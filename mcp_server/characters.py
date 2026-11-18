"""Character sheets: sheet systems, character templates, the NPC pool, and living sheets for agents.

Layout under content/characters/:
- systems/<system_id>.json: attributes, how they are generated, skills, archetypes, trackers, derived
  formulas, the mapping from sheet to runtime components, and the check rule (see dice.py).
- templates/<template_id>.json: an archetype within a system with its own tables and biases. Teams
  (any authoring role, agents included) draft templates; the GM approves them per campaign.
- npcs/<npc_id>.json: generated characters. Seeded, so the same template, seed, and generation settings
  give the same character. The GM approves them into a campaign's pool, or promotes them to the global pool.
- tables.json: the detail tables (personality facets, beliefs, likes, fears, quirks, appearance, history).

Approval is hash-pinned: `approvals[campaign]` (and `global`) hold the content hash the GM approved. Any
edit changes the hash, so the approval stops counting until the GM approves again.

Generation methods (system default; a template or a single call may override it):
- dice: roll `dice` per attribute (default 4d6dl1).
- array: hand out `values`, highest first, along the archetype's priorities, then the rest at random.
- point_buy: start every attribute at `base` and spend `budget` points, weighted toward priorities.
- manual: take `attributes` as given.
Then every method may redistribute: `transfers` [[from, to, points]] move points (never below `floor`),
`assign` {attribute: points} spends the `pool`, and pool points left over go to the first attribute not
assigned yet, up to `cap`, spilling into the next. Missing or NaN values count as 0.

A living sheet (content/agents/sheets/<agent_id>/, snapshotted by checkpoints with other agent state) is
what an agent plays from. It is split into files by who may write them: sheet.json (canon: the sheet,
GM overrides, imposed facts, significant memories; the agent only reads it, the GM and Director write it),
body.json (what the game reports: health, effects, current attributes), and three logs the agent can only
append to (journal, monologue, activity), which the GM and Director may amend. `brief()` renders all of
it as the character description the agent plays.
"""
from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

import advancement
import appearance
import dice
import world_lock
import tuning

AUTHOR_ROLES = ("art", "gm", "coding", "director", "agent")
STATUSES = ("draft", "submitted", "approved", "rejected", "quarantined")
METHODS = ("dice", "array", "point_buy", "manual")
_ID = re.compile(r"^[a-z][a-z0-9_]{1,48}$")
_CAMPAIGN = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
REVIEW_KEYS = ("status", "approvals", "global", "history", "review")
NOTE_KINDS = ("memory", "event", "opinion", "change_of_heart", "goal")
OVERRIDE_PREFIXES = ("attributes.", "skills.", "trackers.", "detail.facets.", "detail.values.", "name", "facts")


class CharacterError(ValueError):
    pass


# ------------------------------------------------------------------ storage

def base(root: Path) -> Path:
    return Path(root) / "content" / "characters"


def _path(root: Path, kind: str, item_id: str) -> Path:
    if not _ID.match(str(item_id)):
        raise CharacterError(f"Invalid id: {item_id!r} (lowercase letters, digits, underscores)")
    return base(root) / kind / f"{item_id}.json"


def _read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _get(root: Path, kind: str, item_id: str) -> dict:
    p = _path(root, kind, item_id)
    if not p.exists():
        raise CharacterError(f"Unknown {kind[:-1]}: {item_id}")
    return _read(p)


def _list(root: Path, kind: str) -> list[dict]:
    d = base(root) / kind
    return [_read(p) for p in sorted(d.glob("*.json"))] if d.is_dir() else []


def tables(root: Path) -> dict:
    return _read(base(root) / "tables.json")


def content_hash(item: dict) -> str:
    body = {k: v for k, v in item.items() if k not in REVIEW_KEYS}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def campaign_id(root: Path, campaign: str | None = None) -> str:
    """The campaign to approve for: as given, else the active lore world, else "default"."""
    if campaign:
        if not _CAMPAIGN.match(campaign):
            raise CharacterError(f"Invalid campaign id: {campaign}")
        return campaign
    active = Path(root) / "content" / "lore" / "active.json"
    if active.exists():
        world = str(json.loads(active.read_text(encoding="utf-8")).get("world_id", ""))
        if _CAMPAIGN.match(world):
            return world
    return "default"


def approved_for(item: dict, campaign: str) -> bool:
    h = content_hash(item)
    return item.get("status") == "approved" and (item.get("approvals", {}).get(campaign) == h or item.get("global") == h)


def _author(role: str) -> str:
    if role not in AUTHOR_ROLES:
        raise PermissionError(f"Authoring needs one of the roles {AUTHOR_ROLES}")
    return role


# ------------------------------------------------------------------ systems

def list_systems(root: Path) -> list[dict]:
    return [{"system_id": s["system_id"], "name": s.get("name"), "description": s.get("description"),
             "generation": s.get("generation"), "check_style": s.get("checks", {}).get("style")} for s in _list(root, "systems")]


def get_system(root: Path, system_id: str) -> dict:
    return _get(root, "systems", system_id)


def _schema_fields(root: Path, component: str) -> dict | None:
    p = Path(root) / "component_schemas" / f"{component}.json"
    if not p.exists():
        return None
    s = _read(p)
    return s.get("fields") or s.get("properties") or {}


def validate_system(root: Path, system: Any) -> list[str]:
    if not isinstance(system, dict):
        return ["a sheet system is a JSON object"]
    errors: list[str] = []
    if not _ID.match(str(system.get("system_id", ""))):
        errors.append("system_id must be lowercase letters, digits, underscores")
    attrs = system.get("attributes")
    if not isinstance(attrs, list) or not attrs or not all(isinstance(a, dict) and isinstance(a.get("id"), str) for a in attrs):
        return errors + ["attributes must be a list of {id, name, min, max}"]
    ids = [a["id"] for a in attrs]
    if len(set(ids)) != len(ids):
        errors.append("attribute ids repeat")
    for a in attrs:
        if not dice.number(a.get("min", 0)) <= dice.number(a.get("max", 0)):
            errors.append(f"attribute {a['id']}: min above max")
    skills = system.get("skills", [])
    skill_ids = [s.get("id") for s in skills if isinstance(s, dict)]
    for s in skills:
        if not isinstance(s, dict) or s.get("attribute") not in ids:
            errors.append(f"skill {s}: needs an id and one of the attributes")
    errors += validate_generation(system.get("generation", {}), ids)
    archetypes = system.get("archetypes", [])
    for a in archetypes:
        if not isinstance(a, dict) or not _ID.match(str(a.get("id", ""))):
            errors.append(f"archetype {a}: needs an id")
            continue
        for p in a.get("priorities", []):
            if p not in ids:
                errors.append(f"archetype {a['id']}: unknown priority {p}")
        for s in a.get("skills", []):
            if s not in skill_ids:
                errors.append(f"archetype {a['id']}: unknown skill {s}")
    numbers = {k for a in archetypes if isinstance(a, dict) for k in (a.get("numbers") or {})}
    names = set(ids) | set(skill_ids) | numbers | {"level"} | {t.get("id") for t in system.get("trackers", []) if isinstance(t, dict)}
    derived = system.get("derived", {})
    for key, formula in derived.items() if isinstance(derived, dict) else []:
        try:
            unknown = dice.formula_names(formula) - names
        except dice.DiceError as exc:
            errors.append(f"derived {key}: {exc}")
            continue
        if unknown:
            errors.append(f"derived {key}: unknown names {sorted(unknown)}")
        names.add(key)
    for t in system.get("trackers", []):
        if isinstance(t, dict) and "start_formula" in t:
            try:
                unknown = dice.formula_names(t["start_formula"]) - names
                if unknown:
                    errors.append(f"tracker {t.get('id')}: unknown names {sorted(unknown)}")
            except dice.DiceError as exc:
                errors.append(f"tracker {t.get('id')}: {exc}")
    for target, formula in (system.get("components") or {}).items():
        comp, _, field = str(target).partition(".")
        fields = _schema_fields(root, comp)
        if fields is None or (fields and field not in fields):
            errors.append(f"components {target}: no such component field")
        try:
            unknown = dice.formula_names(formula) - names
            if unknown:
                errors.append(f"components {target}: unknown names {sorted(unknown)}")
        except dice.DiceError as exc:
            errors.append(f"components {target}: {exc}")
    checks = system.get("checks", {})
    style = checks.get("style") if isinstance(checks, dict) else None
    if style not in ("total", "pool"):
        errors.append("checks.style must be total or pool")
    elif style == "total":
        errors += [f"checks.dice: {e}" for e in dice.validate_dice(checks.get("dice", "1d20"))]
        for key in ("attribute_mod", "skill_mod"):
            try:
                dice.parse_formula(checks.get(key, "0"))
            except dice.DiceError as exc:
                errors.append(f"checks.{key}: {exc}")
    elif not (2 <= int(dice.number(checks.get("sides", tuning.current("sheets.default_pool_sides")))) <= tuning.current("limits.pool_sides")
              and 1 <= int(dice.number(checks.get("success_at", tuning.current("sheets.default_success_at"))))
              <= int(dice.number(checks.get("sides", tuning.current("sheets.default_pool_sides"))))):
        errors.append(f"checks: pool needs sides 2-{tuning.current('limits.pool_sides')} and success_at within the die")
    import rules_modules  # late import: rules_modules -> items -> dice only, but keep characters light
    return errors + advancement.validate(system) + rules_modules.validate_system_modules(root, system)


