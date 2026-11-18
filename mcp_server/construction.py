"""Building on the region grid (see docs/BUILDING.md).

A `construction` rules module lists pieces: footprint in cells, whether they block movement, hit points,
materials, tool functions, skill, time, and what they do (doors, containers, beds, stations, fires). Pieces
are world objects once built (GMRegions); GMBuild (Godot) places them, and GMWork times the building.
"""
from __future__ import annotations

import re
from typing import Any

import dice
import items as item_rules

_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")


def as_actions(module: dict) -> dict:
    """The pieces as actions (build_<piece>): what they consume and which tool functions they need. The dead-end
    and tool-use rules read these."""
    if not module.get("enabled", True):
        return {"enabled": False, "actions": []}
    return {"enabled": True, "actions": [{"id": f"build_{pid}", "consume": p.get("materials", []), "tools": p.get("tools", {})}
                                         for pid, p in (module.get("pieces") or {}).items() if isinstance(p, dict)]}


def tags(module: dict) -> set:
    return {t for p in (module.get("pieces") or {}).values() if isinstance(p, dict) for t in list(p.get("tags", [])) + list(p.get("tags_lit", []))}


def validate_module(module: dict, systems: list[dict], items_modules: list[dict]) -> list[str]:
    errors: list[str] = []
    if not isinstance(module.get("enabled", True), bool):
        errors.append("enabled must be true or false")
    if not (isinstance(module.get("salvage", 50), (int, float)) and 0 <= module.get("salvage", 50) <= 100):
        errors.append("salvage is a percent, 0 to 100")
    pieces = module.get("pieces")
    if not isinstance(pieces, dict) or not pieces:
        return errors + ["pieces maps piece ids to definitions"]
    bases = set.intersection(*[{b["id"] for b in m.get("bases", [])} for m in items_modules]) if items_modules else None
    fns = set().union(*[item_rules.tool_functions(m) for m in items_modules]) if items_modules else None
    skills = None if not systems else set.intersection(*[{k["id"] for k in s.get("skills", [])} for s in systems])
    names = None if not systems else set.intersection(*[{a["id"] for a in s.get("attributes", [])} | {k["id"] for k in s.get("skills", [])} | {"level"} for s in systems])
    if names is not None and fns is not None:
        names |= {f"tool_{f}" for f in fns}
    for pid, p in pieces.items():
        where = f"piece {pid}"
        if not _ID.match(str(pid)) or not isinstance(p, dict):
            errors.append(f"{where}: needs a lowercase id and an object")
            continue
        if not (isinstance(p.get("name"), str) and p["name"]):
            errors.append(f"{where}: needs a name")
        for key in ("color", "lit_color"):
            if key in p and not _COLOR.match(str(p[key])):
                errors.append(f"{where}: {key} is #rrggbb")
        cells = p.get("cells", [1, 1])
        if not (isinstance(cells, list) and len(cells) == 2 and all(isinstance(c, int) and 1 <= c <= 8 for c in cells)):
            errors.append(f"{where}: cells is [width, height], 1 to 8 each")
        if not (isinstance(p.get("hp"), (int, float)) and p["hp"] > 0):
            errors.append(f"{where}: hp must be above 0")
        if not isinstance(p.get("blocks", True), bool):
            errors.append(f"{where}: blocks is true or false")
        mats = p.get("materials", [])
        if not isinstance(mats, list) or not mats or not all(isinstance(m, dict) and isinstance(m.get("count"), int) and m["count"] >= 1
                                                             and (bases is None or m.get("base") in bases) for m in mats):
            errors.append(f"{where}: materials lists {{base, count}} the items module has")
        for key in ("all", "any"):
            got = (p.get("tools") or {}).get(key, [])
            if not isinstance(got, list) or (fns is not None and set(got) - fns):
                errors.append(f"{where}: tools.{key} lists functions some tool offers")
        if p.get("skill") and skills is not None and p["skill"] not in skills:
            errors.append(f"{where}: no skill {p['skill']}")
        try:
            found = dice.formula_names(str(p.get("seconds", "1")))
            if names is not None and found - names:
                errors.append(f"{where}: seconds: unknown names {sorted(found - names)}")
        except dice.DiceError as exc:
            errors.append(f"{where}: seconds: {exc}")
        if p.get("door") and p.get("container"):
            errors.append(f"{where}: a piece is a door or a container, not both")
        if "container" in p and not (isinstance(p["container"], list) and len(p["container"]) == 2 and all(isinstance(c, int) and c > 0 for c in p["container"])):
            errors.append(f"{where}: container is [columns, rows]")
        for key in ("tags", "tags_lit", "services"):
            if not all(isinstance(t, str) and _ID.match(t) for t in p.get(key, [])):
                errors.append(f"{where}: {key} lists lowercase ids")
        if p.get("layer", "solid") not in ("solid", "floor"):
            errors.append(f"{where}: layer is solid or floor")
    return errors
