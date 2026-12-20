"""Procedural, seamlessly tiling PBR texture sets for the Student Kit.

Every texture covers 1 m x 1 m (meshes are UV'd at 1 UV unit = 100 cm), so
texel density matches across the whole kit.

Outputs per material (UE naming):
  T_<Name>_BC.png   base colour, sRGB. Alpha (painted steel only) = tint mask
  T_<Name>_N.png    normal map, DirectX convention (green down) as UE expects
  T_<Name>_ORM.png  packed linear: R = ambient occlusion, G = roughness, B = metallic
"""
from pathlib import Path

import numpy as np
import math

from PIL import Image, ImageDraw, ImageFont

N = 1024
PX_CM = 100.0 / N  # one pixel in centimetres


def fnoise(rng, beta=1.0, sx=1.0, sy=1.0, hi=None):
    """Periodic (tileable) 1/f^beta noise via FFT, zero mean, unit std.

    sx / sy > 1 squash frequencies along that axis, i.e. stretch features
    along it (sx large -> streaks running horizontally)."""
    w = rng.standard_normal((N, N))
    F = np.fft.fft2(w)
    fy = np.fft.fftfreq(N)[:, None] * N
    fx = np.fft.fftfreq(N)[None, :] * N
    f = np.sqrt((fx * sx) ** 2 + (fy * sy) ** 2)
    f[0, 0] = 1.0
    amp = f ** (-beta)
    if hi:
        amp *= np.exp(-((f / hi) ** 2))
    amp[0, 0] = 0.0
    r = np.real(np.fft.ifft2(F * amp))
    return (r - r.mean()) / r.std()


def smoothstep(a, b, x):
    t = np.clip((x - a) / (b - a), 0.0, 1.0)
    return t * t * (3 - 2 * t)


def normal_from_height(h_cm, strength=1.0, directx=True, px=PX_CM):
    dx = (np.roll(h_cm, -1, axis=1) - np.roll(h_cm, 1, axis=1)) / (2 * px)
    dy_up = -(np.roll(h_cm, -1, axis=0) - np.roll(h_cm, 1, axis=0)) / (2 * px)
    n = np.stack([-dx * strength, -dy_up * strength, np.ones_like(h_cm)], axis=-1)
    n /= np.linalg.norm(n, axis=-1, keepdims=True)
    if directx:
        n[..., 1] *= -1
    return n * 0.5 + 0.5


def to8(a):
    return (np.clip(a, 0, 1) * 255 + 0.5).astype(np.uint8)


def save_set(outdir, name, bc, h, rough, metal, ao, nstrength=1.0, tint_mask=None, px=PX_CM):
    outdir = Path(outdir)
    outdir.mkdir(parents=True, exist_ok=True)
    if tint_mask is not None:
        rgba = np.concatenate([bc, tint_mask[..., None]], axis=-1)
        Image.fromarray(to8(rgba), "RGBA").save(outdir / f"T_{name}_BC.png", optimize=True)
    else:
        Image.fromarray(to8(bc), "RGB").save(outdir / f"T_{name}_BC.png", optimize=True)
    Image.fromarray(to8(normal_from_height(h, nstrength, px=px)), "RGB").save(
        outdir / f"T_{name}_N.png", optimize=True)
    orm = np.stack([ao, rough, metal], axis=-1)
    Image.fromarray(to8(orm), "RGB").save(outdir / f"T_{name}_ORM.png", optimize=True)
    return bc


def pct(a, p):
    return np.percentile(a, p)


# ---------------------------------------------------------------- materials

def wood(rng):
    """Oak-style grain running along U (horizontal)."""
    y = np.repeat((np.arange(N) / N)[:, None], N, axis=1)
    warp = fnoise(rng, 2.0, sx=6, sy=1) * 0.6 + fnoise(rng, 2.0, sx=2, sy=1) * 0.25
    phase = y * 28 + warp * 2.2 + fnoise(rng, 1.6, sx=12, sy=1) * 0.12
    t = phase % 1.0
    ring = smoothstep(0.50, 0.72, t) * (1 - smoothstep(0.82, 1.0, t))
    fiber = fnoise(rng, 1.0, sx=30, sy=1, hi=420)
    pore_n = fnoise(rng, 0.4, sx=10, sy=1, hi=500)
    pores = smoothstep(pct(pore_n, 97.5), pct(pore_n, 99.3), pore_n)
    low = fnoise(rng, 2.5, sx=3, sy=1)

    light = np.array([0.70, 0.50, 0.31])
    dark = np.array([0.47, 0.30, 0.16])
    mix = np.clip(ring * 0.75 + fiber * 0.07 + low * 0.08 + 0.1, 0, 1)[..., None]
    bc = light * (1 - mix) + dark * mix
    bc *= (1 - 0.22 * pores)[..., None]
    bc *= (1 + 0.04 * low)[..., None]

    h = -ring * 0.010 + fiber * 0.002 - pores * 0.012
    rough = np.clip(0.55 + ring * 0.10 + fiber * 0.02 + pores * 0.1, 0, 1)
    ao = 1 - pores * 0.25
    return bc, h, rough, np.zeros_like(h), ao


def steel_brushed(rng):
    streak = fnoise(rng, 0.8, sx=60, sy=1, hi=500)
    coarse = fnoise(rng, 2.0)
    g = 0.74 + streak * 0.025 + coarse * 0.02
    bc = g[..., None] * np.array([1.0, 1.0, 1.02])
    rough = np.clip(0.32 + streak * 0.05 + coarse * 0.04, 0, 1)
    h = streak * 0.0006
    return bc, h, rough, np.ones_like(h), np.ones_like(h)


