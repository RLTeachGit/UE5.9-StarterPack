"""Student Kit importer for Unreal Engine 5 (tested on UE 5.9).

Imports everything in the kit, keeping its folder structure:

    StudentKit/Meshes/<any/sub/folders>/SM_*.glb  ->  /Game/StudentKit/Meshes/<same folders>
    StudentKit/Textures/<any/sub/folders>/T_*.png ->  /Game/StudentKit/Textures/<same folders>
    StudentKit/materials.json                     ->  /Game/StudentKit/Materials/<folder>/MI_*
    StudentKit/Unreal/Shaders/*.hlsl              ->  /Game/StudentKit/Materials/Master/M_* (HLSL)

then assigns each mesh's material slots to the matching MI_ by name.
Nothing here lists individual assets: drop new files in and run it again.
Safe to re-run: existing assets are updated in place, so levels keep working.

HOW TO RUN (UE 5.x editor):
  1. Edit > Plugins: make sure "Python Editor Script Plugin" is enabled.
  2. Tools > Execute Python Script...  and pick this file.
     (or type in the Output Log console, "Cmd" mode:  py "<full path to this file>")
"""
import json
import os

import unreal

# Folder that contains materials.json, Meshes/ and Textures/. Normally found
# automatically; set it by hand if Unreal can't work out where this script lives.
KIT_ROOT = ""

DEST = "/Game/StudentKit"
SPAWN_SHOWCASE = False  # True = also build Maps/L_StudentKit_Showcase (every mesh + every material)

eal = unreal.EditorAssetLibrary
mel = unreal.MaterialEditingLibrary
tools = unreal.AssetToolsHelpers.get_asset_tools()


def log(msg):
    unreal.log(f"[StudentKit] {msg}")


def warn(msg):
    unreal.log_warning(f"[StudentKit] {msg}")


def kit_root():
    if KIT_ROOT:
        return KIT_ROOT
    try:
        return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    except NameError:
        raise RuntimeError("Set KIT_ROOT at the top of import_student_kit.py to the StudentKit folder.")


def load(path):
    return eal.load_asset(path) if eal.does_asset_exist(path) else None


def ue_path(*parts):
    return "/".join(p.strip("/") for p in parts if p and p.strip("/"))


def scan(root, sub, ext):
    """{relative folder ('' or 'Props/Keys'): [file paths]} for files with `ext`."""
    out = {}
    base = os.path.join(root, sub)
    for dirpath, _, files in os.walk(base):
        rel = os.path.relpath(dirpath, base).replace(os.sep, "/")
        rel = "" if rel == "." else rel
        for f in sorted(files):
            if f.lower().endswith(ext) and not f.startswith("."):
                out.setdefault(rel, []).append(os.path.join(dirpath, f))
    return out


def import_files(files, dest, options=None):
    tasks = []
    for f in files:
        t = unreal.AssetImportTask()
        t.set_editor_property("filename", f)
        t.set_editor_property("destination_path", dest)
        t.set_editor_property("automated", True)
        t.set_editor_property("replace_existing", True)
        t.set_editor_property("save", True)
        if options is not None:
            t.set_editor_property("options", options)
        tasks.append(t)
    tools.import_asset_tasks(tasks)
    return tasks


# ---------------------------------------------------------------- textures

def import_textures(root):
    """Returns {texture set name: Unreal folder}, e.g. {'Coin_Gold': '/Game/StudentKit/Textures/Props/Coins'}."""
    sets = {}
    count = 0
    for rel, files in scan(root, "Textures", ".png").items():
        dest = "/" + ue_path(DEST, "Textures", rel)
        import_files(files, dest)
        count += len(files)
        for f in files:
            stem = os.path.splitext(os.path.basename(f))[0]
            tex = load(f"{dest}/{stem}")
            if not tex:
                warn(f"texture {stem} did not import")
                continue
            if stem.endswith("_N"):
                tex.set_editor_property("srgb", False)
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_NORMALMAP)
                tex.set_editor_property("flip_green_channel", False)  # already DirectX style
                eal.save_loaded_asset(tex)
            elif stem.endswith("_ORM"):
                tex.set_editor_property("srgb", False)
                tex.set_editor_property("compression_settings", unreal.TextureCompressionSettings.TC_MASKS)
                eal.save_loaded_asset(tex)
            elif stem.startswith("T_") and stem.endswith("_BC"):
                sets[stem[2:-3]] = dest
    log(f"textures imported ({count} files, {len(sets)} sets)")
    return sets