def validate_generation(gen: Any, ids: list[str]) -> list[str]:
    if not isinstance(gen, dict):
        return ["generation must be an object"]
    errors = []
    method = gen.get("method", "dice")
    if method not in METHODS:
        errors.append(f"generation.method must be one of {METHODS}")
    if method == "dice":
        errors += [f"generation.dice: {e}" for e in dice.validate_dice(gen.get("dice", "4d6dl1"))]
    if method == "array" and not (isinstance(gen.get("values"), list) and len(gen["values"]) == len(ids)):
        errors.append("generation.values must hold one number per attribute")
    if method == "point_buy" and not 0 <= dice.number(gen.get("budget", 0)) <= tuning.current("limits.point_budget"):
        errors.append(f"generation.budget must be 0 to {tuning.current('limits.point_budget')}")
    if not 0 <= dice.number(gen.get("pool", 0)) <= tuning.current("limits.generation_pool"):
        errors.append(f"generation.pool must be 0 to {tuning.current('limits.generation_pool')}")
    for key in ("assign",):
        if key in gen and not (isinstance(gen[key], dict) and all(k in ids for k in gen[key])):
            errors.append(f"generation.{key} must map attributes to points")
    for t in gen.get("transfers", []) or []:
        if not (isinstance(t, list) and len(t) == 3 and t[0] in ids and t[1] in ids):
            errors.append("generation.transfers entries are [from, to, points]")
    return errors


def save_system(root: Path, system: dict, role: str, overwrite: bool = False) -> dict:
    """Sheet systems are rules: only the gm and coding roles change them."""
    if role not in ("gm", "coding"):
        raise PermissionError("Only the gm or coding role saves sheet systems")
    errors = validate_system(root, system)
    if errors:
        raise CharacterError("; ".join(errors))
    p = _path(root, "systems", system["system_id"])
    if p.exists() and not overwrite:
        raise CharacterError(f"{system['system_id']} exists; pass overwrite=true")
    _write(p, system)
    return {"saved": system["system_id"]}


# --------------------------------------------------------------- generation

def redistribute(values: dict, order: list[str], gen: dict, limits: dict) -> tuple[dict, dict]:
    """Apply transfers, assignments, and the leftover pool. Returns (values, log)."""
    vals = {k: dice.number(values.get(k)) for k in order}
    cap = dice.number(gen.get("cap", max(dice.number(limits[k][1]) for k in order)))
    floor = dice.number(gen.get("floor", min(dice.number(limits[k][0]) for k in order)))
    pool = max(0.0, dice.number(gen.get("pool", 0)))
    log: dict[str, Any] = {"transfers": [], "assigned": {}, "auto": {}, "unspent": 0}
    for t in gen.get("transfers", []) or []:
        src, dst, n = t[0], t[1], max(0.0, dice.number(t[2]))
        moved = min(n, max(0.0, vals[src] - floor), max(0.0, cap - vals[dst]))
        vals[src] -= moved
        vals[dst] += moved
        log["transfers"].append([src, dst, moved])
    assigned = set()
    for attr, n in (gen.get("assign") or {}).items():
        give = min(max(0.0, dice.number(n)), pool, max(0.0, cap - vals[attr]))
        vals[attr] += give
        pool -= give
        assigned.add(attr)
        log["assigned"][attr] = give
    for attr in [a for a in order if a not in assigned] + [a for a in order if a in assigned]:
        if pool <= 0:
            break
        give = min(pool, max(0.0, cap - vals[attr]))
        if give > 0:
            vals[attr] += give
            pool -= give
            log["auto"][attr] = log["auto"].get(attr, 0) + give
    log["unspent"] = pool
    return {k: int(v) if float(v).is_integer() else v for k, v in vals.items()}, log


def generate_attributes(system: dict, gen: dict, priorities: list[str], rng) -> tuple[dict, dict]:
    attrs = system["attributes"]
    ids = [a["id"] for a in attrs]
    limits = {a["id"]: (a.get("min", 0), a.get("max", tuning.current("sheets.default_attribute_max"))) for a in attrs}
    order = list(dict.fromkeys([p for p in priorities if p in ids] + ids))
    method = gen.get("method", "dice")
    log: dict[str, Any] = {"method": method}
    if method == "dice":
        expr = gen.get("dice", "4d6dl1")
        rolls = {a: dice.roll(expr, rng) for a in ids}
        values = {a: r["total"] for a, r in rolls.items()}
        log["rolls"] = {a: r["text"] for a, r in rolls.items()}
    elif method == "array":
        rest = [a for a in ids if a not in priorities]
        rng.shuffle(rest)
        placement = [p for p in priorities if p in ids] + rest
        values = dict(zip(placement, sorted((dice.number(v) for v in gen["values"]), reverse=True)))
    elif method == "point_buy":
        values = {a: dice.number(gen.get("base", limits[a][0])) for a in ids}
        cap = dice.number(gen.get("cap", tuning.current("sheets.default_attribute_max")))
        top, listed = tuning.current("sheets.priority_weights")
        weights = {a: (top if a in priorities[:2] else listed if a in priorities else 1) for a in ids}
        budget = int(dice.number(gen.get("budget", 0)))
        for _ in range(budget):
            open_ = [a for a in ids if values[a] < cap]
            if not open_:
                break
            total = sum(weights[a] for a in open_)
            pick = rng.random() * total
            for a in open_:
                pick -= weights[a]
                if pick <= 0:
                    values[a] += 1
                    break
        log["budget"] = budget
    else:
        values = {a: dice.number((gen.get("attributes") or {}).get(a)) for a in ids}
    values, redistribution = redistribute(values, order, gen, limits)
    log["redistribution"] = redistribution
    clamped = {a: max(dice.number(limits[a][0]), min(dice.number(limits[a][1]), dice.number(v))) for a, v in values.items()}
    return {a: int(v) if float(v).is_integer() else v for a, v in clamped.items()}, log


def _pick(rng, seq, k=1):
    seq = list(seq)
    rng.shuffle(seq)
    return seq[:k]


def _facet(rng, bias: Any, lo=0, hi=100) -> int:
    if isinstance(bias, list) and len(bias) == 2:
        return int(rng.uniform(dice.number(bias[0]), dice.number(bias[1])))
    return int(max(lo, min(hi, rng.gauss((lo + hi) / 2, (hi - lo) / 5))))


def generate_detail(tab: dict, template: dict, rng) -> dict:
    biases = template.get("detail", {}) if isinstance(template.get("detail"), dict) else {}
    likes = tab["likes"]
    detail = {
        "facets": {f: _facet(rng, (biases.get("facets") or {}).get(f)) for f in tab["facets"]},
        "values": {v: _facet(rng, (biases.get("values") or {}).get(v), -50, 50) for v in tab["values"]},
        "likes": {cat: rng.choice(likes[cat]) for cat in _pick(rng, sorted(likes), tuning.current("characters.likes"))},
        "dislikes": {cat: rng.choice(likes[cat]) for cat in _pick(rng, sorted(likes), tuning.current("characters.dislikes"))},
        "fears": _pick(rng, biases.get("fears") or tab["fears"], rng.randint(*tuning.current("characters.fears"))),
        "quirks": _pick(rng, tab["quirks"], rng.randint(*tuning.current("characters.quirks"))),
        "habits": _pick(rng, tab["habits"], rng.randint(*tuning.current("characters.habits"))),
        "needs": {n: rng.randint(*tuning.current("characters.need_strength")) for n in _pick(rng, tab["needs"], tuning.current("characters.needs"))},
        "appearance": {k: rng.choice(v) for k, v in tab["appearance"].items()},
        "speech": rng.choice(biases.get("speech") or tab["speech"]),
        "voice_style": rng.choice(tab["voice"]["style"]),
        "history": {k: rng.choice(biases.get(k) or v) for k, v in tab["background"].items()},
        "age": rng.randint(*[int(dice.number(x)) for x in (biases.get("age") or tuning.current("characters.age"))]),
    }
    for k in ("likes", "dislikes"):
        detail[k] = {c: x for c, x in detail[k].items() if not (k == "dislikes" and detail["likes"].get(c) == x)}
    return detail