def steel_painted(rng):
    """Light neutral paint (tinted per material instance) with chips of bare metal."""
    mott = fnoise(rng, 2.2)
    fine = fnoise(rng, 1.0, hi=300)
    chipn = fnoise(rng, 1.1, hi=260) + fnoise(rng, 0.6, hi=450) * 0.45
    chip = smoothstep(pct(chipn, 98.3), pct(chipn, 98.9), chipn)
    grime = np.clip(fnoise(rng, 2.5), 0, None)

    paint = 0.82 + mott * 0.02 + fine * 0.01
    bare = 0.50 + fine * 0.03
    g = paint * (1 - chip) + bare * chip
    g *= 1 - 0.06 * grime
    bc = np.repeat(g[..., None], 3, axis=-1)
    rough = np.clip((0.40 + mott * 0.04 + fine * 0.02) * (1 - chip) + 0.55 * chip, 0, 1)
    h = -chip * 0.008 + fine * 0.0004
    ao = 1 - chip * 0.15
    tint_mask = 1 - chip  # paint gets tinted, bare metal stays grey
    return bc, h, rough, chip, ao, tint_mask


def concrete(rng):
    blot = fnoise(rng, 2.2)
    mid = fnoise(rng, 1.2, hi=300)
    pore_n = fnoise(rng, 0.3, hi=600)
    pores = smoothstep(pct(pore_n, 99.0), pct(pore_n, 99.7), pore_n)
    g = 0.56 + blot * 0.022 + mid * 0.018
    g *= 1 - pores * 0.35
    bc = g[..., None] * np.array([1.0, 0.99, 0.96])
    h = mid * 0.004 + blot * 0.006 - pores * 0.03
    rough = np.clip(0.88 + mid * 0.03, 0, 1)
    ao = 1 - pores * 0.5
    return bc, h, rough, np.zeros_like(h), ao


