"""Learning by doing and resting (see docs/PROGRESSION.md).

A `progression` rules module makes skills rise with use: checks, blows, and spells exercise a skill, and enough
exercise raises its rank. A `rest` rules module lets characters rest: game hours pass, and health, trackers, and
the magic resource recover by formula. Each has an `enabled` switch; a sheet system names them in
`modules.progression` and `modules.rest`. GMProgression and GMRest (Godot) run them.
"""
from __future__ import annotations

import re
from typing import Any

import dice

_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_TARGET = re.compile(r"^(tracker|[a-z][a-z0-9_]*)\.[a-z_][a-z0-9_]*$")
STYLES = ("melee", "finesse", "ranged")
GAINS = {"check": {"success", "dc", "margin", "rank", "level"}, "attack": {"hit", "crit", "rank", "level"},
         "cast": {"cost", "rank", "level"}, "craft": {"value", "rank", "level"}, "work": {"seconds", "rank", "level"}}


def _formula(where: str, text: Any, allowed: set | None) -> list[str]:
    if isinstance(text, bool) or not isinstance(text, (str, int, float)) or text == "":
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


def validate_progression(module: dict, systems: list[dict]) -> list[str]:
    errors = []
    if not isinstance(module.get("enabled", True), bool):
        errors.append("enabled must be true or false")
    gain = module.get("gain", {})
    if not isinstance(gain, dict) or set(gain) - set(GAINS):
        errors.append(f"gain maps some of {sorted(GAINS)} to formulas")
    else:
        for k, f in gain.items():
            errors += _formula(f"gain.{k}", f, GAINS[k])
    errors += _formula("need", module.get("need", "10"), {"rank", "level"})
    errors += _formula("raise_award", module.get("raise_award", "0"), {"rank", "level"})
    skills = [{k["id"] for k in s.get("skills", [])} for s in systems]
    styles = module.get("attack_skills", {})
    if not isinstance(styles, dict) or set(styles) - set(STYLES):
        errors.append(f"attack_skills maps some of {STYLES} to skills")
    else:
        for style, skill in styles.items():
            for known in skills:
                if skill not in known:
                    errors.append(f"attack_skills.{style}: no skill {skill} in a system that uses this module")
    return errors


def _names(systems: list[dict]) -> set | None:
    if not systems:
        return None
    common = None
    for s in systems:
        n = {a["id"] for a in s.get("attributes", [])} | {k["id"] for k in s.get("skills", [])} | {t["id"] for t in s.get("trackers", [])}
        common = n if common is None else common & n
    return common | {"level", "health", "health_max"}


def validate_rest(module: dict, systems: list[dict], extra_names: set | None = None) -> list[str]:
    """extra_names: names the systems' magic modules add (the resource and its maximum)."""
    errors = []
    if not isinstance(module.get("enabled", True), bool):
        errors.append("enabled must be true or false")
    for key in ("max_hours", "hostile_radius"):
        v = module.get(key, 1)
        if not (isinstance(v, (int, float)) and not isinstance(v, bool) and v >= 0):
            errors.append(f"{key} must be 0 or more")
    allowed = _names(systems)
    if allowed is not None:
        allowed |= extra_names or set()
    per = module.get("per_hour", {})
    if not isinstance(per, dict):
        errors.append("per_hour maps <component>.<field> or tracker.<id> to formulas")
        per = {}
    for target, f in per.items():
        if not _TARGET.match(str(target)):
            errors.append(f"per_hour.{target}: a target is <component>.<field> or tracker.<id>")
        errors += _formula(f"per_hour.{target}", f, allowed)
    errors += _formula("interrupt", module.get("interrupt", "0"), allowed)
    long = module.get("long_rest", {})
    if not isinstance(long, dict):
        return errors + ["long_rest must be {hours, clears, full}"]
    if not (isinstance(long.get("hours", 8), (int, float)) and long.get("hours", 8) > 0):
        errors.append("long_rest.hours must be above 0")
    if not all(isinstance(c, str) and _ID.match(c) for c in long.get("clears", [])):
        errors.append("long_rest.clears lists condition ids")
    if not all(isinstance(t, str) and _TARGET.match(t) for t in long.get("full", [])):
        errors.append("long_rest.full lists targets restored in full")
    return errors
