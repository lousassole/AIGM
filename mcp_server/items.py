"""Items: generation, description, and validation for items modules (see docs/ITEMS.md).

An item is a plain dictionary the game keeps in inventories and on pickups:
{uid, id (the base id, as older items carry), module, base, name, kind, slot, tier, item_level, weight, value, count, modifiers, affixes,
 identified, durability?: {current, max}, stack?, use?, unique?}
GMItems (godot_project/addons/game_master/runtime/gm_items.gd) generates and describes items the same way:
both use the xorshift32 stream below, seeded by the FNV-1a hash of a seed string, and
tests/fixtures/item_vectors.json keeps the two in step. Regenerate it with items.vectors after a change.
"""
from __future__ import annotations

import copy
import json
import math
import re
from typing import Any

import dice
import tuning

APPLIES = ("modifier", "tick", "heal", "damage", "special", "change", "event", "condition")
SPECIALS = ("identify", "repair", "unbreakable")
TRIGGERS = {"equipped": ("modifier", "tick", "special"), "on_hit": ("damage", "tick", "condition")}
LOOSE_KINDS = ("consumable", "ingredient", "material", "food")  # kinds with no slot, left out of random gear
PLACEHOLDERS = ("{base}", "{prefix}", "{suffix}", "{rare}", "{unique}", "{tier}")
_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_TARGET = re.compile(r"^[a-z_]+\.[A-Za-z_][A-Za-z0-9_]*$")
_COLOR = re.compile(r"^#[0-9a-fA-F]{6}$")
_M = 0xFFFFFFFF


class ItemError(ValueError):
    pass


# ------------------------------------------------------------------ random stream

def fnv(text: str) -> int:
    h = 2166136261
    for b in str(text).encode("utf-8"):
        h ^= b
        h = (h * 16777619) & _M
    return h


class Rng:
    """xorshift32. GMItems.Rng is the same stream."""

    def __init__(self, seed: str):
        self.x = fnv(seed) or 0x9E3779B9

    def next(self) -> int:
        x = self.x
        x ^= (x << 13) & _M
        x ^= x >> 17
        x ^= (x << 5) & _M
        self.x = x & _M
        return self.x

    def range(self, lo: int, hi: int) -> int:
        lo, hi = int(lo), int(hi)
        return lo if hi <= lo else lo + self.next() % (hi - lo + 1)

    def pick(self, entries: list, weight_key: str = "rarity", default: int = 100) -> Any:
        """A weighted choice by integer weights (items.default_rarity when unnamed); None when nothing has weight."""
        total = sum(max(0, int(e.get(weight_key, default))) if isinstance(e, dict) else 1 for e in entries)
        if total <= 0:
            return None
        roll = self.next() % total
        for e in entries:
            roll -= max(0, int(e.get(weight_key, default))) if isinstance(e, dict) else 1
            if roll < 0:
                return e
        return None


# ------------------------------------------------------------------ generation

def tune(root=None, campaign: str | None = "default") -> dict:
    """The items., limits., and inventory. tuning values: a campaign's, or the bundled defaults when root is None."""
    return {k: v for p in ("items.", "limits.", "inventory.") for k, v in tuning.values(root, p, campaign).items()}


def _round_stat(v: float, decimals: int) -> float:
    m = 10.0 ** decimals
    return math.floor(float(v) * m + 0.5) / m


def item_level(module: dict, distance: float, depth: float, tuned: dict | None = None) -> int:
    t = tuned or tune()
    v = dice.evaluate(str(module.get("item_level", "1")), {"distance": float(distance), "depth": float(depth)})
    return max(1, min(int(t["items.max_level"]), int(math.floor(v))))


def _tier(module: dict, tier_id: str) -> dict:
    return next((t for t in module.get("tiers", []) if t.get("id") == tier_id), {})


def _fmt(text: str, parts: dict) -> str:
    for k, v in parts.items():
        text = text.replace("{" + k + "}", v)
    return " ".join(text.split())