def prototype_grid(rng):
    """Classic level-blockout grid: 10 cm minor, 50 cm mid, 100 cm major lines."""
    c = (np.arange(N) + 0.5) * PX_CM  # cm

    def lines(spacing, width):
        d = np.abs(((c + spacing / 2) % spacing) - spacing / 2)
        l1 = np.clip(1 - (d - width / 2) / PX_CM, 0, 1)
        return np.maximum(l1[None, :], l1[:, None])

    checker = ((c[None, :] // 50 + c[:, None] // 50) % 2) * 0.025
    g = 0.56 - checker
    g = g * (1 - lines(10, 0.35)) + 0.47 * lines(10, 0.35)
    g = g * (1 - lines(50, 0.8)) + 0.40 * lines(50, 0.8)
    g = g * (1 - lines(100, 1.6)) + 0.30 * lines(100, 1.6)
    bc = np.repeat(g[..., None], 3, axis=-1)
    z = np.zeros((N, N))
    return bc, z, np.full((N, N), 0.6), z, np.ones((N, N))


# ---------------------------------------------------------------- new surfaces

def metal_worn(rng):
    """Neutral polished metal (tinted to brass / gold / silver / nickel) with fine
    scratches and soft tarnish."""
    scratch = np.zeros((N, N))
    for k in range(3):  # three scratch directions
        sx, sy = [(80, 1), (1, 80), (40, 40)][k]
        scratch += np.clip(fnoise(rng, 0.6, sx=sx, sy=sy, hi=600), 0, None)
    scratch = smoothstep(pct(scratch, 94), pct(scratch, 99.5), scratch)
    tarnish = smoothstep(0.3, 1.8, fnoise(rng, 2.2))
    g = 0.90 - tarnish * 0.10 - scratch * 0.03
    bc = np.repeat(g[..., None], 3, axis=-1)
    rough = np.clip(0.25 + tarnish * 0.2 + scratch * 0.15, 0, 1)
    h = -scratch * 0.0015
    return bc, h, rough, np.ones((N, N)), 1 - tarnish * 0.1


def plastic(rng):
    """Light neutral plastic with a fine moulded texture (tint sets the colour)."""
    fine = fnoise(rng, 0.7, hi=350)
    mott = fnoise(rng, 2.2)
    g = 0.82 + mott * 0.01 + fine * 0.005
    bc = np.repeat(g[..., None], 3, axis=-1)
    rough = np.clip(0.42 + fine * 0.03 + mott * 0.02, 0, 1)
    h = fine * 0.0008
    return bc, h, rough, np.zeros((N, N)), np.ones((N, N))


def cardboard(rng):
    """Kraft cardboard: fibres, faint corrugation lines, light scuffs (tintable)."""
    y = np.repeat((np.arange(N) / N)[:, None], N, axis=1)
    fib = fnoise(rng, 0.9, sx=6, sy=1, hi=500)
    mott = fnoise(rng, 2.2)
    flutes = 0.5 + 0.5 * np.cos(2 * math.pi * y * 140)
    scuff = smoothstep(1.6, 2.6, fnoise(rng, 1.4))
    base = np.array([0.66, 0.50, 0.33])
    k = 1 + fib * 0.04 + mott * 0.05 - flutes * 0.015 + scuff * 0.08
    bc = base * k[..., None]
    rough = np.clip(0.82 + fib * 0.03, 0, 1)
    h = flutes * 0.004 + fib * 0.001 - scuff * 0.003
    return bc, h, rough, np.zeros((N, N)), 1 - flutes * 0.04


def fabric(rng):
    """Upholstery weave (plain weave, ~6 mm threads), neutral light grey: tint per MI."""
    f = 160  # thread pairs per 100 cm tile
    yy, xx = np.mgrid[0:N, 0:N] / N
    u, v = xx * f, yy * f
    checker = ((np.floor(u) + np.floor(v)) % 2).astype(float)
    warp = np.abs(np.sin(math.pi * u))
    weft = np.abs(np.sin(math.pi * v))
    weave = checker * warp + (1 - checker) * weft
    fuzz = fnoise(rng, 0.3, hi=700)
    mott = fnoise(rng, 2.5)
    g = 0.80 + weave * 0.06 + fuzz * 0.03 + mott * 0.025
    bc = np.repeat(g[..., None], 3, axis=-1)
    h = weave * 0.02 + fuzz * 0.003
    rough = np.clip(0.88 + fuzz * 0.04, 0, 1)
    return bc, h, rough, np.zeros((N, N)), 0.85 + weave * 0.15


def food_organic(rng):
    """Neutral organic surface (tinted per food): soft mottling, tiny pores/specks."""
    mott = fnoise(rng, 2.0)
    mid = fnoise(rng, 1.2, hi=250)
    pore_n = fnoise(rng, 0.4, hi=600)
    pores = smoothstep(pct(pore_n, 97.0), pct(pore_n, 99.5), pore_n)
    g = 0.86 + mott * 0.05 + mid * 0.02 - pores * 0.12
    bc = np.repeat(g[..., None], 3, axis=-1)
    h = mott * 0.01 + mid * 0.004 - pores * 0.01
    rough = np.clip(0.6 + mid * 0.05 + pores * 0.1, 0, 1)
    return bc, h, rough, np.zeros((N, N)), 1 - pores * 0.3


# ---------------------------------------------------------------- prop faces
# Round props (coins, chips): the face fills the texture; the outer band
# r = 0.965 .. 1.0 is what the coin's edge samples (reeding / chip inserts).

def _polar(size):
    c = (size - 1) / 2
    yy, xx = np.mgrid[0:size, 0:size]
    dx, dy = (xx - c) / (size / 2), (c - yy) / (size / 2)
    return np.hypot(dx, dy), np.arctan2(dy, dx)


def _font(px):
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


def _blur(a, sigma):
    """Gaussian blur (px) via FFT."""
    fy = np.fft.fftfreq(a.shape[0])[:, None]
    fx = np.fft.fftfreq(a.shape[1])[None, :]
    g = np.exp(-2 * (math.pi * sigma) ** 2 * (fx ** 2 + fy ** 2))
    return np.real(np.fft.ifft2(np.fft.fft2(a) * g))


def _draw_layer(size, fn):
    im = Image.new("L", (size, size), 0)
    fn(ImageDraw.Draw(im), size)
    return np.asarray(im, dtype=float) / 255


def _star(cx, cy, ro, ri, n=5, rot=90):
    pts = []
    for i in range(n * 2):
        r = ro if i % 2 == 0 else ri
        a = math.radians(rot + i * 180 / n)
        pts.append((cx + r * math.cos(a), cy - r * math.sin(a)))
    return pts


def _text_centered(d, size, text, px, cy_frac=0.5, fill=255):
    f = _font(px)
    l, t, r, b = d.textbbox((0, 0), text, font=f)
    d.text(((size - (r - l)) / 2 - l, size * cy_frac - (b - t) / 2 - t), text, font=f, fill=fill)


def coin(rng, design, diameter_cm):
    S = 1024
    r, th = _polar(S)
    R = S / 2

    def emblem(d, size):
        c = size / 2
        if design == "gold":
            d.polygon(_star(c, c - 40, 250, 105), fill=255)
            for i in range(24):
                a = 2 * math.pi * i / 24
                x, y = c + 0.72 * R * math.cos(a), c - 0.72 * R * math.sin(a)
                d.ellipse((x - 14, y - 14, x + 14, y + 14), fill=255)
            _text_centered(d, size, "ONE", 100, 0.76)
        else:
            _text_centered(d, size, "50", 330, 0.47)
            d.ellipse((c - 0.70 * R, c - 0.70 * R, c + 0.70 * R, c + 0.70 * R), outline=255, width=14)
            for i in range(12):
                a = 2 * math.pi * i / 12 + math.pi / 12
                x, y = c + 0.77 * R * math.cos(a), c - 0.77 * R * math.sin(a)
                d.polygon(_star(x, y, 30, 13), fill=255)

    em = _blur(_draw_layer(S, emblem), 2.0) * (r < 0.84)
    rim = smoothstep(0.84, 0.86, r) * (1 - smoothstep(0.955, 0.965, r))
    reed = (0.5 + 0.5 * np.cos(th * 140)) * smoothstep(0.968, 0.975, r)
    field_n = fnoise(rng, 1.0, hi=300) * 0.03
    h = (em * 0.9 + rim * 1.0 + reed * 0.6 + field_n) * 0.012
    raised = np.clip(em + rim, 0, 1)
    cavity = np.clip(_blur(raised, 6) - raised, 0, 1)
    g = 0.84 + raised * 0.08 - cavity * 0.35
    bc = np.repeat(g[..., None], 3, axis=-1)
    rough = np.clip(0.36 - raised * 0.14 + cavity * 0.2, 0, 1)
    ao = 1 - cavity * 0.6
    return dict(bc=bc, h=h, rough=rough, metal=np.ones((S, S)), ao=ao, px=diameter_cm / S)


def casino_chip(rng, diameter_cm=3.9):
    """Tint mask (BC alpha) = the chip colour; white inserts / label stay white."""
    S = 1024
    r, th = _polar(S)
    R = S / 2
    seg = (np.floor((th + math.pi) / (2 * math.pi) * 16) % 2 == 0).astype(float)
    inserts = seg * (r > 0.80)
    dash = (np.floor((th + math.pi) / (2 * math.pi) * 48) % 2 == 0) * (r > 0.66) * (r < 0.70) * 1.0
    label = (r < 0.58) * 1.0
    ring = (r > 0.58) * (r < 0.60) * 1.0

    def text(d, size):
        _text_centered(d, size, "100", 230, 0.47)
        _text_centered(d, size, "CASINO", 70, 0.66)
    txt = _draw_layer(S, text)
    white = np.clip(inserts + dash + label, 0, 1)
    g = np.where(white > 0.5, 0.93, 0.85) * (1 - ring * 0.25)
    bc = np.repeat(g[..., None], 3, axis=-1)
    bc[txt > 0.5] = [0.12, 0.12, 0.14]
    mask = (1 - np.clip(white + txt, 0, 1)).astype(float)
    h = (-label * 0.4 - ring * 0.3 + fnoise(rng, 1.0, hi=250) * 0.02) * 0.01
    h = _blur(np.clip(h / 0.01 + 1, 0, 1), 1.5) * 0.01
    rough = np.full((S, S), 0.35) + label * 0.1
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((S, S)), ao=np.ones((S, S)),
                mask=mask, px=diameter_cm / S)


def keycard(rng):
    """Credit-card-size ID / access card face. 1024 x 512, maps 0..1 over the front.
    Tint mask = the coloured header band. Replace with your own art if you like."""
    W, H = 1024, 646  # true card proportions, resized to 1024 x 512 at the end
    im = Image.new("RGB", (W, H), (236, 238, 240))
    mk = Image.new("L", (W, H), 0)
    d, dm = ImageDraw.Draw(im), ImageDraw.Draw(mk)
    band = int(H * 0.30)
    d.rectangle((0, 0, W, band), fill=(230, 230, 230))
    dm.rectangle((0, 0, W, band), fill=255)
    f_big, f_mid, f_small = _font(78), _font(44), _font(32)
    d.text((48, 48), "ACCESS CARD", font=f_big, fill=(255, 255, 255))
    dm.text((48, 48), "ACCESS CARD", font=f_big, fill=0)
    # photo box with a silhouette
    px0, py0, px1, py1 = 48, band + 40, 300, H - 50
    d.rectangle((px0, py0, px1, py1), fill=(200, 204, 210))
    cx = (px0 + px1) // 2
    d.ellipse((cx - 55, py0 + 45, cx + 55, py0 + 155), fill=(150, 156, 166))
    d.pieslice((cx - 105, py0 + 170, cx + 105, py1 + 120), 180, 360, fill=(150, 156, 166))
    d.text((340, band + 45), "NAME SURNAME", font=f_mid, fill=(40, 42, 48))
    d.text((340, band + 110), "LEVEL 1  CLEARANCE", font=f_small, fill=(90, 94, 102))
    d.text((340, band + 155), "ID 00-1234-5678", font=f_small, fill=(90, 94, 102))
    # barcode
    x = 340
    brng = np.random.default_rng(7)
    while x < W - 60:
        wbar = int(brng.integers(2, 9))
        if brng.random() > 0.4:
            d.rectangle((x, H - 150, x + wbar, H - 55), fill=(30, 30, 34))
        x += wbar + int(brng.integers(2, 6))
    im = im.resize((1024, 512), Image.LANCZOS)
    mk = mk.resize((1024, 512), Image.LANCZOS)
    bc = np.asarray(im, dtype=float) / 255
    mask = np.asarray(mk, dtype=float) / 255
    z = np.zeros((512, 1024))
    return dict(bc=bc, h=z, rough=np.full((512, 1024), 0.32), metal=z, ao=np.ones((512, 1024)),
                mask=mask, px=8.56 / 1024)


def soda_label(rng):
    """Wrap-around soda can label, 1024 x 512 (u = around the can, v = top->bottom).
    Tint mask = the can colour; the white wave and lettering stay white."""
    W, H = 1024, 512
    yy, xx = np.mgrid[0:H, 0:W]
    wave_c = H * 0.62 + 34 * np.sin(xx / W * 2 * math.pi * 2)
    wave = (np.abs(yy - wave_c) < 22).astype(float)
    mk = Image.new("L", (W, H), 255)
    im = Image.new("RGB", (W, H), (235, 235, 235))
    d, dm = ImageDraw.Draw(im), ImageDraw.Draw(mk)
    for cx in (W * 0.14, W * 0.64):  # logo twice so it shows from any side
        for txt, size, cy in (("FIZZ", 112, 0.32), ("COLA", 50, 0.83)):
            f = _font(size)
            l, t, r, b = d.textbbox((0, 0), txt, font=f)
            pos = (cx - (r - l) / 2 - l, H * cy - (b - t) / 2 - t)
            d.text(pos, txt, font=f, fill=(250, 250, 250))
            dm.text(pos, txt, font=f, fill=0)
    bc = np.asarray(im, dtype=float) / 255
    mask = np.asarray(mk, dtype=float) / 255 * (1 - wave)
    bc[wave > 0.5] = 0.97
    band = (yy < 10) | (yy > H - 10)  # thin silver rims
    bc[band] = 0.8
    mask[band] = 0
    z = np.zeros((H, W))
    metal = band.astype(float) + (mask > 0.5) * 0.6
    return dict(bc=bc, h=z, rough=np.full((H, W), 0.28), metal=metal, ao=np.ones((H, W)),
                mask=mask, px=21.0 / W)


def hazard_stripes(rng):
    """Tiling 45-degree warning stripes. Tint mask = the yellow stripes (tint = stripe colour)."""
    yy, xx = np.mgrid[0:N, 0:N]
    period = N / 8                       # 8 stripe pairs per 100 cm, tiles seamlessly
    ph = ((xx + yy) % period) / period
    stripe = smoothstep(0.48, 0.52, ph) * (1 - smoothstep(0.98, 1.0, ph))
    yellow = 1 - stripe
    mott = fnoise(rng, 2.0)
    base = yellow[..., None] * np.array([0.92, 0.92, 0.92]) + (1 - yellow[..., None]) * np.array([0.03, 0.03, 0.03])
    bc = base * (1 + mott[..., None] * 0.04)
    rough = np.clip(0.55 + mott * 0.05, 0, 1)
    h = mott * 0.002
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((N, N)), ao=np.ones((N, N)),
                mask=yellow, px=100.0 / N)


