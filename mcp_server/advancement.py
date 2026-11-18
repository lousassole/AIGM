"""Character advancement: how a sheet system lets characters grow (see docs/ADVANCEMENT.md).

A system's `advancement` block:
- model "levels": experience crosses `xp_per_level` thresholds; each level grants `per_level` points
  (skill_points, attribute_points, and attribute_points_at {level: n}). Raises cost points, from `costs`.
- model "spend": experience is the currency. Raises cost experience, from `costs`.
- costs: {"attribute": formula, "skill": formula} with `new` (the rating after the raise) and `old`.
  An empty or missing formula means that kind cannot be raised.
- awards: experience for "quest" (one ordinary quest), "foe" (one defeated foe), and "check" (one
  successful check). 0 turns a source off.
- skill_choice: "any", or "archetype" (only the archetype's skills, and skills already above 0).
- approval: "auto", or "gm" (an agent's raises wait for the GM; the player's never do).

The progress state: {"xp", "spent", "level", "points": {"attribute", "skill"}}.
GMAdvancement (godot_project/addons/game_master/runtime/gm_advancement.gd) implements the same rules.
tests/fixtures/advancement_vectors.json keeps the two in step.
"""
from __future__ import annotations

import math
import re
from typing import Any

import dice
import tuning

MODELS = ("levels", "spend")
SOURCES = ("quest", "foe", "check")
CHOICES = ("any", "archetype")
APPROVALS = ("auto", "gm")
_NAME = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


class AdvancementError(ValueError):
    pass


def new_state(level: int = 1) -> dict:
    return {"xp": 0.0, "spent": 0.0, "level": int(level), "points": {"attribute": 0, "skill": 0}}


def validate(system: dict) -> list[str]:
    """Problems with a system's advancement block (none when the system has no block)."""
    rules = system.get("advancement")
    if rules is None:
        return []
    if not isinstance(rules, dict):
        return ["advancement must be an object"]
    errors = []
    model = rules.get("model")
    if model not in MODELS:
        errors.append(f"advancement.model must be one of {MODELS}")
    if model == "levels":
        table = rules.get("xp_per_level")
        if not (isinstance(table, list) and 2 <= len(table) <= tuning.current("limits.advancement_levels") and all(isinstance(v, (int, float)) for v in table)
                and table[0] == 0 and all(a < b for a, b in zip(table, table[1:]))):
            errors.append("advancement.xp_per_level must start at 0 and rise, 2 to 30 levels")
        per = rules.get("per_level", {})
        if not isinstance(per, dict) or not all(isinstance(per.get(k, 0), int) and 0 <= per.get(k, 0) <= tuning.current("limits.points_per_level") for k in ("skill_points", "attribute_points")):
            errors.append(f"advancement.per_level needs skill_points and attribute_points, 0 to {tuning.current('limits.points_per_level')}")
        elif not (isinstance(per.get("attribute_points_at", {}), dict) and all(str(k).isdigit() and isinstance(v, int) and 0 <= v <= tuning.current("limits.points_per_level") for k, v in per.get("attribute_points_at", {}).items())):
            errors.append("advancement.per_level.attribute_points_at maps levels to points")
    costs = rules.get("costs", {})
    if not isinstance(costs, dict) or set(costs) - {"attribute", "skill"}:
        errors.append("advancement.costs maps attribute and skill to formulas")
    else:
        for kind, formula in costs.items():
            if formula in ("", None):
                continue
            try:
                unknown = dice.formula_names(formula) - {"new", "old"}
            except dice.DiceError as exc:
                errors.append(f"advancement.costs.{kind}: {exc}")
                continue
            if unknown:
                errors.append(f"advancement.costs.{kind}: only new and old may appear, not {sorted(unknown)}")
            if "//" in str(formula) or "**" in str(formula) or "round(" in str(formula):
                errors.append(f"advancement.costs.{kind}: the game cannot evaluate //, **, or round")
    awards = rules.get("awards", {})
    if not isinstance(awards, dict) or set(awards) - set(SOURCES) or not all(isinstance(v, (int, float)) and 0 <= v <= tuning.current("limits.max_award") for v in awards.values()):
        errors.append(f"advancement.awards maps {SOURCES} to amounts of 0 or more")
    if rules.get("skill_choice", "any") not in CHOICES:
        errors.append(f"advancement.skill_choice must be one of {CHOICES}")
    if rules.get("approval", "auto") not in APPROVALS:
        errors.append(f"advancement.approval must be one of {APPROVALS}")
    for key in ("derived", "components"):  # the game recomputes these on a raise
        for name, formula in (system.get(key) or {}).items():
            if any(op in str(formula) for op in ("//", "**", "round(")):
                errors.append(f"{key} {name}: the game cannot evaluate //, **, or round")
    return errors