def _name(root: Path, tab: dict, template: dict, rng) -> str:
    names = template.get("names") or {}
    if isinstance(names.get("list"), list) and names["list"]:
        return str(rng.choice(names["list"]))
    race = names.get("race")
    if race:
        lore = Path(root) / "content" / "lore" / "tables.json"
        if lore.exists():
            t = json.loads(lore.read_text(encoding="utf-8")).get("races", {}).get(race)
            if t:
                syl = lambda: rng.choice(t["onset"]) + rng.choice(t["vowel"]) + rng.choice(t["coda"])  # noqa: E731
                return (syl() + (rng.choice(t["vowel"]) + rng.choice(t["coda"]) if rng.random() < tuning.current("characters.name_extra_syllable_chance") else "")).capitalize()
    return f"{rng.choice(tab['names']['given'])} {rng.choice(tab['names']['family'])}"


def derive(system: dict, sheet: dict) -> tuple[dict, dict]:
    """Derived values and runtime component values from a sheet."""
    names: dict[str, Any] = {**sheet["attributes"], **{s["id"]: 0 for s in system.get("skills", [])}, **sheet.get("skills", {}),
                             **sheet.get("numbers", {}), "level": sheet.get("level", 1),
                             **{k: v.get("value") for k, v in sheet.get("trackers", {}).items()}}
    derived = {}
    for key, formula in system.get("derived", {}).items():
        derived[key] = round(dice.evaluate(formula, names), 2)
        names[key] = derived[key]
    components: dict[str, dict] = {}
    for target, formula in system.get("components", {}).items():
        comp, _, field = target.partition(".")
        components.setdefault(comp, {})[field] = round(max(0.0, dice.evaluate(formula, names)), 2)
    if "health" in components and "max_health" in components["health"]:
        components["health"]["max_health"] = max(1.0, components["health"]["max_health"])
        components["health"]["current_health"] = components["health"]["max_health"]
    return derived, components


def _persona(system: dict, tab: dict, template: dict, sheet: dict) -> dict:
    d = sheet["detail"]
    strong = sorted(d["facets"].items(), key=lambda kv: -abs(kv[1] - 50))[:tuning.current("characters.persona_facets")]
    marked = tuning.current("characters.persona_threshold")
    traits = [tab["facets"][f]["high" if v >= 50 else "low"] for f, v in strong if abs(v - 50) >= marked]
    beliefs = [tab["values"][v]["holds" if s > 0 else "rejects"] for v, s in sorted(d["values"].items(), key=lambda kv: -abs(kv[1]))[:tuning.current("characters.persona_beliefs")] if abs(s) >= marked]
    f = d["facets"]
    moody = tuning.current("characters.mood_threshold")
    mood = "cheerful" if f.get("cheerfulness", 50) >= moody else "curt" if f.get("anger", 50) >= moody else "subdued" if f.get("melancholy", 50) >= moody else "neutral"
    arch = sheet.get("archetype_name") or sheet.get("archetype") or ""
    return {
        "name": sheet["name"],
        "personality": "; ".join(traits + beliefs) or "unremarkable",
        "background": f"{d['history']['upbringing'].capitalize()}. {d['history']['formative'].capitalize()}. Now {('a ' + arch.lower()) if arch else 'getting by'}.",
        "motivations": [d["history"]["ambition"]] + [f"needs to {n}" for n, s in sorted(d["needs"].items(), key=lambda kv: -kv[1])[:tuning.current("characters.persona_needs")]],
        "goals": list(template.get("goals", [])) or [d["history"]["ambition"]],
        "communication_style": f"{d['speech'].capitalize()}. Voice {d['voice_style']}.",
        "temperament": {"baseline_mood": mood, "irritability": round(f.get("anger", 50) / 100, 2)},
        "voice": {"style": d["voice_style"], "rate": round(tuning.current("characters.voice_rate_base") + f.get("energy", 50) / tuning.current("characters.voice_facet_scale"), 2),
                  "pitch": int((f.get("confidence", 50) - 50) / tuning.current("characters.voice_pitch_step")),
                  "volume": round(tuning.current("characters.voice_volume_base") + f.get("assertiveness", 50) / tuning.current("characters.voice_facet_scale"), 2)},
        "reflex_lines": template.get("reflex_lines") or system.get("reflex_lines", {}),
    }


def generate_npc(root: Path, template: dict, seed: int, generation: dict | None = None, appearance_tags: dict | None = None) -> dict:
    """Build one character from a template. Pure: the same inputs give the same character."""
    system = get_system(root, template["system_id"])
    tab = tables(root)
    rng = dice.rng_for(seed, f"npc:{template['template_id']}")
    archetype = next((a for a in system.get("archetypes", []) if a["id"] == template.get("archetype")), {})
    gen = {**system.get("generation", {}), **(template.get("generation") or {}), **(generation or {})}
    priorities = list(template.get("priorities") or archetype.get("priorities") or [])
    attributes, gen_log = generate_attributes(system, gen, priorities, rng)
    level_range = template.get("level", [1, 1])
    level = rng.randint(int(dice.number(level_range[0])), int(dice.number(level_range[-1])))
    max_rank = int(dice.number(system.get("max_skill_rank", tuning.current("sheets.default_max_skill_rank"))))
    skills: dict[str, int] = {}
    tmpl_skills = template.get("skills", {}) if isinstance(template.get("skills"), dict) else {}
    lo, hi = (tmpl_skills.get("ranks") or [1, 2])[:2]
    for s in list(dict.fromkeys(archetype.get("skills", []) + list(tmpl_skills.get("pick", [])))):
        skills[s] = min(max_rank, rng.randint(int(lo), int(hi)) + (1 if s in archetype.get("skills", []) else 0))
    sheet: dict[str, Any] = {
        "system_id": system["system_id"], "template_id": template["template_id"], "seed": seed,
        "archetype": archetype.get("id", ""), "archetype_name": archetype.get("name", ""), "level": level,
        "attributes": attributes, "skills": skills, "numbers": dict(archetype.get("numbers") or {}),
        "gifts": list(archetype.get("gifts", [])), "generation_log": gen_log,
        "blueprint_id": template.get("blueprint_id", ""), "faction": template.get("faction", ""),
        "gear": list(template.get("gear", [])),
        "spells": list(dict.fromkeys(list(archetype.get("spells", [])) + list(template.get("spells", [])))),
        "outfit": [dict(x) for x in template.get("outfit", [])],
        "proficiencies": dict(archetype.get("proficiencies") or {}),
    }
    sheet["name"] = _name(root, tab, template, rng)
    sheet["detail"] = generate_detail(tab, template, rng)
    names = {**attributes, **skills, **sheet["numbers"], "level": level}
    sheet["trackers"] = {}
    for t in system.get("trackers", []):
        start = dice.evaluate(t["start_formula"], names) if "start_formula" in t else dice.number(t.get("start", t.get("min", 0)))
        sheet["trackers"][t["id"]] = {"value": max(dice.number(t.get("min", 0)), min(dice.number(t.get("max", start)), start)),
                                      "min": t.get("min", 0), "max": t.get("max")}
    sheet["derived"], sheet["components"] = derive(system, sheet)
    sheet["persona"] = _persona(system, tab, template, sheet)
    if appearance.has_catalog(root):
        # Its own stream: adding looks never changes the rolls above.
        catalog = appearance.get_catalog(root)
        # The template's tag filter decides which parts fit; without one, the caller's (the campaign's) does.
        tags = template.get("appearance_tags") or appearance_tags
        sheet["appearance"] = appearance.from_detail(catalog, sheet["detail"], dice.rng_for(seed, f"look:{template['template_id']}"), tags)
        sheet["appearance_text"] = appearance.describe(catalog, sheet["appearance"])
    return sheet


# ---------------------------------------------------------------- templates

def list_templates(root: Path, campaign: str | None = None) -> list[dict]:
    camp = campaign_id(root, campaign)
    return [{"template_id": t["template_id"], "name": t.get("name"), "system_id": t.get("system_id"), "archetype": t.get("archetype"),
             "status": t.get("status", "draft"), "approved_here": approved_for(t, camp), "author": t.get("author")}
            for t in _list(root, "templates")]


