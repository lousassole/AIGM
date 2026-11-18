"""World objects and timed actions with tools (see docs/TOOLS.md).

An `actions` rules module names world object types (trees, rocks, campfires...) with their uses, what they
become, regrowth, and how many each biome holds, and actions on them, on doors, on corpses, on the ground, or
on nothing (item recipes): the tool functions they need, what they consume, how long they take, the skill they
train, a check, what they yield, tool wear, and what happens to the target. GMWork (Godot) runs them.
"""
from __future__ import annotations

import re
from typing import Any

import dice
import items as item_rules

_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
TARGETS = ("", "ground", "door", "corpse", "water", "piece")
DOOR_EFFECTS = ("unlock", "barricade", "unbarricade")
WHEN = ("locked", "closed", "barricaded", "damaged")
PIECE_EFFECTS = ("dismantle", "bash")


def _formula(where: str, text: Any, allowed: set | None) -> list[str]:
    if isinstance(text, bool) or not isinstance(text, (str, int, float)) or text == "":
        return [f"{where} must be a formula"]
    text = str(text)
    if any(op in text for op in ("//", "**", "round(")):
        return [f"{where}: the game cannot evaluate //, **, or round"]
    try:
        found = dice.formula_names(text)
    except dice.DiceError as exc:
        return [f"{where}: {exc}"]
    if allowed is not None and found - allowed:
        return [f"{where}: unknown names {sorted(found - allowed)}"]
    return []


def consumers(module: dict, items_module: dict) -> dict:
    """What each base is consumed by: {base: [action ids]}. A consume entry by ingredient source counts for
    every ingredient of that source."""
    out: dict[str, list[str]] = {}
    if not module.get("enabled", True):
        return out
    ing = {b["id"]: b for b in items_module.get("bases", []) if isinstance(b.get("ingredient"), dict)}
    for a in module.get("actions", []):
        for c in a.get("consume", []):
            if c.get("base"):
                out.setdefault(c["base"], []).append(a["id"])
            elif isinstance(c.get("ingredient"), dict):
                for bid, b in ing.items():
                    if b["ingredient"].get("source") in c["ingredient"].get("sources", []):
                        out.setdefault(bid, []).append(a["id"])
    return out


def tool_functions_used(module: dict) -> set:
    if not module.get("enabled", True):
        return set()
    return {f for a in module.get("actions", []) for key in ("all", "any") for f in (a.get("tools") or {}).get(key, [])}