def generate(module: dict, item_level_value: int, seed: str, base: str = "", kinds: list | None = None, tier: str = "",
             tuned: dict | None = None) -> dict:
    """One item from an items module. base: one base id; kinds: allowed base kinds (default: all but
    consumables); tier: force a tier; tuned: tuning values (default: the bundled defaults). Returns {} when nothing fits."""
    t_ = tuned or tune()
    rarity = int(t_["items.default_rarity"])
    rng = Rng(seed)
    ilvl = max(1, min(int(t_["items.max_level"]), int(item_level_value)))
    bases = [b for b in module.get("bases", []) if int(b.get("level", 1)) <= ilvl and (
        b.get("id") == base if base else (b.get("kind") in kinds if kinds else b.get("kind") not in LOOSE_KINDS))]
    chosen = rng.pick(bases, default=rarity)
    if chosen is None:
        return {}
    allowed = [t for t in module.get("tiers", []) if int(t.get("min_level", 1)) <= ilvl
               and (not chosen.get("tiers") or t.get("id") in chosen["tiers"])]
    if tier:
        allowed = [t for t in allowed if t.get("id") == tier]
    t = rng.pick(allowed, default=rarity)
    if t is None:
        return {}
    unique = None
    if t.get("unique"):
        pool = [u for u in module.get("uniques", []) if u.get("base") == chosen.get("id") and int(u.get("level", 1)) <= ilvl]
        unique = rng.pick(pool, default=rarity)
        if unique is None:
            t = _tier(module, str(t.get("fallback", "")))
            if not t:
                return {}
    quality = float(t.get("quality", 1.0))
    mods = {}
    for target, m in (chosen.get("modifiers") or {}).items():
        mods[target] = {k: _round_stat(float(v) * quality, int(t_["items.stat_decimals"])) if k == "add" else float(v) for k, v in m.items()}
    affixes = []
    if unique is not None:
        for i, a in enumerate(unique.get("affixes", [])):
            lo, hi = a.get("value", [1, 1])
            affixes.append({"id": f"{unique['id']}_{i}", "type": "unique", "effect": a["effect"],
                            "trigger": a.get("trigger", "equipped"), "value": rng.range(lo, hi)})
    else:
        lo, hi = t.get("affixes", [0, 0])
        want = rng.range(lo, hi)
        used: set = set()
        count = {"prefix": 0, "suffix": 0}
        cap = {"prefix": int(t.get("prefixes", 0)), "suffix": int(t.get("suffixes", 0))}
        for _ in range(want):
            pool = [a for a in module.get("affixes", []) if count[a.get("type", "prefix")] < cap[a.get("type", "prefix")]
                    and chosen.get("kind") in a.get("kinds", []) and (not a.get("slots") or chosen.get("slot") in a["slots"]
                                                                      or bool(set(chosen.get("covers") or []) & set(a["slots"])))
                    and int(a.get("level", 1)) <= ilvl and a.get("group", a.get("id")) not in used]
            a = rng.pick(pool, default=rarity)
            if a is None:
                break
            used.add(a.get("group", a.get("id")))
            count[a["type"]] += 1
            vlo, vhi = a.get("value", [1, 1])
            affixes.append({"id": a["id"], "type": a["type"], "effect": a["effect"], "trigger": a.get("trigger", "equipped"),
                            "value": rng.range(vlo, vhi)})
    parts = {"base": str(chosen.get("name", chosen["id"])), "tier": str(t.get("name", t["id"])), "prefix": "", "suffix": "",
             "rare": "", "unique": str(unique.get("name", "")) if unique else ""}
    for a in affixes:
        found = next((x for x in module.get("affixes", []) if x.get("id") == a["id"]), None)
        if found:
            parts[a["type"]] = str(found.get("name", ""))
    if "{rare}" in str(t.get("name_format", "")):
        names = module.get("rare_names", {})
        first = names.get("first", []) or ["Nameless"]
        seconds = (names.get("second") or {}).get(chosen.get("kind"), []) or ["Thing"]
        parts["rare"] = f"{first[rng.next() % len(first)]} {seconds[rng.next() % len(seconds)]}"
    name = _fmt(str(t.get("name_format", "{base}")), parts) or parts["base"]
    ident = module.get("identification") or {}
    item = {"uid": "itm_%08x" % rng.next(), "id": chosen["id"], "module": module.get("module_id", ""), "base": chosen["id"], "name": name,
            "kind": chosen.get("kind", ""), "slot": chosen.get("slot", ""), "tier": t["id"], "item_level": ilvl,
            "weight": float(chosen.get("weight", 0.0)), "count": 1,
            "value": int(math.floor(float(chosen.get("value", 0)) * float(t.get("value", 1.0)) * (1.0 + float(t_["items.value_per_affix"]) * len(affixes)))),
            "modifiers": mods, "affixes": affixes,
            "identified": not (bool(ident.get("enabled")) and t["id"] in ident.get("tiers", []))}
    if unique is not None:
        item["unique"] = unique["id"]
    dur = module.get("durability") or {}
    if dur.get("enabled") and chosen.get("kind") in dur.get("kinds", []) and int(chosen.get("durability", 0)) > 0:
        top = int(math.floor(float(chosen["durability"]) * quality))
        item["durability"] = {"current": top, "max": top}
    if chosen.get("art"):
        item["art"] = str(chosen["art"])
    if isinstance(chosen.get("bag"), list):
        item["bag"] = [int(v) for v in chosen["bag"]]
    if chosen.get("stack"):
        item["stack"] = True
    if isinstance(chosen.get("use"), dict):
        item["use"] = dict(chosen["use"])
    for key in ("ingredient", "potion", "tool", "food"):
        if isinstance(chosen.get(key), dict):
            item[key] = copy.deepcopy(chosen[key])
    for key in ("damage_dice", "style", "proficiency", "ac", "dex_cap", "attack_bonus"):
        if key in chosen:
            item[key] = chosen[key]
    if chosen.get("layer"):
        item["layer"] = str(chosen["layer"])
        item["covers"] = [str(c) for c in chosen.get("covers", [])]
        item["armor"] = _round_stat(float(chosen.get("armor", 0)) * quality, int(t_["items.stat_decimals"]))
        if chosen.get("sided"):
            side = "l" if rng.next() % 2 == 0 else "r"
            item["side"] = side
            item["covers"] = [f"{c}_{side}" for c in item["covers"]]
    return item


