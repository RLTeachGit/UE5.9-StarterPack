# UE 5.9 Starter Pack

**Author:** R Leinfellner

Game-ready meshes and materials for Unreal Engine 5 student projects. Everything is built to the Unreal grid (1 unit = 1 cm) and tested in **UE 5.9**.

- **89 meshes:**
  - doors, stairs and furniture
  - props: keys, coins, health, ammo, toy blasters, food and drink, terminals, buttons, exit signs, barrels, crates, cartoon dynamite and cars
  - environment: trees, bushes, hedges, rocks, a tumbleweed, fences, benches, traffic cones, lampposts, a dumpster and a wheelie bin
- **154 materials:**
  - tiling PBR surfaces
  - world-aligned (triplanar) versions for greyboxing
  - procedural HLSL shaders: grid, hologram and pulse glow

![Street props rendered in UE 5.9](StudentKit/Previews/_UE_Street.png)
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

## Licence

This pack by **R Leinfellner** is licensed under the **[Creative Commons Attribution 4.0 International licence (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)**. The full text is in `LICENSE`.

You may use, change and share it for anything, including commercial projects and coursework. The one condition is that you give credit, for example in your game's credits or README:

> UE 5.9 Starter Pack by R Leinfellner (https://github.com/RLTeachGit/UE5.9-StarterPack), licensed under CC BY 4.0.