def level_for(rules: dict, xp: float) -> int:
    if rules.get("model") != "levels":
        return 1
    table = rules.get("xp_per_level", [0])
    return max(1, sum(1 for t in table if xp >= t))


def next_level_xp(rules: dict, level: int) -> float | None:
    table = rules.get("xp_per_level", [])
    return float(table[level]) if rules.get("model") == "levels" and level < len(table) else None


def award(rules: dict, state: dict, amount: float) -> dict:
    """Add experience. Returns {state, gained: {levels, attribute, skill}}. Levels never go down."""
    out = {"xp": float(state.get("xp", 0)) + max(0.0, float(amount)), "spent": float(state.get("spent", 0)),
           "level": int(state.get("level", 1)), "points": dict(state.get("points") or {"attribute": 0, "skill": 0})}
    gained = {"levels": 0, "attribute": 0, "skill": 0}
    target = level_for(rules, out["xp"])
    per = rules.get("per_level", {})
    while rules.get("model") == "levels" and out["level"] < target:
        out["level"] += 1
        gained["levels"] += 1
        gained["skill"] += int(per.get("skill_points", 0))
        gained["attribute"] += int(per.get("attribute_points", 0)) + int(per.get("attribute_points_at", {}).get(str(out["level"]), 0))
    out["points"]["attribute"] = int(out["points"].get("attribute", 0)) + gained["attribute"]
    out["points"]["skill"] = int(out["points"].get("skill", 0)) + gained["skill"]
    return {"state": out, "gained": gained}


def cost(rules: dict, kind: str, old: float, new: float) -> float | None:
    """What raising from old to new costs, in points (levels) or experience (spend). None: not allowed."""
    formula = (rules.get("costs") or {}).get(kind)
    if formula in ("", None):
        return None
    return dice.evaluate(formula, {"new": float(new), "old": float(old)})


def raise_check(system: dict, sheet: dict, state: dict, kind: str, ident: str) -> dict:
    """Whether one raise is allowed: {ok, detail, cost, currency, old, new}. sheet: {attributes, skills, archetype}."""
    rules = system.get("advancement") or {}
    if not rules:
        return {"ok": False, "detail": "this system has no advancement"}
    if kind == "attribute":
        limits = {a["id"]: a for a in system.get("attributes", [])}
        if ident not in limits:
            return {"ok": False, "detail": f"unknown attribute {ident}"}
        old = dice.number((sheet.get("attributes") or {}).get(ident))
        cap = dice.number(limits[ident].get("max", 0))
    elif kind == "skill":
        known = [s["id"] for s in system.get("skills", [])]
        if ident not in known:
            return {"ok": False, "detail": f"unknown skill {ident}"}
        old = dice.number((sheet.get("skills") or {}).get(ident))
        cap = dice.number(system.get("max_skill_rank", tuning.current("sheets.default_max_skill_rank")))
        if rules.get("skill_choice") == "archetype" and old <= 0:
            arch = next((a for a in system.get("archetypes", []) if a.get("id") == sheet.get("archetype")), {})
            if ident not in arch.get("skills", []):
                return {"ok": False, "detail": f"{ident} is not one of the archetype's skills"}
    else:
        return {"ok": False, "detail": "kind must be attribute or skill"}
    new = old + 1
    if new > cap:
        return {"ok": False, "detail": f"{ident} is at its cap ({int(cap)})"}
    price = cost(rules, kind, old, new)
    if price is None:
        return {"ok": False, "detail": f"{kind}s cannot be raised in this system"}
    if rules.get("model") == "levels":
        have = int((state.get("points") or {}).get(kind, 0))
        currency = f"{kind} points"
    else:
        have = float(state.get("xp", 0)) - float(state.get("spent", 0))
        currency = "experience"
    if have < price:
        return {"ok": False, "detail": f"raising {ident} to {int(new)} costs {_num(price)} {currency}; you have {_num(have)}"}
    unit = currency[:-1] if price == 1 and currency.endswith("points") else currency
    return {"ok": True, "detail": f"{ident} {int(old)} -> {int(new)} for {_num(price)} {unit}", "cost": price, "currency": currency,
            "old": old, "new": new}