def regions(module: dict) -> dict:
    """Body regions of a module: id -> {name, hit}, sided regions expanded to <id>_l and <id>_r."""
    body = module.get("body") or {}
    sides = body.get("sides") or {"l": "left", "r": "right"}
    out = {}
    for r in body.get("regions", []):
        if r.get("sided"):
            for s, word in sides.items():
                out[f"{r['id']}_{s}"] = {"name": f"{word.capitalize()} {str(r.get('name', r['id'])).lower()}", "hit": r.get("hit", 0)}
        else:
            out[r["id"]] = {"name": str(r.get("name", r["id"])), "hit": r.get("hit", 0)}
    return out


def drop(module: dict, item_level_value: int, seed: str, base: str = "", kinds: list | None = None, tier: str = "",
         tuned: dict | None = None) -> list[dict]:
    """What a drop yields: one item, or for a paired base (boots, gauntlets) usually a matched pair: the same item for
    each side, each its own piece. body.pairs.single_percent is the chance only one side drops."""
    item = generate(module, item_level_value, seed, base, kinds, tier, tuned)
    chosen = next((b for b in module.get("bases", []) if b.get("id") == item.get("base")), {}) if item else {}
    if not item or not chosen.get("pair") or "side" not in item:
        return [item] if item else []
    rng = Rng(seed + ":pair")
    if rng.next() % 100 < int(((module.get("body") or {}).get("pairs") or {}).get("single_percent", 0)):
        return [item]
    other = json.loads(json.dumps(item))
    side = "r" if item["side"] == "l" else "l"
    other["uid"] = "itm_%08x" % rng.next()
    other["side"] = side
    other["covers"] = [c[:-2] + "_" + side for c in item["covers"]]
    return [item, other] if item["side"] == "l" else [other, item]


def _num(v: float) -> str:
    v = float(v)
    return str(int(v)) if v == math.floor(v) else "%.1f" % v


