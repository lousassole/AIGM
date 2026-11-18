"""Magic: spells, their cost and chance, and spellmaking (see docs/MAGIC.md).

A `magic` rules module (content/rules/magic/<id>.json) sets the resource spells spend, the schools and their
skills, the parameters a spell effect carries (the GM names them; any number of them), deliveries and area
shapes, and the formulas for cost, chance, failure, cooldown, concentration, and spellmaking. Spells draw on
the module's effects library. GMMagic (godot_project/addons/game_master/runtime/gm_magic.gd) computes costs
and chances the same way; tests/fixtures/magic_vectors.json keeps the two in step.
"""
from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import dice
import tuning

ROLES = ("value", "duration", "area")
DELIVERIES = ("self", "touch", "target")
SHAPES = ("sphere", "cone", "line")
CASTABLE = ("damage", "heal", "tick", "modifier", "change", "event", "condition")
ON_SAVE = ("half", "negate")
_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,47}$")


class MagicError(ValueError):
    pass


# ------------------------------------------------------------------ formulas

def _formula(where: str, text: Any, allowed: set | None) -> list[str]:
    if isinstance(text, (int, float)) and not isinstance(text, bool):
        text = str(text)
    if not isinstance(text, str) or not text:
        return [f"{where} must be a formula"]
    if any(op in text for op in ("//", "**", "round(")):
        return [f"{where}: the game cannot evaluate //, **, or round"]
    try:
        names = dice.formula_names(text)
    except dice.DiceError as exc:
        return [f"{where}: {exc}"]
    if allowed is not None and names - allowed:
        return [f"{where}: unknown names {sorted(names - allowed)}"]
    return []


def _caster_names(systems: list[dict]) -> set | None:
    """Attributes, skills, and level common to every system using the module; None when none uses it."""
    if not systems:
        return None
    common = None
    for s in systems:
        names = {a["id"] for a in s.get("attributes", [])} | {k["id"] for k in s.get("skills", [])} | {"level"}
        common = names if common is None else common & names
    return common


def _resource_names(module: dict) -> set:
    r = module.get("resource") or {}
    rid = str(r.get("id", ""))
    return {rid, f"{rid}_max"} if rid else set()


def param_names(module: dict) -> set:
    out = set()
    for p in module.get("params") or {}:
        out |= {p, f"{p}_min", f"{p}_max"}
    return out


def param_values(module: dict, given: dict | None) -> dict:
    """Each parameter of the module as a number (a range counts as its middle), with <p>_min and <p>_max."""
    out: dict[str, float] = {}
    for pid, spec in (module.get("params") or {}).items():
        v = (given or {}).get(pid, spec.get("min", 0))
        lo, hi = (float(v[0]), float(v[-1])) if isinstance(v, list) and v else (float(dice.number(v)),) * 2
        out[pid] = (lo + hi) / 2
        out[f"{pid}_min"], out[f"{pid}_max"] = lo, hi
    return out


def caster_values(sheet: dict | None, module: dict) -> dict:
    """Formula names of a caster: effective attributes, skills, level, and the resource with its maximum."""
    sheet = sheet or {}
    names: dict[str, Any] = {**(sheet.get("attributes") or {}), **(sheet.get("skills") or {}), "level": sheet.get("level", 1)}
    r = module.get("resource") or {}
    if r.get("id"):
        top = resource_max(module, names)
        names[f"{r['id']}_max"] = top
        held = (sheet.get("trackers") or {}).get(r["id"], top if r.get("start", "max") == "max" else 0.0)
        names[r["id"]] = dice.number(held.get("value") if isinstance(held, dict) else held)
    return names


def resource_max(module: dict, names: dict) -> float:
    r = module.get("resource") or {}
    return max(0.0, dice.evaluate(str(r.get("max", "0")), names)) if r.get("enabled", True) and r.get("id") else 0.0


def _effect_def(effects: dict, effect_id: str) -> dict:
    return next((e for e in effects.get("effects", []) if e.get("id") == effect_id), {})


def effect_cost(module: dict, effects: dict, entry: dict, level: float = 1) -> float:
    e = _effect_def(effects, str(entry.get("effect", "")))
    names = {**param_values(module, entry.get("params")), "base_cost": e.get("base_cost", 1), "level": level}
    return max(0.0, dice.evaluate(str((module.get("cost") or {}).get("effect", "base_cost")), names))


