"""Inventory rules modules and item shapes (see docs/INVENTORY.md).

An inventory module sets a grid of fine cells, how items turn, carry weight, bags, and container sizes.
An item's shape is its art's alpha channel on that grid: every pixel with alpha 128 or more marks the
cells its corners fall in, with the turned art's bounding box anchored on the cell grid (so a straight
24-pixel blade covers exactly 3 cells of 8 pixels). GMGrid (godot_project/addons/game_master/runtime/gm_grid.gd) does the same at
any angle; tests/fixtures/item_shapes.json checks the unturned shapes against Python.
"""
from __future__ import annotations

import io
import math
from pathlib import Path
from typing import Any

ROTATIONS = ("free", "right_angles", "none")


def shape(png: bytes, cell_px: int, tuned: dict | None = None) -> dict:
    """The cells an image covers, unturned: {width, height, rows: ["##..", ...]}."""
    from PIL import Image
    import items
    t = tuned or items.tune()
    lo, hi = float(t["inventory.corner_inset"]), 1.0 - float(t["inventory.corner_inset"])
    corners = ((lo, lo), (hi, lo), (lo, hi), (hi, hi))
    threshold = int(t["inventory.alpha_threshold"])
    image = Image.open(io.BytesIO(png)).convert("RGBA")
    w, h = image.size
    alpha = image.getchannel("A").load()
    cells = set()
    for py in range(h):
        for px in range(w):
            if alpha[px, py] >= threshold:
                for ex, ey in corners:
                    # unturned: the turn is identity and the box is the image, so this is (px + ex) / cell_px
                    cells.add((math.floor(((px + ex - w / 2.0) + w / 2.0) / cell_px), math.floor(((py + ey - h / 2.0) + h / 2.0) / cell_px)))
    if not cells:
        return {"width": 0, "height": 0, "rows": []}
    mx, my = min(c[0] for c in cells), min(c[1] for c in cells)
    width, height = max(c[0] for c in cells) - mx + 1, max(c[1] for c in cells) - my + 1
    rows = ["".join("#" if (x + mx, y + my) in cells else "." for x in range(width)) for y in range(height)]
    return {"width": width, "height": height, "rows": rows}


def art_bytes(root: Path, asset_id: str) -> bytes:
    """An approved, intact item_art asset's bytes."""
    import ui_assets
    record = ui_assets.resolve_asset(root, asset_id, ["item_art"])
    return (Path(root) / record["file"]).read_bytes()


def _names(where: str, formula: Any, allowed: set | None) -> list[str]:
    import items
    return items._names_ok(where, formula, allowed)


def validate_inventory(module: dict, systems: list[dict], tuned: dict | None = None) -> list[str]:
    import items
    t = tuned or items.tune()
    errors = []
    grid = module.get("grid")
    if not isinstance(grid, dict):
        return ["grid must be an object"]
    g_lo, g_hi = t["limits.grid_cells"]
    c_lo, c_hi = t["limits.cell_px"]
    for key, lo, hi in (("width", g_lo, g_hi), ("height", g_lo, g_hi), ("cell_px", c_lo, c_hi)):
        if not (isinstance(grid.get(key), int) and lo <= grid[key] <= hi):
            errors.append(f"grid.{key} must be a whole number from {lo} to {hi}")
    if grid.get("rotation", "free") not in ROTATIONS:
        errors.append(f"grid.rotation must be one of {ROTATIONS}")
    d = grid.get("default_cells", [3, 3])
    d_lo, d_hi = t["limits.default_cells"]
    if not (isinstance(d, list) and len(d) == 2 and all(isinstance(v, int) and d_lo <= v <= d_hi for v in d)):
        errors.append(f"grid.default_cells must be [width, height], {d_lo} to {d_hi}")
    weight = module.get("weight")
    if weight is not None:
        if not isinstance(weight, dict):
            errors.append("weight must be an object")
        else:
            names = None
            if systems:
                names = set.intersection(*[{a["id"] for a in s.get("attributes", [])} | {k["id"] for k in s.get("skills", [])} | {"level"} for s in systems])
            errors += _names("weight.capacity", weight.get("capacity", "100"), names)
            errors += _names("weight.slow", weight.get("slow", "1"), {"load"})
            s_lo, s_hi = t["limits.stop_at"]
            if not (isinstance(weight.get("stop_at", 1.0), (int, float)) and s_lo <= weight.get("stop_at", 1.0) <= s_hi):
                errors.append(f"weight.stop_at must be a load from {s_lo} to {s_hi}")
    bags = module.get("bags")
    if bags is not None and not (isinstance(bags, dict) and isinstance(bags.get("slot", "bag"), str)):
        errors.append("bags must be {enabled, slot}")
    k_lo, k_hi = t["limits.container_cells"]
    for name, size in (module.get("containers") or {}).items():
        if not (isinstance(size, list) and len(size) == 2 and all(isinstance(v, int) and k_lo <= v <= k_hi for v in size)):
            errors.append(f"containers.{name} must be [width, height], {k_lo} to {k_hi}")
    return errors


def check_art(root: Path, items_module: dict, inventories: list[dict]) -> list[str]:
    """Every base's art is approved item_art, and its shape fits each inventory's pack turned some right angle."""
    import items
    import ui_assets
    errors = []
    for b in items_module.get("bases", []):
        aid = b.get("art")
        if aid is None:
            continue
        try:
            png = art_bytes(root, str(aid))
        except ui_assets.AssetError as exc:
            errors.append(f"base {b.get('id')}: art: {exc}")
            continue
        for inv in inventories:
            g = inv.get("grid", {})
            s = shape(png, int(g.get("cell_px", 8)))
            fits = (s["width"] <= g.get("width", 0) and s["height"] <= g.get("height", 0)) or (s["height"] <= g.get("width", 0) and s["width"] <= g.get("height", 0))
            if not fits:
                errors.append(f"base {b.get('id')}: its art covers {s['width']} x {s['height']} cells, too big for {inv.get('module_id')}")
        b_lo, b_hi = items.tune()["limits.bag_cells"]
        if b.get("kind") == "bag" and not (isinstance(b.get("bag"), list) and len(b["bag"]) == 2 and all(isinstance(v, int) and b_lo <= v <= b_hi for v in b["bag"])):
            errors.append(f"base {b.get('id')}: a bag needs bag [width, height] in cells, {b_lo} to {b_hi}")
    return errors


def vectors(root) -> dict:
    """Unturned shapes of every bundled item art, at each inventory module's cell size."""
    import rules_modules as rm
    out = {"format": 1, "shapes": []}
    for inv in rm.list_modules(root, "inventory"):
        module = rm.get(root, "inventory", inv["module_id"])
        cell = int(module["grid"]["cell_px"])
        for items_id in ("fantasy_items", "street_items"):
            for b in rm.get(root, "items", items_id)["bases"]:
                if b.get("art"):
                    out["shapes"].append({"inventory": inv["module_id"], "art": b["art"], "cell_px": cell, **shape(art_bytes(root, b["art"]), cell)})
    return out