def describe(item: dict, module: dict, effects: dict) -> list[str]:
    """Lines a player or agent reads about an item."""
    fx = {e["id"]: e for e in effects.get("effects", [])}
    t = _tier(module, str(item.get("tier", "")))
    base = next((b for b in module.get("bases", []) if b.get("id") == item.get("base")), {})
    known = bool(item.get("identified", True))
    title = item.get("name", "") if known else _fmt(str((module.get("identification") or {}).get("name_format", "Unidentified {base}")),
                                                  {"base": str(base.get("name", item.get("base", "")))})
    if item.get("side"):
        title = f"{title} ({((module.get('body') or {}).get('sides') or {}).get(item['side'], item['side'])})"
    lines = [str(title), f"{t.get('name', item.get('tier', ''))} {base.get('name', item.get('base', ''))}, item level {item.get('item_level', 1)}"]
    if item.get("layer"):
        reg = regions(module)
        layer = next((x for x in (module.get("body") or {}).get("layers", []) if x.get("id") == item["layer"]), {})
        lines.append(f"{layer.get('name', item['layer'])} layer: " + ", ".join(str(reg.get(c, {}).get("name", c)).lower() for c in item.get("covers", [])))
        if float(item.get("armor", 0)) > 0:
            lines.append(f"Armor {_num(item['armor'])}")
    for target, m in (item.get("modifiers") or {}).items():
        label = next((e for e in fx.values() if e.get("target") == target and e.get("op", "add") == "add"), None)
        if "add" in m:
            lines.append(str(label["describe"]).replace("{v}", _num(m["add"])) if label else f"{target} +{_num(m['add'])}")
    if known:
        for a in item.get("affixes", []):
            e = fx.get(a.get("effect"), {})
            text = str(e.get("describe", a.get("effect", ""))).replace("{v}", _num(a.get("value", 0)))
            lines.append(text + (" on hit" if a.get("trigger") == "on_hit" else ""))
    elif item.get("affixes"):
        lines.append("Its properties are hidden until it is identified.")
    if isinstance(item.get("durability"), dict):
        d = item["durability"]
        lines.append("Broken" if int(d.get("current", 0)) <= 0 else f"Durability {int(d.get('current', 0))}/{int(d.get('max', 0))}")
    for e_ in (item.get("potion") or {}).get("effects", []):
        e = fx.get(e_.get("effect"), {})
        lines.append(str(e.get("describe", e.get("name", e_.get("effect", "")))).replace("{v}", _num(e_.get("magnitude", 0)))
                     + (f" for {_num(e_['duration'])}s" if float(e_.get("duration", 0)) > 0 else ""))
    if isinstance(item.get("use"), dict):
        e = fx.get(item["use"].get("effect"), {})
        lines.append("Use: " + str(e.get("describe", item["use"].get("effect", ""))).replace("{v}", _num(item["use"].get("value", 0))))
    if int(item.get("count", 1)) > 1:
        lines.append(f"Count {int(item['count'])}")
    return lines


# ------------------------------------------------------------------ validation

def _names_ok(where: str, formula: Any, allowed: set | None) -> list[str]:
    if not isinstance(formula, str) or not formula:
        return [f"{where} must be a formula"]
    if any(op in formula for op in ("//", "**", "round(")):
        return [f"{where}: the game cannot evaluate //, **, or round"]
    try:
        names = dice.formula_names(formula)
    except dice.DiceError as exc:
        return [f"{where}: {exc}"]
    if allowed is not None and names - allowed:
        return [f"{where}: unknown names {sorted(names - allowed)}"]
    return []


def tool_functions(module: dict) -> set:
    """Functions the module's tools offer (chop, brew, repair...)."""
    return {str(f) for b in module.get("bases", []) for f in ((b.get("tool") or {}).get("functions") or [])}


def tool_names(module: dict) -> set:
    """Formula names for tools: tool_<function> is 1 while the character carries a sound tool with it, else 0."""
    return {f"tool_{f}" for f in tool_functions(module)}


def tool_uses(module: dict, formulas_text: str, used: set | None = None) -> dict:
    """What each tool is good for: {base: [uses]}. A use is striking (damage_dice), a skill bonus, or a function
    some formula reads (tool_<function> in formulas_text), an action needs (used), or durability.repair.tool names."""
    repair = str(((module.get("durability") or {}).get("repair") or {}).get("tool", ""))
    out = {}
    for b in module.get("bases", []):
        t = b.get("tool")
        if not isinstance(t, dict):
            continue
        u = ["strikes"] if b.get("damage_dice") and b.get("slot") == "main_hand" else []
        u += [f"+{v} {k}" for k, v in (t.get("bonus") or {}).items()]
        u += [f"{f}" for f in t.get("functions") or [] if f == repair or f in (used or set()) or re.search(rf"\btool_{re.escape(str(f))}\b", formulas_text)]
        out[b["id"]] = u
    return out


def _sheet_names(systems: list[dict]) -> set | None:
    """Names a formula about a character may use: attributes, skills, level. None when no system uses the module."""
    if not systems:
        return None
    common = None
    for s in systems:
        names = {a["id"] for a in s.get("attributes", [])} | {k["id"] for k in s.get("skills", [])} | {"level", "item_level"}
        common = names if common is None else common & names
    return common


def _range_ok(v: Any, lo: int = 0, hi: int = 1000) -> bool:
    return isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) and not isinstance(x, bool) for x in v) and lo <= v[0] <= v[1] <= hi