def terminal_screen(rng):
    """1024 x 640 computer screen. Tint mask = the text/graphics (tint = text colour,
    e.g. green or amber); the background stays near black. Use with Glow."""
    W, H = 1024, 640
    im = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(im)
    f_big, f = _font(40), _font(26)
    d.rectangle((0, 0, W, 56), fill=255)
    d.text((24, 8), "STUDENT-OS  v1.0", font=f_big, fill=0)
    d.text((W - 250, 12), "SECURE TERMINAL", font=f, fill=0)
    lines = ["> booting core systems ........ OK", "> mounting /data ............... OK",
             "> network link ................. OK", "> security level: 3",
             "", "> ACCESS REQUIRES KEYCARD", "", "> LOGIN: _"]
    for i, t in enumerate(lines):
        d.text((32, 84 + i * 40), t, font=f, fill=255)
    bx = 640                                       # status panel
    d.rectangle((bx, 90, W - 32, 400), outline=255, width=3)
    d.text((bx + 20, 104), "POWER", font=f, fill=255)
    d.text((bx + 20, 194), "SIGNAL", font=f, fill=255)
    d.text((bx + 20, 284), "DOOR LOCK", font=f, fill=255)
    for k, frac in enumerate((0.85, 0.6, 1.0)):
        y = 140 + k * 90
        d.rectangle((bx + 20, y, W - 52, y + 26), outline=255, width=2)
        d.rectangle((bx + 24, y + 4, bx + 24 + int((W - 80 - bx) * frac), y + 22), fill=255)
    for i in range(24):                            # bar graph
        hgt = int(40 + 120 * abs(math.sin(i * 0.7)) * (0.6 + 0.4 * rng.random()))
        x = 32 + i * 24
        d.rectangle((x, H - 40 - hgt, x + 14, H - 40), fill=200)
    d.rectangle((bx, 430, W - 32, H - 40), outline=255, width=3)
    for gx in range(bx, W - 32, 32):
        d.line((gx, 430, gx, H - 40), fill=70)
    for gy in range(430, H - 40, 32):
        d.line((bx, gy, W - 32, gy), fill=70)
    pts = [(bx + 8 + i * 12, int(H - 120 - 60 * math.sin(i * 0.35))) for i in range(30) if bx + 8 + i * 12 < W - 40]
    d.line(pts, fill=255, width=4)
    g = np.asarray(im, dtype=float) / 255
    g = np.maximum(g, _blur(g, 3) * 0.6)           # soft phosphor glow
    scan = 0.85 + 0.15 * (np.arange(H)[:, None] % 4 < 2)
    mask = np.clip(g * scan, 0, 1)
    bg = np.array([0.015, 0.02, 0.02])
    bc = bg * (1 - mask[..., None]) + mask[..., None] * 1.0
    z = np.zeros((H, W))
    return dict(bc=bc, h=z, rough=np.full((H, W), 0.15), metal=z, ao=np.ones((H, W)),
                mask=mask, px=50.0 / W)


