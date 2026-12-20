# Student Kit: game-ready meshes and materials for UE5

**Author:** R Leinfellner

This pack has 89 static meshes, 29 PBR texture sets and 154 ready-made materials, including world-aligned and HLSL procedural materials for general use. Every piece is built to the standard Unreal grid (1 unit = 1 cm). It is free to use and change under **CC BY 4.0**; just give credit (see [Licence](#licence)). Tested in **Unreal Engine 5.9**.

![Architecture](Previews/_Sheet_Architecture.png)
![Furniture](Previews/_Sheet_Furniture.png)
![Keys](Previews/_Sheet_Props_Keys.png)
![Coins](Previews/_Sheet_Props_Coins.png)
![Health](Previews/_Sheet_Props_Health.png)
![Ammo](Previews/_Sheet_Props_Ammo.png)
![Toy weapons](Previews/_Sheet_Props_Weapons.png)
![Food](Previews/_Sheet_Props_Food.png)
![Drinks](Previews/_Sheet_Props_Drinks.png)
![Terminals](Previews/_Sheet_Props_Terminals.png)
![Buttons](Previews/_Sheet_Props_Buttons.png)
![Signs](Previews/_Sheet_Props_Signs.png)
![Barrels](Previews/_Sheet_Props_Barrels.png)
![Crates](Previews/_Sheet_Props_Crates.png)
![Explosives](Previews/_Sheet_Props_Explosives.png)
![Vehicles](Previews/_Sheet_Props_Vehicles.png)
![Street](Previews/_Sheet_Environment_Street.png)
![Nature](Previews/_Sheet_Environment_Nature.png)
![Fences](Previews/_Sheet_Environment_Fences.png)
![The street props rendered in UE 5.9](Previews/_UE_Street.png)
![Rocks, tumbleweed and fences rendered in UE 5.9](Previews/_UE_Rocks.png)
![Material library](Previews/_Sheet_Materials.png)
![HLSL and world-aligned materials, rendered in UE 5.9](Previews/_UE_Materials.png)

## Importing into Unreal

There are two ways to get the kit into a project. Both give exactly the same assets.

### Option A: ready-made assets (UE 5.9 or newer)

1. Unzip `StudentKit_UE5.9_Content.zip` into your project's **`Content`** folder, so that you have `Content/StudentKit/`. Do this with the editor closed, or let it pick up the new files.
2. Open `Content/StudentKit/Maps/L_StudentKit_Showcase`. It contains every mesh in rows by folder, plus a labelled sphere for every material.

These are real `.uasset` files built by Unreal 5.9 itself, so no Python is needed. They won't open in older engine versions; use option B for those.

### Option B: import script (any UE 5 version)

1. In **Edit → Plugins**, check that **Python Editor Script Plugin** is enabled (it is on by default).
2. Open **Tools → Execute Python Script…** and pick `Unreal/import_student_kit.py`.
3. Everything appears under `Content/StudentKit`, using the same folders as this pack, with materials assigned and collision set up.

The script can be run again whenever the pack changes. It updates existing assets in place, so anything already placed in your levels keeps working.

To also build the showcase level, set `SPAWN_SHOWCASE = True` at the top of the script.

## Folder structure

```
StudentKit/
├── materials.json                 ← every material instance, one line each
├── Meshes/
│   ├── Architecture/Doors/        SM_Door_*        (frame + swinging leaf)
│   ├── Architecture/Stairs/       SM_Stairs_*
│   ├── Environment/Fences/        SM_Fence_*_200  (200 cm sections)
│   ├── Environment/Nature/        SM_Tree_*, SM_Bush_*, SM_Rock_*, SM_Tumbleweed
│   ├── Environment/Street/        SM_Dumpster, SM_Bin_*, SM_Lamppost_*, SM_Bench_*, SM_Cone_*
│   ├── Furniture/Beds/            SM_Bed_*
│   ├── Furniture/Chairs/          SM_Chair_*
│   ├── Furniture/Desks/           SM_Desk_*
│   ├── Furniture/Shelves/         SM_Bookshelf_*
│   ├── Furniture/Sofas/           SM_Sofa_*
│   ├── Furniture/Storage/         SM_Locker_*, SM_FilingCabinet_*
│   ├── Furniture/Tables/          SM_Table_*
│   ├── Props/Ammo/                SM_Ammo_*
│   ├── Props/Barrels/             SM_Barrel_*
│   ├── Props/Buttons/             SM_Button_*
│   ├── Props/Coins/               SM_Coin_*
│   ├── Props/Crates/              SM_Crate_*
│   ├── Props/Drinks/              SM_Drink_*
│   ├── Props/Explosives/          SM_Dynamite_*  (cartoon)
│   ├── Props/Food/                SM_Food_*
│   ├── Props/Health/              SM_Health_*
│   ├── Props/Keys/                SM_Key_*
│   ├── Props/Signs/               SM_Sign_*
│   ├── Props/Terminals/           SM_Terminal_*
│   ├── Props/Vehicles/            SM_Car_*  (static prop cars)
│   └── Props/Weapons/             SM_Weapon_Toy*  (toy blasters)
├── Textures/
│   ├── Environment/Nature/        bark, leaves and rock
│   ├── Surfaces/                  tiling materials (wood, steel, plastic, metal, fabric, cardboard, hazard stripes…)
│   ├── Props/Coins/               coin and chip face artwork
│   ├── Props/Drinks/              soda can label artwork
│   ├── Props/Keys/                keycard artwork
│   ├── Props/Signs/               exit sign face
│   └── Props/Terminals/           computer screen
├── Previews/                      a picture of every mesh, same folders
└── Unreal/
    ├── import_student_kit.py
    └── Shaders/*.hlsl             HLSL source for the procedural + world-aligned materials
```

In Unreal this becomes:

| Content/StudentKit/… | What's there |
|---|---|
| `Meshes/<same folders as above>` | the static meshes |
| `Textures/<same folders as above>` | the textures |
| `Materials/Surfaces`, `Materials/Props`, `Materials/Environment` and their subfolders | the `MI_` material instances you use and edit |
| `Materials/WorldAligned` | `MI_WA_*`: world-aligned versions of the main surfaces |
| `Materials/Procedural` | `MI_Proc_*`: HLSL materials with no textures (grid, hologram, pulse glow) |
| `Materials/Master` | the parent materials: `M_StudentKit_Master`, `_Glass`, `_WorldAligned` and the `M_Proc_*` HLSL masters |
| `Maps/L_StudentKit_Showcase` | every mesh and every material, laid out and labelled (option A, or `SPAWN_SHOWCASE = True`) |

## Naming rules

These names are how the import script connects everything, so stick to them.

| Prefix / suffix | Meaning | Example |
|---|---|---|
| `SM_` | static mesh | `SM_Key_Skeleton` |
| `M_` | master material | `M_StudentKit_Master` |
| `MI_` | material instance | `MI_CasinoChip_Blue` |
| `T_<Set>_BC` | base colour (sRGB). The alpha channel, if present, is the **tint mask** | `T_CasinoChip_BC` |
| `T_<Set>_N` | normal map, DirectX style (Unreal's convention) | `T_Coin_Gold_N` |
| `T_<Set>_ORM` | packed R = AO, G = roughness, B = metallic | `T_Metal_Worn_ORM` |

A mesh's **material slot names** must match an entry in `materials.json`. For example, a slot called `Metal_Brass` gets `MI_Metal_Brass`.

## What's in the pack

### Architecture and furniture

| Mesh | Size (cm) | Pivot | Collision |
|---|---|---|---|
| `SM_Door_Wood_Frame`, `SM_Door_Prison_Frame` | 124 × 23 × 232 (opening 100 × 220) | floor, centre of opening | 3 boxes (opening stays clear) |
| `SM_Door_Wood`, `SM_Door_Window`, `SM_Door_Prison` (leaves) | 99 × 5 × 218 | **hinge edge**, floor | box |
| `SM_Stairs_3`, `_6`, `_9` | 200 wide; rise 50, 100, 150; run 100, 200, 300 | floor, centre of the bottom step | smooth ramp |
| `SM_Desk_Wood`, `SM_Desk_Steel` | 120 × 60 × 75 | floor, centre | top + legs (you can walk under it) |
| `SM_Chair_Wood`, `SM_Chair_Steel` | 44 × 42 × 88 | floor, centre | box |
| `SM_Bed_Single` | 100 × 199 × 100 (90 × 190 mattress) | floor, centre | bed + headboard |
| `SM_Bed_Double` | 150 × 209 × 100 (140 × 200 mattress) | floor, centre | bed + headboard |
| `SM_Sofa_3Seat` | 230 × 90 × 84 (seat 46 high) | floor, centre | seat, back, 2 arms (you can sit on it) |
| `SM_Sofa_Armchair` | 106 × 90 × 84 | floor, centre | seat, back, 2 arms |
| `SM_Table_Dining` | 160 × 90 × 75 | floor, centre | top + legs (you can walk under it) |
| `SM_Table_Coffee` | 110 × 60 × 45 | floor, centre | box |
| `SM_Table_Round` | Ø 80 × 75 (cafe table) | floor, centre | box |
| `SM_Bookshelf_Tall`, `SM_Bookshelf_Empty` | 90 × 32 × 200 | floor, centre | box |
| `SM_Bookshelf_Low` | 90 × 32 × 90 | floor, centre | box |
| `SM_Locker_Single` | 38 × 48 × 180 | floor, centre | box |
| `SM_Locker_Bank3` | 114 × 48 × 180 | floor, centre | box |
| `SM_Locker_Frame` + `SM_Locker_Door` | 38 × 45 × 180 | frame: floor, centre; door: **hinge** | frame is hollow (sides, back, top, floor) |
| `SM_FilingCabinet_4Drawer` | 47 × 65 × 134 | floor, centre | box |
| `SM_FilingCabinet_2Drawer` | 47 × 65 × 71 | floor, centre | box |

**Facing:** the front of these meshes faces **+Y** in Unreal, and the stairs climb toward **−Y**. Each step is 16.7 cm high and 33.3 cm deep, so the 3, 6 and 9 step stairs end on the 50 cm grid.

**Beds and sofas:** the headboard and the sofa back are at the back, so like the chairs they face **+Y**. The soft parts use the `MI_Fabric_*` materials, which share one woven fabric texture:

- `MI_Fabric_Grey`: the sofa and armchair.
- `MI_Fabric_Blue`: the duvet.
- `MI_Fabric_White`: the sheets and pillows.
- `MI_Fabric_Green`, `_Red` and `_Mustard`: spare colours to swap in.

To recolour one sofa or bed, select it in the level and swap the slot in the Details panel. To restyle them all, change a material's **Tint**.

**Opening a locker:**

1. Place `SM_Locker_Frame`.
2. Attach `SM_Locker_Door` to it.
3. Set the door's Relative Location to **X = −18.3, Y = 22.5, Z = 9**.
4. Rotate the door in **Yaw** to open it, the same as a room door.

The locker paint is `MI_Steel_Painted_Blue`. Swap in `MI_Steel_Painted_Red`, `_Grey` or any other `MI_Steel_Painted_*` for a different colour.

**Hanging a door:**

1. Place the frame.
2. Drag the leaf onto the frame in the Outliner.
3. Set the leaf's Relative Location to **X = −50, Y = 0, Z = 0**.
4. To open the door, rotate the leaf in **Yaw**. A Timeline from 0 to 90° makes a good first Blueprint exercise.

### Props: keys, coins, health and ammo

| Mesh | Size (cm) | Materials |
|---|---|---|
| `SM_Key_Skeleton` | 8.0 × 2.4 | `MI_Metal_Brass` |
| `SM_Key_House` | 6.9 × 2.4 | `MI_Metal_Nickel` |
| `SM_Key_CarFob` | 13.3 × 3.0 | `MI_Plastic_Black`, `MI_Plastic_Grey`, `MI_Steel_Brushed` |
| `SM_Key_Card` | 8.56 × 5.4 (credit card) | `MI_Keycard_Face`, `MI_Plastic_White`, `MI_Plastic_Black` |
| `SM_Coin_Gold` | Ø 2.6 | `MI_Coin_Gold` |
| `SM_Coin_Silver` | Ø 2.4 | `MI_Coin_Silver` |
| `SM_Coin_CasinoChip` | Ø 3.9 | `MI_CasinoChip_Red` (also Blue, Green, Black) |
| `SM_Health_Medkit` | 32 × 21 × 16 (hard case) | `MI_Plastic_White`, `MI_Plastic_Grey`, `MI_Plastic_Red` |
| `SM_Health_FirstAidPouch` | 16 × 6 × 13.5 | `MI_Plastic_Red`, `MI_Plastic_White`, `MI_Plastic_Black` |
| `SM_Health_Potion` | Ø 10 × 15 (glass flask) | `MI_Glass`, `MI_Liquid_Health`, `MI_Wood_Oak` |
| `SM_Ammo_Can` | 30 × 12 × 21 (military can) | `MI_Steel_Painted_Olive`, `MI_Steel_Brushed`, `MI_Plastic_Black` |
| `SM_Ammo_BoxOpen` | 10 × 6.4 × 10 (open box of 15 rounds) | `MI_Cardboard`, `MI_Metal_Brass`, `MI_Metal_Copper` |
| `SM_Ammo_Crate` | 63 × 40 × 40 (wooden crate) | `MI_Wood_Pine`, `MI_Wood_Walnut`, `MI_Cardboard` |

All props are **real-world size** and have a simple box collision.

- **Keys and coins** lie flat with their **pivot at the centre**, so they spin on the spot. Scale them up ×5 to ×10 for a chunky game pickup.
- **Health and ammo pickups** stand upright with their **pivot at the bottom centre**, so they sit on the floor and spin about their middle when you rotate them in Yaw.

**Recolouring the pickups:**

- **Different potion colour:** duplicate `MI_Liquid_Health` and change its **Color**, for example blue for mana or green for poison.
- **Different medkit:** change `MI_Plastic_Red`, or duplicate it. This also recolours the pouch.
- **Different ammo can colour:** change `MI_Steel_Painted_Olive`'s **Tint**, for example to desert tan.

The potion's glass and liquid are see-through, so the import script switches Nanite off on that mesh automatically.

### Props: toy weapons

These are deliberately **toy blasters**: chunky rounded plastic in bright colours with an orange safety tip, so they can't be mistaken for real weapons.

| Mesh | Length (cm) |
|---|---|
| `SM_Weapon_ToyPistol` | 28 |
| `SM_Weapon_ToyRifle` | 90 (with scope and magazine) |
| `SM_Weapon_ToyShotgun` | 81 (pump action with side shells) |

- **Facing and pivot:** the barrel points **+X**, which is Unreal's forward. The pivot is **where the hand holds the grip**, so the blaster lines up when attached to a character's hand socket (for example `hand_r`).
- **Collision:** a simple box.
- **Material slots:** all three blasters share the same three slots, `Toy_Body`, `Toy_Accent` and `Toy_Grip`.

**To recolour them:**

- **Every blaster at once:** edit `MI_Toy_Body`, `MI_Toy_Accent` and `MI_Toy_Grip` in `Materials/Props/Toy`.
- **One blaster on its own:** select it in the level and, in the Details panel, swap its material slots for the ready-made variants: `MI_Toy_Body_Green`, `_Purple`, `_White`, `MI_Toy_Accent_Yellow` and `_Lime`. You can also duplicate any of them and change the **Tint**.

### Props: food and drink

| Mesh | Size (cm) | Materials |
|---|---|---|
| `SM_Food_Apple` | Ø 8 × 9 | `MI_Food_Apple`, `_Stem`, `_Leaf` |
| `SM_Food_Burger` | Ø 12 × 9 | `MI_Food_Bun`, `_Patty`, `_Cheese`, `_Tomato`, `_Lettuce`, `_Sesame` |
| `SM_Food_PizzaSlice` | 15 × 11.5 × 1.7 | `MI_Food_Crust`, `_Cheese`, `_Pepperoni` |
| `SM_Food_Donut` | Ø 9 × 3 | `MI_Food_Dough`, `_Icing`, `_Sprinkle` |
| `SM_Drink_SodaCan` | Ø 6.6 × 12 (330 ml can) | `MI_Drink_Can_Label` (also Blue, Green, Orange), `MI_Metal_Silver` |
| `SM_Drink_WaterBottle` | Ø 6.5 × 22 | `MI_Glass`, `MI_Liquid_Water`, `MI_Plastic_Blue` |
| `SM_Drink_CoffeeMug` | 11.5 × 8.4 × 9 | `MI_Ceramic_White`, `MI_Food_Coffee` |

Like the health and ammo pickups, these are real-world size with the **pivot at the bottom centre**. Each has a simple box collision. For a game pickup, scale them up ×3 to ×5.

- **Recolouring food:** every food part uses one shared organic texture, tinted by its own `MI_Food_*` instance. Change the **Tint** to make a green apple, chocolate icing or a veggie patty.
- **Soda can:** the can colour is the label's **Tint**. Swap in `MI_Drink_Can_Label_Blue`, `_Green` or `_Orange`, or make your own. To change the lettering, paint over `T_SodaCan_BC`: the label wraps once around the can.
- **Water bottle:** it's see-through, so the import script switches Nanite off on it automatically, as it does for the potion.

### Props: terminals, buttons and signs

| Mesh | Size (cm) | Pivot | Notes |
|---|---|---|---|
| `SM_Terminal_Desktop` | 80 × 56 × 50 | bottom centre | monitor, keyboard, mouse and tower; place it on a desk at Z = 75 |
| `SM_Terminal_Kiosk` | 65 × 57 × 143 | floor, centre | standing console with a keycard reader |
| `SM_Button_BigRed` | 22 × 22 × 12 | bottom centre | all-in-one button for a desk or table |
| `SM_Button_BigRed_Base` + `SM_Button_BigRed_Cap` | | bottom centre | the same button in two parts, so you can animate a press |
| `SM_Button_Pedestal` | 44 × 44 × 100 | floor, centre | stand; put a button on top at Z = 100 |
| `SM_Sign_Exit` | 40 × 6 × 22 | **centre of the back** | wall-mounted: snap it to a wall |
| `SM_Sign_Exit_Hanging` | 40 × 6 × 50 | **top** (ceiling) | double-sided, hangs on two rods |

- **Screens and signs glow.** `MI_Screen_Terminal` and `MI_Sign_Exit` have a **Glow** value above 0. Turn it up for a brighter glow, or set it to 0 to switch them off.
- **Screen colour:** the screen's **Tint** sets the text colour. Ready-made variants are `MI_Screen_Terminal_Amber` and `_Blue`.
- **Your own screen:** paint over `Textures/Props/Terminals/T_Screen_Terminal_BC.png` (1024 × 640, fills the whole screen).
  - **Alpha channel:** white areas take the tint; black areas keep their painted colour.
- **Exit sign colour:** the **Tint** sets the background, which is green by default. `MI_Sign_Exit_Red` gives a US-style red sign.
- **Pressing the button:** place `SM_Button_BigRed_Cap` on `SM_Button_BigRed_Base` at Z = 7 (relative to the base). To press it, move the cap down 2 to 3 cm in a Timeline. `MI_Button_Red_Lit` is a glowing version for an "armed" state.
- **Books:** each colour is its own `MI_Book_*` instance, all on the shared fabric texture. Change those to recolour every book at once.

### Props: barrels, crates and dynamite

| Mesh | Size (cm) | Collision | Notes |
|---|---|---|---|
| `SM_Barrel_Red` | Ø 59 × 88 | cylinder | steel drum with a hazard band |
| `SM_Barrel_Plastic` | Ø 58 × 92 | cylinder | blue plastic drum |
| `SM_Crate_Wood_50`, `SM_Crate_Wood_100` | 50 and 100 cubes | box | stack exactly on the 50 cm grid |
| `SM_Crate_Metal_100` | 100 cube | box | sci-fi cargo crate with yellow corners |
| `SM_Dynamite_Stick` | 5.6 × 18 + fuse | box | chunky **cartoon** stick with a lit fuse |
| `SM_Dynamite_Bundle` | 13 × 12 × 18 + fuse | box | three taped sticks |

- **Pivots:** everything here has its pivot at the bottom centre, so crates stack by adding 50 or 100 to Z.
- **Barrels:** the barrel collision is a cylinder rather than a box. Tick **Simulate Physics** and knock one over and it rolls.
  - **Recolouring:** the red barrel uses `MI_Steel_Painted_Red`. Swap in `_Yellow`, `_Blue` or `_Olive`.
- **Dynamite:** the spark on the fuse uses `MI_Dynamite_Spark`, which glows. Set its **Glow** to 0 for an unlit fuse. It's deliberately a chunky cartoon prop, like the toy blasters.

### Props: vehicles

| Mesh | Size (cm) | Collision | Default paint |
|---|---|---|---|
| `SM_Car_Sedan` | 446 × 200 × 145 | body + cabin | `MI_Car_Paint_Red` |
| `SM_Car_Hatchback` | 396 × 192 × 147 | body + cabin | `MI_Car_Paint_Blue` |
| `SM_Car_Van` | 496 × 216 × 214 | box | `MI_Car_Paint_White` |

- **Static props:** these are scenery, not driveable vehicles. The wheels are part of the mesh.
- **Facing:** the nose points along **+X**, Unreal's forward direction. The pivot is on the ground at the centre.
- **Paint:** swap the paint slot to any `MI_Car_Paint_*`: Red, Blue, White, Yellow, Green, Black or Silver.
- **Lights:** headlights (`MI_Light_Head`) and tail lights (`MI_Light_Tail`) glow. Set their **Glow** to 0 for a parked car.
- **Windows:** opaque dark glass (`MI_Car_Window`), so Nanite stays on and they look the same from every angle.

### Environment: street

| Mesh | Size (cm) | Collision | Notes |
|---|---|---|---|
| `SM_Dumpster` | 216 × 133 × 129 | sloped box | two lids, fork pockets, casters; `MI_Steel_Painted_Green` |
| `SM_Bin_Wheelie` | 67 × 81 × 105 | box | handle and wheels at the back; `MI_Plastic_Green` |
| `SM_Lamppost_Street` | 600 tall, arm 200 | pole | arm points **+X**: rotate it to hang over the road |
| `SM_Lamppost_Park` | 390 tall | pole | old-style lantern |
| `SM_Bench_Park` | 180 × 61 × 86 | seat + back | wooden slats on iron ends; you sit facing **-Y** |
| `SM_Bench_Simple` | 160 × 42 × 46 | box | backless: wooden top on two concrete blocks |
| `SM_Cone_Traffic` | 38 × 38 × 71 | base + cone | two reflective bands |
| `SM_Cone_Traffic_Small` | 24 × 24 × 45 | base + cone | one reflective band |

- **Lamps:** both lamps use `MI_Light_Lamp`, which glows warm white. Set **Glow** to 0 for daytime.
- **Cones:** the white bands (`MI_Reflective_White`) glow faintly, like reflective tape. Turn on **Simulate Physics** and they can be knocked over.
- **Lighting a street:** the glow only makes the lamp look lit. To light the ground too, add a **Spot Light** (street) or **Point Light** (park) just under the lamp.

### Environment: nature

| Mesh | Size (cm) | Collision | Notes |
|---|---|---|---|
| `SM_Tree_Oak` | 540 × 514 × 625 | trunk only | broadleaf tree with a lumpy canopy |
| `SM_Tree_Pine` | 360 × 360 × 765 | trunk only | stacked-cone conifer |
| `SM_Tree_Birch` | 372 × 300 × 704 | trunk only | slim white trunk |
| `SM_Bush_Round` | 170 × 146 × 116 | box | round shrub |
| `SM_Bush_Hedge` | 200 × 70 × 110 | box | trimmed hedge; place them every 200 cm along X for a long hedge |
| `SM_Rock_Small` | about 49 × 42 × 39 | rounded | faceted low-poly stone |
| `SM_Rock_Medium` | about 125 × 109 × 105 | rounded | boulder |
| `SM_Rock_Large` | about 346 × 263 × 218 | rounded | big enough to use as cover |
| `SM_Tumbleweed` | about 72 across | sphere | pivot at the **centre**; rolls with physics |

- **Collision:** trees only block at the trunk, so players can walk under the branches. Bushes and hedges are solid.
- **Seasons:** swap the leaves to `MI_Leaves_Autumn` for orange trees. `MI_Leaves_Green`, `_Dark` and `_Light` are the summer shades.
- **Rocks:**
  - The bottoms sit slightly below the pivot, so the rocks look settled into the ground.
  - Rotate and scale them freely; the texture is projected per facet, so it never stretches.
  - Colours: `MI_Rock_Grey`, `MI_Rock_Sand` (desert) or `MI_Rock_Dark`.
- **Tumbleweed:**
  - Tick **Simulate Physics** and push it with a force, or let wind blow it.
  - Set the pivot's Z to about 36 cm so it rests on the ground.
- **Bark:** comes in `MI_Bark_Brown` and `MI_Bark_Birch`.
- **Forests:** these are solid stylised meshes, not foliage cards, so they're cheap to draw. For a whole forest, paint them with Unreal's **Foliage** tool (Shift+3). Turn on **Random Yaw** and a scale range of 0.8–1.2 so the trees don't all look identical.

### Environment: fences

| Mesh | Size (cm) | Collision | Notes |
|---|---|---|---|
| `SM_Fence_Picket_200` | 200 × 12 × 103 | box | white picket fence (`MI_Paint_White`) |
| `SM_Fence_Panel_200` | 200 × 12 × 183 | box | tall closeboard privacy fence |
| `SM_Fence_Railing_200` | 200 × 8 × 125 | box | black metal railing with spear tops |

- **Pivot:** every section runs from **X = 0 to X = 200**, with its pivot at the left end on the ground.
- **Long fences:** with grid snap on, place sections 200 cm apart along X.
- **Posts:** each end has a half post. Where two sections meet they make one full post, and a corner works by rotating the next section 90° on the same point.
- **Recolouring:** to paint the picket fence, swap `MI_Paint_White` for any `MI_Steel_Painted_*`.

## Changing colours and the look

Every material is an instance of one master material. Open any `MI_` asset and adjust these parameters:

- **Tint:** the colour.
  - On the casino chip, the tint only colours the chip body; the white inserts and the label stay white.
  - On the keycard, it colours only the header band.
- **UV_Scale:** texture density.
- **Roughness_Mult:** makes a surface shinier or more matte.
- **Glow:** makes the material emit light. It is 0 (off) on most materials; screens use 4 and exit signs 6.
- For glass: **Color**, **Opacity** and **Roughness**.

**To make a new casino chip colour:**

1. Right-click `MI_CasinoChip_Red`, choose **Duplicate**, and rename the copy (for example `MI_CasinoChip_Purple`).
2. Change its **Tint**.
3. Drag it onto a chip in your level.

The same works for anything else, such as a red chair (duplicate `MI_Steel_Painted_Blue`) or a bronze coin (duplicate `MI_Coin_Gold`).

**Custom keycard art:** the front of `SM_Key_Card` is UV-mapped across the whole of `Textures/Props/Keys/T_Keycard_BC.png` (1024 × 512).

1. Paint over that file.
2. Re-run the import script, or right-click the texture in Unreal and choose **Reimport**.
3. The header band is coloured by the tint wherever the alpha channel is white. Give your image a fully opaque alpha if you don't want any tinting.

## General-use material library

All of these live under `Content/StudentKit/Materials/` and can be dropped onto any mesh. Browse them all in the showcase level.

### Surfaces (`Materials/Surfaces`)

Tiling PBR materials. One texture tile is 100 cm, matching the grid.

- **Building:**
  - `MI_Brick_Red`, `_Brown`, `_White`
  - `MI_Plaster_White`, `_Cream`, `_Blue`, `_Green`
  - `MI_Concrete`
- **Floors:**
  - `MI_Tiles_White`, `_Blue`, `_Black`
  - `MI_Wood_Floor_Oak`, `_Dark`
  - `MI_Carpet_Grey`, `_Red`, `_Blue`
- **Outdoor:** `MI_Asphalt`, `MI_Grass`.
- **Industrial:** `MI_Metal_Tread`, `MI_Hazard_Stripes` and the `MI_Steel_*` family.
- **Plus:** the wood, plastic, fabric and metal materials the props use.

For a new colour, duplicate the closest one and change its **Tint**. On bricks and tiles the tint colours only the bricks or tiles; the mortar and grout stay grey.

### World-aligned (`Materials/WorldAligned`, `MI_WA_*`)

These place the texture by **world position** instead of the mesh's UVs. That makes them ideal for greyboxing.

- Scale a cube to 800 × 20 × 300 for a wall and the bricks stay brick-sized.
- Walls that meet line up.
- Floors, walls and ceilings all work automatically.

Available: `MI_WA_Brick_Red`, `_Brick_White`, `_Concrete`, `_Tiles_White`, `_Wood_Floor_Oak`, `_Plaster_White`, `_Plaster_Blue`, `_Metal_Tread`, `_Asphalt`, `_Grass`, `_Carpet_Grey`, `_Prototype_Grid` and `_Steel_Painted_Grey`.

| Parameter | What it does |
|---|---|
| `UV_Scale` | 2 = texture twice as dense |
| `Blend_Sharpness` | how sharply the texture switches between faces on round or angled surfaces (higher = sharper) |
| `Tint`, `Roughness_Mult`, `Glow` | the same as the normal materials |

**Caveat:** the texture is fixed in the world, so it slides across a mesh that moves. Use the normal `MI_` versions on moving objects.

### Procedural HLSL (`Materials/Procedural`, `MI_Proc_*`)

These are written in HLSL, Unreal's shader language, and use **no textures at all**.

| Material | What it is | Main parameters |
|---|---|---|
| `MI_Proc_Grid`, `_Dark`, `_Orange` | level-blockout grid: thin lines every 10 cm, thick every 100 cm, in world space | `Color`, `LineColor`, `MinorSize`, `MajorSize`, `LineWidth` |
| `MI_Proc_Hologram_Blue`, `_Green`, `_Red` | see-through sci-fi hologram: glowing edges, scrolling scanlines, flicker | `Color`, `Intensity`, `ScanSpacing`, `ScanSpeed`, `FresnelPower` |
| `MI_Proc_Pulse_Gold`, `_Green`, `_Red` | solid colour that pulses with light, for pickups and objectives | `Color`, `Intensity`, `Speed` (pulses per second), `MinGlow` |

**Hologram and Nanite:** the hologram is see-through, and Nanite can't draw see-through materials. If you put it on a kit mesh, open the mesh and untick **Nanite**. Engine shapes such as the Sphere work as they are.

### Reading and writing the shaders

The shader code lives in `Unreal/Shaders/`:

| File | Material it builds |
|---|---|
| `GreyboxGrid.hlsl` | `M_Proc_GreyboxGrid` |
| `Hologram.hlsl` | `M_Proc_Hologram` |
| `PulseGlow.hlsl` | `M_Proc_PulseGlow` |
| `WorldAligned.hlsl` | `M_StudentKit_WorldAligned`, the triplanar projection behind every `MI_WA_*` |

The import script builds each file into a master material in `Materials/Master`. Inside, the shader is a single **Custom** node.

Each file has two parts:

1. **A header** inside `/* STUDENTKIT { ... } */`, which lists:
   - `params`: values students can tweak in a material instance.
   - `inputs`: world position, normal, camera vector, time or UV.
   - `outputs`: base colour, emissive, roughness, opacity and so on.
   - `blend` and `shading`: opaque or translucent, lit or unlit.
2. **The HLSL body:**
   - Every input and param is a variable with the same name.
   - Extra outputs are set by assigning to their names, for example `Roughness = 0.5;`.
   - `return` gives the first output.

To experiment:

1. Edit a `.hlsl` file, or copy one to make a new shader.
2. Re-run the import script.
3. Add material instances that use it in `materials.json`:

```json
"Proc_Pulse_Blue": {"folder": "Procedural", "type": "hlsl", "shader": "PulseGlow", "params": {"Color": [0.1, 0.3, 1.0], "Speed": 0.5}}
```

You can also open a master material in Unreal and double-click the Custom node to edit the code live. Copy your changes back into the `.hlsl` file, or the next import will overwrite them.

## Adding to the pack

You never need to edit the import script. It scans the folders.

- **New mesh:** export a `.glb` (or have the generator make one) into any folder under `Meshes/`, named `SM_<Thing>_<Variant>.glb`.
  - Its material slot names must exist in `materials.json`.
  - **Collision:** add hand-made shapes as meshes named `UCX_<MeshName>_00`, `_01` and so on (each must be convex). Without them, the mesh gets a simple box.
- **New texture set:** put `T_<Set>_BC.png`, `T_<Set>_N.png` and `T_<Set>_ORM.png` in any folder under `Textures/`. If you leave out `_N` or `_ORM`, flat defaults are used.
- **New material:** add a line to `materials.json`:

  ```json
  "Plastic_Red": {"folder": "Surfaces", "textures": "Plastic", "tint": [0.6, 0.02, 0.02]}
  ```

  Optional keys:
  - `"roughness"`: a multiplier.
  - `"uv_scale"`: texture density.
  - `"glow"`: emissive strength, for example `4`.
  - For glass: `"type": "glass"` with `"color"`, `"opacity"` and `"roughness"`.
  - For world-aligned: `"type": "world"`, same keys as normal, plus an optional `"blend_sharpness"`.
  - For HLSL: `"type": "hlsl"` with `"shader"` (the `.hlsl` file name) and `"params"`.

Then re-run the import script. New folders appear in Unreal automatically.

### Regenerating with the built-in generator

The meshes and textures in this pack are produced by `../tools/` (needs Python 3 with numpy and Pillow):

```bash
python3 tools/build_kit.py
```

To add a generated mesh:

1. Write a small builder function in `tools/build_kit.py` from boxes, cylinders, extruded outlines, rings and discs.
2. Add one line to the `ASSETS` list, naming the folder it belongs in.

Previews and contact sheets are rebuilt automatically.

## Licence

This pack by **R Leinfellner** is licensed under the **[Creative Commons Attribution 4.0 International licence (CC BY 4.0)](https://creativecommons.org/licenses/by/4.0/)**. The full text is in `LICENSE.txt`.

You may use, change and share it for anything, including commercial projects and coursework. The one condition is that you give credit, for example in your game's credits or README:

> UE 5.9 Starter Pack by R Leinfellner (https://github.com/RLTeachGit/UE5.9-StarterPack), licensed under CC BY 4.0.