def validate_effects(module: dict, systems: list[dict]) -> list[str]:
    errors = []
    effects = module.get("effects")
    if not isinstance(effects, list) or not effects:
        return ["effects must be a non-empty list"]
    seen = set()
    for i, e in enumerate(effects):
        where = f"effects[{i}]"
        if not isinstance(e, dict) or not _ID.match(str(e.get("id", ""))):
            errors.append(f"{where}.id must be lowercase letters, digits, underscores")
            continue
        where = f"effect {e['id']}"
        if e["id"] in seen:
            errors.append(f"{where}: duplicate id")
        seen.add(e["id"])
        apply = e.get("apply")
        if apply not in APPLIES:
            errors.append(f"{where}: apply must be one of {APPLIES}")
        if apply == "modifier":
            target = str(e.get("target", ""))
            if not _TARGET.match(target):
                errors.append(f"{where}: target must be attr.<attribute> or <component>.<field>")
            elif target.startswith("attr."):
                for s in systems:
                    if target[5:] not in {a["id"] for a in s.get("attributes", [])}:
                        errors.append(f"{where}: {s.get('system_id')} has no attribute {target[5:]}")
            if e.get("op", "add") not in ("add", "percent"):
                errors.append(f"{where}: op must be add or percent")
        if apply in ("tick", "heal") and e.get("target", "health") != "health":
            errors.append(f"{where}: {apply} effects act on health")
        if apply == "damage" and not _ID.match(str(e.get("damage_type", ""))):
            errors.append(f"{where}: damage needs a damage_type")
        if apply == "condition" and not _ID.match(str(e.get("condition", ""))):
            errors.append(f"{where}: a condition effect names its condition (an id of the combat module)")
        if apply == "change":
            target = str(e.get("target", ""))
            if not _TARGET.match(target):
                errors.append(f"{where}: target must be <component>.<field> or tracker.<id> (a sheet tracker or a magic resource)")
        if apply == "special" and e["id"] not in SPECIALS:
            errors.append(f"{where}: special effects are {SPECIALS}")
        if e.get("sign", 1) not in (1, -1):
            errors.append(f"{where}: sign must be 1 or -1")
        if not isinstance(e.get("describe", ""), str) or not isinstance(e.get("name", ""), str) or not e.get("name"):
            errors.append(f"{where}: needs a name and a describe text")
        if not isinstance(e.get("base_cost", 1), (int, float)) or e.get("base_cost", 1) < 0:
            errors.append(f"{where}: base_cost must be 0 or more")
    return errors