def _running_figure(d, x, y, s, fill):
    """Simple running pictogram at (x, y) = head centre, scale s (pixels)."""
    w = int(s * 0.22)
    d.ellipse((x - s * 0.18, y - s * 0.18, x + s * 0.18, y + s * 0.18), fill=fill)
    hip = (x - s * 0.25, y + s * 1.05)
    neck = (x - s * 0.05, y + s * 0.3)
    for seg in ((neck, hip),
                (neck, (x + s * 0.45, y + s * 0.55)), ((x + s * 0.45, y + s * 0.55), (x + s * 0.75, y + s * 0.3)),
                (neck, (x - s * 0.5, y + s * 0.6)), ((x - s * 0.5, y + s * 0.6), (x - s * 0.8, y + s * 0.85)),
                (hip, (x + s * 0.25, y + s * 1.5)), ((x + s * 0.25, y + s * 1.5), (x + s * 0.2, y + s * 2.0)),
                (hip, (x - s * 0.65, y + s * 1.4)), ((x - s * 0.65, y + s * 1.4), (x - s * 1.05, y + s * 1.75))):
        d.line(seg, fill=fill, width=w)
        for px_, py_ in seg:
            d.ellipse((px_ - w / 2, py_ - w / 2, px_ + w / 2, py_ + w / 2), fill=fill)


def exit_sign(rng):
    """1024 x 512 exit sign face. Tint mask = the background (green; red variant for
    US-style signs); running figure, door, arrow and EXIT stay white. Use with Glow."""
    W, H = 1024, 512
    im = Image.new("L", (W, H), 255)              # 255 = tinted background
    d = ImageDraw.Draw(im)
    d.rectangle((60, 70, 300, 440), outline=0, width=22)       # doorway
    _running_figure(d, 420, 150, 120, 0)
    d.polygon([(560, 220), (700, 220), (700, 170), (800, 256), (700, 342), (700, 292), (560, 292)], fill=0)  # arrow
    f = _font(120)
    l, t, r, b = d.textbbox((0, 0), "EXIT", font=f)
    d.text((W - 60 - (r - l) - l, H - 30 - (b - t) - t), "EXIT", font=f, fill=0)
    mask = np.asarray(im, dtype=float) / 255
    mask[:14] = mask[-14:] = 0
    mask[:, :14] = mask[:, -14:] = 0              # white border
    bc = np.repeat((1 - mask)[..., None] * 0.95 + mask[..., None] * 0.9, 3, axis=-1)
    z = np.zeros((H, W))
    return dict(bc=bc, h=z, rough=np.full((H, W), 0.35), metal=z, ao=np.ones((H, W)),
                mask=mask, px=36.0 / W)