def tex_of(sets, name, suffix):
    folder = sets.get(name)
    return load(f"{folder}/T_{name}_{suffix}") if folder else None


# ---------------------------------------------------------------- materials

def get_or_create(name, folder, cls, factory):
    a = load(f"{folder}/{name}")
    return a if a else tools.create_asset(name, folder, cls, factory)


def expr(mat, cls, x, y, **props):
    e = mel.create_material_expression(mat, cls, x, y)
    for k, v in props.items():
        e.set_editor_property(k, v)
    return e


def build_master(sets):
    """M_StudentKit_Master: BaseColor x Tint (where BC alpha says so), ORM, Normal, UV scale, Glow."""
    folder = f"{DEST}/Materials/Master"
    mat = get_or_create("M_StudentKit_Master", folder, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)

    uv = expr(mat, unreal.MaterialExpressionTextureCoordinate, -1400, 0)
    uv_scale = expr(mat, unreal.MaterialExpressionScalarParameter, -1400, 120,
                    parameter_name="UV_Scale", default_value=1.0)
    uv_mul = expr(mat, unreal.MaterialExpressionMultiply, -1200, 40)
    mel.connect_material_expressions(uv, "", uv_mul, "A")
    mel.connect_material_expressions(uv_scale, "", uv_mul, "B")

    bc = expr(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, -300,
              parameter_name="BaseColor_Tex", texture=tex_of(sets, "Prototype_Grid", "BC"),
              sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_COLOR)
    orm = expr(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, 50,
               parameter_name="ORM_Tex", texture=tex_of(sets, "Prototype_Grid", "ORM"),
               sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_MASKS)
    nrm = expr(mat, unreal.MaterialExpressionTextureSampleParameter2D, -900, 400,
               parameter_name="Normal_Tex", texture=tex_of(sets, "Prototype_Grid", "N"),
               sampler_type=unreal.MaterialSamplerType.SAMPLERTYPE_NORMAL)
    for s in (bc, orm, nrm):
        mel.connect_material_expressions(uv_mul, "", s, "UVs")

    tint = expr(mat, unreal.MaterialExpressionVectorParameter, -900, -520,
                parameter_name="Tint", default_value=unreal.LinearColor(1, 1, 1, 1))
    tinted = expr(mat, unreal.MaterialExpressionMultiply, -550, -420)
    mel.connect_material_expressions(bc, "RGB", tinted, "A")
    mel.connect_material_expressions(tint, "", tinted, "B")
    # BC alpha = where the tint applies (e.g. chip colour yes, white inserts no)
    lerp = expr(mat, unreal.MaterialExpressionLinearInterpolate, -300, -320)
    mel.connect_material_expressions(bc, "RGB", lerp, "A")
    mel.connect_material_expressions(tinted, "", lerp, "B")
    mel.connect_material_expressions(bc, "A", lerp, "Alpha")
    mel.connect_material_property(lerp, "", unreal.MaterialProperty.MP_BASE_COLOR)

    rough_mul = expr(mat, unreal.MaterialExpressionScalarParameter, -600, 230,
                     parameter_name="Roughness_Mult", default_value=1.0)
    rough = expr(mat, unreal.MaterialExpressionMultiply, -300, 120)
    mel.connect_material_expressions(orm, "G", rough, "A")
    mel.connect_material_expressions(rough_mul, "", rough, "B")
    mel.connect_material_property(rough, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.connect_material_property(orm, "R", unreal.MaterialProperty.MP_AMBIENT_OCCLUSION)
    mel.connect_material_property(orm, "B", unreal.MaterialProperty.MP_METALLIC)
    mel.connect_material_property(nrm, "RGB", unreal.MaterialProperty.MP_NORMAL)

    # Glow: emissive = final colour x Glow (0 = off; screens and signs use ~5-20)
    glow = expr(mat, unreal.MaterialExpressionScalarParameter, -300, -560,
                parameter_name="Glow", default_value=0.0)
    emis = expr(mat, unreal.MaterialExpressionMultiply, -100, -460)
    mel.connect_material_expressions(lerp, "", emis, "A")
    mel.connect_material_expressions(glow, "", emis, "B")
    mel.connect_material_property(emis, "", unreal.MaterialProperty.MP_EMISSIVE_COLOR)

    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    return mat


def build_glass_master():
    folder = f"{DEST}/Materials/Master"
    mat = get_or_create("M_StudentKit_Glass", folder, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    mat.set_editor_property("blend_mode", unreal.BlendMode.BLEND_TRANSLUCENT)
    mat.set_editor_property("translucency_lighting_mode", unreal.TranslucencyLightingMode.TLM_SURFACE)
    col = expr(mat, unreal.MaterialExpressionVectorParameter, -500, -100,
               parameter_name="Color", default_value=unreal.LinearColor(0.85, 0.93, 0.97, 1))
    op = expr(mat, unreal.MaterialExpressionScalarParameter, -500, 100,
              parameter_name="Opacity", default_value=0.2)
    rg = expr(mat, unreal.MaterialExpressionScalarParameter, -500, 200,
              parameter_name="Roughness", default_value=0.05)
    mel.connect_material_property(col, "", unreal.MaterialProperty.MP_BASE_COLOR)
    mel.connect_material_property(op, "", unreal.MaterialProperty.MP_OPACITY)
    mel.connect_material_property(rg, "", unreal.MaterialProperty.MP_ROUGHNESS)
    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    return mat


# ---------------------------------------------------------------- HLSL materials
# Every Unreal/Shaders/*.hlsl file becomes a master material built round one
# Custom (HLSL) node. The /* STUDENTKIT {json} */ header at the top of the file
# says which parameters, inputs, textures and outputs to wire up.

HLSL_INPUTS = {
    "WorldPos": unreal.MaterialExpressionWorldPosition,
    "Normal": unreal.MaterialExpressionVertexNormalWS,
    "CameraVector": unreal.MaterialExpressionCameraVectorWS,
    "Time": unreal.MaterialExpressionTime,
    "UV": unreal.MaterialExpressionTextureCoordinate,
}
HLSL_TYPES = {"float": "CMOT_FLOAT1", "float2": "CMOT_FLOAT2", "float3": "CMOT_FLOAT3", "float4": "CMOT_FLOAT4"}
HLSL_PROPS = {
    "BaseColor": "MP_BASE_COLOR", "Emissive": "MP_EMISSIVE_COLOR", "Roughness": "MP_ROUGHNESS",
    "Metallic": "MP_METALLIC", "Specular": "MP_SPECULAR", "AO": "MP_AMBIENT_OCCLUSION",
    "Normal": "MP_NORMAL", "Opacity": "MP_OPACITY",
}
SAMPLERS = {"color": "SAMPLERTYPE_COLOR", "masks": "SAMPLERTYPE_MASKS", "normal": "SAMPLERTYPE_NORMAL"}


def read_shader(path):
    """Returns (header dict, HLSL body) for one .hlsl file."""
    text = open(path).read()
    start, end = text.index("/* STUDENTKIT"), text.index("*/")
    header = json.loads(text[start + len("/* STUDENTKIT"):end])
    return header, text[end + 2:].strip() + "\n"


def build_hlsl_master(path, sets):
    h, code = read_shader(path)
    folder = f"{DEST}/Materials/Master"
    mat = get_or_create(h["material"], folder, unreal.Material, unreal.MaterialFactoryNew())
    mel.delete_all_material_expressions(mat)
    blend = {"opaque": "BLEND_OPAQUE", "translucent": "BLEND_TRANSLUCENT", "additive": "BLEND_ADDITIVE",
             "masked": "BLEND_MASKED"}[h.get("blend", "opaque")]
    mat.set_editor_property("blend_mode", getattr(unreal.BlendMode, blend))
    if h.get("shading") == "unlit":
        mat.set_editor_property("shading_model", unreal.MaterialShadingModel.MSM_UNLIT)
    if h.get("blend") in ("translucent", "additive") and h.get("shading") != "unlit":
        mat.set_editor_property("translucency_lighting_mode", unreal.TranslucencyLightingMode.TLM_SURFACE)
    mat.set_editor_property("two_sided", bool(h.get("two_sided")))
    mat.set_editor_property("tangent_space_normal", not h.get("world_normal"))

    outs = list(h["outputs"].items())
    custom = expr(mat, unreal.MaterialExpressionCustom, -300, 0)
    custom.set_editor_property("code", code)
    custom.set_editor_property("description", os.path.basename(path))
    custom.set_editor_property("output_type", getattr(unreal.CustomMaterialOutputType, HLSL_TYPES[outs[0][1]]))
    extra = []
    for name, typ in outs[1:]:
        o = unreal.CustomOutput()
        o.set_editor_property("output_name", name)
        o.set_editor_property("output_type", getattr(unreal.CustomMaterialOutputType, HLSL_TYPES[typ]))
        extra.append(o)
    custom.set_editor_property("additional_outputs", extra)

    sources = []  # (custom input name, expression)
    y = -600
    for name, (param, sampler) in h.get("textures", {}).items():
        default = tex_of(sets, "Prototype_Grid", {"color": "BC", "masks": "ORM", "normal": "N"}[sampler])
        e = expr(mat, unreal.MaterialExpressionTextureObjectParameter, -900, y, parameter_name=param,
                 texture=default, sampler_type=getattr(unreal.MaterialSamplerType, SAMPLERS[sampler]))
        sources.append((name, e))
        y += 160
    for name, kind in h.get("inputs", {}).items():
        sources.append((name, expr(mat, HLSL_INPUTS[kind], -900, y)))
        y += 120
    for name, default in h.get("params", {}).items():
        if isinstance(default, list):
            e = expr(mat, unreal.MaterialExpressionVectorParameter, -900, y, parameter_name=name,
                     default_value=unreal.LinearColor(*(list(default) + [1.0])[:4]))
        else:
            e = expr(mat, unreal.MaterialExpressionScalarParameter, -900, y, parameter_name=name,
                     default_value=float(default))
        sources.append((name, e))
        y += 120
    inputs = []
    for name, _ in sources:
        ci = unreal.CustomInput()
        ci.set_editor_property("input_name", name)
        inputs.append(ci)
    custom.set_editor_property("inputs", inputs)
    for name, e in sources:
        mel.connect_material_expressions(e, "", custom, name)
    for i, (name, _) in enumerate(outs):
        mel.connect_material_property(custom, "" if i == 0 else name,
                                      getattr(unreal.MaterialProperty, HLSL_PROPS[name]))
    mel.recompile_material(mat)
    eal.save_loaded_asset(mat)
    return h["material"], mat


def build_hlsl_masters(root, sets):
    """{shader file stem: master material} for Unreal/Shaders/*.hlsl."""
    out = {}
    shader_dir = os.path.join(root, "Unreal", "Shaders")
    for f in sorted(os.listdir(shader_dir)) if os.path.isdir(shader_dir) else []:
        if f.endswith(".hlsl"):
            try:
                _, mat = build_hlsl_master(os.path.join(shader_dir, f), sets)
                out[f[:-5]] = mat
            except Exception as e:  # noqa: BLE001
                warn(f"shader {f}: {e}")
    log(f"HLSL materials built ({len(out)})")
    return out


def build_instances(manifest, sets, master, glass_master, shaders):
    """One MI_<name> per entry in materials.json. Returns ({name: MI}, {glass names})."""
    out, glass = {}, set()
    for name, m in manifest.items():
        if name.startswith("_"):
            continue
        folder = "/" + ue_path(DEST, "Materials", m.get("folder", ""))
        mi = get_or_create(f"MI_{name}", folder, unreal.MaterialInstanceConstant,
                           unreal.MaterialInstanceConstantFactoryNew())
        if m.get("type") == "glass":
            mel.set_material_instance_parent(mi, glass_master)
            mel.set_material_instance_vector_parameter_value(mi, "Color", unreal.LinearColor(*m["color"], 1.0))
            mel.set_material_instance_scalar_parameter_value(mi, "Opacity", m.get("opacity", 0.2))
            mel.set_material_instance_scalar_parameter_value(mi, "Roughness", m.get("roughness", 0.05))
            glass.add(name)
        elif m.get("type") == "hlsl":
            parent = shaders.get(m.get("shader"))
            if not parent:
                warn(f"MI_{name}: shader '{m.get('shader')}.hlsl' not found in Unreal/Shaders")
                continue
            mel.set_material_instance_parent(mi, parent)
            for k, v in m.get("params", {}).items():
                if isinstance(v, list):
                    mel.set_material_instance_vector_parameter_value(mi, k, unreal.LinearColor(*(list(v) + [1.0])[:4]))
                else:
                    mel.set_material_instance_scalar_parameter_value(mi, k, float(v))
        else:
            world = m.get("type") == "world"
            mel.set_material_instance_parent(mi, shaders.get("WorldAligned", master) if world else master)
            ts = m.get("textures")
            if ts not in sets:
                warn(f"MI_{name}: texture set '{ts}' not found in Textures/ (needs T_{ts}_BC.png)")
            for param, suf in (("BaseColor_Tex", "BC"), ("ORM_Tex", "ORM"), ("Normal_Tex", "N")):
                t = tex_of(sets, ts, suf)
                if t:  # a missing _N / _ORM keeps the master's flat default
                    mel.set_material_instance_texture_parameter_value(mi, param, t)
            if world and "blend_sharpness" in m:
                mel.set_material_instance_scalar_parameter_value(mi, "Blend_Sharpness", m["blend_sharpness"])
            mel.set_material_instance_vector_parameter_value(
                mi, "Tint", unreal.LinearColor(*m.get("tint", [1, 1, 1]), 1.0))
            mel.set_material_instance_scalar_parameter_value(mi, "Roughness_Mult", m.get("roughness", 1.0))
            mel.set_material_instance_scalar_parameter_value(mi, "UV_Scale", m.get("uv_scale", 1.0))
            mel.set_material_instance_scalar_parameter_value(mi, "Glow", m.get("glow", 0.0))
        mel.update_material_instance(mi)
        eal.save_loaded_asset(mi)
        out[name] = mi
    log(f"materials built ({len(out)} instances)")
    return out, glass


# ---------------------------------------------------------------- meshes

def mesh_import_options():
    """Interchange settings for the .glb files: assets go straight into the
    mirrored folder (no per-file subfolders), no placeholder materials (ours are
    assigned after), UCX_ shapes become collision, otherwise a simple box."""
    try:
        p = unreal.InterchangeGenericAssetsPipeline()
        p.set_editor_property("scene_name_sub_folder", False)
        p.set_editor_property("asset_type_sub_folders", False)
        p.get_editor_property("material_pipeline").set_editor_property("import_materials", False)
        mp = p.get_editor_property("mesh_pipeline")
        mp.set_editor_property("collision", True)
        mp.set_editor_property("import_collision_according_to_mesh_name", True)
        mp.set_editor_property("fallback_collision_type", unreal.InterchangeMeshCollision.BOX)
        stack = unreal.InterchangePipelineStackOverride()
        stack.add_pipeline(p)
        return stack
    except Exception as e:  # noqa: BLE001 (older engine: fall back to project defaults)
        warn(f"using default import settings ({e})")
        return None


def find_mesh(dest, stem, task):
    direct = load(f"{dest}/{stem}")
    if isinstance(direct, unreal.StaticMesh):
        return direct
    for p in list(task.get_editor_property("imported_object_paths") or []):
        a = eal.load_asset(p)
        if isinstance(a, unreal.StaticMesh):
            return a
    return None


def match_material(slot_name, instances):
    s = str(slot_name).lower()
    for key in instances:  # exact match first
        if key.lower() == s:
            return instances[key]
    best = None
    for key in instances:
        if key.lower() in s and (best is None or len(key) > len(best)):
            best = key
    return instances.get(best)


def import_meshes(root, instances, glass):
    options = mesh_import_options()
    meshes = {}
    total = 0
    for rel, files in scan(root, "Meshes", ".glb").items():
        dest = "/" + ue_path(DEST, "Meshes", rel)
        tasks = import_files(files, dest, options)
        for f, task in zip(files, tasks):
            total += 1
            stem = os.path.splitext(os.path.basename(f))[0]
            sm = find_mesh(dest, stem, task)
            if not sm:
                warn(f"{rel}/{stem}: not found after import")
                continue
            has_glass = False
            for i, slot in enumerate(sm.get_editor_property("static_materials")):
                slot_name = slot.get_editor_property("material_slot_name")
                mi = match_material(slot_name, instances)
                if mi:
                    sm.set_material(i, mi)
                    has_glass = has_glass or any(mi.get_name() == f"MI_{g}" for g in glass)
                else:
                    warn(f"{stem}: no material for slot '{slot_name}' (add it to materials.json)")
            if has_glass:  # Nanite can't draw translucent glass
                try:
                    ns = sm.get_editor_property("nanite_settings")
                    if ns.get_editor_property("enabled"):
                        ns.set_editor_property("enabled", False)
                        sm.set_editor_property("nanite_settings", ns)
                except Exception as e:  # noqa: BLE001
                    warn(f"{stem}: turn off Nanite by hand for the glass ({e})")
            eal.save_loaded_asset(sm)
            meshes[f"{rel}/{stem}"] = sm
    log(f"meshes imported ({len(meshes)}/{total})")
    return meshes


def remove_placeholder_materials():
    """Older engines (or default import settings) create a plain material per
    slot; ours replace them. Delete any such placeholders nobody references."""
    removed = 0
    for p in eal.list_assets(f"{DEST}/Meshes", recursive=True, include_folder=False):
        a = eal.load_asset(p)
        if isinstance(a, (unreal.Material, unreal.MaterialInstance)):
            pkg = p.split(".")[0]
            if not eal.find_package_referencers_for_asset(pkg, False) and eal.delete_asset(pkg):
                removed += 1
    if removed:
        log(f"removed {removed} unused placeholder materials")


def spawn_showcase(meshes, instances):
    """Builds and saves /Game/StudentKit/Maps/L_StudentKit_Showcase: lighting, a
    grid floor, one row of meshes per folder and a labelled sphere per material."""
    les = unreal.get_editor_subsystem(unreal.LevelEditorSubsystem)
    actors = unreal.get_editor_subsystem(unreal.EditorActorSubsystem)
    path = f"{DEST}/Maps/L_StudentKit_Showcase"
    if eal.does_asset_exist(path):
        eal.delete_asset(path)
    if not les.new_level(path):
        warn("could not create the showcase level")
        return

    def put(cls, loc, rot=(0, 0, 0)):
        return actors.spawn_actor_from_class(cls, unreal.Vector(*loc), unreal.Rotator(*rot))

    def label(text, loc, size=40.0, centre=False):
        t = put(unreal.TextRenderActor, loc, (0, 0, -90))  # faces -Y, towards the camera/player start
        tc = t.text_render
        tc.set_text(text)
        tc.set_editor_property("world_size", size)
        tc.set_editor_property("horizontal_alignment", unreal.HorizTextAligment.EHTA_CENTER if centre
                               else unreal.HorizTextAligment.EHTA_LEFT)
        tc.set_editor_property("text_render_color", unreal.Color(30, 30, 30, 255))
        return t

    sun = put(unreal.DirectionalLight, (0, 0, 2000), (0, -45, 40))
    sun.light_component.set_editor_property("atmosphere_sun_light", True)
    sun.light_component.set_editor_property("intensity", 8.0)
    put(unreal.SkyAtmosphere, (0, 0, 0))
    sky = put(unreal.SkyLight, (0, 0, 500))
    sky.light_component.set_editor_property("mobility", unreal.ComponentMobility.MOVABLE)
    sky.light_component.set_editor_property("real_time_capture", True)
    put(unreal.ExponentialHeightFog, (0, 0, 0))
    put(unreal.PlayerStart, (-600, -600, 100), (0, 0, 45))

    # meshes: one row per folder
    by_folder = {}
    for key, sm in meshes.items():
        by_folder.setdefault(key.rsplit("/", 1)[0], []).append(sm)
    y, max_x = 0.0, 0.0
    for folder, items in sorted(by_folder.items()):
        label(folder, (-250, y, 5))
        x = 0.0
        names = {sm.get_name(): sm for sm in items}
        for sm in items:
            name = sm.get_name()
            if name + "_Frame" in names:
                continue  # placed with its frame
            actors.spawn_actor_from_object(sm, unreal.Vector(x, y, 0))
            leaf = names.get(name[:-len("_Frame")]) if name.endswith("_Frame") else None
            if leaf:
                actors.spawn_actor_from_object(leaf, unreal.Vector(x - 50, y, 0))
            ext = sm.get_bounding_box().max - sm.get_bounding_box().min
            x += max(ext.x, 20) + 100
        max_x = max(max_x, x)
        y += 500

    # materials: a labelled sphere for every MI_, grouped by folder
    sphere = eal.load_asset("/Engine/BasicShapes/Sphere")
    y += 300
    by_mat_folder = {}
    for name, mi in instances.items():
        folder = str(mi.get_path_name()).split("/Materials/")[-1].rsplit("/", 1)[0]
        by_mat_folder.setdefault(folder, []).append((name, mi))
    for folder, items in sorted(by_mat_folder.items()):
        label(f"Materials/{folder}", (-250, y, 5))
        for i, (name, mi) in enumerate(sorted(items)):
            col, row = i % 12, i // 12
            loc = ((11 - col) * 200.0, y + row * 260.0, 60.0)  # +X is screen-left from the front
            a = actors.spawn_actor_from_object(sphere, unreal.Vector(*loc))
            a.set_actor_scale3d(unreal.Vector(1.2, 1.2, 1.2))
            a.static_mesh_component.set_material(0, mi)
            label(f"MI_{name}", (loc[0], loc[1] - 90, 2), 14.0, centre=True)
        y += 260.0 * (len(items) // 12 + 1) + 200
        max_x = max(max_x, 12 * 200.0)

    floor = actors.spawn_actor_from_object(eal.load_asset("/Engine/BasicShapes/Plane"),
                                           unreal.Vector(max_x / 2 - 300, y / 2 - 300, 0))
    floor.set_actor_scale3d(unreal.Vector((max_x + 1200) / 100, (y + 1200) / 100, 1))
    grid = instances.get("Proc_Grid") or instances.get("Prototype_Grid")
    if grid:
        floor.static_mesh_component.set_material(0, grid)
    les.save_current_level()
    log(f"showcase level saved: {path}")


def main():
    root = kit_root()
    log(f"kit folder: {root}")
    with open(os.path.join(root, "materials.json")) as f:
        manifest = json.load(f)["materials"]
    with unreal.ScopedSlowTask(5, "Importing Student Kit") as task:
        task.make_dialog(True)
        task.enter_progress_frame(1, "Textures")
        sets = import_textures(root)
        task.enter_progress_frame(1, "Materials")
        shaders = build_hlsl_masters(root, sets)
        instances, glass = build_instances(manifest, sets, build_master(sets), build_glass_master(), shaders)
        task.enter_progress_frame(1, "Meshes")
        meshes = import_meshes(root, instances, glass)
        task.enter_progress_frame(1, "Tidy up")
        remove_placeholder_materials()
        task.enter_progress_frame(1, "Save")
        eal.save_directory(DEST, only_if_is_dirty=True, recursive=True)
    if SPAWN_SHOWCASE:
        spawn_showcase(meshes, instances)
    log("done. Assets are in Content/StudentKit")


main()