def validate_items(module: dict, effects: dict, systems: list[dict], tuned: dict | None = None) -> list[str]:
    t_ = tuned or tune()
    q_lo, q_hi = t_["limits.tier_quality"]
    errors = []
    fx = {e.get("id"): e for e in effects.get("effects", []) if isinstance(e, dict)}
    errors += _names_ok("item_level", module.get("item_level", "1"), {"distance", "depth"})
    slots = module.get("slots", [])
    if not isinstance(slots, list) or not all(_ID.match(str(s)) for s in slots):
        errors.append("slots must be a list of slot ids")
        slots = []
    tiers = module.get("tiers")
    if not isinstance(tiers, list) or not tiers:
        return errors + ["tiers must be a non-empty list"]
    tier_ids = [t.get("id") for t in tiers if isinstance(t, dict)]
    if len(set(tier_ids)) != len(tiers) or not all(_ID.match(str(t)) for t in tier_ids):
        errors.append("tier ids must be unique lowercase ids")
    for t in tiers:
        where = f"tier {t.get('id')}"
        if not q_lo <= float(t.get("quality", 1.0)) <= q_hi:
            errors.append(f"{where}: quality must be {q_lo} to {q_hi}")
        if not (isinstance(t.get("rarity", 100), int) and t.get("rarity", 100) >= 0 and isinstance(t.get("min_level", 1), int) and t.get("min_level", 1) >= 1):
            errors.append(f"{where}: rarity is 0 or more and min_level 1 or more, both whole numbers")
        if "affixes" in t and not _range_ok(t["affixes"], 0, int(t_["limits.affixes_per_item"])):
            errors.append(f"{where}: affixes must be [min, max], 0 to {t_['limits.affixes_per_item']}")
        elif "affixes" in t and t["affixes"][0] > int(t.get("prefixes", 0)) + int(t.get("suffixes", 0)):
            errors.append(f"{where}: needs at least {t['affixes'][0]} prefix and suffix slots")
        fmt = str(t.get("name_format", "{base}"))
        if any(p not in PLACEHOLDERS for p in re.findall(r"\{[^}]*\}", fmt)):
            errors.append(f"{where}: name_format may use {PLACEHOLDERS}")
        if "color" in t and not _COLOR.match(str(t["color"])):
            errors.append(f"{where}: color must be #rrggbb")
        fallback = _tier(module, str(t.get("fallback", "")))
        if t.get("unique") and (not fallback or fallback.get("unique")):
            errors.append(f"{where}: a unique tier needs a fallback tier that is not unique")
    base_ids = set()
    for b in module.get("bases", []) if isinstance(module.get("bases"), list) else []:
        where = f"base {b.get('id')}"
        if not _ID.match(str(b.get("id", ""))) or b.get("id") in base_ids:
            errors.append(f"{where}: needs a unique lowercase id")
        base_ids.add(b.get("id"))
        if not _ID.match(str(b.get("kind", ""))):
            errors.append(f"{where}: needs a kind")
        if b.get("damage_dice") is not None:
            try:
                dice.roll(str(b["damage_dice"]), __import__("random").Random(0))
            except Exception as exc:  # noqa: BLE001
                errors.append(f"{where}: damage_dice: {exc}")
        if b.get("style", "melee") not in ("melee", "finesse", "ranged"):
            errors.append(f"{where}: style must be melee, finesse, or ranged")
        for key in ("ac", "dex_cap", "attack_bonus"):
            if key in b and not (isinstance(b[key], (int, float)) and not isinstance(b[key], bool)):
                errors.append(f"{where}: {key} must be a number")
        if b.get("layer") is not None:
            errors += _check_worn(where, b, module)
        elif b.get("kind") not in LOOSE_KINDS and b.get("slot") not in slots and not (b.get("tool") is not None and b.get("slot") == ""):
            errors.append(f"{where}: slot must be one of slots (or give a layer and covers)")
        if not (isinstance(b.get("level", 1), int) and 1 <= b.get("level", 1) <= int(t_["items.max_level"])):
            errors.append(f"{where}: level must be 1 to {t_['items.max_level']}")
        if any(k in b and not (isinstance(b[k], (int, float)) and b[k] >= 0) for k in ("weight", "value", "durability", "rarity")):
            errors.append(f"{where}: weight, value, durability, and rarity are 0 or more")
        for target, m in (b.get("modifiers") or {}).items():
            if not _TARGET.match(str(target)) or not isinstance(m, dict) or set(m) - {"add", "mul"}:
                errors.append(f"{where}: modifiers map <component>.<field> to {{add?, mul?}}")
        if set(b.get("tiers", [])) - set(tier_ids):
            errors.append(f"{where}: unknown tiers {sorted(set(b['tiers']) - set(tier_ids))}")
        if b.get("food") is not None:
            import needs
            errors += needs.validate_food(where, b["food"])
        tool = b.get("tool")
        if tool is not None:
            if not (isinstance(tool, dict) and isinstance(tool.get("functions", []), list) and all(isinstance(f, str) and _ID.match(f) for f in tool.get("functions", []))):
                errors.append(f"{where}: tool.functions lists lowercase ids")
            elif not isinstance(tool.get("bonus", {}), dict) or not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in tool.get("bonus", {}).values()):
                errors.append(f"{where}: tool.bonus maps skills to numbers")
            elif systems and set(tool.get("bonus", {})) - set.intersection(*[{k["id"] for k in sy.get("skills", [])} for sy in systems]):
                errors.append(f"{where}: tool.bonus names skills no system has")
        use = b.get("use")
        if use is not None and not (isinstance(use, dict) and use.get("effect") in fx):
            errors.append(f"{where}: use.effect must be an effect of {effects.get('module_id')}")
        ing = b.get("ingredient")
        if ing is not None and not (isinstance(ing, dict) and ing.get("effects") and all(
                isinstance(e, dict) and e.get("effect") in fx and isinstance(e.get("potency", 1), (int, float)) and e.get("potency", 1) >= 0
                for e in ing["effects"])):
            errors.append(f"{where}: ingredient.effects lists {{effect, potency}} with effects of {effects.get('module_id')}")
        pot = b.get("potion")
        if pot is not None and not (isinstance(pot, dict) and pot.get("effects") and all(
                isinstance(e, dict) and e.get("effect") in fx and all(isinstance(e.get(k, 0), (int, float)) and e.get(k, 0) >= 0 for k in ("magnitude", "duration"))
                for e in pot["effects"])):
            errors.append(f"{where}: potion.effects lists {{effect, magnitude, duration}} with effects of {effects.get('module_id')}")
    if not base_ids:
        errors.append("bases must be a non-empty list")
    seen = set()
    for a in module.get("affixes", []) if isinstance(module.get("affixes"), list) else []:
        where = f"affix {a.get('id')}"
        if not _ID.match(str(a.get("id", ""))) or a.get("id") in seen:
            errors.append(f"{where}: needs a unique lowercase id")
        seen.add(a.get("id"))
        if a.get("type") not in ("prefix", "suffix"):
            errors.append(f"{where}: type must be prefix or suffix")
        e = fx.get(a.get("effect"))
        trig = a.get("trigger", "equipped")
        if e is None:
            errors.append(f"{where}: unknown effect {a.get('effect')}")
        elif trig not in TRIGGERS or e.get("apply") not in TRIGGERS[trig]:
            errors.append(f"{where}: trigger {trig} cannot carry a {e.get('apply')} effect")
        elif e.get("apply") == "special" and e["id"] != "unbreakable":
            errors.append(f"{where}: only the unbreakable special works on equipment")
        if not _range_ok(a.get("value"), 0, int(t_["limits.affix_value"])):
            errors.append(f"{where}: value must be [low, high] whole numbers")
        if not (isinstance(a.get("kinds"), list) and a["kinds"]):
            errors.append(f"{where}: kinds must list base kinds")
    for u in module.get("uniques", []) if isinstance(module.get("uniques"), list) else []:
        where = f"unique {u.get('id')}"
        if not _ID.match(str(u.get("id", ""))) or u.get("base") not in base_ids:
            errors.append(f"{where}: needs an id and a known base")
        for a in u.get("affixes", []):
            e = fx.get(a.get("effect"))
            trig = a.get("trigger", "equipped")
            if e is None or trig not in TRIGGERS or e.get("apply") not in TRIGGERS[trig] or not _range_ok(a.get("value"), 0, int(t_["limits.affix_value"])):
                errors.append(f"{where}: affix {a.get('effect')} needs a known effect fit for {trig} and a [low, high] value")
    errors += _check_body(module)
    who = _sheet_names(systems)
    if who is not None:
        who |= tool_names(module)
    skills = None if not systems else set.intersection(*[{k["id"] for k in s.get("skills", [])} for s in systems])
    ident = module.get("identification")
    if ident is not None:
        if not isinstance(ident, dict) or set(ident.get("tiers", [])) - set(tier_ids):
            errors.append("identification.tiers must be tier ids")
        else:
            errors += _check_ok("identification.check", ident.get("check"), skills)
    dur = module.get("durability")
    if dur is not None:
        if not isinstance(dur, dict):
            errors.append("durability must be an object")
        else:
            errors += _names_ok("durability.wear_chance", dur.get("wear_chance", "0"), who)
            rep = dur.get("repair") or {}
            if rep.get("kit") and rep["kit"] not in base_ids:
                errors.append("durability.repair.kit must be a base id")
            if rep.get("tool") and rep["tool"] not in tool_functions(module):
                errors.append("durability.repair.tool must be a function some tool offers")
            errors += _check_ok("durability.repair.check", rep.get("check"), skills)
            errors += _names_ok("durability.repair.amount", rep.get("amount", "10"), who)
    return errors


