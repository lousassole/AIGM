# Visual Style Guide: Project Symmetry

## 1. General Aesthetic
- **Style**: High-fidelity Pixel Art (32x32 base).
- **Perspective**: Orthographic / Planar 3D.
- **Shading**: Cel-shaded / Limited Palette (2-3 tones per color).
- **Line Work**: 1px dark borders for silhouettes to ensure readability against world backgrounds.

## 2. Color Palette Standards
All assets must adhere to the following material palettes to ensure consistency across components:
- **Metals**: 
    - `Iron`: [Dark Grey -> Silver]
    - `Steel`: [Cool Grey -> Bright Silver]
    - `Gold`: [Deep Ochre -> Bright Gold]
- **Organics**:
    - `Leather`: [Saddle Brown -> Tan]
    - `Cloth`: [Muted Tones]
- **Rarity Glows (Symmetry Tiers)**:
    - `Common`: Neutral/None
    - `Magic`: Soft Blue
    - `Rare`: Vibrant Yellow
    - `Unique`: Deep Orange/Gold
    - `Set`: Ethereal Purple/Cyan

## 3. Component Layout (The Compass)
Assets are authored in 32x32 frames. 
- **N (North)**: Back view.
- **S (South)**: Front view.
- **E (East)**: Right profile.
- **W (West)**: Left profile.

## 4. ComfyUI Prompting Requirements
To maintain consistency, all prompts must include:
- **Keywords**: `pixel art`, `32x32`, `flat lighting`, `white background`, `orthographic`.
- **Negative Prompts**: `gradients`, `blur`, `3d render`, `photorealistic`, `shadows`, `perspective`.
- **Constraint**: All component parts (e.g., `L_arm`) must be centered on the 32x32 canvas to ensure perfect alignment when assembled in-engine.

## 5. Technical Specs & Rendering
- **Resolution**: 32x32 pixels for all in-game assets. (Menu paperdolls use higher resolution variants).
- **Rendering**: Planar 3D (2D components mapped to 3D planes for depth and parallax).
- **Logic**: Entities use Z-axis offsets to prevent Z-fighting and create a layered "Paper-Doll" effect.
