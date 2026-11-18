"""d20-style combat rules (see docs/COMBAT.md).

A `combat` rules module (content/rules/combat/<id>.json) sets how blows land: an attack roll against armor class,
damage dice and modifiers, criticals, advantage and disadvantage, proficiency, saving throws, and conditions.
Every number is a formula or a value the GM sets. GMCombatRules (Godot) computes the same bonuses;
tests/fixtures/combat_vectors.json keeps the two in step.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import dice
import tuning

STYLES = ("melee", "finesse", "ranged")
EDGES = ("advantage", "disadvantage")
SAVE_RULES = ("advantage", "disadvantage", "fail")
_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")


class CombatError(ValueError):
    pass


def _formula(where: str, text: Any, allowed: set | None) -> list[str]:
    if not isinstance(text, (str, int, float)) or isinstance(text, bool) or text == "":
        return [f"{where} must be a formula"]
    text = str(text)
    if any(op in text for op in ("//", "**", "round(")):
        return [f"{where}: the game cannot evaluate //, **, or round"]
    try:
        names = dice.formula_names(text)
    except dice.DiceError as exc:
        return [f"{where}: {exc}"]
    if allowed is not None and names - allowed:
        return [f"{where}: unknown names {sorted(names - allowed)}"]
    return []


def _attrs(systems: list[dict]) -> set | None:
    if not systems:
        return None
    common = None
    for s in systems:
        a = {x["id"] for x in s.get("attributes", [])}
        common = a if common is None else common & a
    return common


def names_allowed(systems: list[dict]) -> set | None:
    a = _attrs(systems)
    if a is None:
        return None
    return a | {f"mod_{x}" for x in a} | {"level", "prof", "proficient", "attack_bonus", "power_bonus", "armor_ac", "dex_cap"}


def validate_module(module: dict, systems: list[dict]) -> list[str]:
    errors: list[str] = []
    allowed = names_allowed(systems)
    roll = module.get("roll", {})
    try:
        dice.roll(str(roll.get("dice", "1d20")), __import__("random").Random(0))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"roll.dice: {exc}")
    for key in ("crit_at", "fumble_at"):
        if not isinstance(roll.get(key, 0), int):
            errors.append(f"roll.{key} must be a whole number")
    errors += _formula("modifier", module.get("modifier", "x"), {"x"})
    errors += _formula("proficiency", module.get("proficiency", "0"), {"level"})
    for part in ("attack", "damage"):
        block = module.get(part, {})
        if not isinstance(block, dict) or set(block) - set(STYLES) or not block:
            errors.append(f"{part} maps some of {STYLES} to formulas")
            continue
        for style, f in block.items():
            errors += _formula(f"{part}.{style}", f, allowed)
    errors += _formula("armor_class", module.get("armor_class", "10"), allowed)
    unarmed = module.get("unarmed", {})
    if unarmed.get("style", "melee") not in STYLES:
        errors.append(f"unarmed.style must be one of {STYLES}")
    try:
        dice.roll(str(unarmed.get("dice", "1")), __import__("random").Random(0))
    except Exception as exc:  # noqa: BLE001
        errors.append(f"unarmed.dice: {exc}")
    if (module.get("critical") or {}).get("dice", "double") not in ("double", "none"):
        errors.append("critical.dice must be double or none")
    for key in ("armor_class", "attack_bonus"):
        if not isinstance((module.get("unsheeted") or {}).get(key, 0), (int, float)):
            errors.append(f"unsheeted.{key} must be a number")
    errors += _formula("saves.proficient", (module.get("saves") or {}).get("proficient", "0"), {"prof", "level"})
    if module.get("untrained_armor", "disadvantage") not in EDGES + ("none",):
        errors.append("untrained_armor must be advantage, disadvantage, or none")
    seen: set = set()
    attrs = _attrs(systems)
    for i, c in enumerate(module.get("conditions", [])):
        if not isinstance(c, dict) or not _ID.match(str(c.get("id", ""))) or c["id"] in seen:
            errors.append(f"conditions[{i}] needs a unique id")
            continue
        seen.add(c["id"])
        for key in ("attack", "attacked", "attacked_melee", "attacked_ranged", "checks"):
            if key in c and c[key] not in EDGES:
                errors.append(f"condition {c['id']}: {key} must be advantage or disadvantage")
        for key in ("act", "crit_melee"):
            if key in c and not isinstance(c[key], bool):
                errors.append(f"condition {c['id']}: {key} must be true or false")
        saves = c.get("saves", {})
        if not isinstance(saves, dict) or any(v not in SAVE_RULES for v in saves.values()) or (attrs is not None and set(saves) - attrs):
            errors.append(f"condition {c['id']}: saves maps attributes to advantage, disadvantage, or fail")
        if not isinstance(c.get("modifiers", {}), dict):
            errors.append(f"condition {c['id']}: modifiers must be an object")
    return errors


def validate_proficiencies(system: dict, module: dict) -> list[str]:
    """Archetype proficiencies: saves (attributes), weapons and armor (categories, free words)."""
    errors = []
    attrs = {a["id"] for a in system.get("attributes", [])}
    for a in system.get("archetypes", []):
        p = a.get("proficiencies", {})
        if not isinstance(p, dict) or set(p) - {"saves", "weapons", "armor"}:
            errors.append(f"archetype {a.get('id')}: proficiencies holds saves, weapons, and armor")
            continue
        if set(p.get("saves", [])) - attrs:
            errors.append(f"archetype {a.get('id')}: saves must be attributes")
        for key in ("weapons", "armor"):
            if not all(isinstance(x, str) and _ID.match(x) for x in p.get(key, [])):
                errors.append(f"archetype {a.get('id')}: {key} lists categories")
    return errors


# ------------------------------------------------------------------ numbers

def _eval(text: Any, names: dict) -> float:
    return dice.evaluate(str(text), names)


def proficiency_bonus(module: dict, level: float) -> float:
    return _eval(module.get("proficiency", "0"), {"level": level})


def names(module: dict, attributes: dict, level: float, worn: list[dict] | None = None, weapon: dict | None = None,
          proficient: bool = True, power_bonus: float = 0.0) -> dict:
    """Formula names for one character: attributes, mod_<attr>, level, prof, proficient, the weapon's attack_bonus,
    power_bonus, and from worn items armor_ac (sum of ac) and dex_cap (lowest, else combat.no_dex_cap)."""
    out: dict[str, float] = {}
    for k, v in attributes.items():
        out[k] = float(v)
        out[f"mod_{k}"] = _eval(module.get("modifier", "x"), {"x": float(v)})
    out["level"] = float(level)
    out["prof"] = proficiency_bonus(module, level)
    out["proficient"] = 1.0 if proficient else 0.0
    out["attack_bonus"] = float((weapon or {}).get("attack_bonus", 0))
    out["power_bonus"] = float(power_bonus)
    out["armor_ac"] = sum(float(w.get("ac", 0)) for w in worn or [])
    caps = [float(w["dex_cap"]) for w in worn or [] if "dex_cap" in w]
    out["dex_cap"] = min(caps) if caps else float(tuning.current("combat.no_dex_cap"))
    return out


def style_of(module: dict, weapon: dict | None) -> str:
    return str((weapon or {}).get("style") or (module.get("unarmed") or {}).get("style", "melee"))


def attack_bonus(module: dict, n: dict, style: str) -> float:
    return _eval((module.get("attack") or {}).get(style, "0"), n)


def damage_bonus(module: dict, n: dict, style: str) -> float:
    return _eval((module.get("damage") or {}).get(style, "0"), n)


def armor_class(module: dict, n: dict) -> float:
    return _eval(module.get("armor_class", "10"), n)


def save_bonus(module: dict, n: dict, attribute: str, proficient: bool) -> float:
    extra = _eval((module.get("saves") or {}).get("proficient", "0"), n) if proficient else 0.0
    return n.get(f"mod_{attribute}", 0.0) + extra


def summary(module: dict, sheet: dict, worn: list[dict] | None = None, weapon: dict | None = None, profs: dict | None = None,
            power: float = 0.0) -> dict:
    """What a character's sheet makes of combat: armor class, attack and damage bonus, damage dice, and saves."""
    profs = profs or {}
    style = style_of(module, weapon)
    proficient = weapon is None or str(weapon.get("proficiency", "")) in profs.get("weapons", []) or not weapon.get("proficiency")
    n = names(module, sheet.get("attributes", {}), sheet.get("level", 1), worn, weapon, proficient, power)
    return {"armor_class": armor_class(module, n), "attack_bonus": attack_bonus(module, n, style), "damage_bonus": damage_bonus(module, n, style),
            "damage_dice": str((weapon or {}).get("damage_dice") or (module.get("unarmed") or {}).get("dice", "1")), "style": style,
            "proficiency": n["prof"], "weapon_proficient": proficient,
            "untrained_armor": [w.get("base", w.get("id", "")) for w in worn or []
                                if ("ac" in w or w.get("layer")) and w.get("proficiency") and w["proficiency"] not in profs.get("armor", [])],
            "saves": {a: save_bonus(module, n, a, a in profs.get("saves", [])) for a in sheet.get("attributes", {})}}