def _check_body(module: dict) -> list[str]:
    """The body map: regions with hit weights, layers from the skin out, side names, pairs, and hit locations."""
    body = module.get("body")
    if body is None:
        return []
    if not isinstance(body, dict):
        return ["body must be an object"]
    errors = []
    ids = [r.get("id") for r in body.get("regions", []) if isinstance(r, dict)]
    if not ids or len(set(ids)) != len(ids) or not all(_ID.match(str(i)) for i in ids):
        errors.append("body.regions needs unique region ids")
    for r in body.get("regions", []):
        if not (isinstance(r.get("hit", 0), (int, float)) and r.get("hit", 0) >= 0 and isinstance(r.get("sided", False), bool)):
            errors.append(f"body region {r.get('id')}: hit is a weight of 0 or more; sided is true or false")
    layers = [x.get("id") for x in body.get("layers", []) if isinstance(x, dict)]
    if not layers or len(set(layers)) != len(layers) or not all(_ID.match(str(x)) for x in layers):
        errors.append("body.layers lists unique layer ids, from the skin out")
    sides = body.get("sides", {"l": "left", "r": "right"})
    if not (isinstance(sides, dict) and set(sides) == {"l", "r"} and all(isinstance(v, str) and v for v in sides.values())):
        errors.append("body.sides names l and r")
    pct = (body.get("pairs") or {}).get("single_percent", 0)
    if not (isinstance(pct, int) and 0 <= pct <= 100):
        errors.append("body.pairs.single_percent must be 0 to 100")
    hits = body.get("hits") or {}
    if not (isinstance(hits.get("enabled", False), bool) and isinstance(hits.get("types", []), list)
            and isinstance(hits.get("min_damage", 0), (int, float)) and hits.get("min_damage", 0) >= 0):
        errors.append("body.hits needs enabled (true or false), types (damage types armor stops), and min_damage (0 or more)")
    return errors


