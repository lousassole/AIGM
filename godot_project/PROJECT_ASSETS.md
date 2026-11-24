# Project Asset Manifest & Organization Standard

## 1. Core Philosophy: Composite Assembly
All entities are constructed as "Paper Dolls." Assets are not single images but component parts layered by Z-index. This allows for dynamic gear swaps and directional orientation without asset duplication.

## 2. Directory Structure
```text
res://assets/
├── entities/
│   ├── hero/
│   │   └── parts/
│   │       └── [direction]/    # {N, S, E, W}
│   └── enemies/
│       └── [enemy_id]/
│           └── parts/
│               └── [direction]/ # {N, S, E, W}
├── equipment/
│   └── weapons/
│       └── [weapon_id]/
│           └── parts/
│               └── [direction]/ # {N, S, E, W}
├── environment/
│   ├── sectors/
│   │   └── [sector_id]/
│   │       ├── tiles/
│   │       └── props/
│   └── global/
├── ui/
│   ├── atlas/
│   └── themes/
└── audio/
    ├── sfx/
    └── music/
```

## 3. Naming Convention
Strict format: `[entity/item]_[slot]_[part]_[direction].[ext]`

- **Examples**:
    - `goblin_arm_L_N.png` (Entity: Goblin, Slot: Arm, Part: Left, Direction: North)
    - `sword_blade_long_N.png` (Item: Sword, Slot: Blade, Part: Long, Direction: North)
    - `sword_guard_basket_N.png` (Item: Sword, Slot: Guard, Part: Basket, Direction: North)

## 4. Z-Layering Order (Back to Front)
1. **Layer 0 (Back)**: Capes, back-slots, background auras.
2. **Layer 1 (Body)**: Base skin, torso, core physique.
3. **Layer 2 (Clothing)**: Chest armor, leggings, tunics.
4. **Layer 3 (Equipment)**: Arms, hands, weapons, shields.
5. **Layer 4 (Front)**: Overlays, facial expressions, held items in front of body.

## 5. Technical Specifications
- **Resolution**: All in-game assets are 32x32 pixels. (Menu paperdolls use higher resolution variants).
- **Rendering**: Planar 3D (2D components mapped to 3D planes for depth and parallax).
- **Orientation**: 4-way (N, S, E, W) standard; 8-way expanded.
- **Grid**: All component parts must be centered on the same pivot point relative to the entity root to ensure perfect alignment during assembly.
- **Format**: Transparent PNGs.