def vectors(root: Path) -> dict:
    """Shared cases for Godot's combat_test: tests/fixtures/combat_vectors.json."""
    import rules_modules as rm
    out: dict = {"format": 1, "cases": []}
    for p in sorted((Path(root) / "content" / "rules" / "combat").glob("*.json")):
        module = json.loads(p.read_text(encoding="utf-8"))
        for system in rm.used_by(root, "combat", module["module_id"]):
            items_mod = rm.get(root, "items", system["modules"]["items"]) if (system.get("modules") or {}).get("items") else {"bases": []}
            weapons = [b for b in items_mod["bases"] if b.get("damage_dice")] + [None]
            armor = [b for b in items_mod["bases"] if "ac" in b]
            for n, (base, level) in enumerate(((8, 1), (12, 4), (16, 9), (20, 17))):
                attrs = {a["id"]: base + (i * 3) % 7 - 3 for i, a in enumerate(system.get("attributes", []))}
                worn = armor[n % 3::3]
                arch = system["archetypes"][n % len(system["archetypes"])]
                for w in weapons:
                    out["cases"].append({"module": module["module_id"], "sheet": {"attributes": attrs, "level": level}, "worn": worn, "weapon": w,
                                         "profs": arch.get("proficiencies", {}), "summary": summary(module, {"attributes": attrs, "level": level}, worn, w, arch.get("proficiencies", {}))})
    return out