# ---------------------------------------------------------------- general surfaces
# All tile every 100 cm (1 UV), cm-accurate, so they line up with the UE grid.

def _cm_grid():
    c = (np.arange(N) + 0.5) * PX_CM
    return np.meshgrid(c, c)  # xc, yc in cm (yc = texture rows, top -> bottom)


def _joint(d, width, bevel):
    """1 inside a block, 0 in the joint, smooth bevel: d = distance to nearest joint (cm)."""
    return smoothstep(width / 2, width / 2 + bevel, d)


def brick(rng):
    """Running-bond bricks 25 x 6.25 cm, 1 cm mortar. Tint mask = bricks (tint = brick colour)."""
    xc, yc = _cm_grid()
    bw, bh = 25.0, 6.25
    row = np.floor(yc / bh).astype(int)
    xo = (xc + (row % 2) * bw / 2) % 100
    col = np.floor(xo / bw).astype(int)
    dx = np.minimum(xo % bw, bw - xo % bw)
    dy = np.minimum(yc % bh, bh - yc % bh)
    block = _joint(dx, 1.0, 0.5) * _joint(dy, 1.0, 0.5)
    tone = rng.uniform(-1, 1, (16, 4))[row % 16, col % 4]
    grit = fnoise(rng, 0.6, hi=500)
    blot = fnoise(rng, 1.8)
    b = 0.78 + tone * 0.07 + grit * 0.02 + blot * 0.03
    mortar = 0.62 + grit * 0.03
    g = block * b + (1 - block) * mortar
    bc = g[..., None] * np.array([1.0, 0.98, 0.95])
    h = block * 0.6 + grit * 0.01 + blot * 0.015 - (1 - block) * 0.1
    rough = 0.86 + grit * 0.03
    return dict(bc=bc, h=h, rough=np.clip(rough, 0, 1), metal=np.zeros((N, N)),
                ao=0.55 + 0.45 * block, mask=block)


def tiles(rng):
    """25 cm ceramic tiles, 0.5 cm grout. Tint mask = tiles (grout stays grey)."""
    xc, yc = _cm_grid()
    s = 25.0
    dx = np.minimum(xc % s, s - xc % s)
    dy = np.minimum(yc % s, s - yc % s)
    block = _joint(dx, 0.5, 0.35) * _joint(dy, 0.5, 0.35)
    tid = (np.floor(yc / s) * 4 + np.floor(xc / s)).astype(int)
    tone = rng.uniform(-1, 1, 16)[tid % 16]
    mott = fnoise(rng, 2.0)
    g = block * (0.9 + tone * 0.02 + mott * 0.01) + (1 - block) * (0.45 + mott * 0.02)
    bc = g[..., None] * np.ones(3)
    h = block * 0.3 + mott * 0.002
    rough = block * (0.18 + mott * 0.03) + (1 - block) * 0.9
    return dict(bc=bc, h=h, rough=np.clip(rough, 0, 1), metal=np.zeros((N, N)),
                ao=0.6 + 0.4 * block, mask=block)


def wood_floor(rng):
    """Floorboards 20 cm wide, joints staggered, running along U.
    Tint mask = all (tint darkens / stains the wood)."""
    xc, yc = _cm_grid()
    pw = 20.0
    row = np.floor(yc / pw).astype(int)
    offs = np.array([0.0, 37.0, 71.0, 13.0, 56.0])
    xs = (xc + offs[row % 5]) % 100
    seam = _joint(np.minimum(yc % pw, pw - yc % pw), 0.25, 0.15) * _joint(np.minimum(xs, 100 - xs), 0.25, 0.15)
    grain = fnoise(rng, 1.1, sx=1, sy=14)          # stretched along U (horizontal streaks)
    fine = fnoise(rng, 0.7, sx=1, sy=30, hi=500)
    gr = np.empty_like(grain)
    fn = np.empty_like(fine)
    for r in range(5):                              # each board gets its own slice of grain
        sel = row == r
        shift = int(rng.integers(0, N))
        gr[sel] = np.roll(grain, shift, axis=1)[sel]
        fn[sel] = np.roll(fine, shift // 2, axis=1)[sel]
    tone = rng.uniform(-1, 1, 5)[row % 5]
    rings = 0.5 + 0.5 * np.sin(gr * 3.0)
    base = np.array([0.62, 0.43, 0.25])
    k = 1 + tone * 0.08 + (rings - 0.5) * 0.18 + fn * 0.04
    bc = base * k[..., None] * (0.35 + 0.65 * seam[..., None])
    h = seam * 0.1 + fn * 0.002 + rings * 0.003
    rough = np.clip(0.55 + fn * 0.05 - rings * 0.05, 0, 1)
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((N, N)), ao=0.5 + 0.5 * seam,
                mask=np.ones((N, N)))


def plaster(rng):
    """Painted plaster wall: soft trowel marks. Tint mask = all (tint = paint colour)."""
    trowel = fnoise(rng, 2.4, sx=1.5, sy=1)
    fine = fnoise(rng, 0.8, hi=400)
    g = 0.9 + trowel * 0.012 + fine * 0.006
    bc = g[..., None] * np.ones(3)
    h = trowel * 0.02 + fine * 0.002
    rough = np.clip(0.85 + fine * 0.03, 0, 1)
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((N, N)), ao=np.ones((N, N)), mask=np.ones((N, N)))