def spell_cost(module: dict, effects: dict, spell: dict) -> float:
    level = dice.number(spell.get("level", 1))
    total = sum(effect_cost(module, effects, x, level) for x in spell.get("effects", []))
    count = len(spell.get("effects", []))
    delivery = (module.get("deliveries") or {}).get(str(spell.get("delivery", "self")), {})
    dmul = dice.evaluate(str(delivery.get("cost", "1")), {"level": level, "count": count})
    return max(0.0, dice.evaluate(str((module.get("cost") or {}).get("spell", "effects * delivery")),
                                  {"effects": total, "delivery": dmul, "count": count, "level": level}))


def school_of(module: dict, effects: dict, spell: dict) -> str:
    """The spell's school, else the school of its costliest effect."""
    if spell.get("school"):
        return str(spell["school"])
    level = dice.number(spell.get("level", 1))
    best = max(spell.get("effects", []), key=lambda x: effect_cost(module, effects, x, level), default={})
    return str(_effect_def(effects, str(best.get("effect", ""))).get("school", ""))


def cast_names(module: dict, effects: dict, spell: dict, caster: dict) -> dict:
    """Names for casting formulas: the caster's, plus skill (the school's skill rank) and cost."""
    school = next((s for s in module.get("schools", []) if s.get("id") == school_of(module, effects, spell)), {})
    return {**caster, "skill": caster.get(str(school.get("skill", "")), 0) if school.get("skill") else 0,
            "cost": spell_cost(module, effects, spell)}


def chance(module: dict, effects: dict, spell: dict, caster: dict) -> float:
    names = cast_names(module, effects, spell, caster)
    return max(0.0, min(100.0, dice.evaluate(str((module.get("casting") or {}).get("chance", "100")), names)))


def fail_cost(module: dict, effects: dict, spell: dict, caster: dict) -> float:
    return max(0.0, dice.evaluate(str((module.get("casting") or {}).get("fail_cost", "0")), cast_names(module, effects, spell, caster)))


def price(module: dict, effects: dict, spell: dict, caster: dict) -> float:
    names = {**caster, "cost": spell_cost(module, effects, spell)}
    return max(0.0, dice.evaluate(str((module.get("spellmaking") or {}).get("price", "0")), names))


# ------------------------------------------------------------------ validation