def get_template(root: Path, template_id: str) -> dict:
    return _get(root, "templates", template_id)


def _check_outfit(root: Path, system: dict, outfit: Any) -> list[str]:
    """Pieces a character wears when it appears: [{base, side?, chance?, tier?}] from the system's items module.
    A sided base without a side rolls each side on its own, so a character may wear one boot (docs/ITEMS.md)."""
    import rules_modules
    mid = (system.get("modules") or {}).get("items")
    module = rules_modules.get(root, "items", mid) if mid else {}
    bases = {b["id"]: b for b in module.get("bases", [])}
    tiers = {t.get("id") for t in module.get("tiers", [])}
    top = tuning.current("limits.outfit_pieces")
    if not isinstance(outfit, list) or len(outfit) > top:
        return [f"outfit must be a list of up to {top} pieces"]
    errors = []
    for i, x in enumerate(outfit):
        b = bases.get(x.get("base")) if isinstance(x, dict) else None
        if b is None:
            errors.append(f"outfit[{i}]: base must be a base of {mid or 'the system items module'}")
            continue
        if "side" in x and (x["side"] not in ("l", "r") or not b.get("sided")):
            errors.append(f"outfit[{i}]: side is l or r, for sided pieces only")
        if not (isinstance(x.get("chance", 1), (int, float)) and 0 <= x.get("chance", 1) <= 1):
            errors.append(f"outfit[{i}]: chance must be 0 to 1")
        if x.get("tier") and x["tier"] not in tiers:
            errors.append(f"outfit[{i}]: tier must be one of {sorted(tiers)}")
    return errors


def validate_template(root: Path, template: Any) -> list[str]:
    if not isinstance(template, dict):
        return ["a template is a JSON object"]
    errors = []
    if not _ID.match(str(template.get("template_id", ""))):
        errors.append("template_id must be lowercase letters, digits, underscores")
    try:
        system = get_system(root, str(template.get("system_id", "")))
    except CharacterError as exc:
        return errors + [str(exc)]
    ids = [a["id"] for a in system["attributes"]]
    skill_ids = [s["id"] for s in system.get("skills", [])]
    if template.get("archetype") and template["archetype"] not in [a["id"] for a in system.get("archetypes", [])]:
        errors.append(f"unknown archetype {template['archetype']}")
    for p in template.get("priorities", []) or []:
        if p not in ids:
            errors.append(f"unknown priority attribute {p}")
    if "generation" in template:
        errors += validate_generation({**system.get("generation", {}), **template["generation"]}, ids)
    for s in (template.get("skills") or {}).get("pick", []):
        if s not in skill_ids:
            errors.append(f"unknown skill {s}")
    lv = template.get("level", [1, 1])
    if not (isinstance(lv, list) and 1 <= len(lv) <= 2 and all(isinstance(x, int) and 1 <= x <= tuning.current("limits.advancement_levels") for x in lv) and lv[0] <= lv[-1]):
        errors.append(f"level must be [min, max] within 1-{tuning.current('limits.advancement_levels')}")
    if template.get("outfit") is not None:
        errors += _check_outfit(root, system, template["outfit"])
    if template.get("spells"):
        mid = (system.get("modules") or {}).get("magic")
        import rules_modules  # late import: rules_modules -> items -> dice only
        known = {sp.get("id") for sp in rules_modules.get(root, "magic", mid).get("spells", [])} if mid else set()
        if not isinstance(template["spells"], list) or set(map(str, template["spells"])) - known:
            errors.append(f"spells must be spells of the system's magic module: {sorted(known)}")
    bp = template.get("blueprint_id")
    if bp and not (Path(root) / "content" / "blueprints" / f"{bp}.json").exists():
        errors.append(f"unknown blueprint {bp}")
    tab = tables(root)
    detail = template.get("detail", {}) or {}
    for group, known in (("facets", tab["facets"]), ("values", tab["values"])):
        for k, v in (detail.get(group) or {}).items():
            if k not in known or not (isinstance(v, list) and len(v) == 2):
                errors.append(f"detail.{group}.{k}: unknown, or not [low, high]")
    if template.get("schedule") is not None:  # the routine its cast characters follow by default
        import quests  # late import: quests -> agent_runtime -> characters
        sched = template["schedule"]
        if not isinstance(sched, dict) or set(sched) - {"routine", "places", "blocks"}:
            errors.append("schedule must be {routine, places?, blocks?}")
        else:
            errors += [f"schedule: {e}" for e in quests.validate_schedule(root, str(sched.get("routine", "")), sched.get("places"), sched.get("blocks"))]
    if template.get("appearance_tags") is not None and appearance.has_catalog(root):
        errors += [f"appearance_tags: {e}" for e in appearance.validate_filter(appearance.get_catalog(root), template["appearance_tags"])]
    text = json.dumps(template)
    if len(text) > tuning.current("limits.template_bytes"):
        errors.append(f"template is over {tuning.current('limits.template_bytes')} bytes")
    return errors


def save_template(root: Path, template: dict, role: str, overwrite: bool = False) -> dict:
    """Draft or edit a template (any authoring role). Saving returns it to draft; approvals stop matching."""
    _author(role)
    errors = validate_template(root, template)
    if errors:
        raise CharacterError("; ".join(errors))
    p = _path(root, "templates", template["template_id"])
    old = _read(p) if p.exists() else None
    if old and not overwrite:
        raise CharacterError(f"{template['template_id']} exists; pass overwrite=true")
    item = {k: v for k, v in template.items() if k not in REVIEW_KEYS}
    item.update({"author": (old or {}).get("author", role), "status": "draft",
                 "approvals": (old or {}).get("approvals", {}), "global": (old or {}).get("global"),
                 "history": ((old or {}).get("history", []) + [{"action": "edited" if old else "drafted", "by": role}])[-tuning.current("limits.history_kept"):]})
    _write(p, item)
    return {"template_id": item["template_id"], "status": "draft", "hash": content_hash(item)}


def submit(root: Path, kind: str, item_id: str, role: str, note: str = "") -> dict:
    _author(role)
    p = _path(root, kind, item_id)
    item = _get(root, kind, item_id)
    if item.get("status") in ("quarantined",):
        raise CharacterError(f"{item_id} is quarantined; only the GM can release it")
    item["status"] = "submitted"
    item["history"] = (item.get("history", []) + [{"action": "submitted", "by": role, "note": note[:tuning.current("limits.review_note")]}])[-tuning.current("limits.history_kept"):]
    _write(p, item)
    return {"id": item_id, "status": "submitted"}


def review_template(root: Path, template_id: str, samples: int = 5, seed: int = 1) -> dict:
    """What the GM looks at before deciding: validation, and sample characters with their briefs."""
    t = get_template(root, template_id)
    problems = validate_template(root, t)
    out: dict[str, Any] = {"template_id": template_id, "status": t.get("status"), "hash": content_hash(t),
                           "problems": problems, "approvals": t.get("approvals", {}), "global": t.get("global") == content_hash(t)}
    if not problems:
        system = get_system(root, t["system_id"])
        out["samples"] = []
        for i in range(max(1, min(tuning.current("limits.review_samples"), samples))):
            npc = generate_npc(root, t, seed * 1000 + i)
            out["samples"].append({"name": npc["name"], "attributes": npc["attributes"], "skills": npc["skills"],
                                   "components": npc["components"], "brief": brief({**npc, "journal": {}}, system)[:tuning.current("characters.sample_brief_chars")]})
        out["attribute_ranges"] = {a: [min(s["attributes"][a] for s in out["samples"]), max(s["attributes"][a] for s in out["samples"])]
                                   for a in out["samples"][0]["attributes"]}
    return out


