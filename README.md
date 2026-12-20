# UE 5.9 Starter Pack

Game-ready meshes and materials for Unreal Engine 5 student projects. Everything is built to the Unreal grid (1 unit = 1 cm) and tested in **UE 5.9**.

- **66 meshes:**
  - doors, stairs and furniture
  - props: keys, coins, health, ammo, toy blasters, food and drink, terminals, buttons, exit signs, barrels, crates and cartoon dynamite
- **127 materials:**
  - tiling PBR surfaces
  - world-aligned (triplanar) versions for greyboxing
  - procedural HLSL shaders: grid, hologram and pulse glow

![HLSL and world-aligned materials, rendered in UE 5.9](StudentKit/Previews/_UE_Materials.png)

## Getting it into Unreal

**Option A: drop-in assets (UE 5.9 or newer).** Download `StudentKit_UE5.9_Content.zip` from the [latest release](../../releases/latest) and unzip it into your project's `Content` folder. Then open `Content/StudentKit/Maps/L_StudentKit_Showcase`.

**Option B: import script (any UE 5).** Clone this repo, or download `StudentKit.zip` from the release. In Unreal, run `StudentKit/Unreal/import_student_kit.py` with **Tools → Execute Python Script…**.

The full guide covers naming rules, recolouring, Nanite and writing your own shaders: **[StudentKit/README.md](StudentKit/README.md)**

## Repository layout

| Folder | Contents |
|---|---|
| `StudentKit/` | the pack: meshes (`.glb`), textures, `materials.json`, the import script, HLSL shaders and previews |
| `tools/` | the Python generators that build the meshes and textures (`python3 tools/build_kit.py`; needs numpy and Pillow) |