def _number(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def validate_module(module: dict, effects: dict, systems: list[dict]) -> list[str]:
    errors: list[str] = []
    caster = _caster_names(systems)
    res = module.get("resource")
    if res is not None:
        if not isinstance(res, dict):
            return ["resource must be an object"]
        if not _NAME.match(str(res.get("id", ""))):
            errors.append("resource.id must be a name (letters, digits, underscores)")
        if not isinstance(res.get("name", ""), str) or not res.get("name"):
            errors.append("resource.name must be text")
        for key in ("max", "regen"):
            errors += _formula(f"resource.{key}", res.get(key, "0"), caster)
        if res.get("start", "max") not in ("max", "zero"):
            errors.append("resource.start must be max or zero")
        for s in systems:
            if res.get("id") in {a["id"] for a in s.get("attributes", [])} | {k["id"] for k in s.get("skills", [])}:
                errors.append(f"resource.id {res.get('id')} is also a name in {s.get('system_id')}")
    schools = module.get("schools", [])
    if not isinstance(schools, list):
        errors.append("schools must be a list")
        schools = []
    seen: set = set()
    skills = None if caster is None else {k["id"] for s in systems for k in s.get("skills", [])}
    for i, s in enumerate(schools):
        if not isinstance(s, dict) or not _ID.match(str(s.get("id", ""))) or s["id"] in seen:
            errors.append(f"schools[{i}] needs a unique id")
            continue
        seen.add(s["id"])
        if s.get("skill") and skills is not None and s["skill"] not in skills:
            errors.append(f"school {s['id']}: no skill {s['skill']} in the systems that use this module")
    params = module.get("params", {})
    roles: list = []
    if not isinstance(params, dict) or not params:
        errors.append("params must name at least one parameter")
        params = {}
    for pid, spec in params.items():
        if not _NAME.match(str(pid)) or not isinstance(spec, dict):
            errors.append(f"params.{pid}: a name and an object")
            continue
        if not (_number(spec.get("min", 0)) and _number(spec.get("max", 0)) and spec.get("min", 0) <= spec.get("max", 0)):
            errors.append(f"params.{pid}: min and max must be numbers, min at most max")
        if "role" in spec:
            if spec["role"] not in ROLES:
                errors.append(f"params.{pid}.role must be one of {ROLES}")
            roles.append(spec["role"])
    if len(roles) != len(set(roles)):
        errors.append("each role belongs to one parameter")
    deliveries = module.get("deliveries", {})
    if not isinstance(deliveries, dict) or not deliveries or set(deliveries) - set(DELIVERIES):
        errors.append(f"deliveries maps some of {DELIVERIES} to their settings")
        deliveries = {}
    for did, d in deliveries.items():
        errors += _formula(f"deliveries.{did}.cost", (d or {}).get("cost", "1"), {"level", "count"})
        for key in ("reach", "range", "speed"):
            if key in (d or {}) and not (_number(d[key]) and d[key] > 0):
                errors.append(f"deliveries.{did}.{key} must be above 0")
    shapes = module.get("shapes", {})
    if not isinstance(shapes, dict) or set(shapes) - set(SHAPES):
        errors.append(f"shapes maps some of {SHAPES} to their settings")
    else:
        angle = shapes.get("cone", {}).get("angle", tuning.current("magic.cone_angle"))
        if "cone" in shapes and not (_number(angle) and 0 < angle <= 360):
            errors.append("shapes.cone.angle must be 1 to 360 degrees")
        width = shapes.get("line", {}).get("width", tuning.current("magic.line_width"))
        if "line" in shapes and not (_number(width) and width > 0):
            errors.append("shapes.line.width must be above 0")
    cost = module.get("cost", {})
    errors += _formula("cost.effect", (cost or {}).get("effect", "base_cost"), {"base_cost", "level"} | param_names(module))
    errors += _formula("cost.spell", (cost or {}).get("spell", "effects * delivery"), {"effects", "delivery", "count", "level"})
    casting = module.get("casting", {}) or {}
    cast_ok = None if caster is None else caster | {"skill", "cost"} | _resource_names(module)
    for key in ("chance", "fail_cost", "cooldown"):
        errors += _formula(f"casting.{key}", casting.get(key, "0"), cast_ok)
    if not (_number(casting.get("min_duration", 1)) and casting.get("min_duration", 1) >= 0):
        errors.append("casting.min_duration must be 0 or more")
    conc = casting.get("concentration")
    if conc is not None:
        if not isinstance(conc, dict) or not isinstance(conc.get("enabled", True), bool):
            errors.append("casting.concentration must be {enabled, attribute, skill, dc}")
        else:
            errors += _formula("casting.concentration.dc", conc.get("dc", "10"), {"damage"})
            errors += _check_target("casting.concentration", conc, systems)
    making = module.get("spellmaking")
    if making is not None:
        if not isinstance(making, dict):
            errors.append("spellmaking must be an object")
        else:
            for key in ("enabled", "known_effects"):
                if not isinstance(making.get(key, True), bool):
                    errors.append(f"spellmaking.{key} must be true or false")
            top = tuning.current("limits.spell_effects")
            if not (isinstance(making.get("max_effects", 1), int) and 1 <= making.get("max_effects", 1) <= top):
                errors.append(f"spellmaking.max_effects must be 1 to {top}")
            errors += _formula("spellmaking.price", making.get("price", "0"), None if caster is None else caster | {"cost"} | _resource_names(module))
            pay = making.get("pay_with", "")
            trackers = {t["id"] for s in systems for t in s.get("trackers", [])} | {str((res or {}).get("id", ""))}
            if pay and systems and pay not in trackers:
                errors.append(f"spellmaking.pay_with must be a tracker of the systems or empty, not {pay}")
    spells = module.get("spells", [])
    if not isinstance(spells, list):
        return errors + ["spells must be a list"]
    ids: set = set()
    for i, sp in enumerate(spells):
        sid = sp.get("id") if isinstance(sp, dict) else None
        if sid in ids:
            errors.append(f"spells[{i}]: duplicate id {sid}")
        ids.add(sid)
        errors += validate_spell(module, effects, sp, systems)
    return errors


def _check_target(where: str, spec: dict, systems: list[dict]) -> list[str]:
    """attribute and skill of a check must exist in each system."""
    errors = []
    for s in systems:
        if spec.get("attribute") and spec["attribute"] not in {a["id"] for a in s.get("attributes", [])}:
            errors.append(f"{where}: {s.get('system_id')} has no attribute {spec['attribute']}")
        if spec.get("skill") and spec["skill"] not in {k["id"] for k in s.get("skills", [])}:
            errors.append(f"{where}: {s.get('system_id')} has no skill {spec['skill']}")
    if not spec.get("attribute") and not spec.get("skill"):
        errors.append(f"{where} needs an attribute or a skill")
    return errors


def validate_spell(module: dict, effects: dict, spell: Any, systems: list[dict], max_effects: int | None = None) -> list[str]:
    if not isinstance(spell, dict):
        return ["a spell is an object"]
    where = f"spell {spell.get('id', '?')}"
    errors = []
    if not _ID.match(str(spell.get("id", ""))):
        errors.append(f"{where}: id must be lowercase letters, digits, underscores")
    if not isinstance(spell.get("name", ""), str) or not 1 <= len(spell.get("name", "")) <= tuning.current("limits.spell_name_chars"):
        errors.append(f"{where}: name must be 1 to {tuning.current('limits.spell_name_chars')} characters")
    if spell.get("school") and spell["school"] not in {s.get("id") for s in module.get("schools", []) if isinstance(s, dict)}:
        errors.append(f"{where}: school must be one of the module's schools")
    if spell.get("delivery", "self") not in (module.get("deliveries") or {}):
        errors.append(f"{where}: delivery must be one of {sorted(module.get('deliveries') or {})}")
    if spell.get("shape") and spell["shape"] not in (module.get("shapes") or {}):
        errors.append(f"{where}: shape must be one of {sorted(module.get('shapes') or {})}")
    if not _number(spell.get("level", 1)):
        errors.append(f"{where}: level must be a number")
    if not (isinstance(spell.get("tags", []), list) and all(isinstance(t, str) for t in spell.get("tags", []))):
        errors.append(f"{where}: tags must be a list of words")
    if not isinstance(spell.get("concentration", False), bool):
        errors.append(f"{where}: concentration must be true or false")
    for r in spell.get("requires", []) if isinstance(spell.get("requires", []), list) else [None]:
        if not (isinstance(r, dict) and _ID.match(str(r.get("item", ""))) and isinstance(r.get("consume", False), bool)):
            errors.append(f"{where}: requires holds {{item, consume}}")
    entries = spell.get("effects")
    top = max_effects if max_effects is not None else tuning.current("limits.spell_effects")
    if not isinstance(entries, list) or not 1 <= len(entries) <= top:
        return errors + [f"{where}: effects must be a list of 1 to {top}"]
    params = module.get("params") or {}
    caster = _caster_names(systems)
    for j, x in enumerate(entries):
        at = f"{where} effects[{j}]"
        e = _effect_def(effects, str((x or {}).get("effect", ""))) if isinstance(x, dict) else {}
        if not e:
            errors.append(f"{at}: unknown effect")
            continue
        if e.get("apply") not in CASTABLE:
            errors.append(f"{at}: {e['id']} ({e.get('apply')}) cannot be cast")
        given = x.get("params", {})
        if not isinstance(given, dict):
            errors.append(f"{at}: params must be an object")
            continue
        for pid, v in given.items():
            spec = params.get(pid)
            if spec is None:
                errors.append(f"{at}: no parameter {pid} in the module")
                continue
            vals = v if isinstance(v, list) else [v]
            if not (1 <= len(vals) <= 2 and all(_number(n) for n in vals) and vals[0] <= vals[-1]):
                errors.append(f"{at}.{pid}: a number or [low, high]")
            elif vals[0] < spec.get("min", 0) or vals[-1] > spec.get("max", 0):
                errors.append(f"{at}.{pid}: within {spec.get('min', 0)} to {spec.get('max', 0)}")
        save = x.get("save")
        if save is not None:
            if not isinstance(save, dict):
                errors.append(f"{at}: save must be {{attribute, skill, dc, on_save}}")
                continue
            errors += _check_target(f"{at}.save", save, systems)
            errors += _formula(f"{at}.save.dc", save.get("dc", "10"), None if caster is None else caster | {"cost"} | param_names(module) | _resource_names(module))
            if save.get("on_save", "half") not in ON_SAVE:
                errors.append(f"{at}.save.on_save must be one of {ON_SAVE}")
    return errors


# ------------------------------------------------------------------ authoring

def _modules():
    import rules_modules
    return rules_modules


def load(root: Path, module_id: str) -> tuple[dict, dict]:
    rm = _modules()
    module = rm.get(root, "magic", module_id)
    return module, rm.get(root, "effects", str(module.get("effects", "")))


def validate(root: Path, module_id: str, spell: dict) -> list[str]:
    module, effects = load(root, module_id)
    return validate_spell(module, effects, spell, _modules().used_by(root, "magic", module_id))


def save_spell(root: Path, module_id: str, spell: dict, role: str, overwrite: bool = False) -> dict:
    """The GM writes a spell into a magic module."""
    if role not in ("gm", "coding"):
        raise PermissionError("Only the gm or coding role writes spells")
    module, effects = load(root, module_id)
    errors = validate(root, module_id, spell)
    if errors:
        raise MagicError("; ".join(errors))
    spells = module.setdefault("spells", [])
    old = next((i for i, s in enumerate(spells) if s.get("id") == spell["id"]), None)
    if old is not None and not overwrite:
        raise MagicError(f"{spell['id']} exists; pass overwrite=true")
    if old is None:
        spells.append(copy.deepcopy(spell))
    else:
        spells[old] = copy.deepcopy(spell)
    _modules().save(root, "magic", module, role, overwrite=True)
    return {"saved": spell["id"], "module": module_id, "cost": round(spell_cost(module, effects, spell), 2)}


def preview(root: Path, module_id: str, spell: dict | str, sheet: dict | None = None) -> dict:
    """A spell's cost and school; with a character sheet, its chance, the resource, and whether it can pay."""
    module, effects = load(root, module_id)
    if isinstance(spell, str):
        spell = next((s for s in module.get("spells", []) if s.get("id") == spell), None) or {}
        if not spell:
            raise MagicError("no such spell in the module")
    out: dict[str, Any] = {"spell": spell.get("id"), "cost": round(spell_cost(module, effects, spell), 2),
                           "school": school_of(module, effects, spell), "problems": validate(root, module_id, spell)}
    if sheet is not None:
        caster = caster_values(sheet, module)
        res = module.get("resource") or {}
        out["chance"] = round(chance(module, effects, spell, caster), 2)
        out["fail_cost"] = round(fail_cost(module, effects, spell, caster), 2)
        if res.get("id") and res.get("enabled", True):
            out["resource"] = {"id": res["id"], "name": res.get("name", res["id"]), "current": caster[res["id"]], "max": caster[f"{res['id']}_max"]}
            out["can_pay"] = caster[res["id"]] >= out["cost"]
        if (module.get("spellmaking") or {}).get("enabled", False):
            out["price"] = round(price(module, effects, spell, caster), 2)
    return out


def vectors(root: Path) -> dict:
    """Shared cases: the Python and Godot suites both check tests/fixtures/magic_vectors.json."""
    rm = _modules()
    out: dict = {"format": 1, "cases": []}
    for p in sorted((Path(root) / "content" / "rules" / "magic").glob("*.json")):
        module = json.loads(p.read_text(encoding="utf-8"))
        effects = rm.get(root, "effects", module["effects"])
        systems = rm.used_by(root, "magic", module["module_id"])
        for system in systems or [{}]:
            attrs = [a["id"] for a in system.get("attributes", [])]
            skills = [k["id"] for k in system.get("skills", [])]
            for n, (base, rank, level) in enumerate(((10, 0, 1), (14, 2, 3), (18, 5, 8))):
                sheet = {"attributes": {a: base + i % 3 for i, a in enumerate(attrs)}, "skills": {k: rank for k in skills}, "level": level}
                caster = caster_values(sheet, module)
                for spell in module.get("spells", []):
                    out["cases"].append({"module": module["module_id"], "system": system.get("system_id", ""), "sheet": sheet, "spell": spell,
                                         "cost": spell_cost(module, effects, spell), "chance": chance(module, effects, spell, caster),
                                         "fail_cost": fail_cost(module, effects, spell, caster), "school": school_of(module, effects, spell),
                                         "resource_max": resource_max(module, caster), "price": price(module, effects, spell, caster)})
    return out