def decide(root: Path, kind: str, item_id: str, decision: str, role: str, campaign: str | None = None, note: str = "") -> dict:
    """GM decision: approve (for a campaign), promote (to the global pool), reject, quarantine, or release."""
    if role != "gm":
        raise PermissionError("Only the gm role approves, rejects, or quarantines characters")
    p = _path(root, kind, item_id)
    item = _get(root, kind, item_id)
    camp = campaign_id(root, campaign)
    h = content_hash(item)
    if decision in ("approve", "promote"):
        if kind == "looks":  # a look joins a campaign only if its parts fit that campaign's tags; the global pool has no filter
            problems = appearance.validate_look(root, item, appearance.campaign_tags(root, camp) if decision == "approve" else None)
        else:
            problems = (validate_template if kind == "templates" else validate_npc)(root, item)
        if problems:
            raise CharacterError("cannot approve: " + "; ".join(problems))
        if kind == "npcs" and not item.get("template_id", "").startswith("manual") and _path(root, "templates", item["template_id"]).exists():
            tmpl = get_template(root, item["template_id"])
            if not (approved_for(tmpl, camp) or (decision == "promote" and tmpl.get("global") == content_hash(tmpl))):
                raise CharacterError(f"template {item['template_id']} is not approved for {camp}")
        item["status"] = "approved"
        if decision == "approve":
            item.setdefault("approvals", {})[camp] = h
        else:
            item["global"] = h
    elif decision == "reject":
        item["status"] = "rejected"
        item.get("approvals", {}).pop(camp, None)
    elif decision == "quarantine":
        item["status"] = "quarantined"
        item["approvals"], item["global"] = {}, None
    elif decision == "release":
        item["status"] = "draft"
    else:
        raise CharacterError("decision must be approve, promote, reject, quarantine, or release")
    item["history"] = (item.get("history", []) + [{"action": decision, "by": role, "campaign": camp, "note": note[:tuning.current("limits.review_note")], "hash": h}])[-tuning.current("limits.history_kept"):]
    _write(p, item)
    return {"id": item_id, "status": item["status"], "campaign": camp, "hash": h}


# --------------------------------------------------------------------- NPCs

def validate_npc(root: Path, npc: Any) -> list[str]:
    if not isinstance(npc, dict):
        return ["an NPC is a JSON object"]
    errors = []
    if not _ID.match(str(npc.get("npc_id", ""))):
        errors.append("npc_id must be lowercase letters, digits, underscores")
    try:
        system = get_system(root, str(npc.get("system_id", "")))
    except CharacterError as exc:
        return errors + [str(exc)]
    for a in system["attributes"]:
        v = npc.get("attributes", {}).get(a["id"])
        if not isinstance(v, (int, float)) or not a.get("min", -1e9) <= v <= a.get("max", 1e9):
            errors.append(f"attribute {a['id']} missing or outside {a.get('min')}-{a.get('max')}")
    for comp, values in (npc.get("components") or {}).items():
        fields = _schema_fields(root, comp) or {}
        for field, v in values.items():
            spec = fields.get(field, {})
            lo = spec.get("min", spec.get("minimum"))
            if lo is not None and dice.number(v) < lo:
                errors.append(f"component {comp}.{field}={v} is below {lo}")
    if not str(npc.get("name", "")).strip():
        errors.append("the character needs a name")
    if npc.get("appearance") is not None and appearance.has_catalog(root):
        errors += [f"appearance: {e}" for e in appearance.validate_spec(appearance.get_catalog(root), npc["appearance"])]
    return errors


def generate(root: Path, template_id: str, count: int = 1, seed: int = 1, campaign: str | None = None,
             generation: dict | None = None, role: str = "", preview: bool = False, look_id: str = "") -> dict:
    """Generate characters from a template. Saved as drafts for GM review unless preview is set.
    The template must be approved for the campaign; a GM may preview any template."""
    camp = campaign_id(root, campaign)
    t = get_template(root, template_id)
    if not approved_for(t, camp) and not (preview and role == "gm"):
        raise CharacterError(f"template {template_id} is not approved for campaign {camp}")
    if generation:
        problems = validate_generation({**get_system(root, t["system_id"]).get("generation", {}), **generation},
                                       [a["id"] for a in get_system(root, t["system_id"])["attributes"]])
        if problems:
            raise CharacterError("; ".join(problems))
    if not preview:
        _author(role)
    look = None
    if look_id:
        look = get_look(root, look_id)
        if not approved_for(look, camp):
            raise CharacterError(f"look {look_id} is not approved for campaign {camp}")
        problems = appearance.validate_look(root, look, appearance.campaign_tags(root, camp))  # a global look may not fit here
        if problems:
            raise CharacterError(f"look {look_id}: " + "; ".join(problems))
    existing = {n["name"] for n in _list(root, "npcs") if campaign_id(root, n.get("campaign")) == camp}
    made = []
    for i in range(max(1, min(tuning.current("limits.npc_batch"), int(count)))):
        s = int(seed) + i
        sheet = generate_npc(root, t, s, generation, appearance.campaign_tags(root, camp) if appearance.has_catalog(root) else None)
        if look is not None:
            sheet["appearance"] = copy.deepcopy(look["spec"])
            sheet["appearance_text"] = appearance.describe(appearance.get_catalog(root), look["spec"])
            sheet["look_id"] = look_id
        bump = 0
        while sheet["name"] in existing and bump < 20:
            bump += 1
            sheet["name"] = f"{sheet['name']} {['II', 'III', 'IV', 'V'][min(bump - 1, 3)]}" if bump < 5 else f"{sheet['name']} {bump}"
            sheet["persona"]["name"] = sheet["name"]
        existing.add(sheet["name"])
        npc_id = re.sub(r"[^a-z0-9_]", "_", f"{template_id}_{s}".lower())[:48]
        npc = {"npc_id": npc_id, "format": 1, "campaign": camp, "template_hash": content_hash(t), **sheet,
               "status": "draft", "author": role or "preview", "approvals": {}, "global": None,
               "history": [{"action": "generated", "by": role or "preview"}]}
        if not preview:
            p = _path(root, "npcs", npc_id)
            if p.exists():
                raise CharacterError(f"{npc_id} exists; use another seed")
            _write(p, npc)
        made.append(npc if preview else {"npc_id": npc_id, "name": npc["name"], "archetype": npc["archetype"], "level": npc["level"]})
    return {"campaign": camp, "template_id": template_id, "preview": preview, "characters": made}


def get_npc(root: Path, npc_id: str) -> dict:
    return _get(root, "npcs", npc_id)


def pool(root: Path, campaign: str | None = None, system_id: str = "", archetype: str = "", faction: str = "",
         text: str = "", include_drafts: bool = False) -> list[dict]:
    """The characters a campaign may use: approved for it or promoted to the global pool."""
    camp = campaign_id(root, campaign)
    out = []
    for n in _list(root, "npcs"):
        ok = approved_for(n, camp)
        if not ok and not (include_drafts and n.get("status") in ("draft", "submitted")):
            continue
        if (system_id and n.get("system_id") != system_id) or (archetype and n.get("archetype") != archetype) or (faction and n.get("faction") != faction):
            continue
        if text and text.lower() not in json.dumps(n.get("detail", {})).lower() + n.get("name", "").lower():
            continue
        out.append({"npc_id": n["npc_id"], "name": n["name"], "system_id": n["system_id"], "archetype": n.get("archetype"),
                    "level": n.get("level"), "faction": n.get("faction"), "status": n.get("status"), "approved_here": ok,
                    "personality": n["persona"]["personality"][:tuning.current("characters.list_personality_chars")]})
    return out


# -------------------------------------------------------------------- looks

def get_look(root: Path, look_id: str) -> dict:
    return _get(root, "looks", look_id)


def save_look(root: Path, look: dict, role: str, overwrite: bool = False) -> dict:
    """Draft or edit a saved look (any authoring role). Saving returns it to draft; approvals stop matching."""
    _author(role)
    errors = appearance.validate_look(root, look)
    if errors:
        raise CharacterError("; ".join(errors))
    p = _path(root, "looks", look["look_id"])
    old = _read(p) if p.exists() else None
    if old and not overwrite:
        raise CharacterError(f"{look['look_id']} exists; pass overwrite=true")
    item = {"look_id": look["look_id"], "name": look["name"], "note": look.get("note", ""),
            "spec": appearance.normalize(appearance.get_catalog(root), look["spec"]),
            "author": (old or {}).get("author", role), "status": "draft", "approvals": (old or {}).get("approvals", {}),
            "global": (old or {}).get("global"), "history": ((old or {}).get("history", []) + [{"action": "edited" if old else "drafted", "by": role}])[-tuning.current("limits.history_kept"):]}
    _write(p, item)
    return {"look_id": item["look_id"], "status": "draft", "hash": content_hash(item)}