def _check_worn(where: str, b: dict, module: dict) -> list[str]:
    """A worn piece: its layer, the regions it covers (unsided names for a sided piece), armor, and pairing."""
    body = module.get("body") or {}
    errors = []
    if b.get("slot"):
        errors.append(f"{where}: a layered piece has no slot")
    if b.get("layer") not in [x.get("id") for x in body.get("layers", [])]:
        errors.append(f"{where}: layer must be one of body.layers")
    sided = {r["id"] for r in body.get("regions", []) if r.get("sided")}
    names = set(regions(module)) | sided
    covers = b.get("covers")
    if not (isinstance(covers, list) and covers and set(covers) <= names):
        errors.append(f"{where}: covers must list body regions")
    elif b.get("sided") and not set(covers) <= sided:
        errors.append(f"{where}: a sided piece covers sided regions by their plain names (hand, foot)")
    elif not b.get("sided") and set(covers) & sided:
        errors.append(f"{where}: name a side (hand_l) or make the piece sided")
    if not (isinstance(b.get("armor", 0), (int, float)) and b.get("armor", 0) >= 0):
        errors.append(f"{where}: armor is 0 or more")
    if b.get("pair") and not b.get("sided"):
        errors.append(f"{where}: only a sided piece comes in pairs")
    return errors


def _check_ok(where: str, check: Any, skills: set | None) -> list[str]:
    if check is None:
        return []
    if not isinstance(check, dict) or not _ID.match(str(check.get("skill", ""))) or not (("dc" in check) ^ ("difficulty" in check)):
        return [f"{where} must be {{skill, dc | difficulty}}"]
    errors = _names_ok(f"{where}.{'dc' if 'dc' in check else 'difficulty'}", str(check.get("dc", check.get("difficulty"))), {"item_level"})
    if skills is not None and check["skill"] not in skills:
        errors.append(f"{where}: unknown skill {check['skill']}")
    return errors


# ------------------------------------------------------------------ shared test cases

def vectors(root) -> dict:
    """Shared cases: the Python and Godot suites both check tests/fixtures/item_vectors.json."""
    import rules_modules as rm
    out: dict = {"format": 1, "cases": []}
    for mid in ("fantasy_items", "street_items"):
        module = rm.get(root, "items", mid)
        effects = rm.get(root, "effects", module["effects"])
        levels = {"fantasy_items": [[0, 0], [3, 0], [10, 2], [40, 9]], "street_items": [[0, 0], [12, 1]]}[mid]
        out["cases"].append({"module": mid, "item_levels": [[d, p, item_level(module, d, p)] for d, p in levels]})
        tiers = [t["id"] for t in module["tiers"]]
        specs = [(lvl, "", None, "") for lvl in (1, 4, 9, 20, 40)] + [(10, "", None, t) for t in tiers] + [(8, "", ["jewelry", "implant"], ""), (3, module["bases"][-1]["id"], None, "")]
        for n, (lvl, base, kinds, tier) in enumerate(specs):
            for s in range(3):
                seed = f"{mid}:{n}:{s}"
                item = generate(module, lvl, seed, base, kinds, tier)
                case = {"module": mid, "seed": seed, "item_level": lvl, "base": base, "kinds": kinds or [], "tier": tier, "item": item,
                        "text": describe(item, module, effects) if item else []}
                if item:
                    case["text_identified"] = describe({**item, "identified": True}, module, effects)
                out["cases"].append(case)
        for b in module["bases"]:
            if b.get("layer"):
                for s in range(6):
                    seed = f"{mid}:drop:{b['id']}:{s}"
                    found = drop(module, 12, seed, b["id"])
                    out["drops"] = out.get("drops", []) + [{"module": mid, "seed": seed, "base": b["id"], "items": found,
                                                             "text": [describe(x, module, effects) for x in found]}]
    return out
