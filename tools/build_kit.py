"""Builds the Student Kit: textures, meshes (.glb) and preview images.

    python3 tools/build_kit.py            # everything
    python3 tools/build_kit.py --no-tex   # reuse existing textures

Authoring space: centimetres, Z up, X = width, -Y = front (like Blender).
The glTF writer converts to glTF's metres / Y-up, which UE5 converts back to
centimetres / Z-up on import.
"""
import json
import math
import shutil
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, str(Path(__file__).resolve().parent))
import textures  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent / "StudentKit"
MESH_DIR = ROOT / "Meshes"
TEX_DIR = ROOT / "Textures"
PREVIEW_DIR = ROOT / "Previews"

# Material slots: StudentKit/materials.json is the single source of truth
# (the Unreal importer reads the same file).
METALLIC_SETS = {"Metal_Tread", "Steel_Brushed", "Metal_Worn", "Coin_Gold", "Coin_Silver"}


def load_materials():
    raw = json.loads((ROOT / "materials.json").read_text())["materials"]
    out = {}
    for name, m in raw.items():
        if m.get("type") == "glass":
            out[name] = dict(glass=True, color=tuple(m["color"]), opacity=m["opacity"], rough=m["roughness"])
        elif m.get("type") == "hlsl":  # procedural shader: no textures to preview
            out[name] = dict(hlsl=True, tex=None, tint=tuple(m.get("params", {}).get("Color", (0.5, 0.5, 0.5))))
        else:
            out[name] = dict(tex=m["textures"], tint=tuple(m.get("tint", (1, 1, 1))),
                             metal=1.0 if m["textures"] in METALLIC_SETS else 0.0, rough=0.5,
                             glow=m.get("glow", 0.0))
    return out


MATERIALS = load_materials()


def srgb_to_lin(c):
    c = np.asarray(c, float)
    return np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)


def lin_to_srgb(c):
    c = np.clip(np.asarray(c, float), 0, 1)
    return np.where(c <= 0.0031308, c * 12.92, 1.055 * c ** (1 / 2.4) - 0.055)


# ------------------------------------------------------------------ mesh builder

def _signed_area(pts):
    x, y = pts[:, 0], pts[:, 1]
    return 0.5 * np.sum(x * np.roll(y, -1) - np.roll(x, -1) * y)


def _earclip(pts):
    """Triangulate a simple CCW polygon (ear clipping)."""
    idx = list(range(len(pts)))
    tris = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    guard = 0
    while len(idx) > 3 and guard < 10000:
        guard += 1
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if cross(a, b, c) <= 1e-12:
                continue
            if any(cross(a, b, pts[j]) >= 0 and cross(b, c, pts[j]) >= 0 and cross(c, a, pts[j]) >= 0
                   for j in idx if j not in (i0, i1, i2)):
                continue
            tris.append((i0, i1, i2))
            idx.pop(k)
            break
        else:
            raise ValueError("polygon could not be triangulated")
    tris.append(tuple(idx))
    return tris


def rot_x(deg):
    a = math.radians(deg)
    return np.array([[1, 0, 0], [0, math.cos(a), -math.sin(a)], [0, math.sin(a), math.cos(a)]])


def rot_y(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), 0, math.sin(a)], [0, 1, 0], [-math.sin(a), 0, math.cos(a)]])


def circle_profile(R, r, zc, a0=-90, a1=270, n=20):
    """(radius, z) points round a circle centred at (R, zc): for donut-like lathes."""
    return [(R + r * math.cos(math.radians(a)), zc + r * math.sin(math.radians(a)))
            for a in np.linspace(a0, a1, n + 1)]


def rot_z(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])


def cross_shape(size, arm):
    """Medical cross outline (plus sign), centred."""
    s, w = size, arm
    return [(-w, -s), (w, -s), (w, -w), (s, -w), (s, w), (w, w), (w, s), (-w, s), (-w, w), (-s, w), (-s, -w), (-w, -w)]


def round_poly(pts, r, seg=4):
    """Soften every corner of a 2D outline (quadratic curve, radius ~r)."""
    pts = [np.asarray(q, float) for q in pts]
    n = len(pts)
    out = []
    for i in range(n):
        a, v, b = pts[i - 1], pts[i], pts[(i + 1) % n]
        da, db = a - v, b - v
        la, lb = np.linalg.norm(da), np.linalg.norm(db)
        d = min(r, 0.45 * la, 0.45 * lb)
        p1, p2 = v + da / la * d, v + db / lb * d
        for t in np.linspace(0, 1, seg + 1):
            out.append(tuple((1 - t) ** 2 * p1 + 2 * (1 - t) * t * v + t ** 2 * p2))
    return out


def side_part(m, mat, outline, thick, y=0.0, r=0.8):
    """Chunky side-profile piece: outline drawn in X (length) / Z (height),
    rounded, extruded `thick` across Y and centred on y."""
    t = Mesh("tmp")
    t.extrude(mat, round_poly(outline, r), -thick / 2, thick / 2, smooth_deg=50)
    m.add_mesh(t, rot_x(90), (0, y, 0))