def looks(root: Path, campaign: str | None = None, include_waiting: bool = False) -> list[dict]:
    """Saved looks a campaign may use (approved for it or global); with include_waiting, also those awaiting review."""
    camp = campaign_id(root, campaign)
    catalog = appearance.get_catalog(root) if appearance.has_catalog(root) else None
    out = []
    for item in _list(root, "looks"):
        ok = approved_for(item, camp)
        if not ok and not (include_waiting and item.get("status") in ("draft", "submitted")):
            continue
        out.append({"look_id": item["look_id"], "name": item["name"], "author": item.get("author"), "status": item.get("status"),
                    "approved_here": ok, "note": item.get("note", ""),
                    "describe": appearance.describe(catalog, item["spec"]) if catalog and not appearance.validate_spec(catalog, item["spec"]) else "uses parts that are no longer approved"})
    return out


# ---------------------------------------------------------------- living sheets
#
# One folder per agent, content/agents/sheets/<agent_id>/, snapshotted by checkpoints with other agent
# state. Files are split by who may write them:
#
#   sheet.json       canon   agent: read only.    gm, director: read and write.
#                            The approved sheet, GM overrides, imposed facts, significant memories.
#   body.json        game    agent: read only.    Written from what Godot reports each turn:
#                            health, effects (buffs, debuffs, statuses), current attributes, trackers.
#   journal.json     notes   agent: append only.  gm, director: may amend or remove (the edit is logged).
#                            Memories, events, opinions, changes of heart, goals in the agent's words.
#   monologue.json   thought agent: append only.  Inner thoughts, one line a turn.
#   activity.json    log     agent: append only.  What it said and did, results, checks rolled for it.
#
# The agent side of this module can only call append_notes / append_log / write_body. Nothing an agent
# sends can change an entry already written. A log that grows past tuning.current("characters.log_rotate_lines") entries moves its
# older half to <name>.archive.json: history is kept, never edited. Logs are JSON documents (not JSON
# lines) because the checkpoint files provider snapshots .json files; a restore rolls them back with the world.

AGENT_LOGS = ("journal", "monologue", "activity")
CURATOR_ROLES = ("gm", "director")


def living_dir(root: Path, agent_id: str) -> Path:
    if not re.match(r"^[A-Za-z0-9_.-]{1,64}$", str(agent_id)) or ".." in str(agent_id):
        raise CharacterError(f"Invalid agent id: {agent_id}")
    return Path(root) / "content" / "agents" / "sheets" / agent_id


def _state_write(path: Path, data: dict) -> None:
    world_lock.check_path(path)
    _write(path, data)


def _log_path(root: Path, agent_id: str, log: str) -> Path:
    if log not in AGENT_LOGS:
        raise CharacterError(f"log must be one of {AGENT_LOGS}")
    return living_dir(root, agent_id) / f"{log}.json"


def _log_entries(path: Path) -> list[dict]:
    if not path.exists():
        return []
    world_lock.note_read(path)
    data = _read(path)
    return [e for e in data.get("entries", []) if isinstance(e, dict)]


def read_log(root: Path, agent_id: str, log: str, limit: int = 0) -> list[dict]:
    """Entries of one log, oldest first (the last `limit` when given). Removed entries are skipped."""
    out = [e for e in _log_entries(_log_path(root, agent_id, log)) if not e.get("removed")]
    return out[-limit:] if limit else out


def append_log(root: Path, agent_id: str, log: str, entry: dict, by: str = "agent") -> dict:
    """Append one entry. This is the only way anything reaches a log on the agent's behalf: earlier entries
    are carried over untouched. Logs are JSON documents so checkpoints snapshot and restore them."""
    p = _log_path(root, agent_id, log)
    entries = _log_entries(p)
    record = {"seq": (int(entries[-1].get("seq", 0)) + 1) if entries else 1, "by": by,
              **{k: v for k, v in entry.items() if k not in ("seq", "by", "removed")}}
    if not entries:
        archive = p.parent / f"{log}.archive.json"
        if archive.exists():
            record["seq"] = int(_log_entries(archive)[-1].get("seq", 0)) + 1
    if len(entries) >= tuning.current("characters.log_rotate_lines"):
        archive = p.parent / f"{log}.archive.json"
        half = len(entries) // 2
        _state_write(archive, {"format": 1, "entries": _log_entries(archive) + entries[:half]})
        entries = entries[half:]
    _state_write(p, {"format": 1, "entries": entries + [record]})
    return record


def edit_log(root: Path, agent_id: str, log: str, seq: int, role: str, text: str | None = None, reason: str = "") -> dict:
    """GM or Director correction of a log entry: amend its text, or remove it (text omitted). The edit itself
    is appended to the same log, so no change goes unrecorded."""
    if role not in CURATOR_ROLES:
        raise PermissionError(f"Only {CURATOR_ROLES} edit an agent's logs")
    p = _log_path(root, agent_id, log)
    entries = _log_entries(p)
    found = None
    for entry in entries:
        if int(entry.get("seq", -1)) == int(seq) and not entry.get("removed") and entry.get("kind") != "edit":
            found = dict(entry)
            if text is None:
                entry["removed"] = True
            else:
                entry["text"] = " ".join(str(text).split())[:tuning.current("characters.note_chars")]
                entry["amended_by"] = role
            break
    if found is None:
        raise CharacterError(f"no entry {seq} in {log}")
    _state_write(p, {"format": 1, "entries": entries})
    append_log(root, agent_id, log, {"kind": "edit", "target": int(seq), "action": "removed" if text is None else "amended",
                                     "was": str(found.get("text", ""))[:tuning.current("characters.note_chars")], "reason": reason[:tuning.current("characters.reason_chars")]}, by=role)
    return {"edited": found, "action": "removed" if text is None else "amended"}


def _fold_journal(entries: list[dict]) -> dict:
    """The journal as the brief uses it: lists per kind, and opinions folded into running scores."""
    journal: dict[str, Any] = {k: ([] if k != "opinion" else {}) for k in NOTE_KINDS}
    for e in entries:
        kind = e.get("kind")
        if kind == "opinion":
            about = str(e.get("about", ""))
            score = int(journal["opinion"].get(about, {"score": 0})["score"]) + int(dice.number(e.get("score_change", 0)))
            journal["opinion"][about] = {"score": max(-100, min(100, score)), "note": e.get("text", ""), "turn": e.get("turn", 0)}
        elif kind in journal:
            journal[kind].append({"text": e.get("text", ""), "about": e.get("about", ""), "importance": int(dice.number(e.get("importance", 2))),
                                  "turn": e.get("turn", 0), "seq": e.get("seq")})
    return journal


def load_canon(root: Path, agent_id: str) -> dict | None:
    """sheet.json alone: what the GM and Director edit."""
    p = living_dir(root, agent_id) / "sheet.json"
    if not p.exists():
        return None
    world_lock.note_read(p)
    return _read(p)


def load_living(root: Path, agent_id: str) -> dict | None:
    """Everything the character is right now, assembled from its files (nothing is written)."""
    sheet = load_canon(root, agent_id)
    if sheet is None:
        return None
    body_path = living_dir(root, agent_id) / "body.json"
    sheet["body"] = _read(body_path) if body_path.exists() else {}
    sheet["journal"] = _fold_journal(read_log(root, agent_id, "journal"))
    sheet["monologue"] = read_log(root, agent_id, "monologue", tuning.current("characters.brief_thoughts"))
    sheet["activity"] = read_log(root, agent_id, "activity", tuning.current("characters.brief_activity_read"))
    return sheet


def create_living(root: Path, agent_id: str, npc: dict) -> dict:
    canon = {k: copy.deepcopy(v) for k, v in npc.items() if k not in REVIEW_KEYS + ("author", "template_hash")}
    canon.update({"agent_id": agent_id, "overrides": {}, "facts": [], "memories": []})
    _state_write(living_dir(root, agent_id) / "sheet.json", canon)
    return load_living(root, agent_id)


def effective(sheet: dict) -> dict:
    """The sheet with the game's body and GM overrides applied: what checks and the brief use."""
    out = copy.deepcopy(sheet)
    body = sheet.get("body") or {}
    for attr, value in (body.get("attributes") or {}).items():
        if attr in out.get("attributes", {}):
            out["attributes"][attr] = value
    for k, v in (body.get("trackers") or {}).items():
        if k in out.get("trackers", {}):
            out["trackers"][k]["value"] = v
    for k, v in (body.get("skills") or {}).items():  # raised in play
        out.setdefault("skills", {})[k] = v
    if isinstance(body.get("level"), int):
        out["level"] = body["level"]
    if isinstance(body.get("advancement"), dict):
        out["advancement"] = body["advancement"]
    if isinstance(body.get("appearance"), dict):
        out["appearance"] = body["appearance"]
        if body.get("appearance_text"):
            out["appearance_text"] = body["appearance_text"]
    for path, o in (sheet.get("overrides") or {}).items():
        parts = path.split(".")
        target = out
        for part in parts[:-1]:
            target = target.setdefault(part, {})
        key = parts[-1]
        if isinstance(target.get(key), dict) and "value" in target[key]:
            target[key]["value"] = o["value"]
        else:
            target[key] = o["value"]
        if path == "name":
            out.setdefault("persona", {})["name"] = o["value"]
    return out