def apply_raise(system: dict, sheet: dict, state: dict, kind: str, ident: str) -> dict:
    """Do one raise. Returns {sheet, state, detail}; raises AdvancementError when it is not allowed."""
    ok = raise_check(system, sheet, state, kind, ident)
    if not ok["ok"]:
        raise AdvancementError(ok["detail"])
    sheet = {**sheet, "attributes": dict(sheet.get("attributes") or {}), "skills": dict(sheet.get("skills") or {})}
    state = {**state, "points": dict(state.get("points") or {})}
    sheet["attributes" if kind == "attribute" else "skills"][ident] = int(ok["new"])
    if (system.get("advancement") or {}).get("model") == "levels":
        state["points"][kind] = int(state["points"].get(kind, 0)) - int(ok["cost"])
    else:
        state["spent"] = float(state.get("spent", 0)) + float(ok["cost"])
    return {"sheet": sheet, "state": state, "detail": ok["detail"]}


def derive(system: dict, attributes: dict, skills: dict, level: int, numbers: dict, trackers: dict | None = None) -> dict:
    """The system's derived values and component values for a sheet: {derived: {...}, components: {...}}."""
    names: dict[str, Any] = {**{s["id"]: 0.0 for s in system.get("skills", [])}, **{k: dice.number(v) for k, v in (trackers or {}).items()},
                             **{k: dice.number(v) for k, v in (numbers or {}).items()}, **{k: dice.number(v) for k, v in skills.items()},
                             **{k: dice.number(v) for k, v in attributes.items()}, "level": float(level)}
    derived = {}
    for key, formula in (system.get("derived") or {}).items():
        derived[key] = dice.evaluate(formula, names)
        names[key] = derived[key]
    components = {target: dice.evaluate(formula, names) for target, formula in (system.get("components") or {}).items()}
    return {"derived": derived, "components": components}


def _num(v: float) -> str:
    return str(int(v)) if float(v) == math.floor(float(v)) else f"{float(v):.1f}"


def vectors(root) -> dict:
    """Shared test cases: the Python and Godot suites both check them against
    godot_project/tests/fixtures/advancement_vectors.json. Regenerate that file after changing the rules."""
    import json
    from pathlib import Path
    systems = {sid: json.loads((Path(root) / "content" / "characters" / "systems" / f"{sid}.json").read_text(encoding="utf-8"))
               for sid in ("heroic_fantasy", "gothic_nocturne", "neon_street")}
    sheets = {
        "heroic_fantasy": [({"STR": 15, "DEX": 13, "CON": 9, "INT": 10, "WIS": 12, "CHA": 8}, {"athletics": 1}, 1, {"hit_die": 10}),
                           ({"STR": 15, "DEX": 13, "CON": 14, "INT": 10, "WIS": 12, "CHA": 8}, {"athletics": 2}, 3, {"hit_die": 10})],
        "gothic_nocturne": [({"strength": 2, "dexterity": 3, "stamina": 2, "charisma": 3, "manipulation": 2, "composure": 3,
                              "intelligence": 2, "wits": 3, "resolve": 1}, {"brawl": 2}, 1, {})],
        "neon_street": [({"INT": 5, "REF": 7, "DEX": 6, "TECH": 4, "COOL": 6, "WILL": 5, "LUCK": 4, "MOVE": 5, "BODY": 6, "EMP": 4},
                         {"brawling": 3}, 1, {})],
    }
    out = {"format": 1, "cases": []}
    for sid, system in systems.items():
        rules = system["advancement"]
        case = {"system_id": sid, "levels": {str(x): level_for(rules, x) for x in (0, 299, 300, 2699, 2700, 70000)},
                "costs": [[k, o, cost(rules, k, o, o + 1)] for k in ("attribute", "skill") for o in (0, 1, 2, 3)],
                "awards": [], "derive": [], "raises": []}
        state = new_state()
        for amount in (250, 700, 2000, 4000):
            r = award(rules, state, amount)
            state = r["state"]
            case["awards"].append({"amount": amount, "state": state, "gained": r["gained"]})
        for attrs, skills, level, numbers in sheets[sid]:
            case["derive"].append({"attributes": attrs, "skills": skills, "level": level, "numbers": numbers,
                                   "result": derive(system, attrs, skills, level, numbers)})
        attrs, skills, level, numbers = sheets[sid][0]
        rich = {"xp": 5000.0, "spent": 0.0, "level": 4, "points": {"attribute": 2, "skill": 1}}
        poor = new_state()
        for kind, ident, st in (("attribute", list(attrs)[0], rich), ("skill", list(skills)[0], rich), ("skill", list(skills)[0], poor),
                                ("skill", "no_such_skill", rich)):
            r = raise_check(system, {"attributes": attrs, "skills": skills, "archetype": ""}, st, kind, ident)
            case["raises"].append({"kind": kind, "id": ident, "state": st, "ok": r["ok"], "cost": r.get("cost")})
        out["cases"].append(case)
    return out