def validate_module(module: dict, systems: list[dict], items_modules: list[dict], construction_modules: list[dict] | None = None) -> list[str]:
    errors: list[str] = []
    if not isinstance(module.get("enabled", True), bool):
        errors.append("enabled must be true or false")
    objects = module.get("objects")
    if not isinstance(objects, dict):
        return errors + ["objects maps object ids to {name, color, size, uses, ...}"]
    tags = set()
    for oid, o in objects.items():
        where = f"object {oid}"
        if not _ID.match(str(oid)) or not isinstance(o, dict):
            errors.append(f"{where}: needs a lowercase id and an object")
            continue
        if not (isinstance(o.get("name"), str) and o["name"]):
            errors.append(f"{where}: needs a name")
        for key in ("color", "lit_color"):
            if key in o and not _COLOR.match(str(o[key])):
                errors.append(f"{where}: {key} is #rrggbb")
        if not (isinstance(o.get("size"), (int, float)) and o["size"] > 0):
            errors.append(f"{where}: size must be above 0 (px)")
        if not (isinstance(o.get("uses"), int) and o["uses"] >= 1):
            errors.append(f"{where}: uses must be a whole number, 1 or more")
        for key in ("becomes", "regrows_as"):
            if key in o and o[key] not in objects:
                errors.append(f"{where}: {key} must be an object id")
        if "regrow_hours" in o and not (isinstance(o["regrow_hours"], (int, float)) and o["regrow_hours"] >= 0):
            errors.append(f"{where}: regrow_hours must be 0 or more")
        for biome, span in (o.get("biomes") or {}).items():
            if not (isinstance(span, list) and len(span) == 2 and all(isinstance(x, int) and x >= 0 for x in span) and span[0] <= span[1]):
                errors.append(f"{where}: biomes.{biome} must be [min, max] counts")
        tags |= set(o.get("tags_lit", []))
    import construction
    pieces = set().union(*[set((c.get("pieces") or {}).keys()) for c in construction_modules or []]) if construction_modules else set()
    tags |= set().union(*[construction.tags(c) for c in construction_modules or []]) if construction_modules else set()
    bases = None
    ing_sources = set()
    tool_fns = set()
    if items_modules:
        bases = set.intersection(*[{b["id"] for b in m.get("bases", [])} for m in items_modules])
        ing_sources = set().union(*[{b["ingredient"].get("source") for b in m.get("bases", []) if isinstance(b.get("ingredient"), dict)} for m in items_modules])
        tool_fns = set().union(*[item_rules.tool_functions(m) for m in items_modules])
    skills = None if not systems else set.intersection(*[{k["id"] for k in s.get("skills", [])} for s in systems])
    caster = None if not systems else set.intersection(*[{a["id"] for a in s.get("attributes", [])} | {k["id"] for k in s.get("skills", [])} | {"level"} for s in systems])
    names = None if caster is None else caster | {f"tool_{f}" for f in tool_fns} | {"uses"}
    seen = set()
    actions = module.get("actions")
    if not isinstance(actions, list):
        return errors + ["actions must be a list"]
    for a in actions:
        where = f"action {a.get('id') if isinstance(a, dict) else a}"
        if not isinstance(a, dict) or not _ID.match(str(a.get("id", ""))) or a.get("id") in seen:
            errors.append(f"{where}: needs a unique lowercase id")
            continue
        seen.add(a["id"])
        if not (isinstance(a.get("name"), str) and a["name"]):
            errors.append(f"{where}: needs a name")
        target = str(a.get("target", ""))
        if target not in TARGETS and not (target.startswith("object:") and all(t in objects or t in pieces for t in target[7:].split(","))):
            errors.append(f"{where}: target is '', ground, door, corpse, water, piece, or object:<id>[,<id>...]")
        for key in ("all", "any"):
            fns = (a.get("tools") or {}).get(key, [])
            if not isinstance(fns, list) or (items_modules and set(fns) - tool_fns):
                errors.append(f"{where}: tools.{key} lists functions some tool offers ({sorted(set(fns) - tool_fns) if isinstance(fns, list) else fns})")
        for c in a.get("consume", []):
            ok = isinstance(c, dict) and isinstance(c.get("count", 1), int) and c.get("count", 1) >= 1
            if ok and c.get("piece_material") is True:
                ok = target == "piece"
            elif ok and c.get("base"):
                ok = bases is None or c["base"] in bases
            elif ok and isinstance(c.get("ingredient"), dict):
                ok = not items_modules or set(c["ingredient"].get("sources", [])) <= ing_sources
            else:
                ok = False
            if not ok:
                errors.append(f"{where}: consume lists {{base, count}} or {{ingredient: {{sources}}, count}} the items module has")
        for y in a.get("yields", []):
            ok = isinstance(y, dict) and (bases is None or y.get("base") in bases or isinstance(y.get("ingredient"), dict))
            if not ok:
                errors.append(f"{where}: yields list {{base | ingredient, count, chance?}} the items module has")
                continue
            errors += _formula(f"{where}: yield count", y.get("count", "1"), names)
            if not (isinstance(y.get("chance", 100), (int, float)) and 0 <= y.get("chance", 100) <= 100):
                errors.append(f"{where}: yield chance is 0 to 100")
        errors += _formula(f"{where}: seconds", a.get("seconds", "1"), names)
        if a.get("skill") and skills is not None and a["skill"] not in skills:
            errors.append(f"{where}: no skill {a['skill']}")
        chk = a.get("check")
        if chk is not None:
            if not isinstance(chk, dict) or (skills is not None and chk.get("skill") not in skills):
                errors.append(f"{where}: check is {{skill, dc}}")
            else:
                errors += _formula(f"{where}: check dc", chk.get("dc", "10"), names)
        if not (isinstance(a.get("wear", 0), int) and a.get("wear", 0) >= 0):
            errors.append(f"{where}: wear is a whole number, 0 or more")
        if set(a.get("near", [])) - tags:
            errors.append(f"{where}: near names tags objects carry when lit ({sorted(tags)})")
        eff = str(a.get("object", ""))
        if eff and not (eff in ("deplete", "remove") or (eff.startswith("create:") and eff[7:] in objects)
                        or (eff.startswith("light:") and re.match(r"^\d+(\.\d+)?$", eff[6:]))):
            errors.append(f"{where}: object is deplete, remove, create:<object>, or light:<hours>")
        if eff.startswith("create:") and target != "ground":
            errors.append(f"{where}: create:<object> needs target ground")
        if a.get("door") is not None and (a["door"] not in DOOR_EFFECTS or target != "door"):
            errors.append(f"{where}: door is {DOOR_EFFECTS} on target door")
        if a.get("when") is not None and (a["when"] not in WHEN or target != ("piece" if a["when"] == "damaged" else "door")):
            errors.append(f"{where}: when is locked, closed, or barricaded on a door, damaged on a piece")
        eff_p = str(a.get("piece", ""))
        if eff_p and not (eff_p in PIECE_EFFECTS or re.match(r"^repair:\d+$", eff_p)) or (eff_p and target != "piece"):
            errors.append(f"{where}: piece is dismantle, bash, or repair:<percent> on target piece")
        if a.get("unless") is not None and a["unless"] != "lit":
            errors.append(f"{where}: unless is lit")
    return errors