def _curate(root: Path, agent_id: str, role: str) -> dict:
    if role not in CURATOR_ROLES:
        raise PermissionError(f"Only {CURATOR_ROLES} change a character's sheet")
    canon = load_canon(root, agent_id)
    if canon is None:
        raise CharacterError(f"{agent_id} has no living sheet; cast them from the pool first")
    return canon


def override(root: Path, agent_id: str, path: str, value: Any, reason: str, role: str) -> dict:
    """GM or Director: set a sheet value or impose a fact. The agent reads these and cannot change them."""
    canon = _curate(root, agent_id, role)
    if not any(path == p or path.startswith(p) for p in OVERRIDE_PREFIXES) or ".." in path:
        raise CharacterError(f"path must start with one of {OVERRIDE_PREFIXES}")
    if path == "facts":
        text = " ".join(str(value).split())[:tuning.current("characters.note_chars")]
        if not text:
            raise CharacterError("a fact needs text")
        canon["facts"] = (canon.get("facts", []) + [{"text": text, "reason": reason[:tuning.current("characters.reason_chars")], "by": role}])[-tuning.current("characters.max_facts"):]
    elif value is None:
        canon["overrides"].pop(path, None)
    else:
        if not isinstance(value, (int, float, str, bool)):
            raise CharacterError("override values are numbers, text, or true/false")
        canon["overrides"][path] = {"value": value, "reason": reason[:tuning.current("characters.reason_chars")], "by": role}
    _state_write(living_dir(root, agent_id) / "sheet.json", canon)
    return {"agent_id": agent_id, "overrides": canon["overrides"], "facts": canon.get("facts", [])}


def significant_memory(root: Path, agent_id: str, role: str, text: str = "", importance: int = 3,
                       promote_seq: int | None = None, remove_index: int | None = None) -> dict:
    """GM or Director curation of the significant memories on the sheet: add one, promote one of the agent's
    own journal entries (promote_seq), or remove one (remove_index). These are true for the character."""
    canon = _curate(root, agent_id, role)
    memories = canon.setdefault("memories", [])
    if remove_index is not None:
        if not 0 <= int(remove_index) < len(memories):
            raise CharacterError("no such memory")
        removed = memories.pop(int(remove_index))
        _state_write(living_dir(root, agent_id) / "sheet.json", canon)
        return {"removed": removed}
    source = "curator"
    if promote_seq is not None:
        match = [e for e in read_log(root, agent_id, "journal") if int(e.get("seq", -1)) == int(promote_seq) and e.get("kind") != "edit"]
        if not match:
            raise CharacterError(f"no journal entry {promote_seq}")
        text, importance, source = match[0].get("text", ""), match[0].get("importance", importance), f"journal:{promote_seq}"
    text = " ".join(str(text).split())[:tuning.current("characters.note_chars")]
    if not text:
        raise CharacterError("a memory needs text")
    memories.append({"text": text, "importance": int(max(1, min(5, dice.number(importance)))), "by": role, "source": source})
    if len(memories) > tuning.current("characters.max_significant"):
        raise CharacterError(f"at most {tuning.current("characters.max_significant")} significant memories; remove one first")
    _state_write(living_dir(root, agent_id) / "sheet.json", canon)
    return {"agent_id": agent_id, "memories": memories}


def set_appearance(root: Path, agent_id: str, role: str, spec: dict | None = None, look_id: str = "", campaign: str | None = None) -> dict:
    """GM or Director: change how a cast character looks (new clothes, a scar, a haircut) from a spec or an
    approved look. Returns the stored look and its description; the caller queues the avatar update."""
    canon = _curate(root, agent_id, role)
    catalog = appearance.get_catalog(root)
    if look_id:
        look = get_look(root, look_id)
        if not approved_for(look, campaign_id(root, campaign)):
            raise CharacterError(f"look {look_id} is not approved for this campaign")
        spec = look["spec"]
    errors = appearance.validate_spec(catalog, spec, appearance.campaign_tags(root, campaign_id(root, campaign)))
    if errors:
        raise CharacterError("; ".join(errors))
    canon["appearance"] = appearance.normalize(catalog, spec)
    canon["appearance_text"] = appearance.describe(catalog, canon["appearance"])
    _state_write(living_dir(root, agent_id) / "sheet.json", canon)
    return {"agent_id": agent_id, "appearance": canon["appearance"], "appearance_text": canon["appearance_text"]}


def append_notes(root: Path, agent_id: str, notes: Any, turn: int) -> tuple[list[dict], list[str]]:
    """The agent's own notes, appended to its journal within limits. Returns (accepted, dropped reasons).
    Notes never touch sheet.json or body.json."""
    accepted, dropped = [], []
    if not isinstance(notes, list):
        return accepted, (["sheet: not a list"] if notes else [])
    recent = sum(1 for e in read_log(root, agent_id, "journal")
                 if e.get("by") == "agent" and turn - int(dice.number(e.get("turn", 0))) < tuning.current("characters.note_window_turns"))
    for note in notes:
        if len(accepted) >= tuning.current("characters.notes_per_turn"):
            dropped.append("sheet: at most 2 notes per turn")
            break
        if recent >= tuning.current("characters.notes_per_window"):
            dropped.append(f"sheet: at most {tuning.current("characters.notes_per_window")} notes per {tuning.current("characters.note_window_turns")} turns")
            break
        if not isinstance(note, dict) or note.get("kind") not in NOTE_KINDS:
            dropped.append(f"sheet: kind must be one of {NOTE_KINDS}")
            continue
        kind = note["kind"]
        text = " ".join(re.sub(r"[\x00-\x1f]", " ", str(note.get("text", ""))).split())[:tuning.current("characters.note_chars")]
        about = " ".join(str(note.get("about", "")).split())[:tuning.current("characters.about_chars")]
        if not text:
            dropped.append(f"sheet {kind}: needs text")
            continue
        if kind == "opinion" and not about:
            dropped.append("sheet opinion: needs about")
            continue
        entry = {"kind": kind, "about": about, "text": text, "turn": turn,
                 "importance": int(max(1, min(5, dice.number(note.get("importance", 2)))))}
        if kind == "opinion":
            step = tuning.current("characters.opinion_step")
            entry["score_change"] = max(-step, min(step, int(dice.number(note.get("score_change", 0)))))
        append_log(root, agent_id, "journal", entry)
        recent += 1
        accepted.append({"kind": kind, "about": about, "text": text})
    return accepted, dropped


def write_body(root: Path, agent_id: str, state: dict) -> dict:
    """Mirror what the game reports into body.json: health, effects, current attributes and trackers."""
    body: dict[str, Any] = {}
    if "health" in state:
        body["health"] = state["health"]
        body["max_health"] = state.get("max_health")
    if isinstance(state.get("effects"), list):
        body["effects"] = state["effects"][:tuning.current("characters.body_effects")]
    stats = state.get("sheet") if isinstance(state.get("sheet"), dict) else {}
    for key in ("attributes", "trackers", "skills"):
        if isinstance(stats.get(key), dict):
            body[key] = {k: v for k, v in stats[key].items() if isinstance(v, (int, float))}
    if isinstance(stats.get("level"), (int, float)):
        body["level"] = int(stats["level"])
    look = state.get("appearance") if isinstance(state.get("appearance"), dict) else {}
    if isinstance(look.get("spec"), dict):  # the GM restyled the avatar in the game
        body["appearance"] = look["spec"]
        body["appearance_text"] = str(look.get("text", ""))[:tuning.current("characters.appearance_text_chars")]
    if isinstance(stats.get("progress"), dict):
        p = stats["progress"]
        body["advancement"] = {"xp": dice.number(p.get("xp")), "spent": dice.number(p.get("spent")), "level": int(dice.number(p.get("level", 1))),
                               "points": {k: int(dice.number(v)) for k, v in (p.get("points") or {}).items() if k in ("attribute", "skill")},
                               "next_level_xp": p.get("next_level_xp"), "pending": len(p.get("pending") or [])}
    _state_write(living_dir(root, agent_id) / "body.json", body)
    return body