def metal_tread(rng):
    """Diamond tread plate: raised bars alternating +/-45 deg on a 3.125 cm grid."""
    xc, yc = _cm_grid()
    s = 100 / 32
    cx = np.floor(xc / s)
    cy = np.floor(yc / s)
    lx = xc - (cx + 0.5) * s
    ly = yc - (cy + 0.5) * s
    sign = np.where((cx + cy) % 2 == 0, 1.0, -1.0)
    u = (lx + sign * ly) / math.sqrt(2)
    v = (lx - sign * ly) / math.sqrt(2)
    e = (u / 1.25) ** 2 + (v / 0.28) ** 2
    bump = smoothstep(1.0, 0.55, e)
    scratch = fnoise(rng, 0.5, sx=1, sy=8, hi=600)
    blot = fnoise(rng, 2.0)
    rim = smoothstep(1.6, 1.0, e) - bump               # thin dark contact edge round each bar
    g = 0.5 + bump * 0.2 - rim * 0.12 + scratch * 0.02 + blot * 0.03
    bc = g[..., None] * np.array([1.0, 1.0, 1.02])
    h = bump * 0.15 + scratch * 0.001
    rough = np.clip(0.38 + blot * 0.06 - bump * 0.08 + scratch * 0.03, 0.1, 1)
    return dict(bc=bc, h=h, rough=rough, metal=np.ones((N, N)), ao=0.75 + 0.25 * (1 - rim), mask=None)


def asphalt(rng):
    """Road asphalt: dark binder with light aggregate stones."""
    stones_n = fnoise(rng, 0.2, hi=500)
    stones = smoothstep(pct(stones_n, 80), pct(stones_n, 92), stones_n)
    mid = fnoise(rng, 1.5)
    pore_n = fnoise(rng, 0.3, hi=700)
    pores = smoothstep(pct(pore_n, 97), pct(pore_n, 99.5), pore_n)
    g = 0.11 + stones * 0.12 + mid * 0.012 - pores * 0.05
    bc = g[..., None] * np.array([1.0, 1.0, 1.02])
    h = stones * 0.08 - pores * 0.1 + mid * 0.01
    rough = np.clip(0.9 - stones * 0.1, 0, 1)
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((N, N)), ao=1 - pores * 0.5, mask=None)


def grass(rng):
    """Stylised short lawn: blade streaks in two directions, mixed greens."""
    b1 = fnoise(rng, 0.6, sx=1, sy=5, hi=500)
    b2 = fnoise(rng, 0.6, sx=5, sy=1, hi=500)
    patch = fnoise(rng, 2.2)
    dry = smoothstep(1.2, 2.2, fnoise(rng, 1.8))
    blades = np.maximum(b1, b2)
    green = np.array([0.13, 0.30, 0.05])
    light = np.array([0.30, 0.48, 0.10])
    straw = np.array([0.45, 0.42, 0.18])
    t = np.clip(0.5 + blades * 0.25 + patch * 0.15, 0, 1)[..., None]
    bc = green * (1 - t) + light * t
    bc = bc * (1 - dry[..., None] * 0.6) + straw * dry[..., None] * 0.6
    h = blades * 0.05 + patch * 0.02
    rough = np.clip(0.88 + blades * 0.03, 0, 1)
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((N, N)), ao=0.75 + 0.25 * t[..., 0], mask=None)


def carpet(rng):
    """Loop-pile carpet. Tint mask = all (tint = carpet colour)."""
    pile = fnoise(rng, 0.2, hi=650)
    tuft = fnoise(rng, 0.7, hi=300)
    wear = fnoise(rng, 2.5)
    g = 0.78 + pile * 0.05 + tuft * 0.03 + wear * 0.02
    bc = g[..., None] * np.ones(3)
    h = pile * 0.03 + tuft * 0.02
    return dict(bc=bc, h=h, rough=np.ones((N, N)), metal=np.zeros((N, N)), ao=0.85 + 0.15 * (pile > 0),
                mask=np.ones((N, N)))


def bark(rng):
    """Tree bark: long vertical ridges split by dark fissures (U = round the trunk,
    V = up). Tint mask = all, so one set makes brown oak bark and pale birch bark."""
    ridge = fnoise(rng, 0.55, sx=1, sy=9, hi=90)
    ridge2 = fnoise(rng, 0.8, sx=1, sy=5, hi=300)
    patch = fnoise(rng, 2.2)
    r = ridge + ridge2 * 0.35
    fiss = smoothstep(-0.6, -1.3, r)                     # deep cracks between ridges
    marks = smoothstep(2.2, 3.0, fnoise(rng, 1.0, sx=8, sy=1, hi=300))  # short horizontal scars
    g = 0.80 + ridge2 * 0.03 + patch * 0.04
    g = g * (1 - 0.7 * fiss) * (1 - 0.4 * marks)
    bc = np.repeat(g[..., None], 3, axis=-1)
    h = np.clip(r, -1.5, 1.5) * 0.12 - fiss * 0.15
    rough = np.clip(0.85 + fiss * 0.1, 0, 1)
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((N, N)), ao=1 - fiss * 0.5, mask=np.ones((N, N)))


def foliage(rng):
    """Dense leafy canopy: thousands of overlapping leaves (2-4 cm) over dark gaps.
    Tint mask = all (tint = leaf colour: green, dark pine, autumn...)."""
    g = np.full((N, N), 0.12)
    h = np.zeros((N, N))
    ao = np.full((N, N), 0.35)
    n_leaves = 11000
    for k in range(n_leaves):
        L = rng.uniform(22, 42)
        W = L * rng.uniform(0.38, 0.5)
        a = rng.uniform(0, math.pi)
        cx, cy = rng.uniform(0, N, 2)
        R = int(L / 2) + 2
        ys, xs = np.mgrid[-R:R + 1, -R:R + 1]
        u = (xs * math.cos(a) + ys * math.sin(a)) / (L / 2)
        v = (-xs * math.sin(a) + ys * math.cos(a)) / (W / 2)
        inside = u * u + v * v <= 1
        if not inside.any():
            continue
        iy = (ys + int(cy)) % N
        ix = (xs + int(cx)) % N
        layer = k / n_leaves
        dome = np.sqrt(np.clip(1 - u * u - v * v, 0, 1))
        shade = rng.uniform(0.6, 1.0) * (0.8 + 0.2 * dome) * (1 - 0.18 * (np.abs(v) < 0.12))  # midrib
        sel = (iy[inside], ix[inside])
        g[sel] = shade[inside]
        h[sel] = layer * 0.6 + dome[inside] * 0.15
        ao[sel] = 0.55 + 0.45 * layer
    rough = np.clip(0.65 + (g < 0.2) * 0.3, 0, 1)
    bc = np.repeat(g[..., None], 3, axis=-1)
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((N, N)), ao=ao, mask=np.ones((N, N)))