def rounded_rect(w, h, r, seg=6):
    pts = []
    for cx, cy, a0 in ((w / 2 - r, -h / 2 + r, -90), (w / 2 - r, h / 2 - r, 0),
                       (-w / 2 + r, h / 2 - r, 90), (-w / 2 + r, -h / 2 + r, 180)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
    return pts


class Mesh:
    def __init__(self, name, rng_seed=0):
        self.name = name
        self.parts = {}
        self.collision = []  # list of (verts, faces) convex hulls -> UCX_ meshes
        self.rng = np.random.default_rng(rng_seed)

    def col_hull(self, verts, faces):
        """Convex collision piece. faces: vertex index lists (any winding)."""
        self.collision.append((np.asarray(verts, float), faces))

    def col_box(self, mn, mx):
        (x0, y0, z0), (x1, y1, z1) = mn, mx
        v = [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
             (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]
        f = [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]
        self.col_hull(v, f)

    def col_cyl(self, r, z0, z1, seg=12, centre=(0, 0)):
        """Convex upright cylinder collision (lets barrels roll with physics)."""
        cx, cy = centre
        a = np.linspace(0, 2 * math.pi, seg, endpoint=False)
        ring = [(cx + r * math.cos(t), cy + r * math.sin(t)) for t in a]
        v = [(x, y, z0) for x, y in ring] + [(x, y, z1) for x, y in ring]
        f = [list(range(seg)), list(range(seg, 2 * seg))]
        f += [(i, (i + 1) % seg, seg + (i + 1) % seg, seg + i) for i in range(seg)]
        self.col_hull(v, f)

    def col_ellipsoid(self, centre, radii, seg=10, rings=6):
        """Convex ellipsoid collision (rolling rocks / tumbleweed)."""
        c, R = np.asarray(centre, float), np.asarray(radii, float)
        v = [tuple(c + R * (0, 0, -1))]
        for j in range(1, rings):
            th = math.pi * j / rings - math.pi / 2
            for i in range(seg):
                ph = 2 * math.pi * i / seg
                v.append(tuple(c + R * (math.cos(th) * math.cos(ph), math.cos(th) * math.sin(ph), math.sin(th))))
        v.append(tuple(c + R * (0, 0, 1)))
        top = len(v) - 1
        ring = lambda j, i: 1 + (j - 1) * seg + i % seg
        f = [(0, ring(1, i + 1), ring(1, i)) for i in range(seg)]
        f += [(top, ring(rings - 1, i), ring(rings - 1, i + 1)) for i in range(seg)]
        for j in range(1, rings - 1):
            f += [(ring(j, i), ring(j, i + 1), ring(j + 1, i + 1), ring(j + 1, i)) for i in range(seg)]
        self.col_hull(v, f)

    def col_cone(self, r0, r1, z0, z1, seg=12):
        """Convex upright frustum collision (traffic cones)."""
        a = np.linspace(0, 2 * math.pi, seg, endpoint=False)
        v = [(r0 * math.cos(t), r0 * math.sin(t), z0) for t in a] + [(r1 * math.cos(t), r1 * math.sin(t), z1) for t in a]
        f = [list(range(seg)), list(range(seg, 2 * seg))]
        f += [(i, (i + 1) % seg, seg + (i + 1) % seg, seg + i) for i in range(seg)]
        self.col_hull(v, f)

    def tube(self, mat, pts, r, seg=10):
        """Smooth tube along a polyline (fuses, cables, pipes). Ends are capped."""
        pts = [np.asarray(q, float) for q in pts]
        for p0, p1 in zip(pts[:-1], pts[1:]):
            self.cyl(mat, p0, p1, r, seg=seg, caps=False)
        for q in pts:                                  # little joint spheres hide seams
            self.lathe(mat, [(0, -r), (r * 0.71, -r * 0.71), (r, 0), (r * 0.71, r * 0.71), (0, r)],
                       seg=seg, smooth_deg=90, centre=tuple(q))

    def _part(self, mat):
        if mat not in MATERIALS:
            raise KeyError(mat)
        return self.parts.setdefault(mat, {"P": [], "N": [], "UV": [], "I": []})

    def poly(self, mat, pts, normal, uvs):
        """Convex planar polygon; winding fixed up to face `normal`."""
        p = self._part(mat)
        pts = np.asarray(pts, float)
        n = np.asarray(normal, float)
        n = n / np.linalg.norm(n)
        order = list(range(len(pts)))
        if np.dot(np.cross(pts[1] - pts[0], pts[2] - pts[0]), n) < 0:
            order.reverse()
        base = len(p["P"])
        for i in order:
            p["P"].append(pts[i])
            p["N"].append(n)
            p["UV"].append(uvs[i])
        for k in range(1, len(pts) - 1):
            p["I"] += [base, base + k, base + k + 1]

    def quad_world(self, mat, pts, normal, off=(0.0, 0.0)):
        """Planar-projected UVs at 1 UV = 100 cm, projected along the dominant normal axis."""
        k = int(np.argmax(np.abs(normal)))
        a, b = [i for i in range(3) if i != k]
        uvs = [(pt[a] / 100 + off[0], pt[b] / 100 + off[1]) for pt in pts]
        self.poly(mat, pts, normal, uvs)

    def box(self, mat, mn, mx, grain=None, skip=()):
        """Axis-aligned box. Texture U runs along `grain` axis (0/1/2) or the
        longest side of each face, so wood grain follows the length of a part."""
        mn = np.asarray(mn, float)
        mx = np.asarray(mx, float)
        size = mx - mn
        off = self.rng.random(2)
        for k in range(3):
            a, b = [i for i in range(3) if i != k]
            for sign in (-1, 1):
                if (k, sign) in skip:
                    continue
                c = mx[k] if sign > 0 else mn[k]
                corners = []
                for ua, ub in ((mn[a], mn[b]), (mx[a], mn[b]), (mx[a], mx[b]), (mn[a], mx[b])):
                    pt = np.zeros(3)
                    pt[k], pt[a], pt[b] = c, ua, ub
                    corners.append(pt)
                if grain is not None and grain in (a, b):
                    u_ax = grain
                else:
                    u_ax = a if size[a] >= size[b] else b
                v_ax = b if u_ax == a else a
                uvs = [(pt[u_ax] / 100 + off[0], pt[v_ax] / 100 + off[1]) for pt in corners]
                nrm = np.zeros(3)
                nrm[k] = sign
                self.poly(mat, corners, nrm, uvs)

    def soft_box(self, mat, mn, mx, r, steps=4):
        """Box with every edge and corner rounded by radius r (cushions, mattresses).
        Smooth normals; UVs projected per face at 1 UV = 100 cm."""
        p = self._part(mat)
        mn, mx = np.asarray(mn, float), np.asarray(mx, float)
        c, h = (mn + mx) / 2, (mx - mn) / 2
        r = min(r, *(h * 0.999))
        inner = h - r
        ang = np.radians(np.linspace(0, 45, steps + 1)[1:])

        def samples(k):
            mid = np.linspace(-inner[k], inner[k], max(2, int(2 * inner[k] / 25) + 2))
            edge = inner[k] + r * np.tan(ang)
            return np.concatenate([-edge[::-1], mid, edge])

        for k in range(3):
            a, b = [i for i in range(3) if i != k]
            sa, sb = samples(a), samples(b)
            for sign in (-1, 1):
                base = len(p["P"])
                for vb in sb:
                    for va in sa:
                        q = np.zeros(3)
                        q[k], q[a], q[b] = sign * (inner[k] + r), va, vb
                        cl = np.clip(q, -inner, inner)
                        d = q - cl
                        n = d / np.linalg.norm(d)
                        pt = c + cl + n * r
                        p["P"].append(pt)
                        p["N"].append(n)
                        p["UV"].append((pt[a] / 100, pt[b] / 100))
                na = len(sa)
                for j in range(len(sb) - 1):
                    for i in range(na - 1):
                        v0 = base + j * na + i
                        quad = (v0, v0 + 1, v0 + na + 1, v0 + na)
                        P = [p["P"][q] for q in quad]
                        g = np.cross(P[1] - P[0], P[2] - P[0])
                        nn = np.zeros(3)
                        nn[k] = sign
                        if np.dot(g, nn) < 0:
                            quad = quad[::-1]
                        p["I"] += [quad[0], quad[1], quad[2], quad[0], quad[2], quad[3]]

    def cyl(self, mat, p0, p1, r, seg=16, caps=True):
        """Cylinder from p0 to p1, smooth sides. U runs along the length."""
        p = self._part(mat)
        p0 = np.asarray(p0, float)
        p1 = np.asarray(p1, float)
        axis = p1 - p0
        L = np.linalg.norm(axis)
        d = axis / L
        helper = np.array([0, 0, 1.0]) if abs(d[2]) < 0.9 else np.array([1.0, 0, 0])
        e1 = np.cross(d, helper)
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(d, e1)
        off = self.rng.random(2)
        base = len(p["P"])
        for i in range(seg + 1):
            ang = 2 * math.pi * i / seg
            n = math.cos(ang) * e1 + math.sin(ang) * e2
            v = ang * r / 100 + off[1]
            p["P"] += [p0 + r * n, p1 + r * n]
            p["N"] += [n, n]
            p["UV"] += [(off[0], v), (L / 100 + off[0], v)]
        tris = []
        for i in range(seg):
            a, b, c, e = base + 2 * i, base + 2 * i + 1, base + 2 * i + 2, base + 2 * i + 3
            tris.append((a, c, e))
            tris.append((a, e, b))
        # verify outward winding on the first triangle, flip all if needed
        P = p["P"]
        t0 = tris[0]
        fn = np.cross(P[t0[1]] - P[t0[0]], P[t0[2]] - P[t0[0]])
        if np.dot(fn, p["N"][t0[0]]) < 0:
            tris = [(x, z, y) for x, y, z in tris]
        for t in tris:
            p["I"] += list(t)
        if caps:
            for centre, sgn in ((p0, -1), (p1, 1)):
                ring = [centre + r * (math.cos(2 * math.pi * i / seg) * e1 +
                                      math.sin(2 * math.pi * i / seg) * e2) for i in range(seg)]
                uvs = [(np.dot(q, e1) / 100, np.dot(q, e2) / 100) for q in ring]
                self.poly(mat, ring, d * sgn, uvs)


    # -- helpers for props ------------------------------------------------
    def _wall(self, mat, loop, z0, z1, smooth_deg=35):
        """Vertical wall along a closed 2D loop; normals point to the right of the
        direction of travel (outward for a CCW loop, into the hole for a CW loop)."""
        p = self._part(mat)
        loop = np.asarray(loop, float)
        n = len(loop)
        en = []
        for i in range(n):
            d = loop[(i + 1) % n] - loop[i]
            e = np.array([d[1], -d[0], 0.0])
            en.append(e / (np.linalg.norm(e) + 1e-12))
        cos_lim = math.cos(math.radians(smooth_deg))
        vn = []
        for i in range(n):
            a, b = en[i - 1], en[i]
            vn.append((a + b) / np.linalg.norm(a + b) if np.dot(a, b) > cos_lim else None)
        u = 0.0
        for i in range(n):
            j = (i + 1) % n
            p0, p1 = loop[i], loop[j]
            L = np.linalg.norm(p1 - p0)
            n0 = vn[i] if vn[i] is not None else en[i]
            n1 = vn[j] if vn[j] is not None else en[i]
            base = len(p["P"])
            for (q, nn, uu) in ((p0, n0, u), (p1, n1, u + L)):
                p["P"] += [np.array([q[0], q[1], z0]), np.array([q[0], q[1], z1])]
                p["N"] += [nn, nn]
                p["UV"] += [(uu / 100, z0 / 100), (uu / 100, z1 / 100)]
            p["I"] += [base, base + 2, base + 3, base, base + 3, base + 1]
            u += L

    def extrude(self, mat, pts, z0, z1, mat_top=None, mat_bot=None, uv_top=None, uv_bot=None, smooth_deg=35):
        """Extrude a simple 2D polygon (XY) between z0 and z1. Concave shapes are fine."""
        pts = np.asarray(pts, float)
        if _signed_area(pts) < 0:
            pts = pts[::-1]
        tris = _earclip(pts)
        for z, nz, m, uvf in ((z1, 1, mat_top or mat, uv_top), (z0, -1, mat_bot or mat, uv_bot)):
            uvf = uvf or (lambda x, y: (x / 100, y / 100))
            p = self._part(m)
            base = len(p["P"])
            for x, y in pts:
                p["P"].append(np.array([x, y, z]))
                p["N"].append(np.array([0, 0, float(nz)]))
                p["UV"].append(uvf(x, y))
            for a, b, c in tris:
                p["I"] += [base + a, base + b, base + c] if nz > 0 else [base + a, base + c, base + b]
        self._wall(mat, pts, z0, z1, smooth_deg)

    def ring_extrude(self, mat, outer, inner, z0, z1):
        """Flat ring (e.g. a key head with a hole): outer and inner loops have the
        same number of points, both CCW."""
        outer = np.asarray(outer, float)
        inner = np.asarray(inner, float)
        n = len(outer)
        for z, nz in ((z1, 1), (z0, -1)):
            for i in range(n):
                j = (i + 1) % n
                q = [outer[i], outer[j], inner[j], inner[i]]
                pts = [np.array([a[0], a[1], z]) for a in q]
                self.poly(mat, pts, (0, 0, nz), [(a[0] / 100, a[1] / 100) for a in q])
        self._wall(mat, outer, z0, z1, 40)
        self._wall(mat, inner[::-1], z0, z1, 40)

    def torus(self, mat, centre, R, r, seg=32, side=12):
        """Ring lying flat (axis = Z)."""
        p = self._part(mat)
        c = np.asarray(centre, float)
        base = len(p["P"])
        for i in range(seg + 1):
            u = 2 * math.pi * i / seg
            for j in range(side + 1):
                v = 2 * math.pi * j / side
                n = np.array([math.cos(v) * math.cos(u), math.cos(v) * math.sin(u), math.sin(v)])
                p["P"].append(c + np.array([R * math.cos(u), R * math.sin(u), 0]) + r * n)
                p["N"].append(n)
                p["UV"].append((u * R / 100, v * r / 100))
        tris = []
        for i in range(seg):
            for j in range(side):
                a = base + i * (side + 1) + j
                b = a + side + 1
                tris += [(a, b, b + 1), (a, b + 1, a + 1)]
        P = p["P"]
        t = tris[0]
        if np.dot(np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]]), p["N"][t[0]]) < 0:
            tris = [(x, z, y) for x, y, z in tris]
        for t in tris:
            p["I"] += list(t)

    def token(self, mat, R, T, seg=64, chamfer=0.04):
        """Coin / chip: disc lying flat, centred on the origin. The faces map to a
        round face texture; the chamfer and edge sample its outer band
        (r = 0.965..1.0), so reeding / chip inserts carry round the edge."""
        c = min(chamfer, T / 3, R / 10)
        z0, z1 = -T / 2, T / 2
        k = 0.965 / (R - c)

        def tuv(rr, a):
            return (0.5 + 0.5 * rr * math.cos(a), 0.5 - 0.5 * rr * math.sin(a))

        p = self._part(mat)
        s2 = math.sqrt(0.5)
        # strips: (r_a, z_a, r_b, z_b, normal radial part, normal z part, uv radius a, uv radius b)
        strips = [(R - c, z0, R, z0 + c, s2, -s2, 0.965, 0.975),
                  (R, z0 + c, R, z1 - c, 1.0, 0.0, 0.99, 0.99),
                  (R, z1 - c, R - c, z1, s2, s2, 0.975, 0.965)]
        for ra, za, rb, zb, nr, nz, ua, ub in strips:
            base = len(p["P"])
            for i in range(seg + 1):
                a = 2 * math.pi * i / seg
                ca, sa = math.cos(a), math.sin(a)
                nrm = np.array([nr * ca, nr * sa, nz])
                p["P"] += [np.array([ra * ca, ra * sa, za]), np.array([rb * ca, rb * sa, zb])]
                p["N"] += [nrm, nrm]
                p["UV"] += [tuv(ua, a), tuv(ub, a)]
            tris = []
            for i in range(seg):
                a0 = base + 2 * i
                tris += [(a0, a0 + 2, a0 + 3), (a0, a0 + 3, a0 + 1)]
            P = p["P"]
            t = tris[0]
            if np.dot(np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]]), p["N"][t[0]]) < 0:
                tris = [(x, z, y) for x, y, z in tris]
            for t in tris:
                p["I"] += list(t)
        ring = [((R - c) * math.cos(2 * math.pi * i / seg), (R - c) * math.sin(2 * math.pi * i / seg))
                for i in range(seg)]
        top = [np.array([x, y, z1]) for x, y in ring]
        bot = [np.array([x, y, z0]) for x, y in ring]
        self.poly(mat, top, (0, 0, 1), [(0.5 + 0.5 * k * x, 0.5 - 0.5 * k * y) for x, y in ring])
        self.poly(mat, bot, (0, 0, -1), [(0.5 - 0.5 * k * x, 0.5 - 0.5 * k * y) for x, y in ring])

    def lathe(self, mat, prof, seg=32, smooth_deg=40, centre=(0, 0, 0), uv_wrap=None):
        """Revolve a (radius, z) profile round the Z axis (bottles, bullets...).
        List the profile bottom to top along the OUTSIDE of the shape.
        uv_wrap=(z_top, z_bottom): map a label 0..1 once round and top to bottom."""
        p = self._part(mat)
        prof = np.asarray(prof, float)
        c = np.asarray(centre, float)
        segs = []
        for k in range(len(prof) - 1):
            d = prof[k + 1] - prof[k]
            L = np.linalg.norm(d)
            if L < 1e-9 or (prof[k][0] < 1e-9 and prof[k + 1][0] < 1e-9):
                segs.append(None)
                continue
            segs.append(np.array([d[1], -d[0]]) / L)
        cos_lim = math.cos(math.radians(smooth_deg))

        def vnorm(k, own):
            nb = [segs[j] for j in (k - 1, k) if 0 <= j < len(segs) and segs[j] is not None]
            if len(nb) == 2 and np.dot(nb[0], nb[1]) > cos_lim:
                v = nb[0] + nb[1]
                return v / np.linalg.norm(v)
            return own

        rmax = max(prof[:, 0].max(), 1e-3)
        vlen = 0.0
        for k, sn in enumerate(segs):
            if sn is None:
                continue
            ends = [(prof[k], vnorm(k, sn)), (prof[k + 1], vnorm(k + 1, sn))]
            seglen = np.linalg.norm(prof[k + 1] - prof[k])
            base = len(p["P"])
            for i in range(seg + 1):
                a = 2 * math.pi * i / seg
                ca, sa = math.cos(a), math.sin(a)
                for e, ((r, z), (nr, nz)) in enumerate(ends):
                    p["P"].append(c + np.array([r * ca, r * sa, z]))
                    p["N"].append(np.array([nr * ca, nr * sa, nz]))
                    if uv_wrap:
                        p["UV"].append((i / seg, (uv_wrap[0] - z) / (uv_wrap[0] - uv_wrap[1])))
                    else:
                        p["UV"].append((a * rmax / 100, (vlen + e * seglen) / 100))
            tris = []
            for i in range(seg):
                a0 = base + 2 * i
                tris += [(a0, a0 + 2, a0 + 3), (a0, a0 + 3, a0 + 1)]
            P = p["P"]
            for t in tris:  # orient each triangle outward (degenerate ones at the axis are harmless)
                g = np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]])
                nsum = p["N"][t[0]] + p["N"][t[1]] + p["N"][t[2]]
                p["I"] += list(t) if np.dot(g, nsum) >= 0 else [t[0], t[2], t[1]]
            vlen += seglen

    def blob(self, mat, centre, radii, lump=0.12, nu=28, nv=16, freq=3.0, flat=False, z_floor=None, side_poles=False):
        """Lumpy ellipsoid (tree canopies, bushes): a UV sphere pushed in and out by
        smooth random waves. Smooth welded normals; UVs ~1 UV = 100 cm."""
        p = self._part(mat)
        c = np.asarray(centre, float)
        rad = np.asarray(radii, float)
        waves = [(self.rng.normal(size=3), self.rng.uniform(0, 2 * math.pi)) for _ in range(6)]
        rows = []
        for j in range(nv + 1):
            th = math.pi * j / nv - math.pi / 2
            row = []
            for i in range(nu + 1):
                ph = 2 * math.pi * i / nu
                d = np.array([math.cos(th) * math.cos(ph), math.cos(th) * math.sin(ph), math.sin(th)])
                if side_poles:  # poles at +-Y instead of top/bottom (no spike on top of rocks)
                    d = np.array([d[0], d[2], -d[1]])
                k = 1 + lump * sum(math.sin(freq * float(np.dot(w, d)) + o) for w, o in waves) / 3
                q = c + d * rad * k
                if z_floor is not None:
                    q[2] = max(q[2], z_floor)
                row.append(q)
            rows.append(row)
        r_avg = float(rad.mean())
        base = len(p["P"])
        idx = {}
        for j in range(nv + 1):
            for i in range(nu + 1):
                idx[j, i] = base + j * (nu + 1) + i
                p["P"].append(rows[j][i])
                p["UV"].append((2 * math.pi * i / nu * r_avg / 100, math.pi * j / nv * r_avg / 100))
                p["N"].append(np.zeros(3))
        tris = []
        for j in range(nv):
            for i in range(nu):
                a, b, cc, d = idx[j, i], idx[j, i + 1], idx[j + 1, i + 1], idx[j + 1, i]
                tris += [(a, b, cc), (a, cc, d)]
        P = p["P"]
        acc = {}
        for t in tris:
            g = np.cross(P[t[1]] - P[t[0]], P[t[2]] - P[t[0]])
            if np.linalg.norm(g) < 1e-9:
                continue
            if np.dot(g, (P[t[0]] + P[t[1]] + P[t[2]]) / 3 - c) < 0:
                t = (t[0], t[2], t[1])
                g = -g
            p["I"] += list(t)
            for v in t:
                key = tuple(np.round(P[v], 3))
                acc[key] = acc.get(key, np.zeros(3)) + g
        for v in range(base, len(P)):
            n = acc.get(tuple(np.round(P[v], 3)), P[v] - c)
            p["N"][v] = n / (np.linalg.norm(n) + 1e-12)
        if flat:  # faceted (rocks): every triangle gets its own vertices and face normal
            new_i = p["I"][:]
            start = None
            for k in range(0, len(new_i), 3):
                if new_i[k] >= base:
                    start = k
                    break
            tris = [new_i[k:k + 3] for k in range(start, len(new_i), 3)]
            PP, UU = p["P"][base:], p["UV"][base:]
            del p["P"][base:], p["N"][base:], p["UV"][base:]
            del p["I"][start:]
            for t in tris:
                a, b, cc = (PP[i - base] for i in t)
                n = np.cross(b - a, cc - a)
                n = n / (np.linalg.norm(n) + 1e-12)
                k0 = len(p["P"])
                ax = int(np.argmax(np.abs(n)))                       # planar UV per facet: no pinching
                ua, ub = [j for j in range(3) if j != ax]
                for i in t:
                    q = PP[i - base]
                    p["P"].append(q)
                    p["N"].append(n)
                    p["UV"].append((q[ua] / 100, q[ub] / 100))
                p["I"] += [k0, k0 + 1, k0 + 2]

    def frustum(self, mat, bot, top):
        """Tapered box: bot = (x0, x1, y0, y1, z0), top = (x0, x1, y0, y1, z1)."""
        (a0, a1, b0, b1, z0), (c0, c1, d0, d1, z1) = bot, top
        V = np.array([(a0, b0, z0), (a1, b0, z0), (a1, b1, z0), (a0, b1, z0),
                      (c0, d0, z1), (c1, d0, z1), (c1, d1, z1), (c0, d1, z1)], float)
        cen = V.mean(0)
        for f in ((0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)):
            pts = V[list(f)]
            n = np.cross(pts[1] - pts[0], pts[2] - pts[0])
            if np.linalg.norm(n) < 1e-9:
                n = np.cross(pts[2] - pts[0], pts[3] - pts[0])
            n /= np.linalg.norm(n)
            if np.dot(n, pts.mean(0) - cen) < 0:
                n = -n
            self.quad_world(mat, pts, n)

    def col_prism_xz(self, outline, y0, y1):
        """Convex collision from a convex X/Z side outline pushed across Y."""
        n = len(outline)
        v = [(x, y0, z) for x, z in outline] + [(x, y1, z) for x, z in outline]
        f = [list(range(n)), list(range(n, 2 * n))] + [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
        self.col_hull(v, f)

    def add_mesh(self, other, rot=None, offset=(0, 0, 0)):
        """Copy another Mesh in, rotated (3x3 matrix) then moved."""
        R = np.eye(3) if rot is None else np.asarray(rot, float)
        off = np.asarray(offset, float)
        for mat, part in other.parts.items():
            p = self._part(mat)
            base = len(p["P"])
            p["P"] += [R @ np.asarray(q) + off for q in part["P"]]
            p["N"] += [R @ np.asarray(n) for n in part["N"]]
            p["UV"] += list(part["UV"])
            p["I"] += [i + base for i in part["I"]]

    def move_pivot(self, point):
        """Make `point` (cm) the new pivot."""
        pt = np.asarray(point, float)
        for part in self.parts.values():
            part["P"] = [np.asarray(q) - pt for q in part["P"]]
        self.collision = [(V - pt, f) for V, f in self.collision]

    def recentre(self):
        """Move the pivot to the centre of the bounding box (for pickups that spin)."""
        mn, mx = self.bounds()
        c = (mn + mx) / 2
        for part in self.parts.values():
            part["P"] = [np.asarray(q) - c for q in part["P"]]
        self.collision = [(V - c, f) for V, f in self.collision]

    def bounds(self):
        P = np.concatenate([np.asarray(pt["P"]) for pt in self.parts.values()])
        return P.min(0), P.max(0)

    def tri_count(self):
        return sum(len(pt["I"]) // 3 for pt in self.parts.values())


# ------------------------------------------------------------------ glTF writer

def to_gltf(v, scale=0.01):
    """cm Z-up (X right, -Y front) -> glTF m Y-up (X right, +Z front)."""
    v = np.asarray(v, float)
    return np.stack([v[:, 0], v[:, 2], -v[:, 1]], axis=1) * scale


def material_factor(mat, tex_bc):
    """Average colour so the mesh still looks right if imported without the script."""
    m = MATERIALS[mat]
    if m.get("glass"):
        c = list(m["color"]) + [m["opacity"]]
        return dict(name=mat, alphaMode="BLEND", doubleSided=False,
                    pbrMetallicRoughness=dict(baseColorFactor=c, metallicFactor=0.0,
                                              roughnessFactor=m["rough"]))
    bc, mask = tex_bc[m["tex"]]
    lin = srgb_to_lin(bc).reshape(-1, 3).mean(0)
    tint = np.asarray(m["tint"])
    if mask is not None:
        k = mask.mean()
        lin = lin * (k * tint + (1 - k))
    else:
        lin = lin * tint
    return dict(name=mat, pbrMetallicRoughness=dict(
        baseColorFactor=[float(x) for x in lin] + [1.0],
        metallicFactor=float(m.get("metal", 0.0)),
        roughnessFactor=float(m.get("rough", 0.6))))


def write_glb(mesh, path, tex_bc):
    bin_parts, views, accessors, prims, mats = [], [], [], [], []
    offset = 0

    def add_view(data, target):
        nonlocal offset
        raw = data.tobytes()
        pad = (-len(raw)) % 4
        bin_parts.append(raw + b"\0" * pad)
        views.append(dict(buffer=0, byteOffset=offset, byteLength=len(raw), target=target))
        offset += len(raw) + pad
        return len(views) - 1

    for mi, (mat, part) in enumerate(mesh.parts.items()):
        P = to_gltf(part["P"]).astype(np.float32)
        Nn = to_gltf(part["N"], 1.0)
        Nn = (Nn / np.linalg.norm(Nn, axis=1, keepdims=True)).astype(np.float32)
        UV = np.asarray(part["UV"], np.float32)
        I = np.asarray(part["I"], np.uint32)
        attrs = {}
        for key, arr, typ in (("POSITION", P, "VEC3"), ("NORMAL", Nn, "VEC3"), ("TEXCOORD_0", UV, "VEC2")):
            v = add_view(arr, 34962)
            acc = dict(bufferView=v, componentType=5126, count=len(arr), type=typ)
            if key == "POSITION":
                acc["min"] = [float(x) for x in arr.min(0)]
                acc["max"] = [float(x) for x in arr.max(0)]
            accessors.append(acc)
            attrs[key] = len(accessors) - 1
        v = add_view(I, 34963)
        accessors.append(dict(bufferView=v, componentType=5125, count=len(I), type="SCALAR"))
        prims.append(dict(attributes=attrs, indices=len(accessors) - 1, material=mi))
        mats.append(material_factor(mat, tex_bc))

    nodes = [dict(name=mesh.name, mesh=0)]
    meshes = [dict(name=mesh.name, primitives=prims)]
    for ci, (V, faces) in enumerate(mesh.collision):
        centre = V.mean(0)
        idx = []
        for f in faces:
            for k in range(1, len(f) - 1):
                a, b, c = f[0], f[k], f[k + 1]
                n = np.cross(V[b] - V[a], V[c] - V[a])
                if np.dot(n, V[a] - centre) < 0:
                    b, c = c, b
                idx += [a, b, c]
        Pc = to_gltf(V).astype(np.float32)
        v = add_view(Pc, 34962)
        accessors.append(dict(bufferView=v, componentType=5126, count=len(Pc), type="VEC3",
                              min=[float(x) for x in Pc.min(0)], max=[float(x) for x in Pc.max(0)]))
        pa = len(accessors) - 1
        v = add_view(np.asarray(idx, np.uint32), 34963)
        accessors.append(dict(bufferView=v, componentType=5125, count=len(idx), type="SCALAR"))
        cname = f"UCX_{mesh.name}_{ci:02d}"
        meshes.append(dict(name=cname, primitives=[dict(attributes=dict(POSITION=pa), indices=len(accessors) - 1)]))
        nodes.append(dict(name=cname, mesh=len(meshes) - 1))

    gltf = dict(
        asset=dict(version="2.0", generator="StudentKit build_kit.py"),
        scene=0, scenes=[dict(nodes=list(range(len(nodes))))],
        nodes=nodes,
        meshes=meshes,
        materials=mats, accessors=accessors, bufferViews=views,
        buffers=[dict(byteLength=offset)],
    )
    js = json.dumps(gltf, separators=(",", ":")).encode()
    js += b" " * ((-len(js)) % 4)
    binb = b"".join(bin_parts)
    total = 12 + 8 + len(js) + 8 + len(binb)
    with open(path, "wb") as f:
        f.write(struct.pack("<III", 0x46546C67, 2, total))
        f.write(struct.pack("<II", len(js), 0x4E4F534A) + js)
        f.write(struct.pack("<II", len(binb), 0x004E4942) + binb)


# ------------------------------------------------------------------ assets
# Shared door dimensions (cm). Opening 100 x 220, frame 120 x 230 x 20 deep.
OPEN_W, OPEN_H, JAMB, FRAME_D = 100.0, 220.0, 10.0, 20.0
LEAF_X0, LEAF_X1, LEAF_Z0, LEAF_Z1 = 0.5, 99.5, 1.0, 219.0  # leaf-local, hinge at x = 0


def door_frame(name, mat):
    """Pivot: floor level, centre of the opening, centre of wall depth."""
    m = Mesh(name, 1)
    hw, hd = OPEN_W / 2, FRAME_D / 2
    top = OPEN_H + JAMB
    m.box(mat, (-hw - JAMB, -hd, 0), (-hw, hd, top), grain=2)
    m.box(mat, (hw, -hd, 0), (hw + JAMB, hd, top), grain=2)
    m.box(mat, (-hw, -hd, OPEN_H), (hw, hd, top), grain=0)
    # door stops (leaf closes against these, behind the leaf)
    s0, s1 = 2.6, 5.6
    m.box(mat, (-hw, s0, 0), (-hw + 1.5, s1, OPEN_H), grain=2)
    m.box(mat, (hw - 1.5, s0, 0), (hw, s1, OPEN_H), grain=2)
    m.box(mat, (-hw + 1.5, s0, OPEN_H - 1.5), (hw - 1.5, s1, OPEN_H), grain=0)
    # architrave trim on both wall faces
    for y0, y1 in ((-hd - 1.5, -hd), (hd, hd + 1.5)):
        m.box(mat, (-hw - JAMB - 2, y0, 0), (-hw - 1, y1, top + 2), grain=2)
        m.box(mat, (hw + 1, y0, 0), (hw + JAMB + 2, y1, top + 2), grain=2)
        m.box(mat, (-hw - 1, y0, OPEN_H + 1), (hw + 1, y1, top + 2), grain=0)
    yd = hd + 1.5
    m.col_box((-hw - JAMB - 2, -yd, 0), (-hw, yd, top + 2))
    m.col_box((hw, -yd, 0), (hw + JAMB + 2, yd, top + 2))
    m.col_box((-hw, -yd, OPEN_H), (hw, yd, top + 2))
    return m


def lever_handles(m, x, z, T, mat="Steel_Brushed"):
    for s in (-1, 1):
        y_face = s * T / 2
        m.cyl(mat, (x, y_face, z), (x, y_face + s * 0.8, z), 3.2, seg=20)        # rose
        m.cyl(mat, (x, y_face + s * 0.8, z), (x, y_face + s * 5.0, z), 0.9)       # neck
        m.cyl(mat, (x + 1.0, y_face + s * 5.0, z), (x - 12.0, y_face + s * 5.0, z), 1.0)  # lever


def hinges(m, T, mat="Steel_Brushed", r=0.9, zs=(20, 110, 200), length=10):
    for z in zs:
        m.cyl(mat, (0.3, -T / 2, z - length / 2), (0.3, -T / 2, z + length / 2), r)


def panel_leaf_base(m, mat, T, mid_z0, mid_z1, stile=12.0, top_rail=12.0, bot_rail=20.0):
    x0, x1, z0, z1 = LEAF_X0, LEAF_X1, LEAF_Z0, LEAF_Z1
    m.box(mat, (x0, -T / 2, z0), (x0 + stile, T / 2, z1), grain=2)
    m.box(mat, (x1 - stile, -T / 2, z0), (x1, T / 2, z1), grain=2)
    m.box(mat, (x0 + stile, -T / 2, z1 - top_rail), (x1 - stile, T / 2, z1), grain=0)
    m.box(mat, (x0 + stile, -T / 2, mid_z0), (x1 - stile, T / 2, mid_z1), grain=0)
    m.box(mat, (x0 + stile, -T / 2, z0), (x1 - stile, T / 2, z0 + bot_rail), grain=0)
    return x0 + stile, x1 - stile, z0 + bot_rail, z1 - top_rail


def raised_panel(m, mat, xa, xb, za, zb, core_t=3.0, field_t=3.8, inset=4.0):
    m.box(mat, (xa - 1, -core_t / 2, za - 1), (xb + 1, core_t / 2, zb + 1), grain=2)
    m.box(mat, (xa + inset, -field_t / 2, za + inset), (xb - inset, field_t / 2, zb - inset), grain=2)


def door_wood():
    """Four-panel style door leaf. Pivot on the hinge edge, floor level, centre of thickness."""
    T = 4.5
    m = Mesh("SM_Door_Wood", 2)
    mat = "Wood_Walnut"
    xa, xb, za, zb = panel_leaf_base(m, mat, T, 95, 110)
    raised_panel(m, mat, xa, xb, 110, zb)
    raised_panel(m, mat, xa, xb, za, 95)
    lever_handles(m, 90, 100, T)
    hinges(m, T)
    return m


def door_window():
    """Half-glazed door: lower raised panel, upper 4-pane glass with wooden muntins."""
    T = 4.5
    m = Mesh("SM_Door_Window", 3)
    mat = "Wood_Walnut"
    xa, xb, za, zb = panel_leaf_base(m, mat, T, 95, 110)
    raised_panel(m, mat, xa, xb, za, 95)
    # glass pane in a slot
    m.box("Glass", (xa - 1, -0.4, 109), (xb + 1, 0.4, zb + 1))
    # glazing beads on both faces
    bead = 1.5
    for s in (-1, 1):
        y0, y1 = sorted((s * 0.4, s * 1.9))
        m.box(mat, (xa, y0, 110), (xa + bead, y1, zb), grain=2)
        m.box(mat, (xb - bead, y0, 110), (xb, y1, zb), grain=2)
        m.box(mat, (xa + bead, y0, zb - bead), (xb - bead, y1, zb), grain=0)
        m.box(mat, (xa + bead, y0, 110), (xb - bead, y1, 110 + bead), grain=0)
    # muntins (cross bars)
    cx, cz = (xa + xb) / 2, (110 + zb) / 2
    m.box(mat, (cx - 1.5, -1.9, 110), (cx + 1.5, 1.9, zb), grain=2)
    m.box(mat, (xa, -1.9, cz - 1.5), (xb, 1.9, cz + 1.5), grain=0)
    lever_handles(m, 90, 100, T)
    hinges(m, T)
    return m


def door_prison():
    """Cell door: steel stiles/rails, round vertical bars through flat bands, lock box."""
    T = 5.0
    m = Mesh("SM_Door_Prison", 4)
    mat = "Steel_Painted_Dark"
    x0, x1, z0, z1 = LEAF_X0, LEAF_X1, LEAF_Z0, LEAF_Z1
    st = 8.0
    m.box(mat, (x0, -T / 2, z0), (x0 + st, T / 2, z1))
    m.box(mat, (x1 - st, -T / 2, z0), (x1, T / 2, z1))
    m.box(mat, (x0 + st, -T / 2, z1 - st), (x1 - st, T / 2, z1))
    m.box(mat, (x0 + st, -T / 2, z0), (x1 - st, T / 2, z0 + 25))          # kick plate
    for zc in (80, 150):                                                    # flat bands
        m.box(mat, (x0 + st, -1.5, zc - 3), (x1 - st, 1.5, zc + 3))
    xa, xb = x0 + st, x1 - st
    n_bars = 7
    for i in range(n_bars):
        x = xa + (xb - xa) * (i + 1) / (n_bars + 1)
        m.cyl(mat, (x, 0, z0 + 25), (x, 0, z1 - st), 1.3, seg=12, caps=False)
    # lock box on the latch side (both faces)
    m.box(mat, (x1 - 20, -6.5, 92), (x1 - 1, 6.5, 122))
    m.box("Steel_Brushed", (x1 - 12, -6.9, 104), (x1 - 8, -6.5, 110))      # key plate front
    m.box("Steel_Brushed", (x1 - 12, 6.5, 104), (x1 - 8, 6.9, 110))        # key plate back
    # pull handle on the front
    for zc in (96, 118):
        m.cyl("Steel_Brushed", (x1 - 25, -T / 2, zc), (x1 - 25, -T / 2 - 5, zc), 1.0)
    m.cyl("Steel_Brushed", (x1 - 25, -T / 2 - 5, 94), (x1 - 25, -T / 2 - 5, 120), 1.2)
    hinges(m, T, mat="Steel_Brushed", r=1.6, zs=(25, 110, 195), length=14)
    return m


def stairs(n, width=200.0):
    """Solid stairs. 6 steps = 100 cm rise over 200 cm run (16.7 cm rise, 33.3 cm tread),
    so 3 / 6 / 9 steps end exactly on the 50 cm grid.
    Pivot: floor level, centre of the bottom (front) edge; climbs toward +Y."""
    rise, tread = 100.0 / 6, 100.0 / 3
    m = Mesh(f"SM_Stairs_{n}", 10 + n)
    hw = width / 2
    L, H = n * tread, n * rise
    mat = "Concrete"
    for i in range(n):
        y0, y1, z0, z1 = i * tread, (i + 1) * tread, i * rise, (i + 1) * rise
        m.quad_world(mat, [(-hw, y0, z1), (hw, y0, z1), (hw, y1, z1), (-hw, y1, z1)], (0, 0, 1))
        m.quad_world(mat, [(-hw, y0, z0), (hw, y0, z0), (hw, y0, z1), (-hw, y0, z1)], (0, -1, 0))
        for x, nx in ((-hw, -1), (hw, 1)):
            m.quad_world(mat, [(x, y0, 0), (x, y1, 0), (x, y1, z1), (x, y0, z1)], (nx, 0, 0))
    m.quad_world(mat, [(-hw, L, 0), (hw, L, 0), (hw, L, H), (-hw, L, H)], (0, 1, 0))
    m.quad_world(mat, [(-hw, 0, 0), (hw, 0, 0), (hw, L, 0), (-hw, L, 0)], (0, 0, -1))
    prof = [(0, 0), (0, rise), ((n - 1) * tread, H), (L, H), (L, 0)]
    verts = [(x, y, z) for x in (-hw, hw) for (y, z) in prof]
    faces = [(0, 1, 2, 3, 4), (5, 6, 7, 8, 9)] + [(i, (i + 1) % 5, (i + 1) % 5 + 5, i + 5) for i in range(5)]
    m.col_hull(verts, faces)
    return m


def desk_wood():
    """120 x 60 x 75 cm. Pivot: floor, centre."""
    m = Mesh("SM_Desk_Wood", 20)
    w = "Wood_Oak"
    m.box(w, (-60, -30, 72), (60, 30, 75), grain=0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * 54.5, sy * 24.5
            m.box(w, (cx - 2.5, cy - 2.5, 0), (cx + 2.5, cy + 2.5, 72), grain=2)
    m.box(w, (-52, 24, 62), (52, 26, 72), grain=0)          # back apron
    m.box(w, (-52, -26, 62), (52, -24, 72), grain=0)        # front apron
    for sx in (-1, 1):
        m.box(w, (sx * 54.5 - 1, -22, 62), (sx * 54.5 + 1, 22, 72), grain=1)
    m.box(w, (-25, -26.6, 63.5), (25, -26, 70.5), grain=0)  # drawer front
    m.cyl("Steel_Brushed", (0, -26.6, 67), (0, -28.8, 67), 1.2)
    m.col_box((-60, -30, 62), (60, 30, 75))
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.col_box((sx * 54.5 - 2.5, sy * 24.5 - 2.5, 0), (sx * 54.5 + 2.5, sy * 24.5 + 2.5, 62))
    return m


def desk_steel():
    """Steel office/school desk with pedestal drawer. 120 x 60 x 75 cm. Pivot: floor, centre."""
    m = Mesh("SM_Desk_Steel", 21)
    p = "Steel_Painted_Grey"
    b = "Steel_Brushed"
    m.box(p, (-60, -30, 72.5), (60, 30, 75), grain=0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            cx, cy = sx * 56, sy * 26
            m.box(p, (cx - 2, cy - 2, 1.5), (cx + 2, cy + 2, 72.5), grain=2)
            m.cyl(b, (cx, cy, 0), (cx, cy, 1.5), 1.8)                 # levelling feet
        m.box(p, (sx * 56 - 1.5, -24, 8), (sx * 56 + 1.5, 24, 11), grain=1)     # low side rail
        m.box(p, (sx * 56 - 1.5, -24, 67), (sx * 56 + 1.5, 24, 72.5), grain=1)  # top side rail
    m.box(p, (-54, 25, 35), (54, 26, 72.5), grain=0)                     # modesty panel
    m.box(p, (20, -24, 55), (54, 24, 72.5), grain=0)                      # drawer pedestal
    m.box(p, (21, -24.6, 56), (53, -24, 71.5), grain=0)                   # drawer front
    for x in (31, 43):
        m.cyl(b, (x, -24.6, 66), (x, -27, 66), 0.6)
    m.cyl(b, (29.5, -27, 66), (44.5, -27, 66), 0.8)
    m.col_box((-60, -30, 67), (60, 30, 75))
    m.col_box((20, -27, 55), (54, 24, 67))
    m.col_box((-54, 24, 35), (54, 26, 67))
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.col_box((sx * 56 - 2, sy * 26 - 2, 0), (sx * 56 + 2, sy * 26 + 2, 67))
    return m


def chair_wood():
    """Seat 44 x 42 at 46 cm, back to 88 cm. Pivot: floor, centre of footprint."""
    m = Mesh("SM_Chair_Wood", 30)
    w = "Wood_Oak"
    m.box(w, (-22, -21, 43), (22, 21, 46), grain=0)
    for sx in (-1, 1):
        m.box(w, (sx * 19 - 2, -20, 0), (sx * 19 + 2, -16, 43), grain=2)  # front legs
        m.box(w, (sx * 19 - 2, 16, 0), (sx * 19 + 2, 20, 88), grain=2)    # back legs
        m.box(w, (sx * 19 - 1, -16, 14), (sx * 19 + 1, 16, 17), grain=1)  # side stretcher
        m.box(w, (sx * 19 - 1, -16, 36), (sx * 19 + 1, 16, 43), grain=1)  # seat rail
    m.box(w, (-17, -19, 12), (17, -17, 15), grain=0)                    # front stretcher
    m.box(w, (-17, 17, 78), (17, 19, 86), grain=0)                      # back top rail
    m.box(w, (-17, 17, 55), (17, 19, 59), grain=0)                      # back lower rail
    for x in (-8.5, 0, 8.5):
        m.box(w, (x - 2, 17.5, 59), (x + 2, 18.5, 78), grain=2)          # slats
    return m


def chair_steel():
    """Tubular steel frame, painted steel seat and back. Pivot: floor, centre."""
    m = Mesh("SM_Chair_Steel", 31)
    b = "Steel_Brushed"
    p = "Steel_Painted_Blue"
    r = 1.1
    for sx in (-1, 1):
        x = sx * 19
        m.cyl(b, (x, -18, 0), (x, -18, 43), r)          # front leg
        m.cyl(b, (x, 18, 0), (x, 18, 85), r)            # back leg
        m.cyl(b, (x, -18, 42), (x, 18, 42), r, caps=False)  # seat side rail
        m.cyl(b, (x, -18, 12), (x, 18, 12), r * 0.8, caps=False)
    m.cyl(b, (-19, 18, 84), (19, 18, 84), r, caps=False)  # top back rail
    m.cyl(b, (-19, -18, 12), (19, -18, 12), r * 0.8, caps=False)
    m.box(p, (-21, -21, 43.1), (21, 19.5, 45), grain=0)   # seat
    m.box(p, (-18, 15.9, 58), (18, 16.9, 80), grain=0)    # back
    return m


# ---------------------------------------------------------------- furniture: beds & sofas
# Front faces -Y (UE +Y) like the chairs and desks; pivot at floor centre.
# Fabric parts use MI_Fabric_* (swap for another colour, or change the Tint).

def _bed(name, seed, W, L, pillows):
    """W x L mattress. Headboard at the back (+Y)."""
    m = Mesh(name, seed)
    wood, sheet, duvet = "Wood_Walnut", "Fabric_White", "Fabric_Blue"
    fw, y0, y1 = W / 2 + 4, -L / 2 - 4, L / 2 + 4
    m.box(wood, (-fw, y0, 18), (fw, y1, 30), grain=1)                       # side rails / base
    for sx in (-1, 1):
        for y in (y0, y1 - 6):
            x0, x1 = sorted((sx * fw, sx * (fw - 6)))
            m.box(wood, (x0, y, 0), (x1, y + 6, 18), grain=2)                   # legs
    m.box(wood, (-fw, y1 - 4, 0), (fw, y1, 100), grain=0)                   # headboard
    m.box(wood, (-fw - 1, y1 - 5, 96), (fw + 1, y1 + 1, 100), grain=0)
    m.box(wood, (-fw, y0, 0), (fw, y0 + 4, 45), grain=0)                    # footboard
    top = 52
    m.soft_box(sheet, (-W / 2, -L / 2, 30), (W / 2, L / 2 - 1, top), 5)     # mattress
    fold = L / 2 - 62
    m.soft_box(duvet, (-W / 2 - 3, -L / 2 - 2, top - 16), (W / 2 + 3, fold, top + 4), 4)  # duvet
    m.soft_box(sheet, (-W / 2 - 2.5, fold - 8, top - 10), (W / 2 + 2.5, fold + 4, top + 5.5), 4)  # folded sheet
    pw = min(60.0, (W - 10) / pillows)
    for i in range(pillows):
        cx = (i - (pillows - 1) / 2) * (pw + 4)
        m.soft_box(sheet, (cx - pw / 2, L / 2 - 46, top - 2), (cx + pw / 2, L / 2 - 8, top + 12), 6)
    m.col_box((-fw, y0, 0), (fw, y1, top + 4))
    m.col_box((-fw, y1 - 4, 0), (fw, y1 + 1, 100))
    return m


def bed_single():
    """90 x 190 cm mattress (single)."""
    return _bed("SM_Bed_Single", 40, 90, 190, 1)


def bed_double():
    """140 x 200 cm mattress (double)."""
    return _bed("SM_Bed_Double", 41, 140, 200, 2)


def _sofa(name, seed, seats):
    """Seat height 44 cm, back 84 cm, arms 62 cm, depth 90 cm. Back at +Y."""
    m = Mesh(name, seed)
    f, legs = "Fabric_Grey", "Wood_Walnut"
    sw, arm, D = 62, 22, 90
    iw = seats * sw
    W = iw + 2 * arm
    m.soft_box(f, (-iw / 2, -D / 2 + 2, 12), (iw / 2, D / 2 - 4, 36), 3)        # base
    m.soft_box(f, (-W / 2 + 2, D / 2 - 22, 12), (W / 2 - 2, D / 2, 84), 6)      # back
    for sx in (-1, 1):                                                           # arms
        x0, x1 = sorted((sx * W / 2, sx * (W / 2 - arm)))
        m.soft_box(f, (x0, -D / 2, 12), (x1, D / 2, 62), 7)
        for y in (-D / 2 + 6, D / 2 - 6):
            x = sx * (W / 2 - 8)
            m.cyl(legs, (x, y, 0), (x, y, 12.5), 2.4, seg=14)
    for i in range(seats):
        cx = -iw / 2 + sw * (i + 0.5)
        m.soft_box(f, (cx - sw / 2 + 0.5, -D / 2 + 0.5, 34), (cx + sw / 2 - 0.5, D / 2 - 21, 46), 5)   # seat
        m.soft_box(f, (cx - sw / 2 + 1, D / 2 - 38, 44), (cx + sw / 2 - 1, D / 2 - 20, 80), 7)       # back cushion
    m.col_box((-W / 2, -D / 2, 0), (W / 2, D / 2 - 20, 46))
    m.col_box((-W / 2, D / 2 - 22, 0), (W / 2, D / 2, 84))
    for sx in (-1, 1):
        x0, x1 = sorted((sx * W / 2, sx * (W / 2 - arm)))
        m.col_box((x0, -D / 2, 0), (x1, D / 2, 62))
    return m


def sofa_3seat():
    return _sofa("SM_Sofa_3Seat", 42, 3)


def sofa_armchair():
    return _sofa("SM_Sofa_Armchair", 43, 1)


# ---------------------------------------------------------------- furniture: tables & shelves

def table_dining():
    """160 x 90 top at 75 cm, seats 6. Collision: top + legs (walk/crawl under it)."""
    m = Mesh("SM_Table_Dining", 44)
    w = "Wood_Oak"
    m.box(w, (-80, -45, 71), (80, 45, 75), grain=0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * 72, sy * 37
            m.box(w, (x - 3.5, y - 3.5, 0), (x + 3.5, y + 3.5, 71), grain=2)
            m.col_box((x - 3.5, y - 3.5, 0), (x + 3.5, y + 3.5, 71))
        m.box(w, (sx * 72 - 1.5, -33.5, 61), (sx * 72 + 1.5, 33.5, 71), grain=1)      # end aprons
        m.box(w, (-68.5, sx * 37 - 1.5, 61), (68.5, sx * 37 + 1.5, 71), grain=0)      # side aprons
    m.col_box((-80, -45, 61), (80, 45, 75))
    return m


def table_coffee():
    """110 x 60 x 45 low table with a shelf underneath."""
    m = Mesh("SM_Table_Coffee", 45)
    w = "Wood_Walnut"
    m.box(w, (-55, -30, 41), (55, 30, 45), grain=0)
    m.box(w, (-49, -24, 12), (49, 24, 14), grain=0)
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * 49, sy * 24
            m.box(w, (x - 3, y - 3, 0), (x + 3, y + 3, 41), grain=2)
    return m


def table_round():
    """Round cafe table, 80 cm across, 75 high, steel pedestal."""
    m = Mesh("SM_Table_Round", 46)
    m.lathe("Wood_Oak", [(0, 71), (38, 71), (40, 72.2), (40, 74.2), (39, 75), (0, 75)], seg=48, smooth_deg=50)
    st = "Steel_Brushed"
    m.lathe(st, [(0, 0), (26, 0), (26, 1.5), (22, 3), (4, 4), (0, 4)], seg=40, smooth_deg=30)   # base disc
    m.cyl(st, (0, 0, 3.5), (0, 0, 69), 3.2, seg=24)
    m.lathe(st, [(0, 68), (14, 68), (14, 71), (0, 71)], seg=32)                                # top plate
    return m


def _fill_books(m, x0, x1, y_front, z0, max_h, rng):
    """Row of books standing on z0, spines facing -Y, between x0 and x1."""
    cols = ["Book_Red", "Book_Blue", "Book_Green", "Book_Tan", "Book_Black"]
    x = x0 + rng.uniform(0, 3)
    while True:
        bw = rng.uniform(2.2, 5.0)
        if x + bw > x1 - 1:
            break
        if rng.random() < 0.08:                   # leave a gap now and then
            x += rng.uniform(4, 10)
            continue
        h = rng.uniform(0.62, 0.95) * max_h
        dpt = rng.uniform(15, 23)
        yf = y_front + rng.uniform(0.5, 2.5)
        mat = cols[rng.integers(len(cols))]
        m.box(mat, (x, yf, z0), (x + bw - 0.15, yf + dpt, z0 + h), grain=2)
        if rng.random() < 0.35:                   # gold title band on the spine
            m.box("Metal_Gold", (x + 0.2, yf - 0.08, z0 + h * 0.72), (x + bw - 0.35, yf, z0 + h * 0.8), grain=0)
        x += bw


def _bookshelf(name, seed, H, shelves, books=True):
    """90 wide x 32 deep. Open front faces -Y (UE +Y). Pivot floor centre."""
    m = Mesh(name, seed)
    w = "Wood_Oak"
    W, D, t = 90, 32, 2
    m.box(w, (-W / 2, -D / 2, 0), (-W / 2 + t, D / 2, H), grain=2)        # sides
    m.box(w, (W / 2 - t, -D / 2, 0), (W / 2, D / 2, H), grain=2)
    m.box(w, (-W / 2, -D / 2, H - t), (W / 2, D / 2, H), grain=0)          # top
    m.box(w, (-W / 2 + t, D / 2 - 1, 0), (W / 2 - t, D / 2, H - t), grain=0)  # back panel
    m.box(w, (-W / 2 + t, -D / 2 + 1, 0), (W / 2 - t, -D / 2 + 3, 8), grain=0)  # kick plate
    levels = np.linspace(8, H - t, shelves + 1)
    for z in levels[:-1]:
        m.box(w, (-W / 2 + t, -D / 2, z), (W / 2 - t, D / 2 - 1, z + t), grain=0)
    if books:
        rng = np.random.default_rng(seed)
        for z0, z1 in zip(levels[:-1], levels[1:]):
            _fill_books(m, -W / 2 + t, W / 2 - t, -D / 2 + 4, z0 + t, (z1 - z0 - t) - 3, rng)
    return m


def bookshelf_tall():
    """200 cm tall, 5 shelves of books."""
    return _bookshelf("SM_Bookshelf_Tall", 47, 200, 5)


def bookshelf_low():
    """90 cm tall, 2 shelves of books."""
    return _bookshelf("SM_Bookshelf_Low", 48, 90, 2)


def bookshelf_empty():
    """200 cm tall, empty: fill it yourself."""
    return _bookshelf("SM_Bookshelf_Empty", 49, 200, 5, books=False)


# ---------------------------------------------------------------- props: terminals, buttons, signs

def _screen(m, mat, x0, x1, z0, z1, y, tilt_deg=0.0, pivot_z=None, flip=False):
    """Screen face quad, UV 0..1 (texture top at the top), facing -Y (or +Y if flip),
    optionally tilted back by tilt_deg about the X axis at height pivot_z."""
    pts = np.array([(x0, y, z1), (x1, y, z1), (x1, y, z0), (x0, y, z0)], float)
    uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    if flip:
        uvs = [(1, 0), (0, 0), (0, 1), (1, 1)]
    nrm = np.array([0, 1.0 if flip else -1.0, 0])
    if tilt_deg:
        pz = z0 if pivot_z is None else pivot_z
        R = rot_x(-tilt_deg)
        pts = (pts - [0, y, pz]) @ R.T + [0, y, pz]
        nrm = R @ nrm
    m.poly(mat, pts, nrm, uvs)


def terminal_desktop():
    """Desk computer: 16:10 monitor, keyboard, mouse and tower. Sits on a desk;
    pivot at the bottom centre (put it on SM_Desk_* at Z = 75)."""
    m = Mesh("SM_Terminal_Desktop", 90)
    bk, gr = "Plastic_Black", "Plastic_Grey"
    m.box(bk, (-12, -2, 0), (12, 14, 1.5), grain=0)                    # stand foot
    m.box(bk, (-3, 8, 1.5), (3, 11, 16), grain=2)                      # neck
    m.soft_box(bk, (-28, 3, 14), (28, 8, 50), 1.2)                     # monitor bezel
    _screen(m, "Screen_Terminal", -26, 26, 16.5, 48.5, 2.95)
    m.soft_box(gr, (-22, -26, 0), (22, -12, 2.0), 0.6)                 # keyboard
    for r in range(4):
        for c in range(14):
            x = -20.2 + c * 2.9
            y = -24.3 + r * 2.9
            m.box(bk, (x, y, 2.0), (x + 2.4, y + 2.4, 2.8), grain=0)
    m.soft_box(gr, (27, -22, 0), (33, -12, 3.2), 1.4)                  # mouse
    m.soft_box(bk, (34, -10, 0), (52, 30, 42), 1.0)                    # tower
    m.box(gr, (37, -10.2, 30), (49, -10, 32), grain=0)                 # drive slot
    m.cyl("Button_Green", (43, -10, 36), (43, -10.6, 36), 0.9, seg=16) # power light
    m.move_pivot((5, 0, 0))
    return m


def terminal_kiosk():
    """Standing sci-fi console, 150 cm, angled screen, keycard reader on the side."""
    m = Mesh("SM_Terminal_Kiosk", 91)
    dk, st = "Steel_Painted_Dark", "Steel_Brushed"
    m.box("Hazard_Stripes", (-30, -25, 0), (30, 25, 4), grain=0)       # base plate
    m.soft_box(dk, (-24, -18, 4), (24, 18, 12), 2)
    m.soft_box(dk, (-16, -10, 12), (16, 14, 95), 3)                    # column
    head = Mesh("tmp")                                                 # tilted head
    head.soft_box(dk, (-32, -6, 0), (32, 6, 46), 2.5)
    _screen(head, "Screen_Terminal", -28, 28, 4, 39, -6.05)
    head.box(st, (-32.5, -7, 42), (32.5, 7, 44), grain=0)
    m.add_mesh(head, rot_x(-20), (0, -2, 98))
    m.soft_box(dk, (-24, -32, 90), (24, -8, 96), 1.5)                  # keyboard shelf
    m.box("Plastic_Grey", (-20, -29, 96), (20, -12, 96.8), grain=0)
    m.soft_box("Plastic_Black", (16, -6, 70), (22, 4, 84), 1.0)        # keycard reader
    m.box("Plastic_Grey", (16.5, -6.2, 74), (21.5, -6.0, 75), grain=0) # card slot
    m.cyl("Button_Green", (19, -6, 80), (19, -6.6, 80), 0.8, seg=16)
    m.cyl("Button_Red", (17.5, -6, 80), (17.5, -6.6, 80), 0.8, seg=16)
    return m


_BTN_CAP = [(0, 0), (6.5, 0), (6.5, 1.8), (6.1, 3.2), (5.0, 4.3), (3.0, 5.0), (0, 5.2)]
_BTN_TOP = 8.0  # height of the cap seat on the base


def _button_base(m):
    m.box("Hazard_Stripes", (-11, -11, 0), (11, 11, 3), grain=0)
    m.lathe("Steel_Painted_Dark", [(0, 3), (9.5, 3), (9.5, 6), (8.5, _BTN_TOP), (7.0, _BTN_TOP), (7.0, _BTN_TOP - 1),
                                   (0, _BTN_TOP - 1)], seg=40, smooth_deg=30)
    for sx in (-1, 1):
        for sy in (-1, 1):
            m.cyl("Steel_Brushed", (sx * 9.5, sy * 9.5, 3), (sx * 9.5, sy * 9.5, 3.6), 0.8, seg=10)  # screws


def button_bigred():
    """All-in-one desk button, 22 x 22 x 13 cm."""
    m = Mesh("SM_Button_BigRed", 92)
    _button_base(m)
    m.lathe("Button_Red", [(r, z + _BTN_TOP - 1) for r, z in _BTN_CAP], seg=40, smooth_deg=60)
    return m


def button_bigred_base():
    """Base only: put SM_Button_BigRed_Cap on it at Z = 7 to animate the press."""
    m = Mesh("SM_Button_BigRed_Base", 93)
    _button_base(m)
    return m


def button_bigred_cap():
    """The red cap only, pivot at its bottom. Move it down 2-3 cm to 'press' it."""
    m = Mesh("SM_Button_BigRed_Cap", 94)
    m.lathe("Button_Red", _BTN_CAP, seg=40, smooth_deg=60)
    return m


def button_pedestal():
    """Pedestal, top at 100 cm, sized for SM_Button_BigRed / _Base on top."""
    m = Mesh("SM_Button_Pedestal", 95)
    dk = "Steel_Painted_Dark"
    m.box("Hazard_Stripes", (-22, -22, 0), (22, 22, 3), grain=0)
    m.soft_box(dk, (-16, -16, 3), (16, 16, 10), 2)
    m.soft_box(dk, (-8, -8, 10), (8, 8, 94), 2)
    m.soft_box(dk, (-14, -14, 94), (14, 14, 100), 1.5)
    return m


def _exit_box(m, W, H, D, faces):
    m.soft_box("Plastic_White", (-W / 2, 0, 0), (W / 2, D, H), 1.0)
    fw, fh = W - 4, (W - 4) / 2
    z0 = (H - fh) / 2
    if "front" in faces:
        _screen(m, "Sign_Exit", -fw / 2, fw / 2, z0, z0 + fh, -0.05)
    if "back" in faces:
        _screen(m, "Sign_Exit", -fw / 2, fw / 2, z0, z0 + fh, D + 0.05, flip=True)


def sign_exit_wall():
    """Wall-mounted light box 40 x 6 x 22. Pivot = centre of the BACK face, so
    snap it onto a wall; the face points +Y in Unreal."""
    m = Mesh("SM_Sign_Exit", 96)
    _exit_box(m, 40, 22, 6, ("front",))
    m.move_pivot((0, 6, 11))
    return m


def sign_exit_hanging():
    """Double-sided ceiling sign on two rods. Pivot at the top (ceiling)."""
    m = Mesh("SM_Sign_Exit_Hanging", 97)
    _exit_box(m, 40, 22, 6, ("front", "back"))
    for sx in (-1, 1):
        m.cyl("Steel_Brushed", (sx * 15, 3, 22), (sx * 15, 3, 50), 0.5, seg=10)
        m.cyl("Steel_Brushed", (sx * 15, 3, 49.5), (sx * 15, 3, 50), 3, seg=20)
    m.move_pivot((0, 3, 50))
    return m


# ---------------------------------------------------------------- furniture: storage
# Lockers 38 wide x 45 deep x 180 tall (stack side by side every 38 cm).

LK_W, LK_D, LK_H, LK_PL = 38.0, 45.0, 180.0, 8.0
LK_DOOR_W, LK_DOOR_H = 36.6, LK_H - LK_PL - 2.0


def _locker_body(m, cx, paint):
    t = 1.0
    x0, x1, y0, y1 = cx - LK_W / 2, cx + LK_W / 2, -LK_D / 2, LK_D / 2
    m.box(paint, (x0, y0, 0), (x0 + t, y1, LK_H), grain=2)               # sides
    m.box(paint, (x1 - t, y0, 0), (x1, y1, LK_H), grain=2)
    m.box(paint, (x0 + t, y1 - t, LK_PL), (x1 - t, y1, LK_H - t), grain=2)  # back
    m.box(paint, (x0 + t, y0, LK_H - t), (x1 - t, y1, LK_H), grain=0)    # top
    m.box("Steel_Painted_Dark", (x0 + t, y0 + 3, 0), (x1 - t, y1, LK_PL), grain=0)  # plinth
    m.box(paint, (x0 + t, y0, LK_PL), (x1 - t, y1 - t, LK_PL + 1), grain=0)  # floor
    m.box(paint, (x0 + t, y0 + 2, 148), (x1 - t, y1 - t, 149), grain=0)  # hat shelf
    m.cyl("Steel_Brushed", (cx, y1 - t, 140), (cx, y1 - 5, 138), 0.5, seg=8)  # coat hook


def _locker_door(m, paint, offset=(0, 0, 0), number=None):
    """Door in hinge space: hinge edge at x=0, front face at y=-1.5, bottom at z=0."""
    d = Mesh("tmp")
    W, H = LK_DOOR_W, LK_DOOR_H
    d.box(paint, (0, -1.5, 0), (W, 0, H), grain=2)
    for k in range(6):                                                   # vents top and bottom
        for z in (H - 18 + k * 2.4, 8 + k * 2.4):
            d.box("Plastic_Black", (W * 0.25, -1.55, z), (W * 0.75, -1.45, z + 1.2), grain=0)
    d.box("Steel_Brushed", (W - 6, -3.2, H * 0.5 - 8), (W - 4, -1.5, H * 0.5 + 8), grain=2)  # handle
    d.cyl("Steel_Brushed", (W - 5, -1.5, H * 0.5 + 12), (W - 5, -2.4, H * 0.5 + 12), 1.1, seg=14)  # lock
    d.box("Steel_Brushed", (W / 2 - 4, -1.7, H - 26), (W / 2 + 4, -1.5, H - 22), grain=0)  # number plate
    for z in (12, H - 12):                                               # hinges
        d.cyl("Steel_Brushed", (-0.2, -0.75, z - 4), (-0.2, -0.75, z + 4), 0.6, seg=8)
    m.add_mesh(d, None, offset)


def _hinge_offset(cx):
    return (cx - LK_W / 2 + 0.7, -LK_D / 2, LK_PL + 1.0)


def locker_single():
    """One closed locker, all in one piece."""
    m = Mesh("SM_Locker_Single", 60)
    _locker_body(m, 0, "Steel_Painted_Blue")
    _locker_door(m, "Steel_Painted_Blue", _hinge_offset(0))
    return m


def locker_bank3():
    """Three lockers side by side, 114 cm wide."""
    m = Mesh("SM_Locker_Bank3", 61)
    for i in (-1, 0, 1):
        cx = i * LK_W
        _locker_body(m, cx, "Steel_Painted_Blue")
        _locker_door(m, "Steel_Painted_Blue", _hinge_offset(cx))
    return m


def locker_frame():
    """Locker without its door (pair with SM_Locker_Door to make it open).
    Collision: sides, back, top and floor, so things can go inside."""
    m = Mesh("SM_Locker_Frame", 62)
    _locker_body(m, 0, "Steel_Painted_Blue")
    x0, x1, y0, y1 = -LK_W / 2, LK_W / 2, -LK_D / 2, LK_D / 2
    m.col_box((x0, y0, 0), (x0 + 1, y1, LK_H))
    m.col_box((x1 - 1, y0, 0), (x1, y1, LK_H))
    m.col_box((x0, y1 - 1, 0), (x1, y1, LK_H))
    m.col_box((x0, y0, LK_H - 1), (x1, y1, LK_H))
    m.col_box((x0, y0, 0), (x1, y1, LK_PL + 1))
    return m


def locker_door():
    """Locker door alone. Pivot = the hinge (bottom of the hinge edge): rotate in Yaw to open."""
    m = Mesh("SM_Locker_Door", 63)
    _locker_door(m, "Steel_Painted_Blue")
    return m


def _filing_cabinet(name, seed, drawers):
    """47 wide x 62 deep, 33 cm per drawer. Grey painted steel."""
    m = Mesh(name, seed)
    p = "Steel_Painted_Grey"
    W, D = 47.0, 62.0
    H = 6 + drawers * 31.5 + 1.5
    m.soft_box(p, (-W / 2, -D / 2 + 1.5, 0), (W / 2, D / 2, H), 0.8)     # carcass
    m.box("Steel_Painted_Dark", (-W / 2 + 1, -D / 2 + 1, 0), (W / 2 - 1, -D / 2 + 2, 6), grain=0)  # kick
    for i in range(drawers):
        z0 = 6 + i * 31.5
        m.soft_box(p, (-W / 2 + 0.8, -D / 2, z0 + 0.4), (W / 2 - 0.8, -D / 2 + 2, z0 + 31.1), 0.6)
        zc = z0 + 22
        m.box("Steel_Brushed", (-9, -D / 2 - 2.6, zc - 1.6), (9, -D / 2 - 1.4, zc - 0.4), grain=0)   # handle bar
        for sx in (-1, 1):
            m.box("Steel_Brushed", (sx * 8.5 - 0.8, -D / 2 - 2.6, zc - 1.6), (sx * 8.5 + 0.8, -D / 2, zc + 0.6), grain=2)
        m.box("Steel_Brushed", (-6, -D / 2 - 0.4, zc + 3.5), (6, -D / 2, zc + 7.5), grain=0)          # label holder
        m.box("Paper", (-5.2, -D / 2 - 0.45, zc + 4.1), (5.2, -D / 2 - 0.4, zc + 6.9), grain=0)
    return m


def filing_cabinet_4():
    return _filing_cabinet("SM_FilingCabinet_4Drawer", 64, 4)


def filing_cabinet_2():
    return _filing_cabinet("SM_FilingCabinet_2Drawer", 65, 2)


# ---------------------------------------------------------------- props: barrels, crates, dynamite

def barrel_red():
    """Classic red 200 L steel drum, 59 x 88, with a hazard band. Cylinder collision
    (it rolls if you turn on Simulate Physics)."""
    m = Mesh("SM_Barrel_Red", 100)
    prof = [(0, 0.5), (27, 0.5), (28.5, 0), (29.3, 1.0), (29.3, 2.5), (28.6, 3), (28.6, 28), (29.6, 29),
            (29.6, 30.5), (28.6, 31.5), (28.6, 56.5), (29.6, 57.5), (29.6, 59), (28.6, 60), (28.6, 85),
            (29.3, 85.5), (29.3, 88), (28.3, 88), (28.0, 86.8), (0, 86.8)]
    m.lathe("Steel_Painted_Red", prof, seg=40, smooth_deg=35)
    m.lathe("Hazard_Stripes", [(28.68, 38), (28.68, 50)], seg=40)
    m.cyl("Steel_Brushed", (14, 0, 86.6), (14, 0, 88.2), 2.8, seg=16)
    m.cyl("Steel_Brushed", (-15, 3, 86.6), (-15, 3, 87.9), 1.6, seg=12)
    m.col_cyl(29.6, 0, 88)
    return m


def barrel_plastic():
    """Blue plastic drum, 58 x 90, moulded rings and two caps."""
    m = Mesh("SM_Barrel_Plastic", 101)
    prof = [(0, 0), (25, 0), (28, 1.5), (29, 4), (29, 22), (28, 23.5), (29, 25), (29, 64), (28, 65.5), (29, 67),
            (29, 86), (28, 88.5), (26, 90), (0, 90)]
    m.lathe("Plastic_Blue", prof, seg=40, smooth_deg=50)
    for x, r in ((14, 3.0), (-14, 2.2)):
        m.lathe("Plastic_White", [(0, 89.6), (r, 89.6), (r, 91.2), (r * 0.9, 91.6), (0, 91.6)], seg=20,
                centre=(x, 0, 0))
    m.col_cyl(29, 0, 90)
    return m


def _crate_wood(name, seed, S):
    """Stackable plank crate, S cm cube, pivot bottom centre."""
    m = Mesh(name, seed)
    core, frame = "Wood_Pine", "Wood_Walnut"
    w = S * 0.11
    h = S / 2
    m.box(core, (-h + 1, -h + 1, 1), (h - 1, h - 1, S - 1), grain=0)
    for k in range(3):                                                   # 12 edge beams
        a, b = [i for i in range(3) if i != k]
        for sa in (-1, 1):
            for sb in (-1, 1):
                mn, mx = np.zeros(3), np.zeros(3)
                mn[k], mx[k] = -h, h
                mn[a], mx[a] = sorted((sa * h, sa * (h - w)))
                mn[b], mx[b] = sorted((sb * h, sb * (h - w)))
                mn[2] += h
                mx[2] += h
                m.box(frame, mn, mx, grain=k)
    L = S - 2 * w
    for i in range(4):                                                   # diagonal braces
        brace = Mesh("tmp")
        bh = w * 0.8
        ld = L * math.sqrt(2) - bh * 1.2
        brace.box(core, (-ld / 2, -0.6, -bh / 2), (ld / 2, 0.6, bh / 2), grain=0)
        brace2 = Mesh("tmp")
        brace2.add_mesh(brace, rot_y(45 if i % 2 else -45), (0, -h + 0.9, h))
        m.add_mesh(brace2, rot_z(90 * i))
    for i in range(1, 4):                                                # plank lines on the lid
        y = -h + w + i * L / 4
        m.box(frame, (-h + w, y - 0.3, S - 1), (h - w, y + 0.3, S - 0.6), grain=0)
    return m


def crate_wood_50():
    return _crate_wood("SM_Crate_Wood_50", 102, 50.0)


def crate_wood_100():
    return _crate_wood("SM_Crate_Wood_100", 103, 100.0)


def crate_metal_100():
    """Sci-fi metal cargo crate, 100 cm cube, yellow corner guards."""
    m = Mesh("SM_Crate_Metal_100", 104)
    S, h = 100.0, 50.0
    m.soft_box("Steel_Painted_Dark", (-h + 2, -h + 2, 2), (h - 2, h - 2, S - 2), 2)
    c = 16
    for sx in (-1, 1):
        for sy in (-1, 1):
            for sz in (0, 1):
                x0, x1 = sorted((sx * h, sx * (h - c)))
                y0, y1 = sorted((sy * h, sy * (h - c)))
                z0, z1 = (0, c) if sz == 0 else (S - c, S)
                m.soft_box("Steel_Painted_Yellow", (x0, y0, z0), (x1, y1, z1), 2.5)
    m.soft_box("Steel_Brushed", (-h + c, -h + 1, 46), (h - c, h - 1, 54), 1.5)   # middle band
    m.soft_box("Steel_Brushed", (-h + 1, -h + c, 46), (h - 1, h - c, 54), 1.5)
    for sx in (-1, 1):                                                   # side handles
        x = sx * (h - 4.0)                                           # stays inside the 100 cm cube
        m.cyl("Steel_Brushed", (x + sx * 2.6, -12, 70), (x + sx * 2.6, 12, 70), 1.2, seg=12)
        for y in (-12, 12):
            m.cyl("Steel_Brushed", (x, y, 70), (x + sx * 3.6, y, 70), 1.2, seg=12)
    m.box("Hazard_Stripes", (-24, -h + 1.6, 64), (24, -h + 2.2, 80), grain=0)   # warning panel
    return m


def _convex_hull_2d(pts):
    """Counter-clockwise convex hull (monotone chain)."""
    P = sorted(set((round(x, 6), round(y, 6)) for x, y in pts))
    cross = lambda o, a, b: (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])
    lo, hi = [], []
    for p in P:
        while len(lo) >= 2 and cross(lo[-2], lo[-1], p) <= 0:
            lo.pop()
        lo.append(p)
    for p in reversed(P):
        while len(hi) >= 2 and cross(hi[-2], hi[-1], p) <= 0:
            hi.pop()
        hi.append(p)
    return lo[:-1] + hi[:-1]


def _dynamite_stick(m, x, y, z0=0.0, L=18.0, r=2.8):
    m.lathe("Dynamite_Paper", [(r - 0.25, z0 + 0.6), (r, z0 + 1.0), (r, z0 + L - 1.0), (r - 0.25, z0 + L - 0.6)],
            seg=24, smooth_deg=50, centre=(x, y, 0))
    for zc, sgn in ((z0 + 0.6, -1), (z0 + L - 0.6, 1)):                  # rounded paper ends
        m.lathe("Dynamite_End", [(0, zc + sgn * 0.6), (r * 0.6, zc + sgn * 0.5), (r - 0.25, zc)][::sgn],
                seg=24, smooth_deg=60, centre=(x, y, 0))


def _fuse_and_spark(m, x, y, z):
    pts = []
    for t in np.linspace(0, 1, 28):
        a = 4.2 * math.pi * t
        pts.append((x + 3.0 * t + 2.0 * math.sin(a), y + 2.0 * (1 - math.cos(a)) * 0.6, z + 10 * t))
    m.tube("Dynamite_Fuse", pts, 0.5, seg=10)
    sx, sy, sz = pts[-1]
    m.lathe("Dynamite_Spark", [(0, -1.3), (0.9, -0.9), (1.3, 0), (0.9, 0.9), (0, 1.3)], seg=12,
            smooth_deg=90, centre=(sx, sy, sz))
    for k in range(8):                                                   # spark rays
        ray = Mesh("tmp")
        ray.box("Dynamite_Spark", (0.8, -0.22, -0.22), (3.8 - 1.0 * (k % 2), 0.22, 0.22))
        m.add_mesh(ray, rot_y(-90 + 45 * k) @ rot_z(35 * k), (sx, sy, sz))


def dynamite_stick():
    """One chunky cartoon stick, 5.6 x 18 cm, with a curly lit fuse. Pivot bottom centre."""
    m = Mesh("SM_Dynamite_Stick", 105)
    _dynamite_stick(m, 0, 0)
    _fuse_and_spark(m, 0, 0, 18.4)
    return m


def dynamite_bundle():
    """Cartoon bundle of three taped sticks with a curly lit fuse."""
    m = Mesh("SM_Dynamite_Bundle", 106)
    rc = 2.8 / math.sin(math.radians(60))
    for k in range(3):
        a = math.radians(90 + 120 * k)
        _dynamite_stick(m, rc * math.cos(a), rc * math.sin(a))
    R = 2.8 + 0.18                                                        # tape hugs the 3 sticks
    pts = []
    for k in range(3):
        cxy = (rc * math.cos(math.radians(90 + 120 * k)), rc * math.sin(math.radians(90 + 120 * k)))
        pts += [(cxy[0] + R * math.cos(t), cxy[1] + R * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 48, endpoint=False)]
    hull = _convex_hull_2d(pts)
    for z in (3.5, 12.5):
        m.extrude("Dynamite_Tape", hull, z, z + 2.5, smooth_deg=40)
    _fuse_and_spark(m, 0, rc, 18.4)
    return m


# ---------------------------------------------------------------- props: keys
# Props lie flat (Z = thickness) and are pivoted at their centre, so they can be
# spun as pickups. Sizes are real-world; scale up in-game if needed.

def key_skeleton():
    """Old-fashioned brass key, 7.4 cm."""
    m = Mesh("SM_Key_Skeleton", 40)
    b = "Metal_Brass"
    m.torus(b, (0, 0, 0), 1.0, 0.22, seg=40, side=12)
    m.torus(b, (0, 0, 0), 0.45, 0.12, seg=28, side=10)            # inner decorative ring
    for a in (0, 90, 180, 270):                                    # spokes joining the rings
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        m.cyl(b, (0.45 * ca, 0.45 * sa, 0), (0.95 * ca, 0.95 * sa, 0), 0.09, seg=8, caps=False)
    m.cyl(b, (1.1, 0, 0), (1.7, 0, 0), 0.3, seg=16)                 # collar
    m.cyl(b, (1.25, 0, 0), (1.35, 0, 0), 0.36, seg=16)
    m.cyl(b, (1.55, 0, 0), (1.65, 0, 0), 0.36, seg=16)
    m.cyl(b, (1.7, 0, 0), (6.8, 0, 0), 0.2, seg=14)                 # shaft
    bit = [(5.4, 0), (5.4, -1.0), (5.75, -1.0), (5.75, -0.7), (5.95, -0.7), (5.95, -1.0),
           (6.25, -1.0), (6.25, -0.55), (6.42, -0.55), (6.42, -1.0), (6.6, -1.0), (6.6, 0)]
    m.extrude(b, bit, -0.08, 0.08, smooth_deg=5)
    m.recentre()
    return m


def key_house():
    """Modern cylinder-lock key, nickel silver, 6.9 cm."""
    m = Mesh("SM_Key_House", 41)
    mat = "Metal_Nickel"
    n = 40
    outer, inner = [], []
    for i in range(n):
        a = 2 * math.pi * i / n
        c, s_ = math.cos(a), math.sin(a)
        outer.append((1.35 * np.sign(c) * abs(c) ** (2 / 2.6), 1.2 * np.sign(s_) * abs(s_) ** (2 / 2.6)))
        inner.append((-0.45 + 0.3 * c, 0.3 * s_))
    m.ring_extrude(mat, outer, inner, -0.13, 0.13)
    blade = [(1.0, -0.6), (1.6, -0.6), (1.6, -0.45), (5.2, -0.45), (5.55, -0.05), (5.3, 0.3),
             (4.95, 0.12), (4.55, 0.4), (4.15, 0.1), (3.75, 0.42), (3.35, 0.18), (2.95, 0.42),
             (2.55, 0.22), (2.15, 0.45), (1.6, 0.45), (1.6, 0.6), (1.0, 0.6)]
    m.extrude(mat, blade, -0.1, 0.1, smooth_deg=5)
    m.recentre()
    return m


def key_car_fob():
    """Car remote with a fixed blade and key ring."""
    m = Mesh("SM_Key_CarFob", 42)
    body, grey, steel = "Plastic_Black", "Plastic_Grey", "Steel_Brushed"
    m.extrude(body, rounded_rect(5.8, 3.0, 1.2, seg=8), -0.75, 0.75, smooth_deg=40)
    m.extrude(body, rounded_rect(5.2, 2.5, 0.95, seg=8), 0.75, 0.9, smooth_deg=40)
    for x in (-1.4, 0.0, 1.4):
        m.cyl(grey, (x, 0, 0.88), (x, 0, 1.02), 0.42, seg=20)
    blade = [(2.6, -0.42), (8.0, -0.42), (8.5, 0.0), (8.0, 0.42), (7.6, 0.42), (7.3, 0.25),
             (6.8, 0.42), (6.3, 0.22), (5.8, 0.42), (5.3, 0.25), (4.8, 0.42), (2.6, 0.42)]
    m.extrude(steel, blade, -0.14, 0.14, smooth_deg=5)
    m.torus(steel, (-3.75, 0, 0), 0.95, 0.07, seg=36, side=8)
    m.recentre()
    return m


def key_card():
    """Credit-card-size access card (8.56 x 5.4 cm). Front face is UV'd 0..1 to
    T_Keycard_BC, so students can paint their own card design."""
    m = Mesh("SM_Key_Card", 43)
    W, H, T = 8.56, 5.4, 0.08
    m.extrude("Plastic_White", rounded_rect(W, H, 0.32, seg=6), -T / 2, T / 2,
              mat_top="Keycard_Face",
              uv_top=lambda x, y: ((x + W / 2) / W, (H / 2 - y) / H), smooth_deg=40)
    m.box("Plastic_Black", (-W / 2 + 0.01, 0.9, -T / 2 - 0.006), (W / 2 - 0.01, 2.15, -T / 2))  # magstripe
    return m


# ---------------------------------------------------------------- props: coins

def coin_gold():
    m = Mesh("SM_Coin_Gold", 50)
    m.token("Coin_Gold", 1.3, 0.22, seg=64, chamfer=0.035)
    return m


def coin_silver():
    m = Mesh("SM_Coin_Silver", 51)
    m.token("Coin_Silver", 1.2, 0.20, seg=64, chamfer=0.03)
    return m


def casino_chip():
    """Material instance tint = chip colour (MI_CasinoChip_Red/Blue/Green/Black)."""
    m = Mesh("SM_Coin_CasinoChip", 52)
    m.token("CasinoChip_Red", 1.95, 0.33, seg=72, chamfer=0.05)
    return m


# ---------------------------------------------------------------- props: health & ammo
# Pickups stand on the floor: pivot = bottom centre, so they sit on the ground
# and spin about their own middle (rotate in Yaw).

def _decal_cross(m, mat, size, arm, face_y, centre_z, thick=0.15):
    """Raised medical cross on the -Y (front) face."""
    t = Mesh("tmp")
    t.extrude(mat, cross_shape(size, arm), 0, thick, smooth_deg=5)
    m.add_mesh(t, rot_x(90), (0, face_y, centre_z))


def health_medkit():
    """Hard-shell first aid case, 32 x 20 x 16 cm."""
    m = Mesh("SM_Health_Medkit", 60)
    w, grey, red = "Plastic_White", "Plastic_Grey", "Plastic_Red"
    m.extrude(w, rounded_rect(32, 20, 2.5, seg=6), 0, 12, smooth_deg=40)
    m.extrude(grey, rounded_rect(32.4, 20.4, 2.7, seg=6), 8.8, 9.4, smooth_deg=40)   # lid seam
    for x in (-6, 6):
        m.box(grey, (x - 1, -1.2, 12), (x + 1, 1.2, 14.5))                            # handle posts
    m.box(grey, (-7, -1.2, 14.5), (7, 1.2, 16))                                        # handle grip
    for x in (-11, 11):
        m.box(grey, (x - 1.5, -10.5, 8.0), (x + 1.5, -9.8, 10.6))                     # latches
    _decal_cross(m, red, 3.4, 1.15, -10.0, 4.4)
    t = Mesh("tmp")                                                                    # lid crosses
    for x in (-11.5, 11.5):
        t.extrude(red, [(a + x, b) for a, b in cross_shape(3.0, 1.0)], 12, 12.15, smooth_deg=5)
    m.add_mesh(t)
    return m


def health_pouch():
    """Soft red first aid pouch, 16 x 6 x 12 cm, with carry loop."""
    m = Mesh("SM_Health_FirstAidPouch", 61)
    body = Mesh("tmp")
    body.extrude("Plastic_Red", rounded_rect(16, 11, 2.2, seg=6), -3, 3, smooth_deg=40)
    m.add_mesh(body, rot_x(90), (0, 0, 5.5))
    zip_ = Mesh("tmp")                                                                 # zip band round the edge
    zip_.extrude("Plastic_Black", rounded_rect(16.2, 11.2, 2.3, seg=6), -0.35, 0.35, smooth_deg=40)
    m.add_mesh(zip_, rot_x(90), (0, 0, 5.5))
    _decal_cross(m, "Plastic_White", 2.8, 0.95, -3.0, 5.5)
    m.box("Plastic_Black", (-3.5, -0.9, 11.0), (-2.5, 0.9, 12.6))                    # carry loop
    m.box("Plastic_Black", (2.5, -0.9, 11.0), (3.5, 0.9, 12.6))
    m.box("Plastic_Black", (-3.5, -0.9, 12.6), (3.5, 0.9, 13.4))
    return m


def health_potion():
    """Round glass flask of red health potion with a cork, 15 cm tall."""
    m = Mesh("SM_Health_Potion", 62)
    glass = [(0, 0), (2.6, 0), (3.4, 0.4), (4.6, 2.0), (5.0, 4.0), (4.6, 6.2), (3.4, 7.8),
             (1.4, 9.2), (1.2, 10.0), (1.2, 12.6), (1.6, 12.8), (1.6, 13.4), (0, 13.4)]
    m.lathe("Glass", glass, seg=32)
    liquid = [(0, 0.3), (2.4, 0.3), (3.2, 0.7), (4.35, 2.1), (4.75, 4.0), (4.4, 6.0), (3.7, 7.0), (0, 7.0)]
    m.lathe("Liquid_Health", liquid, seg=32)
    m.lathe("Wood_Oak", [(0, 12.2), (1.05, 12.2), (1.15, 13.4), (1.3, 14.8), (1.15, 15.0), (0, 15.0)], seg=20)
    return m


def ammo_can():
    """Military steel ammo can, 28 x 11 x 21 cm."""
    m = Mesh("SM_Ammo_Can", 63)
    o, st = "Steel_Painted_Olive", "Steel_Brushed"
    m.box(o, (-14, -5.5, 0), (14, 5.5, 17))
    m.box(o, (-14.3, -5.8, 17), (14.3, 5.8, 19.5))                                    # lid
    for z in (4.5, 11.5):
        m.box(o, (-14.15, -5.65, z), (14.15, 5.65, z + 1.0))                          # stiffening ribs
    m.cyl(o, (-12, 5.9, 17.6), (12, 5.9, 17.6), 0.55, seg=12)                         # hinge
    for x in (-5, 5):
        m.box(o, (x - 0.6, -0.6, 19.5), (x + 0.6, 0.6, 20.3))                         # handle lugs
    m.cyl(st, (-5.8, 0, 20.6), (5.8, 0, 20.6), 0.5, seg=12)                           # handle
    m.box(o, (14.3, -2.0, 12.5), (15.1, 2.0, 20.2))                                   # latch
    m.box(st, (15.1, -1.2, 16.5), (15.6, 1.2, 19.8))
    m.box("Plastic_Black", (-14.02, -5.52, 14.0), (14.02, 5.52, 15.0))                  # marking band
    return m


def ammo_box_open():
    """Open cardboard box of 15 rounds, 10 x 6.4 x 4 cm (lid flipped back)."""
    m = Mesh("SM_Ammo_BoxOpen", 64)
    c = "Cardboard"
    W, D, H, t = 10.0, 6.4, 4.0, 0.2
    m.box(c, (-W / 2, -D / 2, 0), (W / 2, D / 2, t))
    m.box(c, (-W / 2, -D / 2, t), (W / 2, -D / 2 + t, H))
    m.box(c, (-W / 2, D / 2 - t, t), (W / 2, D / 2, H))
    m.box(c, (-W / 2, -D / 2 + t, t), (-W / 2 + t, D / 2 - t, H))
    m.box(c, (W / 2 - t, -D / 2 + t, t), (W / 2, D / 2 - t, H))
    lid = Mesh("tmp")
    lid.box(c, (-W / 2, 0, 0), (W / 2, D, t))
    m.add_mesh(lid, rot_x(105), (0, D / 2, H))
    casing = [(0, 0), (0.5, 0), (0.5, 0.12), (0.44, 0.18), (0.47, 0.25), (0.47, 2.5), (0.44, 2.6), (0, 2.6)]
    tip = [(0, 2.55), (0.44, 2.55), (0.44, 2.9), (0.38, 3.4), (0.24, 3.8), (0, 4.05)]
    for x in (-3.6, -1.8, 0, 1.8, 3.6):
        for y in (-1.8, 0, 1.8):
            m.lathe("Metal_Brass", casing, seg=12, centre=(x, y, t))
            m.lathe("Metal_Copper", tip, seg=12, centre=(x, y, t))
    return m


def ammo_crate():
    """Wooden ammo crate, 60 x 40 x 40 cm, frame and planks."""
    m = Mesh("SM_Ammo_Crate", 65)
    f, pl, dark = "Wood_Pine", "Wood_Pine", "Wood_Walnut"
    X, Y, Z, b = 30.0, 20.0, 40.0, 4.0
    m.box(dark, (-X + 3, -Y + 3, 0.5), (X - 3, Y - 3, Z - 1.5))                       # shadowy core
    for sx in (-1, 1):
        for sy in (-1, 1):
            x0, x1 = sorted((sx * X, sx * (X - b)))
            y0, y1 = sorted((sy * Y, sy * (Y - b)))
            m.box(f, (x0, y0, 0), (x1, y1, Z), grain=2)                               # corner posts
    for z0 in (0, Z - b):
        for sy in (-1, 1):
            y0, y1 = sorted((sy * Y, sy * (Y - b)))
            m.box(f, (-X + b, y0, z0), (X - b, y1, z0 + b), grain=0)                  # long rails
        for sx in (-1, 1):
            x0, x1 = sorted((sx * X, sx * (X - b)))
            m.box(f, (x0, -Y + b, z0), (x1, Y - b, z0 + b), grain=1)                  # short rails
    gap = 0.6
    span = (Z - 2 * b - 2 * gap) / 3
    for i in range(3):
        z0 = b + i * (span + gap)
        for sy in (-1, 1):
            y0, y1 = sorted((sy * (Y - 1), sy * (Y - 3)))
            m.box(pl, (-X + b, y0, z0), (X - b, y1, z0 + span), grain=0)              # front/back planks
        for sx in (-1, 1):
            x0, x1 = sorted((sx * (X - 1), sx * (X - 3)))
            m.box(pl, (x0, -Y + b, z0), (x1, Y - b, z0 + span), grain=1)              # end planks
    yspan = (2 * (Y - b) - 2 * gap) / 3
    for i in range(3):
        y0 = -(Y - b) + i * (yspan + gap)
        m.box(pl, (-X + b, y0, Z - 3), (X - b, y0 + yspan, Z - 1), grain=0)           # lid planks
    for sx in (-1, 1):                                                                # rope handles
        m.cyl("Cardboard", (sx * (X + 0.6), -6, 26), (sx * (X + 0.6), 6, 26), 0.7, seg=10)
        for y in (-6, 6):
            m.cyl("Cardboard", (sx * X, y, 26), (sx * (X + 0.6), y, 26), 0.7, seg=10, caps=False)
    return m


# ---------------------------------------------------------------- props: toy weapons
# Toy blasters: chunky rounded plastic with an orange safety tip, so they read
# as toys. Three shared slots: Toy_Body, Toy_Accent, Toy_Grip (recolour via MI).
# Barrel points +X; pivot = where the hand holds the grip (for attaching to a
# hand socket).

def _trigger_guard(m, cx, cz, thick=1.4):
    t = Mesh("tmp")
    outer = [(x + cx, y + cz) for x, y in rounded_rect(6.4, 4.0, 1.6, seg=6)]
    inner = [(x + cx, y + cz) for x, y in rounded_rect(4.6, 2.4, 0.9, seg=6)]
    t.ring_extrude("Toy_Grip", outer, inner, -thick / 2, thick / 2)
    m.add_mesh(t, rot_x(90))
    side_part(m, "Toy_Accent", [(cx - 1.8, cz + 1.8), (cx - 0.6, cz + 1.8), (cx - 1.0, cz - 0.6), (cx - 1.6, cz - 0.4)],
              0.8, r=0.3)


def toy_pistol():
    m = Mesh("SM_Weapon_ToyPistol", 70)
    B, A, G = "Toy_Body", "Toy_Accent", "Toy_Grip"
    side_part(m, B, [(-4, 8), (18, 8), (18, 13), (-4, 13)], 3.6, r=1.2)                 # slide
    side_part(m, G, [(-3.2, 8.5), (2.8, 8.5), (1.2, 0), (-4.6, 0)], 3.2, r=1.0)         # grip
    side_part(m, A, [(-4.9, -0.4), (1.5, -0.4), (1.4, 1.2), (-4.6, 1.2)], 3.4, r=0.5)   # grip cap
    _trigger_guard(m, 6.0, 6.2)
    m.cyl(G, (18, 0, 11), (21, 0, 11), 1.3, seg=20)                                    # barrel
    m.cyl(A, (21, 0, 11), (23, 0, 11), 1.6, seg=20)                                    # orange tip
    m.cyl(A, (6, -2.3, 10.5), (6, 2.3, 10.5), 1.8, seg=20)                             # energy drum
    side_part(m, A, [(0, 12.8), (16, 12.8), (16, 13.8), (0, 13.8)], 1.2, r=0.3)        # top rib
    side_part(m, G, [(-3.5, 12.8), (-1.5, 12.8), (-1.5, 14.6), (-3.5, 14.6)], 2.0, r=0.4)
    side_part(m, G, [(15.5, 13.4), (16.8, 13.4), (16.8, 14.6), (15.5, 14.6)], 1.0, r=0.3)
    side_part(m, A, [(9, 9), (17, 9), (17, 9.8), (9, 9.8)], 3.9, r=0.3)                 # side stripes
    m.move_pivot((-1.0, 0, 8.0))
    return m


def toy_rifle():
    m = Mesh("SM_Weapon_ToyRifle", 71)
    B, A, G = "Toy_Body", "Toy_Accent", "Toy_Grip"
    side_part(m, B, [(-10, 6), (30, 6), (34, 9), (34, 13), (-10, 14)], 5.0, r=1.5)     # receiver
    m.cyl(B, (34, 0, 11), (52, 0, 11), 2.2, seg=24)                                    # barrel shroud
    for x in (38, 42, 46):
        m.cyl(G, (x, 0, 11), (x + 0.8, 0, 11), 2.4, seg=24)
    m.cyl(A, (52, 0, 11), (55, 0, 11), 2.7, seg=24)                                    # orange tip
    side_part(m, G, [(30, 5.5), (46, 7.5), (46, 9.2), (30, 9.2)], 3.4, r=0.6)          # handguard
    side_part(m, B, [(-9, 6.5), (-9, 13.5), (-30, 12.8), (-33, 11), (-33, 2.5), (-29, 2), (-15, 7)],
              4.0, r=1.2)                                                               # stock
    side_part(m, G, [(-34.5, 2.2), (-32.5, 2.2), (-32.5, 12.5), (-34.5, 12.5)], 4.3, r=0.6)
    side_part(m, G, [(-2, 6.5), (3.5, 6.5), (2, -3), (-3.5, -3)], 3.6, r=1.0)          # grip
    _trigger_guard(m, 6.5, 4.4)
    side_part(m, A, [(10, 6.5), (15, 6.5), (16.5, -5), (11.5, -5)], 2.8, r=0.8)        # magazine
    m.cyl(G, (2, 0, 17.5), (18, 0, 17.5), 1.8, seg=24)                                 # scope
    m.cyl(A, (1.2, 0, 17.5), (2.0, 0, 17.5), 2.2, seg=24)
    m.cyl(A, (18, 0, 17.5), (18.8, 0, 17.5), 2.2, seg=24)
    for x in (5, 13):
        side_part(m, G, [(x, 13.5), (x + 2, 13.5), (x + 2, 16.2), (x, 16.2)], 1.6, r=0.3)
    side_part(m, A, [(-6, 10), (28, 10), (28, 11), (-6, 11)], 5.3, r=0.4)              # side stripe
    m.move_pivot((0.5, 0, 6.0))
    return m


def toy_shotgun():
    m = Mesh("SM_Weapon_ToyShotgun", 72)
    B, A, G = "Toy_Body", "Toy_Accent", "Toy_Grip"
    side_part(m, B, [(-6, 6), (18, 6), (18, 13), (-6, 13.5)], 4.4, r=1.3)              # receiver
    m.cyl(B, (18, 0, 11.2), (48, 0, 11.2), 1.6, seg=20)                                # barrel
    m.cyl(G, (18, 0, 8), (44, 0, 8), 1.3, seg=20)                                      # tube
    m.cyl(A, (24, 0, 8), (36, 0, 8), 2.2, seg=24)                                      # pump
    for x in (26, 30, 34):
        m.cyl(G, (x, 0, 8), (x + 0.6, 0, 8), 2.35, seg=24)
    side_part(m, B, [(43, 6.6), (45, 6.6), (45, 12.6), (43, 12.6)], 2.6, r=0.5)        # barrel band
    m.cyl(A, (48, 0, 11.2), (50.5, 0, 11.2), 2.0, seg=20)                              # orange tip
    side_part(m, B, [(-5, 7), (-5, 13.3), (-26, 12.5), (-29, 10.5), (-29, 3.5), (-25, 3), (-12, 6.5)],
              3.8, r=1.2)                                                               # stock
    side_part(m, G, [(-30.5, 3.2), (-28.6, 3.2), (-28.6, 12.2), (-30.5, 12.2)], 4.1, r=0.5)
    _trigger_guard(m, 4.0, 4.4)
    side_part(m, G, [(-3.3, 7.5), (5.9, 7.5), (5.9, 11.5), (-3.3, 11.5)], 0.6, y=-2.45, r=0.4)  # shell holder
    for x in (-2.0, 0.3, 2.6, 4.8):
        m.cyl(A, (x, -2.95, 7.2), (x, -2.95, 11.8), 0.85, seg=14)                      # toy shells
    side_part(m, A, [(-4, 12.2), (16, 12.2), (16, 12.9), (-4, 12.9)], 4.7, r=0.3)      # top stripe
    m.move_pivot((1.0, 0, 6.0))
    return m


# ---------------------------------------------------------------- props: food & drink
# Real-world size, pivot at the bottom centre (sits on a surface, spins in Yaw).
# Colours come from tinted MI_Food_* / MI_Drink_* instances.

def food_apple():
    m = Mesh("SM_Food_Apple", 80)
    prof = []
    for phi in np.linspace(-90, 90, 25):
        f = math.radians(phi)
        r = 4.1 * math.cos(f) * (1 - 0.07 * math.sin(f))
        z = 3.8 + 3.6 * math.sin(f)
        dimple = math.exp(-(r / 1.4) ** 2)
        z += -1.0 * dimple if phi > 0 else 0.55 * dimple
        prof.append((max(r, 0.0), z))
    m.lathe("Food_Apple", prof, seg=36, smooth_deg=80)
    m.cyl("Food_Stem", (0, 0, 6.2), (0.35, 0, 8.6), 0.17, seg=8)
    leaf = Mesh("tmp")
    leaf.extrude("Food_Leaf", [(0, 0), (0.9, -0.55), (2.0, -0.62), (3.0, -0.25), (3.4, 0), (3.0, 0.25),
                               (2.0, 0.62), (0.9, 0.55)], -0.04, 0.04, smooth_deg=50)
    m.add_mesh(leaf, rot_y(-28), (0.3, 0, 8.0))
    mn, _ = m.bounds()
    m.move_pivot((0, 0, mn[2]))
    return m


def food_burger():
    m = Mesh("SM_Food_Burger", 81)
    m.lathe("Food_Bun", [(0, 0), (4.6, 0), (5.2, 0.4), (5.4, 1.0), (5.3, 1.8), (0, 1.8)], seg=36, smooth_deg=60)
    m.lathe("Food_Patty", [(0, 1.7), (5.3, 1.7), (5.6, 2.2), (5.6, 3.0), (5.3, 3.4), (0, 3.4)], seg=36, smooth_deg=60)
    cheese = Mesh("tmp")
    cheese.box("Food_Cheese", (-4.5, -4.5, 3.35), (4.5, 4.5, 3.6))
    m.add_mesh(cheese, rot_z(20))
    m.lathe("Food_Tomato", [(0, 3.55), (4.6, 3.55), (4.8, 3.8), (4.6, 4.05), (0, 4.05)], seg=36, smooth_deg=60)
    m.lathe("Food_Lettuce", [(0, 4.0), (5.8, 4.0), (6.0, 4.25), (5.8, 4.45), (0, 4.45)], seg=36, smooth_deg=60)
    dome = [(0, 4.4), (5.3, 4.4), (5.5, 5.0), (5.3, 6.2), (4.6, 7.4), (3.4, 8.3), (1.8, 8.8), (0, 8.95)]
    m.lathe("Food_Bun", dome, seg=36, smooth_deg=60)
    rs = [q[0] for q in dome[1:]][::-1]
    zs = [q[1] for q in dome[1:]][::-1]
    rng = np.random.default_rng(3)
    for i in range(18):                                                               # sesame seeds
        a = rng.uniform(0, 360)
        r = math.sqrt(rng.uniform(0.3, 1.0)) * 4.3
        z = float(np.interp(r, rs, zs))
        seed = Mesh("tmp")
        seed.box("Food_Sesame", (-0.25, -0.12, -0.06), (0.25, 0.12, 0.08))
        m.add_mesh(seed, rot_z(a + 90), (r * math.cos(math.radians(a)), r * math.sin(math.radians(a)), z))
    return m


def food_pizza():
    m = Mesh("SM_Food_PizzaSlice", 82)
    R, half = 15.0, 22
    arc = [(R * math.cos(math.radians(a)), R * math.sin(math.radians(a))) for a in np.linspace(-half, half, 9)]
    m.extrude("Food_Crust", [(0, 0)] + arc, 0, 0.5, smooth_deg=10)
    cheese = [(0.6, 0)] + [(x * 0.93, y * 0.93) for x, y in arc]
    m.extrude("Food_Cheese", cheese, 0.5, 0.72, smooth_deg=10)
    rim = [((R - 0.4) * math.cos(math.radians(a)), (R - 0.4) * math.sin(math.radians(a))) for a in np.linspace(-half, half, 9)]
    for (x0, y0), (x1, y1) in zip(rim[:-1], rim[1:]):                                   # puffy crust edge
        m.cyl("Food_Crust", (x0, y0, 0.8), (x1, y1, 0.8), 0.85, seg=12)
    for x, y in ((5.0, 0.4), (9.0, -2.0), (10.5, 2.4), (12.3, -0.2)):
        m.cyl("Food_Pepperoni", (x, y, 0.7), (x, y, 0.86), 1.05, seg=18)
    mn, mx = m.bounds()
    m.move_pivot(((mn[0] + mx[0]) / 2, (mn[1] + mx[1]) / 2, 0))
    return m


def food_donut():
    m = Mesh("SM_Food_Donut", 83)
    R, r = 3.0, 1.5
    m.lathe("Food_Dough", circle_profile(R, r, r, n=24), seg=40, smooth_deg=60)
    m.lathe("Food_Icing", circle_profile(R, r + 0.13, r, a0=-12, a1=192, n=20), seg=40, smooth_deg=60)
    rng = np.random.default_rng(5)
    for i in range(40):                                                               # sprinkles
        phi = rng.uniform(0, 360)
        th = math.radians(rng.uniform(35, 145))
        rr = R + (r + 0.18) * math.cos(th)
        z = r + (r + 0.18) * math.sin(th)
        sp = Mesh("tmp")
        sp.box("Food_Sprinkle", (-0.28, -0.07, -0.07), (0.28, 0.07, 0.07))
        m.add_mesh(sp, rot_z(rng.uniform(0, 180)),
                   (rr * math.cos(math.radians(phi)), rr * math.sin(math.radians(phi)), z))
    return m


def drink_soda_can():
    """330 ml can. The side is UV'd once round to T_SodaCan_BC (1024 x 512)."""
    m = Mesh("SM_Drink_SodaCan", 84)
    al = "Metal_Silver"
    m.lathe(al, [(0, 0.5), (2.2, 0.2), (2.8, 0), (3.3, 0.6), (3.3, 1.2)], seg=40)
    m.lathe("Drink_Can_Label", [(3.3, 1.2), (3.3, 10.6)], seg=40, uv_wrap=(10.6, 1.2))
    m.lathe(al, [(3.3, 10.6), (3.3, 10.9), (2.65, 12.0), (2.75, 12.2), (2.55, 12.25), (2.45, 11.8), (0, 11.8)], seg=40)
    m.box(al, (-0.5, -1.4, 11.8), (0.5, 0.6, 11.9))                                   # ring pull
    return m


def drink_water_bottle():
    m = Mesh("SM_Drink_WaterBottle", 85)
    m.lathe("Glass", [(0, 0), (3.1, 0), (3.25, 0.5), (3.25, 14), (2.6, 16.5), (1.3, 19),
                      (1.3, 20.5), (0, 20.5)], seg=32)
    m.lathe("Liquid_Water", [(0, 0.3), (3.05, 0.3), (3.05, 14.0), (0, 14.0)], seg=32)
    m.lathe("Plastic_Blue", [(0, 20.3), (1.45, 20.3), (1.45, 22.2), (0, 22.2)], seg=24)
    m.lathe("Plastic_Blue", [(3.27, 6.0), (3.27, 11.0)], seg=32)                       # label band
    return m


def drink_coffee_mug():
    m = Mesh("SM_Drink_CoffeeMug", 86)
    c = "Ceramic_White"
    m.lathe(c, [(0, 0), (3.6, 0), (3.9, 0.4), (4.2, 8.6), (4.2, 9.0), (4.0, 9.2), (3.8, 9.0),
                (3.5, 0.9), (0, 0.9)], seg=40, smooth_deg=50)
    m.lathe("Food_Coffee", [(3.76, 7.6), (0, 7.6)], seg=40)
    handle = Mesh("tmp")
    handle.torus(c, (0, 0, 0), 2.3, 0.55, seg=28, side=10)
    m.add_mesh(handle, rot_x(90), (4.4, 0, 4.8))
    return m


# ---------------------------------------------------------------- props: vehicles

def _arch_outline(L, z_bot, wheels, r_arch, z_axle, front, rear):
    """Car side profile (X = length, front at +X, Z up) with round wheel arches cut
    into the sill. front/rear = the outline above the sill, listed front-to-back."""
    pts = [(-L / 2, z_bot)]
    for xc in sorted(wheels):
        pts += [(xc - r_arch, z_bot), (xc - r_arch, z_axle)]
        pts += [(xc + r_arch * math.cos(math.radians(a)), z_axle + r_arch * math.sin(math.radians(a)))
                for a in range(165, 0, -15)]
        pts += [(xc + r_arch, z_axle), (xc + r_arch, z_bot)]
    pts += [(L / 2, z_bot)] + front + rear
    return pts


def _car(name, seed, paint, L, W, wheels, r_wheel, upper, cabin, roof, lights_z, tail_z, belt):
    """Stylised toy-like car. Nose at +X (Unreal's forward). Pivot on the ground,
    centred. Separate slots: paint, windows, tyres, trim, head/tail lights."""
    m = Mesh(name, seed)
    z_axle, z_bot = r_wheel, r_wheel * 0.72
    body = _arch_outline(L, z_bot, wheels, r_wheel + 4, z_axle, upper[0], upper[1])
    side_part(m, paint, body, W, r=5)
    side_part(m, "Car_Window", cabin, W - 18, r=4)                          # glasshouse
    side_part(m, paint, roof, W - 14, r=3)                                    # roof
    hw = W / 2
    for xc in wheels:                                                         # wheels
        for sy in (-1, 1):
            y_in, y_out = sy * (hw - 26), sy * (hw - 2)
            m.cyl("Rubber_Black", (xc, y_in, z_axle), (xc, y_out, z_axle), r_wheel, seg=28)
            m.cyl("Metal_Silver", (xc, y_out, z_axle), (xc, y_out + sy * 0.8, z_axle), r_wheel * 0.55, seg=20)
            m.cyl("Plastic_Black", (xc, y_out + sy * 0.8, z_axle), (xc, y_out + sy * 1.4, z_axle), r_wheel * 0.18,
                  seg=12)
    xf, xr = upper[0][0][0], upper[1][-1][0]                                 # front / rear faces
    m.soft_box("Plastic_Black", (xf - 6, -hw + 1, z_bot - 2), (xf + 5, hw - 1, z_bot + 15), 4)   # bumpers
    m.soft_box("Plastic_Black", (xr - 5, -hw + 1, z_bot - 2), (xr + 6, hw - 1, z_bot + 15), 4)
    m.soft_box("Plastic_Black", (xf - 2, -hw * 0.36, lights_z - 18), (xf + 2.5, hw * 0.36, lights_z - 2), 2)  # grille
    for sy in (-1, 1):
        y0, y1 = sorted((sy * hw * 0.5, sy * (hw - 7)))
        m.soft_box("Light_Head", (xf - 2, y0, lights_z - 6), (xf + 3, y1, lights_z + 6), 2.5)
        m.soft_box("Light_Tail", (xr - 3, y0, tail_z - 7), (xr + 2, y1, tail_z + 7), 2.5)
        y0, y1 = sorted((sy * (hw - 2), sy * (hw + 10)))                         # mirrors
        m.soft_box(paint, (cabin[0][0] - 20, y0, belt + 3), (cabin[0][0] - 6, y1, belt + 15), 3)
        for x in (cabin[0][0] - 50, (cabin[0][0] + cabin[-1][0]) / 2 - 30):       # door handles
            yy0, yy1 = sorted((sy * hw, sy * (hw + 1.2)))
            m.box("Plastic_Black", (x - 7, yy0, belt - 9), (x + 7, yy1, belt - 6))
    zt = max(z for _, z in roof)
    m.col_box((xr - 4, -hw - 2, 0), (xf + 4, hw + 2, belt))
    m.col_prism_xz(_convex_hull_2d(cabin + roof), -hw + 8, hw - 8)
    return m


def car_sedan():
    """Four-door saloon, 430 x 180 x 146 cm."""
    L = 430
    upper = ([(L / 2 + 4, 34), (L / 2 + 4, 66), (L / 2 - 6, 80), (110, 90)],
             [(-150, 90), (-L / 2 + 4, 88), (-L / 2 - 2, 74), (-L / 2 - 2, 34)])
    cabin = [(118, 88), (40, 138), (-85, 138), (-158, 88)]
    roof = [(41, 136), (-87, 136), (-84, 145), (37, 145)]
    return _car("SM_Car_Sedan", 120, "Car_Paint_Red", L, 180, (-135, 135), 33, upper, cabin, roof, 70, 76, 89)


def car_hatchback():
    """Small hatchback, 380 x 172 x 148 cm."""
    L = 380
    upper = ([(L / 2 + 4, 34), (L / 2 + 4, 66), (L / 2 - 6, 80), (95, 90)],
             [(-L / 2 + 6, 92), (-L / 2 - 2, 80), (-L / 2 - 2, 34)])
    cabin = [(103, 88), (30, 140), (-150, 140), (-L / 2 + 2, 90)]
    roof = [(31, 138), (-152, 138), (-149, 147), (27, 147)]
    return _car("SM_Car_Hatchback", 121, "Car_Paint_Blue", L, 172, (-118, 120), 31, upper, cabin, roof, 70, 84, 90)


def car_van():
    """Delivery van, 480 x 196 x 214 cm: solid cargo box, cab windows up front."""
    L = 480
    upper = ([(L / 2 + 4, 38), (L / 2 + 4, 84), (L / 2 - 10, 104), (195, 112), (112, 112), (112, 214),
              (-L / 2 + 6, 214)],
             [(-L / 2 - 2, 204), (-L / 2 - 2, 38)])
    cabin = [(198, 110), (134, 200), (106, 200), (106, 110)]
    roof = [(138, 198), (106, 198), (106, 212), (126, 212)]
    m = _car("SM_Car_Van", 122, "Car_Paint_White", L, 196, (-150, 150), 36, upper, cabin, roof, 82, 120, 112)
    m.box("Plastic_Black", (-L / 2 - 2.8, -0.6, 44), (-L / 2 - 1.6, 0.6, 208))          # rear door split
    for sy in (-1, 1):
        y0, y1 = sorted((sy * 92, sy * 60))
        m.box("Plastic_Black", (-L / 2 - 3, y0, 150), (-L / 2 - 1.6, y1, 152))         # door handle-ish trim
    m.collision = []
    m.col_box((-L / 2 - 4, -100, 0), (L / 2 + 6, 100, 214))
    return m


# ---------------------------------------------------------------- environment: street

def dumpster():
    """Large wheeled waste bin (skip/dumpster), 200 x 122 x 130 cm, front at -Y.
    Two lids, fork pockets, four casters."""
    m = Mesh("SM_Dumpster", 130)
    body = Mesh("tmp")
    # profile in (Y, Z): sloped front, near-vertical back
    body.extrude("Steel_Painted_Green", round_poly([(-50, 16), (54, 16), (60, 122), (-61, 122)], 4),
                 -98, 98, smooth_deg=20)
    m.add_mesh(body, np.array([[0, 0, 1], [1, 0, 0], [0, 1, 0]]))
    m.soft_box("Steel_Painted_Green", (-101, -63, 116), (101, 63, 124), 2)                 # top rim
    for x0, x1, tilt in ((-99, -1, 0), (1, 99, 0)):                                         # lids
        m.soft_box("Plastic_Black", (x0, -64, 124), (x1, 64, 129), 2)
        for x in (x0 + 25, x1 - 25):
            m.soft_box("Plastic_Black", (x - 6, -67, 125), (x + 6, -63, 128), 1)          # lid grips
    m.cyl("Steel_Brushed", (-100, 64, 124), (100, 64, 124), 2.2, seg=12)                  # hinge bar
    for sx in (-1, 1):
        m.cyl("Steel_Brushed", (sx * 98, 0, 95), (sx * 108, 0, 95), 5, seg=16)             # lifting pins
        m.soft_box("Steel_Painted_Dark", (sx * 99 - 2, -40, 30), (sx * 99 + 2, 40, 42), 1)   # fork pockets
    for sx in (-1, 1):
        for sy in (-1, 1):
            x, y = sx * 82, sy * 40 + (4 if sy > 0 else 0)
            m.box("Steel_Painted_Dark", (x - 6, y - 6, 12), (x + 6, y + 6, 16))
            m.box("Steel_Painted_Dark", (x - 5, y - 1, 6), (x + 5, y + 1, 13))
            m.cyl("Rubber_Black", (x - 3, y, 6), (x + 3, y, 6), 6, seg=16)
    m.col_hull([(-100, -50, 0), (100, -50, 0), (100, 56, 0), (-100, 56, 0),
                (-102, -65, 130), (102, -65, 130), (102, 66, 130), (-102, 66, 130)],
               [(0, 1, 2, 3), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)])
    return m


def bin_wheelie():
    """Wheelie bin, 60 x 74 x 107 cm. Front at -Y, wheels and handle at the back."""
    m = Mesh("SM_Bin_Wheelie", 131)
    m.frustum("Plastic_Green", (-25, 25, -29, 27, 4), (-29, 29, -35, 31, 100))
    m.soft_box("Plastic_Green", (-30.5, -36.5, 96), (30.5, 32, 101), 1.5)                  # rim
    m.soft_box("Plastic_Green", (-31, -38, 101), (31, 33, 105), 2)                         # lid
    m.soft_box("Plastic_Green", (-14, -39.5, 99), (14, -36, 104), 1.5)                     # lid lip
    m.cyl("Plastic_Black", (-24, 37, 101), (24, 37, 101), 2.0, seg=12)                    # handle
    for sx in (-1, 1):
        m.box("Plastic_Green", (sx * 24 - 2, 30, 96), (sx * 24 + 2, 37, 102))
    m.box("Plastic_Green", (-27, 24, 4), (27, 32, 22))                                     # axle housing
    m.cyl("Steel_Brushed", (-33, 30, 11), (33, 30, 11), 1.2, seg=10)
    for sx in (-1, 1):
        m.cyl("Rubber_Black", (sx * 27, 30, 11), (sx * 33, 30, 11), 11, seg=20)
        m.cyl("Plastic_Grey", (sx * 33, 30, 11), (sx * 33.6, 30, 11), 6, seg=14)
    m.box("Plastic_Black", (-20, -30, 0), (20, -24, 4))                                    # front foot
    m.col_box((-31, -39, 0), (33, 38, 105))
    return m


def lamppost_street():
    """Street light, 600 cm, arm and lamp head pointing +X. Lamp glows (MI_Light_Lamp)."""
    m = Mesh("SM_Lamppost_Street", 132)
    d = "Steel_Painted_Dark"
    m.lathe(d, [(0, 0), (16, 0), (16, 4), (13, 6), (13, 60), (10, 66), (8, 70), (6.5, 560), (5.5, 600), (0, 600)],
            seg=24, smooth_deg=40)
    arc = [(5 + 60 * (1 - math.cos(math.radians(a))) * 0.9, 0, 560 + 45 * math.sin(math.radians(a)))
           for a in range(0, 91, 15)]
    arc += [(arc[-1][0] + 70, 0, arc[-1][2] - 2)]
    m.tube(d, arc, 3.5, seg=12)
    hx = arc[-1][0]
    m.soft_box(d, (hx - 15, -20, 595), (hx + 60, 20, 612), 5)                               # lamp head
    m.soft_box("Light_Lamp", (hx - 8, -15, 591), (hx + 52, 15, 597), 2)                     # glowing lens
    m.col_cyl(16, 0, 600)
    return m


def lamppost_park():
    """Old-style park lamp, 390 cm, lantern on top glows (MI_Light_Lamp)."""
    m = Mesh("SM_Lamppost_Park", 133)
    d = "Steel_Painted_Dark"
    m.lathe(d, [(0, 0), (22, 0), (22, 8), (17, 12), (15, 40), (10, 48), (9, 60), (7, 70), (5.5, 300), (8, 304),
                (9, 310), (11, 312), (0, 312)], seg=24, smooth_deg=40)
    m.lathe("Light_Lamp", [(0, 312), (10, 312), (16, 335), (18, 350), (0, 350)], seg=16, smooth_deg=20)
    m.lathe(d, [(0, 348), (21, 348), (21, 352), (14, 362), (4, 374), (3, 382), (4.5, 386), (0, 390)],
            seg=16, smooth_deg=30)
    for k in range(4):                                                          # lantern frame
        a = math.radians(45 + 90 * k)
        p0 = (11 * math.cos(a), 11 * math.sin(a), 312)
        p1 = (18.6 * math.cos(a), 18.6 * math.sin(a), 349)
        m.cyl(d, p0, (16.8 * math.cos(a), 16.8 * math.sin(a), 336), 0.9, seg=8)
        m.cyl(d, (16.8 * math.cos(a), 16.8 * math.sin(a), 336), p1, 0.9, seg=8)
    m.col_cyl(22, 0, 390)
    return m


# ---------------------------------------------------------------- environment: nature

def _trunk(m, bark, r0, r1, h, flare=1.6):
    m.lathe(bark, [(0, -5), (r0 * flare, -5), (r0 * flare, 0), (r0 * 1.15, 18), (r0, 40), (r1, h), (0, h)],
            seg=16, smooth_deg=50)


def _branch(m, bark, p0, p1, r):
    m.cyl(bark, p0, p1, r, seg=10)


def tree_oak():
    """Broadleaf tree, about 620 cm tall, 520 cm wide. Trunk-only collision."""
    m = Mesh("SM_Tree_Oak", 140)
    _trunk(m, "Bark_Brown", 24, 13, 380)
    for a, z, L in ((20, 240, 150), (150, 280, 140), (260, 300, 130), (330, 220, 120)):
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        _branch(m, "Bark_Brown", (0, 0, z), (ca * L, sa * L, z + L * 0.9), 8)
    m.blob("Leaves_Green", (0, 0, 430), (200, 200, 150), lump=0.10)
    for a, rr, z, R in ((20, 150, 410, 120), (100, 140, 450, 110), (180, 160, 400, 115), (260, 150, 440, 120),
                        (320, 130, 390, 105), (60, 70, 520, 115), (220, 80, 510, 110)):
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        m.blob("Leaves_Green", (ca * rr, sa * rr, z), (R, R, R * 0.85), lump=0.12)
    m.col_cyl(26, 0, 320, seg=10)
    return m


def tree_pine():
    """Conifer, about 760 cm tall, 360 cm wide: stacked cones. Trunk-only collision."""
    m = Mesh("SM_Tree_Pine", 141)
    _trunk(m, "Bark_Brown", 18, 6, 700, flare=1.4)
    tiers = [(120, 330, 180), (250, 440, 150), (370, 550, 118), (480, 650, 88), (580, 760, 58)]
    for z0, z1, R in tiers:
        prof = [(0, z0), (R * 0.55, z0 - 4), (R, z0 + 12), (R * 0.93, z0 + 22)]
        prof += [(R * (1 - t) * 0.93, z0 + 22 + (z1 - z0 - 22) * t) for t in (0.35, 0.7)] + [(0, z1)]
        m.lathe("Leaves_Dark", prof, seg=12, smooth_deg=70)
    m.col_cyl(20, 0, 300, seg=10)
    return m


def tree_birch():
    """Slim silver birch, about 700 cm tall, 320 cm wide. Trunk-only collision."""
    m = Mesh("SM_Tree_Birch", 142)
    _trunk(m, "Bark_Birch", 13, 6, 560, flare=1.3)
    _branch(m, "Bark_Birch", (0, 0, 330), (90, 30, 470), 5)
    _branch(m, "Bark_Birch", (0, 0, 380), (-80, -40, 520), 4.5)
    for c, R in (((0, 0, 600), (120, 120, 110)), ((95, 40, 500), (90, 90, 95)), ((-85, -45, 540), (85, 85, 95)),
                 ((20, -70, 450), (75, 75, 80)), ((-30, 70, 470), (70, 70, 80))):
        m.blob("Leaves_Light", c, R, lump=0.14)
    m.col_cyl(14, 0, 300, seg=10)
    return m


def bush_round():
    """Round shrub, about 160 x 140 x 105 cm."""
    m = Mesh("SM_Bush_Round", 143)
    m.blob("Leaves_Green", (0, 0, 50), (65, 60, 55), lump=0.12)
    for a, R in ((30, 42), (150, 45), (260, 40)):
        ca, sa = math.cos(math.radians(a)), math.sin(math.radians(a))
        m.blob("Leaves_Green", (ca * 45, sa * 40, 38), (R, R, R * 0.85), lump=0.14)
    m.col_box((-75, -65, 0), (75, 65, 100))
    return m


def bush_hedge():
    """Trimmed box hedge, 200 x 70 x 110 cm. Tile them end to end along X."""
    m = Mesh("SM_Bush_Hedge", 144)
    m.soft_box("Leaves_Dark", (-100, -35, 0), (100, 35, 110), 14, steps=4)
    m.col_box((-100, -35, 0), (100, 35, 110))
    return m


# ---------------------------------------------------------------- environment: fences
# Every section runs from X = 0 to X = 200 (pivot at the left end, on the ground) with a
# half post at each end, so sections snapped end to end on the grid make one full post.

def _half_posts(m, mat, w, h, cap=None):
    for x0, x1 in ((0, w / 2), (200 - w / 2, 200)):
        m.box(mat, (x0, -w / 2, 0), (x1, w / 2, h), grain=2)
        if cap:
            m.box(cap, (x0, -w / 2 - 1, h), (x1, w / 2 + 1, h + 3), grain=0)


def fence_picket():
    """White picket fence, 200 x 10 x 106 cm section."""
    m = Mesh("SM_Fence_Picket_200", 150)
    paint = "Paint_White"
    _half_posts(m, paint, 10, 100, cap=paint)
    for z in (25, 75):
        m.box(paint, (5, 1, z - 4), (195, 4.5, z + 4), grain=0)
    n = 15
    step = 190 / n
    for i in range(n):
        x0 = 5 + i * step + 1.8
        x1 = x0 + step - 3.6
        xc = (x0 + x1) / 2
        side_part(m, paint, [(x0, 6), (x1, 6), (x1, 92), (xc, 100), (x0, 92)], 2.0, y=-0.2, r=0.4)
    m.col_box((0, -5, 0), (200, 5, 103))
    return m


def fence_panel():
    """Closeboard wooden fence (privacy fence), 200 x 12 x 183 cm section."""
    m = Mesh("SM_Fence_Panel_200", 151)
    _half_posts(m, "Wood_Walnut", 10, 180, cap="Wood_Walnut")
    m.box("Wood_Walnut", (5, -1, 0), (195, 4, 15), grain=0)                    # gravel board
    for z in (35, 160):
        m.box("Wood_Pine", (5, 2, z - 5), (195, 6, z + 5), grain=0)              # rails behind
    n = 19
    for i in range(n):
        x0 = 5 + i * 190 / n
        y = -1.5 if i % 2 else -0.5
        m.box("Wood_Pine", (x0, y - 1.6, 15), (x0 + 190 / n + 1.2 * (i < n - 1), y, 178), grain=2)
    m.box("Wood_Walnut", (5, -4, 178), (195, 5, 181), grain=0)                   # capping rail
    m.col_box((0, -6, 0), (200, 6, 183))
    return m


def fence_railing():
    """Black metal railing with spear tops, 200 x 8 x 125 cm section."""
    m = Mesh("SM_Fence_Railing_200", 152)
    d = "Steel_Painted_Dark"
    _half_posts(m, d, 7, 118)
    for x in (0, 200):
        m.lathe(d, [(0, 118), (3.2, 118), (3.8, 121), (2.8, 124.5), (0, 125)], seg=14, centre=(x, 0, 0))
    for z in (12, 104):
        m.box(d, (3.5, -1.5, z - 2), (196.5, 1.5, z + 2), grain=0)
    for i in range(16):
        x = 3.5 + (i + 0.5) * 193 / 16
        m.cyl(d, (x, 0, 4), (x, 0, 114), 0.9, seg=8)
        m.lathe(d, [(0, 113), (1.8, 114), (0.4, 120), (0, 120.4)], seg=8, centre=(x, 0, 0))
    m.col_box((0, -4, 0), (200, 4, 125))
    return m


# ---------------------------------------------------------------- environment: benches and cones

def bench_park():
    """Park bench with a back, 180 x 66 x 86 cm. Front (where you sit) faces -Y."""
    m = Mesh("SM_Bench_Park", 153)
    iron, wood = "Steel_Painted_Dark", "Wood_Oak"
    frame = [(-27, 0), (-20, 0), (-16, 38), (15, 38), (19, 0), (26, 0), (23, 40), (34, 85), (29, 86),
             (19, 45), (-23, 45)]
    for x in (-78, 78):
        t = Mesh("tmp")
        side_part(t, iron, frame, 5, r=1.2)
        m.add_mesh(t, rot_z(90), (x, 0, 0))
    for i in range(4):                                                        # seat slats
        y0 = -26 + i * 11
        m.soft_box(wood, (-90, y0, 45), (90, y0 + 9.5, 48.5), 1.2)
    ang = math.degrees(math.atan2(11, 34))
    for i in range(3):                                                        # back slats
        t = Mesh("tmp")
        t.soft_box(wood, (-90, -1.6, -5), (90, 1.6, 5), 1.2)
        zc = 54 + i * 12
        yc = 21.5 + (zc - 48) * 11 / 34
        m.add_mesh(t, rot_x(-ang), (0, yc, zc))
    m.col_box((-90, -27, 0), (90, 22, 49))
    m.col_box((-90, 18, 44), (90, 36, 88))
    return m


def bench_simple():
    """Backless bench: wooden top on two concrete blocks, 160 x 42 x 46 cm."""
    m = Mesh("SM_Bench_Simple", 154)
    for x in (-58, 58):
        m.soft_box("Concrete", (x - 18, -18, 0), (x + 18, 18, 40), 2)
    m.soft_box("Wood_Oak", (-80, -21, 40), (80, 21, 46), 1.5)
    m.col_box((-80, -21, 0), (80, 21, 46))
    return m


def _cone(name, seed, H, bands):
    m = Mesh(name, seed)
    b = H * 0.27                                                              # base half width
    m.soft_box("Plastic_Orange", (-b, -b, 0), (b, b, 3.5), 1.2)
    r0, r1 = H * 0.2, H * 0.045
    rad = lambda z: r0 + (r1 - r0) * (z - 3.5) / (H - 3.5)
    m.lathe("Plastic_Orange", [(0, 3.5), (r0 + 1.0, 3.5), (r0, 4.5), (r1, H), (r1 * 0.7, H + 0.4), (0, H + 0.4)],
            seg=28, smooth_deg=30)
    for z0, z1 in bands:
        m.lathe("Reflective_White", [(rad(z0) + 0.15, z0), (rad(z1) + 0.15, z1)], seg=28)
    m.col_box((-b, -b, 0), (b, b, 3.5))
    m.col_cone(r0, r1, 3.5, H)
    return m


def cone_traffic():
    """Standard traffic cone, 71 cm tall, two reflective bands."""
    return _cone("SM_Cone_Traffic", 155, 71.0, ((40, 49), (54, 60)))


def cone_traffic_small():
    """Small traffic cone, 45 cm tall, one reflective band."""
    return _cone("SM_Cone_Traffic_Small", 156, 45.0, ((24, 31),))


# ---------------------------------------------------------------- environment: rocks, tumbleweed

def _rock(name, seed, size, squash):
    m = Mesh(name, seed)
    sx, sy, sz = size
    m.blob("Rock_Grey", (0, 0, sz * 0.35), (sx / 2, sy / 2, sz * squash), lump=0.2, nu=12, nv=8, freq=2.2,
           flat=True, z_floor=-sz * 0.08, side_poles=True)
    mn, mx = m.bounds()
    m.col_ellipsoid(((mn + mx) / 2)[:2].tolist() + [(mn[2] + mx[2]) / 2], ((mx - mn) / 2 * 0.92).tolist(),
                    seg=10, rings=6)
    return m


def rock_small():
    """Small rock, about 45 cm. Sits slightly sunk into the ground."""
    return _rock("SM_Rock_Small", 160, (45, 38, 30), 0.75)


def rock_medium():
    """Medium boulder, about 130 cm."""
    return _rock("SM_Rock_Medium", 161, (130, 105, 85), 0.7)


def rock_large():
    """Large boulder, about 320 cm: climbable cover."""
    return _rock("SM_Rock_Large", 162, (320, 250, 200), 0.62)


def tumbleweed():
    """Tumbleweed, about 75 cm across: a tangle of twigs round a ball. Pivot at the
    centre and round collision, so it rolls when Simulate Physics is on."""
    m = Mesh("SM_Tumbleweed", 163)
    rng = m.rng
    for k in range(70):
        ax = rng.normal(size=3)
        ax /= np.linalg.norm(ax)
        e1 = np.cross(ax, [0.3, 0.5, 0.8])
        e1 /= np.linalg.norm(e1)
        e2 = np.cross(ax, e1)
        R = rng.uniform(22, 37) if k > 12 else rng.uniform(10, 20)
        a0 = rng.uniform(0, 2 * math.pi)
        span = rng.uniform(1.6, 3.6)
        pts = []
        for t in np.linspace(0, span, 9):
            q = R * (math.cos(a0 + t) * e1 + math.sin(a0 + t) * e2) + rng.normal(size=3) * 1.2
            pts.append(q)
        for p0, p1 in zip(pts[:-1], pts[1:]):
            m.cyl("Tumbleweed", p0, p1, rng.uniform(0.3, 0.55), seg=5, caps=False)
    m.col_ellipsoid((0, 0, 0), (34, 34, 34), seg=10, rings=6)
    return m


# Folder under Meshes/ (mirrored into Content/StudentKit/Meshes in Unreal) -> asset builder
ASSETS = [
    ("Architecture/Doors", lambda: door_frame("SM_Door_Wood_Frame", "Wood_Walnut")),
    ("Architecture/Doors", door_wood),
    ("Architecture/Doors", door_window),
    ("Architecture/Doors", lambda: door_frame("SM_Door_Prison_Frame", "Steel_Painted_Dark")),
    ("Architecture/Doors", door_prison),
    ("Architecture/Stairs", lambda: stairs(3)),
    ("Architecture/Stairs", lambda: stairs(6)),
    ("Architecture/Stairs", lambda: stairs(9)),
    ("Furniture/Desks", desk_wood),
    ("Furniture/Desks", desk_steel),
    ("Furniture/Chairs", chair_wood),
    ("Furniture/Chairs", chair_steel),
    ("Furniture/Beds", bed_single),
    ("Furniture/Beds", bed_double),
    ("Furniture/Sofas", sofa_3seat),
    ("Furniture/Sofas", sofa_armchair),
    ("Furniture/Tables", table_dining),
    ("Furniture/Tables", table_coffee),
    ("Furniture/Tables", table_round),
    ("Furniture/Shelves", bookshelf_tall),
    ("Furniture/Shelves", bookshelf_low),
    ("Furniture/Shelves", bookshelf_empty),
    ("Furniture/Storage", locker_single),
    ("Furniture/Storage", locker_bank3),
    ("Furniture/Storage", locker_frame),
    ("Furniture/Storage", locker_door),
    ("Furniture/Storage", filing_cabinet_4),
    ("Furniture/Storage", filing_cabinet_2),
    ("Props/Keys", key_skeleton),
    ("Props/Keys", key_house),
    ("Props/Keys", key_car_fob),
    ("Props/Keys", key_card),
    ("Props/Coins", coin_gold),
    ("Props/Coins", coin_silver),
    ("Props/Coins", casino_chip),
    ("Props/Health", health_medkit),
    ("Props/Health", health_pouch),
    ("Props/Health", health_potion),
    ("Props/Ammo", ammo_can),
    ("Props/Ammo", ammo_box_open),
    ("Props/Ammo", ammo_crate),
    ("Props/Weapons", toy_pistol),
    ("Props/Weapons", toy_rifle),
    ("Props/Weapons", toy_shotgun),
    ("Props/Terminals", terminal_desktop),
    ("Props/Terminals", terminal_kiosk),
    ("Props/Buttons", button_bigred),
    ("Props/Buttons", button_bigred_base),
    ("Props/Buttons", button_bigred_cap),
    ("Props/Buttons", button_pedestal),
    ("Props/Signs", sign_exit_wall),
    ("Props/Signs", sign_exit_hanging),
    ("Props/Barrels", barrel_red),
    ("Props/Barrels", barrel_plastic),
    ("Props/Crates", crate_wood_50),
    ("Props/Crates", crate_wood_100),
    ("Props/Crates", crate_metal_100),
    ("Props/Explosives", dynamite_stick),
    ("Props/Explosives", dynamite_bundle),
    ("Props/Food", food_apple),
    ("Props/Food", food_burger),
    ("Props/Food", food_pizza),
    ("Props/Food", food_donut),
    ("Props/Drinks", drink_soda_can),
    ("Props/Drinks", drink_water_bottle),
    ("Props/Drinks", drink_coffee_mug),
    ("Props/Vehicles", car_sedan),
    ("Props/Vehicles", car_hatchback),
    ("Props/Vehicles", car_van),
    ("Environment/Street", dumpster),
    ("Environment/Street", bin_wheelie),
    ("Environment/Street", lamppost_street),
    ("Environment/Street", lamppost_park),
    ("Environment/Nature", tree_oak),
    ("Environment/Nature", tree_pine),
    ("Environment/Nature", tree_birch),
    ("Environment/Nature", bush_round),
    ("Environment/Nature", bush_hedge),
    ("Environment/Nature", rock_small),
    ("Environment/Nature", rock_medium),
    ("Environment/Nature", rock_large),
    ("Environment/Nature", tumbleweed),
    ("Environment/Fences", fence_picket),
    ("Environment/Fences", fence_panel),
    ("Environment/Fences", fence_railing),
    ("Environment/Street", bench_park),
    ("Environment/Street", bench_simple),
    ("Environment/Street", cone_traffic),
    ("Environment/Street", cone_traffic_small),
]

# extra preview tiles: (mesh name, slot overrides, label)
PREVIEW_VARIANTS = [
    ("SM_Coin_CasinoChip", {"CasinoChip_Red": v}, f"SM_Coin_CasinoChip + MI_{v}")
    for v in ("CasinoChip_Blue", "CasinoChip_Green", "CasinoChip_Black")
] + [
    ("SM_Weapon_ToyPistol", {"Toy_Body": "Toy_Body_Purple", "Toy_Accent": "Toy_Accent_Lime"},
     "ToyPistol: Body_Purple, Accent_Lime"),
    ("SM_Weapon_ToyRifle", {"Toy_Body": "Toy_Body_Green", "Toy_Accent": "Toy_Accent_Yellow"},
     "ToyRifle: Body_Green, Accent_Yellow"),
    ("SM_Weapon_ToyShotgun", {"Toy_Body": "Toy_Body_White"},
     "ToyShotgun: Body_White"),
] + [
    ("SM_Bed_Double", {"Fabric_Blue": "Fabric_Red"}, "Bed_Double: duvet MI_Fabric_Red"),
    ("SM_Sofa_3Seat", {"Fabric_Grey": "Fabric_Green"}, "Sofa_3Seat: MI_Fabric_Green"),
    ("SM_Sofa_Armchair", {"Fabric_Grey": "Fabric_Mustard"}, "Sofa_Armchair: MI_Fabric_Mustard"),
] + [
    ("SM_Terminal_Desktop", {"Screen_Terminal": "Screen_Terminal_Amber"}, "Terminal_Desktop: Screen_Terminal_Amber"),
    ("SM_Terminal_Kiosk", {"Screen_Terminal": "Screen_Terminal_Blue"}, "Terminal_Kiosk: Screen_Terminal_Blue"),
    ("SM_Button_BigRed", {"Button_Red": "Button_Red_Lit"}, "Button_BigRed: MI_Button_Red_Lit"),
    ("SM_Sign_Exit", {"Sign_Exit": "Sign_Exit_Red"}, "Sign_Exit: MI_Sign_Exit_Red (US style)"),
] + [
    ("SM_Locker_Bank3", {"Steel_Painted_Blue": "Steel_Painted_Red"}, "Locker_Bank3: Steel_Painted_Red"),
    ("SM_Barrel_Red", {"Steel_Painted_Red": "Steel_Painted_Yellow"}, "Barrel_Red: Steel_Painted_Yellow"),
    ("SM_Barrel_Red", {"Steel_Painted_Red": "Steel_Painted_Olive"}, "Barrel_Red: Steel_Painted_Olive"),
] + [
    ("SM_Car_Sedan", {"Car_Paint_Red": "Car_Paint_Yellow"}, "Car_Sedan: MI_Car_Paint_Yellow"),
    ("SM_Car_Hatchback", {"Car_Paint_Blue": "Car_Paint_Green"}, "Car_Hatchback: MI_Car_Paint_Green"),
    ("SM_Car_Van", {"Car_Paint_White": "Car_Paint_Silver"}, "Car_Van: MI_Car_Paint_Silver"),
    ("SM_Tree_Oak", {"Leaves_Green": "Leaves_Autumn"}, "Tree_Oak: MI_Leaves_Autumn"),
    ("SM_Rock_Medium", {"Rock_Grey": "Rock_Sand"}, "Rock_Medium: MI_Rock_Sand"),
    ("SM_Rock_Large", {"Rock_Grey": "Rock_Dark"}, "Rock_Large: MI_Rock_Dark"),
] + [
    ("SM_Drink_SodaCan", {"Drink_Can_Label": v}, f"SodaCan: MI_{v}")
    for v in ("Drink_Can_Label_Blue", "Drink_Can_Label_Green", "Drink_Can_Label_Orange")
]


# ------------------------------------------------------------------ preview renderer

def render(mesh, tex, size=420, ss=2, extra=(), override=None):
    """Small software rasteriser for thumbnails. `extra` = [(mesh, offset)] drawn too;
    `override` = {slot: material} to preview another material instance."""
    override = override or {}
    S = size * ss
    items = [(mesh, np.zeros(3))] + [(m, np.asarray(o, float)) for m, o in extra]
    tris = []
    for m, off in items:
        for mat, part in m.parts.items():
            P = np.asarray(part["P"]) + off
            tris.append((mat, P, np.asarray(part["N"]), np.asarray(part["UV"]),
                         np.asarray(part["I"]).reshape(-1, 3)))
    allP = np.concatenate([t[1] for t in tris])
    centre = (allP.min(0) + allP.max(0)) / 2
    cam = np.array([-0.55, -1.0, 0.5])
    cam /= np.linalg.norm(cam)
    right = np.cross(-cam, [0, 0, 1.0])
    right /= np.linalg.norm(right)
    up = np.cross(right, -cam)
    proj = lambda P: np.stack([(P - centre) @ right, (P - centre) @ up, (P - centre) @ cam], 1)
    q = proj(allP)
    scale = 0.86 * S / max(np.ptp(q[:, 0]), np.ptp(q[:, 1]))
    qc = (q[:, :2].max(0) + q[:, :2].min(0)) / 2

    yy = np.linspace(0, 1, S)[:, None, None]
    img = (np.array([0.93, 0.94, 0.95]) * (1 - yy) + np.array([0.80, 0.82, 0.85]) * yy) * np.ones((S, S, 3))
    zbuf = np.full((S, S), -1e9)
    L1 = np.array([-0.35, -0.6, 0.75]); L1 /= np.linalg.norm(L1)
    L2 = np.array([0.7, 0.3, 0.3]); L2 /= np.linalg.norm(L2)

    texc = {}
    for name, (bc, mask) in tex.items():
        texc[name] = (srgb_to_lin(bc), mask)

    glass_jobs = []
    for mat, P, Nn, UV, I in tris:
        info = MATERIALS[override.get(mat, mat)]
        q = proj(P)
        sx = (q[:, 0] - qc[0]) * scale + S / 2
        sy = S / 2 - (q[:, 1] - qc[1]) * scale
        sz = q[:, 2]
        if info.get("glass"):
            glass_jobs.append((sx, sy, sz, I, info))
            continue
        lin, mask = texc[info["tex"]]
        tint = np.asarray(info["tint"])
        for t in I:
            x, y, z = sx[t], sy[t], sz[t]
            x0, x1 = int(max(math.floor(x.min()), 0)), int(min(math.ceil(x.max()), S - 1))
            y0, y1 = int(max(math.floor(y.min()), 0)), int(min(math.ceil(y.max()), S - 1))
            if x0 > x1 or y0 > y1:
                continue
            den = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
            if abs(den) < 1e-9:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            w0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / den
            w1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / den
            w2 = 1 - w0 - w1
            inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
            if not inside.any():
                continue
            zz = w0 * z[0] + w1 * z[1] + w2 * z[2]
            zsub = zbuf[y0:y1 + 1, x0:x1 + 1]
            vis = inside & (zz > zsub)
            if not vis.any():
                continue
            n = w0[..., None] * Nn[t[0]] + w1[..., None] * Nn[t[1]] + w2[..., None] * Nn[t[2]]
            n /= np.linalg.norm(n, axis=-1, keepdims=True) + 1e-9
            uv = w0[..., None] * UV[t[0]] + w1[..., None] * UV[t[1]] + w2[..., None] * UV[t[2]]
            H, W = lin.shape[:2]
            tx = ((uv[..., 0] % 1) * W).astype(int) % W
            ty = ((uv[..., 1] % 1) * H).astype(int) % H
            col = lin[ty, tx]
            if mask is not None:
                k = mask[ty, tx][..., None]
                col = col * (k * tint + (1 - k))
            else:
                col = col * tint
            d1 = np.clip(n @ L1, 0, None)[..., None]
            d2 = np.clip(n @ L2, 0, None)[..., None]
            shade = 0.30 + 0.75 * d1 + 0.25 * d2
            if info.get("metal"):
                shade = shade * 0.8 + 0.25 * (np.clip(n @ cam, 0, 1)[..., None] ** 8)
            if info.get("glow"):
                shade = np.full_like(shade, 1.25)  # emissive: unlit, bright
            out = lin_to_srgb(col * shade * 1.6)
            region = img[y0:y1 + 1, x0:x1 + 1]
            region[vis] = out[vis]
            zsub[vis] = zz[vis]

    for sx, sy, sz, I, info in glass_jobs:
        gl = lin_to_srgb(np.asarray(info["color"]) * 0.8)
        alpha = max(0.35, info["opacity"] * 0.85)
        for t in I:
            x, y, z = sx[t], sy[t], sz[t]
            x0, x1 = int(max(math.floor(x.min()), 0)), int(min(math.ceil(x.max()), S - 1))
            y0, y1 = int(max(math.floor(y.min()), 0)), int(min(math.ceil(y.max()), S - 1))
            den = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
            if x0 > x1 or y0 > y1 or abs(den) < 1e-9:
                continue
            gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
            w0 = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / den
            w1 = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / den
            w2 = 1 - w0 - w1
            inside = (w0 >= 0) & (w1 >= 0) & (w2 >= 0)
            zz = w0 * z[0] + w1 * z[1] + w2 * z[2]
            region = img[y0:y1 + 1, x0:x1 + 1]
            vis = inside & (zz > zbuf[y0:y1 + 1, x0:x1 + 1])
            region[vis] = region[vis] * (1 - alpha) + gl * alpha

    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8))
    return im.resize((size, size), Image.LANCZOS)


def label_font(px):
    try:
        return ImageFont.load_default(size=px)
    except TypeError:
        return ImageFont.load_default()


def sheet_key(folder):
    """One contact sheet per top folder; Props gets one per kind (Props_Keys...)."""
    parts = folder.split("/")
    return "_".join(parts[:2]) if parts[0] in ("Props", "Environment") else parts[0]


def contact_sheet(shots, path, cols=4, cell=420):
    rows = math.ceil(len(shots) / cols)
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 34)), (245, 246, 248))
    d = ImageDraw.Draw(sheet)
    f = label_font(19)
    for i, (label, im) in enumerate(shots):
        x, y = (i % cols) * cell, (i // cols) * (cell + 34)
        sheet.paste(im, (x, y))
        d.text((x + 12, y + cell + 6), label, fill=(30, 32, 36), font=f)
    sheet.save(path)


def main():
    keep = {f.name: f.read_bytes() for f in PREVIEW_DIR.glob("_UE_*.png")}  # Unreal renders: not ours to delete
    for d in (MESH_DIR, PREVIEW_DIR):  # generated output: rebuilt from scratch
        if d.exists():
            shutil.rmtree(d)
    PREVIEW_DIR.mkdir(parents=True, exist_ok=True)
    for name, data in keep.items():
        (PREVIEW_DIR / name).write_bytes(data)
    if "--no-tex" in sys.argv:
        tex = textures.load_all(TEX_DIR)
    else:
        print("Textures:")
        tex = textures.build_all(TEX_DIR)

    print("Meshes:")
    meshes, folder_of = {}, {}
    for folder, make in ASSETS:
        m = make()
        for slot in m.parts:
            assert slot in MATERIALS, f"{m.name}: slot {slot} missing from materials.json"
        meshes[m.name] = m
        folder_of[m.name] = folder
        (MESH_DIR / folder).mkdir(parents=True, exist_ok=True)
        write_glb(m, MESH_DIR / folder / f"{m.name}.glb", tex)
        mn, mx = m.bounds()
        print(f"  {folder + '/' + m.name:42s} {m.tri_count():5d} tris  size {np.round(mx - mn, 2)} cm")

    print("Previews:")
    by_cat = {}
    for name, m in meshes.items():
        extra, label = (), name
        frame = {"SM_Door_Wood": "SM_Door_Wood_Frame", "SM_Door_Window": "SM_Door_Wood_Frame",
                 "SM_Door_Prison": "SM_Door_Prison_Frame"}.get(name)
        if frame:
            extra = [(meshes[frame], (0, 0, 0))]
            m = _offset_mesh(m, (-50, 0, 0))
            label = f"{name} (+frame)"
        im = render(m, tex, extra=extra)
        folder = folder_of[name]
        (PREVIEW_DIR / folder).mkdir(parents=True, exist_ok=True)
        im.save(PREVIEW_DIR / folder / f"{name}.png")
        by_cat.setdefault(sheet_key(folder), []).append((label, im))
    for name, override, label in PREVIEW_VARIANTS:
        im = render(meshes[name], tex, override=override)
        by_cat.setdefault(sheet_key(folder_of[name]), []).append((label, im))
    for cat, shots in by_cat.items():
        contact_sheet(shots, PREVIEW_DIR / f"_Sheet_{cat}.png")
        print(f"  {cat}: {len(shots)} tiles")
    material_sheet(tex)
    print("Done ->", ROOT)


def material_sheet(tex):
    """Every tiling Surfaces material on a 100 cm rounded cube (1 texture tile per face)."""
    raw = json.loads((ROOT / "materials.json").read_text())["materials"]
    shots = []
    for name, m in raw.items():
        if m.get("folder") != "Surfaces" or m.get("type") == "glass":
            continue
        cube = Mesh("swatch")
        cube.soft_box(name, (-50, -50, 0), (50, 50, 100), 6, steps=3)
        shots.append((f"MI_{name}", render(cube, tex, size=300)))
    contact_sheet(shots, PREVIEW_DIR / "_Sheet_Materials.png", cols=8, cell=300)
    print(f"  Materials: {len(shots)} swatches")


def _offset_mesh(m, off):
    c = Mesh(m.name)
    for mat, part in m.parts.items():
        c.parts[mat] = dict(part, P=[np.asarray(p) + off for p in part["P"]])
    return c


if __name__ == "__main__":
    main()
