\"\"\"Survival needs (see docs/NEEDS.md).

A `needs` rules module lists needs (hunger, thirst, fatigue...): how fast each rises per game hour, awake and
resting, and the levels it passes, each with attribute modifiers, a condition, and damage per hour. Food items
(a `food` block in the items module) lower needs; resting lowers what rest_rate says. GMNeeds (Godot) runs them.
\"\"\"
from __future__ import annotations

import re
from typing import Any

import dice
import items as item_rules

_ID = re.compile(r\"^[a-z][a-z0-9_]{0,47}$\")
_TARGET = re.compile(r\"^[a-z][a-z0-9_]*\.[A-Za-z_][A-Za-z0-9_]*$\")
FOOD_KEYS = (\"spoils_hours\", \"sick\", \"rotten\")


def _formula(where: str, text: Any, allowed: set | None) -> list[str]:
    if isinstance(text, bool) or not isinstance(text, (str, int, float)) or text == \"\":
        return [f\"{where} must be a formula\"]
    text = str(text)
    if any(op in text for op in (\"//\", \"**\", \"round(\")):
        return [f\"{where}: the game cannot evaluate //, **, or round\"]
    try:
        found = dice.formula_names(text)
    except dice.DiceError as exc:
        return [f\"{where}: {exc}\"]
    if allowed is not None and found - allowed:
        return [f\"{where}: unknown names {sorted(found - allowed)}\"]
    return []


def resolve_needs(item: dict) -> dict:
    \"\"\"Map item food properties to need reduction amounts.\"\"\"
    food = item.get(\"food\")
    if not isinstance(food, dict):
        return {}
    return {k: v for k, v in food.items() if k not in FOOD_KEYS}


def validate_food(where: str, food: Any) -> list[str]:
    \"\"\"A food block: need ids to amounts lowered (negative raises), spoils_hours, and sick / rotten
    {condition, chance, hours}.\"\"\"
    if not isinstance(food, dict):
        return [f\"{where}: food must be an object\"]
    errors = []
    for k, v in food.items():
        if k in (\"sick\", \"rotten\"):
            if not (isinstance(v, dict) and _ID.match(str(v.get(\"condition\", \"\"))) and 0 <= float(v.get(\"chance\", -1)) <= 100
                    and float(v.get(\"hours\", 0)) > 0):
                errors.append(f\"{where}: food.{k} is {{condition, chance 0-100, hours above 0}}\")
        elif k == \"spoils_hours\":
            if not (isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0):
                errors.append(f\"{where}: food.spoils_hours must be above 0\")
        elif not (_ID.match(str(k)) and isinstance(v, (int, float)) and not isinstance(v, bool)):
            errors.append(f\"{where}: food maps need ids to numbers\")
    return errors


def validate_module(module: dict, systems: list[dict], items_modules: list[dict], conditions: set | None) -> list[str]:
    errors: list[str] = []
    if not isinstance(module.get(\"enabled\", True), bool):
        errors.append(\"enabled must be true or false\")
    if module.get(\"applies_to\", \"player\") not in (\"player\", \"all\"):
        errors.append(\"applies_to is player or all\")
    caster = None if not systems else set.intersection(*[{a[\"id\"] for a in s.get(\"attributes\", [])} | {k[\"id\"] for k in s.get(\"skills\", [])} | {\"level\"} for s in systems])
    tools = set().union(*[item_rules.tool_names(m) for m in items_modules]) if items_modules else set()
    names = None if caster is None else caster | tools | {\"working\", \"near_fire\", \"near_bed\"}
    lst = module.get(\"needs\")
    if not isinstance(lst, list) or not lst:
        return errors + [\"needs must be a non-empty list\"]
    seen = set()
    for n in lst:
        where = f\"need {n.get('id') if isinstance(n, dict) else n}\"
        if not isinstance(n, dict) or not _ID.match(str(n.get(\"id\", \"\"))) or n.get(\"id\") in seen:
            errors.append(f\"{where}: needs a unique lowercase id\")
            continue
        seen.add(n[\"id\"])
        top = n.get(\"max\", 100)
        if not (isinstance(top, (int, float)) and top > 0):
            errors.append(f\"{where}: max must be above 0\")
            continue
        if not (isinstance(n.get(\"start\", 0), (int, float)) and 0 <= n.get(\"start\", 0) <= top):
            errors.append(f\"{where}: start must be 0 to max\")
        for key in (\"rate\", \"rest_rate\"):
            errors += _formula(f\"{where}: {key}\", n.get(key, \"0\"), names)
        last = -1.0
        for lv in n.get(\"levels\", []):
            if not (isinstance(lv, dict) and isinstance(lv.get(\"at\"), (int, float)) and last < lv[\"at\"] <= top and lv.get(\"name\")):
                errors.append(f\"{where}: levels rise, each {{at (0 to max), name}}\")
                break
            last = float(lv[\"at\"])
            for target, m in (lv.get(\"modifiers\") or {}).items():
                if not _TARGET.match(str(target)) or not isinstance(m, dict) or set(m) - {\"add\", \"mul\"}:
                    errors.append(f\"{where}: modifiers map <component>.<field> or attr.<id> to {{add?, mul?}}\")
            if lv.get(\"condition\") and conditions is not None and lv[\"condition\"] not in conditions:
                errors.append(f\"{where}: no condition {lv['condition']} in the combat module\")
            if \"damage\" in lv:
                errors += _formula(f\"{where}: damage\", lv[\"damage\"], names)
    return errors