def rock(rng):
    """Weathered stone: large tonal patches, faint strata, cracks and lichen-free grit.
    Tint mask = all (grey granite, sandstone, dark basalt)."""
    big = fnoise(rng, 2.0)
    mid = fnoise(rng, 1.3, hi=200)
    grit = fnoise(rng, 0.5, hi=600)
    strata = np.sin(np.linspace(0, 2 * math.pi * 9, N)[:, None] + fnoise(rng, 2.0) * 1.2) * np.ones((1, N))
    crack = smoothstep(0.06, 0.0, np.abs(fnoise(rng, 1.6, hi=160)))
    g = 0.68 + big * 0.06 + mid * 0.05 + grit * 0.04 + strata * 0.03
    g = g * (1 - 0.45 * crack)
    bc = np.repeat(np.clip(g, 0, 1)[..., None], 3, axis=-1)
    h = big * 0.4 + mid * 0.25 + grit * 0.03 + strata * 0.05 - crack * 0.25
    rough = np.clip(0.82 + grit * 0.04 + crack * 0.1, 0, 1)
    return dict(bc=bc, h=h, rough=rough, metal=np.zeros((N, N)), ao=1 - crack * 0.4, mask=np.ones((N, N)))


TEXTURE_SETS = {
    # name: (generator, normal strength, seed, folder under Textures/)
    "Wood_Oak": (wood, 6.0, 11, "Surfaces"),
    "Steel_Brushed": (steel_brushed, 3.0, 12, "Surfaces"),
    "Steel_Painted": (steel_painted, 4.0, 13, "Surfaces"),
    "Concrete": (concrete, 5.0, 14, "Surfaces"),
    "Prototype_Grid": (prototype_grid, 1.0, 15, "Surfaces"),
    "Metal_Worn": (metal_worn, 3.0, 16, "Surfaces"),
    "Plastic": (plastic, 2.0, 17, "Surfaces"),
    "Cardboard": (cardboard, 3.0, 22, "Surfaces"),
    "Food_Organic": (food_organic, 3.0, 23, "Surfaces"),
    "Fabric": (fabric, 3.0, 25, "Surfaces"),
    "Hazard_Stripes": (hazard_stripes, 1.0, 26, "Surfaces"),
    "Brick": (brick, 2.5, 30, "Surfaces"),
    "Tiles": (tiles, 2.0, 31, "Surfaces"),
    "Wood_Floor": (wood_floor, 2.0, 32, "Surfaces"),
    "Plaster": (plaster, 2.0, 33, "Surfaces"),
    "Metal_Tread": (metal_tread, 2.5, 34, "Surfaces"),
    "Asphalt": (asphalt, 2.5, 35, "Surfaces"),
    "Grass": (grass, 2.0, 36, "Surfaces"),
    "Carpet": (carpet, 2.0, 37, "Surfaces"),
    "Bark": (bark, 2.5, 38, "Environment/Nature"),
    "Foliage": (foliage, 2.0, 39, "Environment/Nature"),
    "Rock": (rock, 3.0, 40, "Environment/Nature"),
    "Coin_Gold": (lambda rng: coin(rng, "gold", 2.6), 0.6, 18, "Props/Coins"),
    "Coin_Silver": (lambda rng: coin(rng, "silver", 2.4), 0.6, 19, "Props/Coins"),
    "CasinoChip": (casino_chip, 0.6, 20, "Props/Coins"),
    "Keycard": (keycard, 1.0, 21, "Props/Keys"),
    "SodaCan": (soda_label, 1.0, 24, "Props/Drinks"),
    "Screen_Terminal": (terminal_screen, 0.5, 27, "Props/Terminals"),
    "ExitSign": (exit_sign, 0.5, 28, "Props/Signs"),
}


def build_all(outdir):
    """Writes every texture set into its folder; returns {name: (base colour, tint mask)}."""
    result = {}
    for name, (gen, strength, seed, folder) in TEXTURE_SETS.items():
        out = gen(np.random.default_rng(seed))
        if isinstance(out, dict):
            d = out
        else:
            d = dict(zip(("bc", "h", "rough", "metal", "ao", "mask"), out))
        bc = np.clip(d["bc"], 0, 1)
        save_set(Path(outdir) / folder, name, bc, d["h"], d["rough"], d["metal"], d["ao"],
                 strength, d.get("mask"), d.get("px", PX_CM))
        result[name] = (bc, d.get("mask"))
        print(f"  texture set {folder}/{name}")
    return result


def load_all(outdir):
    """Reads the base colours back (for previews) without regenerating."""
    result = {}
    for name, (_, _, _, folder) in TEXTURE_SETS.items():
        a = np.asarray(Image.open(Path(outdir) / folder / f"T_{name}_BC.png")).astype(float) / 255
        result[name] = (a[..., :3], a[..., 3] if a.shape[-1] == 4 else None)
    return result


if __name__ == "__main__":
    build_all(Path(__file__).resolve().parent.parent / "StudentKit" / "Textures")