def brief(sheet: dict, system: dict | None = None, limit: int | None = None) -> str:
    """The character as an improv actor needs it: who they are, their body now, what drives them, what
    is true about their past, what the GM has made true, and what they have noted and done lately."""
    eff = effective(sheet)
    d = eff.get("detail", {})
    p = eff.get("persona", {})
    lines = [f"You are {eff.get('name')}, {('a level ' + str(eff.get('level')) + ' ') if eff.get('level') else ''}{eff.get('archetype_name') or eff.get('archetype') or 'person'}"
             f"{', age ' + str(d['age']) if d.get('age') else ''}."]
    adv = eff.get("advancement") or {}
    if adv.get("xp"):
        pts = adv.get("points") or {}
        spend = ", ".join(f"{n} {k} point{'s' if n != 1 else ''}" for k, n in pts.items() if n) or "nothing"
        nxt = f" of {int(adv['next_level_xp'])} for the next level" if adv.get("next_level_xp") else ""
        lines.append(f"Experience: {int(dice.number(adv['xp']))}{nxt}; unspent: {spend}"
                     + (f", {int(dice.number(adv['xp']) - dice.number(adv.get('spent')))} experience" if not pts and not adv.get("next_level_xp") else "") + ".")
    a = d.get("appearance") or {}
    if eff.get("appearance_text"):
        lines.append(f"Looks: {eff['appearance_text']}{'; ' + a['marks'] if a.get('marks') not in (None, 'none') and a['marks'] not in eff['appearance_text'] else ''}.")
    elif a:
        lines.append(f"Looks: {a.get('height', '')}, {a.get('build', '')} build, {a.get('hair', '')} {a.get('hair_color', '')} hair, "
                     f"{a.get('eyes', '')} eyes, {a.get('skin', '')} skin, {a.get('marks', 'none') if a.get('marks') != 'none' else 'no notable marks'}; dresses {a.get('dress', '')}.")
    body = eff.get("body") or {}
    now = []
    if body.get("max_health"):
        now.append(f"health {round(dice.number(body.get('health')))}/{round(dice.number(body['max_health']))}")
    for e in body.get("effects", []) or []:
        now.append(f"{e.get('name', e.get('id'))} ({e.get('kind', 'effect')}{', ' + str(round(dice.number(e['remaining']))) + 's left' if e.get('remaining') else ''})")
    for k, t in (eff.get("trackers") or {}).items():
        v = dice.number(t.get("value"))
        now.append(f"{k} {int(v) if v.is_integer() else v}")
    if now:
        lines.append("Right now: " + "; ".join(now) + ".")
    base_attrs = sheet.get("attributes", {})
    attrs = ", ".join(f"{k} {v}" + (f" (normally {base_attrs[k]})" if base_attrs.get(k) != v else "") for k, v in eff.get("attributes", {}).items())
    lines.append(f"Abilities: {attrs}.")
    good = [f"{k} {v}" for k, v in sorted(eff.get("skills", {}).items(), key=lambda kv: -kv[1]) if v]
    if good:
        lines.append("Skills: " + ", ".join(good) + (f". Gifts: {', '.join(eff['gifts'])}" if eff.get("gifts") else "") + ".")
    lines.append(f"Personality: {p.get('personality', '')}.")
    lines.append(f"Speech: {p.get('communication_style', '')}")
    if d.get("likes"):
        lines.append("Likes: " + ", ".join(f"{v} ({k})" for k, v in d["likes"].items()) + ". Dislikes: " + ", ".join(f"{v} ({k})" for k, v in (d.get("dislikes") or {}).items()) + ".")
    if d.get("fears"):
        lines.append(f"Fears: {', '.join(d['fears'])}. Quirks: {', '.join(d.get('quirks', []))}. Habits: {', '.join(d.get('habits', []))}.")
    if d.get("needs"):
        lines.append("Needs: " + ", ".join(f"to {n} ({s}/10)" for n, s in sorted(d["needs"].items(), key=lambda kv: -kv[1])) + ".")
    h = d.get("history") or {}
    if h:
        lines.append(f"History: {p.get('background', '')} Secret: {h.get('secret', 'none')}. Regret: {h.get('regret', '')}. Ambition: {h.get('ambition', '')}.")
    significant = sorted(eff.get("memories") or [], key=lambda m: -int(dice.number(m.get("importance", 3))))[:tuning.current("characters.brief_memories")]
    if significant:
        lines.append("Significant memories (these happened): " + "; ".join(m["text"] for m in significant) + ".")
    facts = eff.get("facts") or []
    if facts or eff.get("overrides"):
        lines.append("Made true by the GM (play these as fact): " + "; ".join([f["text"] for f in facts] +
                     [f"{k} = {o['value']}" for k, o in (eff.get("overrides") or {}).items()]) + ".")
    j = eff.get("journal") or {}
    if j.get("change_of_heart"):
        lines.append("Changes of heart: " + "; ".join(n["text"] for n in j["change_of_heart"][-tuning.current("characters.brief_changes"):]) + ".")
    if j.get("opinion"):
        ranked = sorted(j["opinion"].items(), key=lambda kv: -abs(kv[1]["score"]))[:tuning.current("characters.brief_opinions")]
        lines.append("How you feel about: " + "; ".join(f"{k} {v['score']:+d} ({v['note']})" for k, v in ranked) + ".")
    if j.get("goal"):
        lines.append("Your own goals: " + "; ".join(n["text"] for n in j["goal"][-tuning.current("characters.brief_goals"):]) + ".")
    lived = sorted((j.get("memory") or []) + (j.get("event") or []), key=lambda n: (-n["importance"], -n["turn"]))[:tuning.current("characters.brief_lived")]
    if lived:
        lines.append("Your own notes on what you have lived through: " + "; ".join(n["text"] for n in sorted(lived, key=lambda n: n["turn"])) + ".")
    thoughts = [str(t.get("text", "")) for t in (eff.get("monologue") or []) if t.get("kind") != "edit"][-tuning.current("characters.brief_thoughts_shown"):]
    if thoughts:
        lines.append("Your recent thoughts: " + " / ".join(thoughts))
    recent = [str(t.get("text", "")) for t in (eff.get("activity") or []) if t.get("kind") != "edit"][-tuning.current("characters.brief_activity"):]
    if recent:
        lines.append("What you did lately: " + "; ".join(recent) + ".")
    text = "\n".join(lines)
    limit = tuning.current("characters.brief_chars") if limit is None else limit
    return text if len(text) <= limit else text[:limit - 3] + "..."


# --------------------------------------------------------------------- checks

def check(root: Path, sheet: dict, spec: dict, seed: Any, label: str) -> dict:
    system = get_system(root, sheet["system_id"])
    rule = dict(system.get("checks", {}))
    return dice.check(effective(sheet), rule, spec, dice.rng_for(seed, label))


def opposed(root: Path, a: dict, spec_a: dict, b: dict, spec_b: dict, seed: Any, label: str) -> dict:
    system = get_system(root, a["system_id"])
    if b.get("system_id") != a.get("system_id"):
        raise CharacterError("opposed checks need both characters in the same sheet system")
    return dice.opposed(effective(a), spec_a, effective(b), spec_b, dict(system.get("checks", {})), dice.rng_for(seed, label))


def runtime_components(root: Path, sheet: dict) -> dict:
    """Component values for spawning: the sheet's derived components plus the sheet itself for Godot checks."""
    system = get_system(root, sheet["system_id"])
    eff = effective(sheet)
    comps = copy.deepcopy(eff.get("components", {}))
    comps["sheet"] = {"system_id": sheet["system_id"], "attributes": eff["attributes"], "skills": eff.get("skills", {}),
                      "trackers": {k: v.get("value") for k, v in eff.get("trackers", {}).items()},
                      "checks": system.get("checks", {}), "skill_attributes": {s["id"]: s["attribute"] for s in system.get("skills", [])}}
    comps["sheet"].update(level=int(eff.get("level", 1)), archetype=str(eff.get("archetype", "")), numbers=dict(eff.get("numbers") or {}),
                          progress=dict(eff.get("advancement") or advancement.new_state(int(eff.get("level", 1)))))
    comps["sheet"].update(spells=list(eff.get("spells") or []), spellbook=dict(eff.get("spellbook") or {}))
    comps["sheet"]["proficiencies"] = dict(eff.get("proficiencies") or {})
    if eff.get("outfit"):
        comps.setdefault("inventory", {})["outfit"] = [dict(x) for x in eff["outfit"]]
    comps["effects"] = {"effects": []}
    if eff.get("appearance"):
        comps["appearance"] = {"spec": eff["appearance"]}
    return comps
