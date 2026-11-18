"""Alchemy and enchanting (see docs/CRAFTING.md).

A `crafting` rules module has two switchable parts:
- alchemy: ingredients (item bases of kind "ingredient", each with effects and potencies) combine into potions
  and poisons. An effect enters the brew when enough ingredients carry it; formulas set its magnitude,
  duration, and the potion's value. Recipes fix the exact result of a set of ingredients.
- enchanting: bind an effect the character knows to a weapon, armor, or jewelry; learn effects by
  disenchanting items. Formulas set the magnitude, the reagent cost, and the new value.

Generation is GM-side and frozen: generate_ingredients and generate_affixes write new bases and affixes into the
items module; existing entries are never touched, and the GM may edit any generated value afterwards.
brew and enchant match GMCrafting (Godot): tests/fixtures/crafting_vectors.json checks both.
"""
from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path
from typing import Any

import dice
import items as item_rules

_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
TRIGGERS = item_rules.TRIGGERS
LOOSE_KINDS = item_rules.LOOSE_KINDS


class CraftingError(ValueError):
    pass


def _fx(effects: dict) -> dict:
    return {e["id"]: e for e in effects.get("effects", [])}


def _eval(text: Any, names: dict) -> float:
    return float(dice.evaluate(str(text), names))


def section(module: dict, part: str) -> dict:
    """The alchemy or enchanting part, or {} when absent or switched off."""
    s = module.get(part)
    return s if isinstance(s, dict) and s.get("enabled", True) else {}


def ingredient_bases(items_module: dict) -> dict:
    return {b["id"]: b for b in items_module.get("bases", []) if isinstance(b.get("ingredient"), dict)}


def _join(names: list[str]) -> str:
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


def effect_name(al: dict, fx: dict, effect_id: str) -> str:
    return str((al.get("effect_names") or {}).get(effect_id) or fx.get(effect_id, {}).get("name", effect_id))


# ------------------------------------------------------------------ alchemy

def brew(module: dict, effects: dict, items_module: dict, base_ids: list[str], names: dict) -> dict:
    """What a set of ingredients brews into for a character's names (attributes, skills, level).
    {ok, effects: [{effect, magnitude, duration}], harmful, name, value, count, chance, recipe, shared, detail}."""
    al = section(module, "alchemy")
    fx = _fx(effects)
    if not al:
        return {"ok": False, "detail": "Alchemy is off."}
    lo, hi = al.get("ingredients", [2, 3])
    ids = list(base_ids)
    if not lo <= len(ids) <= hi or len(set(ids)) != len(ids):
        return {"ok": False, "detail": f"Use {lo} to {hi} different ingredients."}
    known = ingredient_bases(items_module)
    if any(i not in known for i in ids):
        return {"ok": False, "detail": "Those are not all ingredients."}
    chance = max(0.0, min(100.0, _eval(al.get("chance", "100"), names)))
    count = max(1, int(math.floor(_eval(al.get("count", "1"), names))))
    recipe = next((r for r in al.get("recipes", []) if sorted(r.get("ingredients", [])) == sorted(ids)), None)
    carriers: dict[str, list[float]] = {}
    for i in ids:
        for e in known[i]["ingredient"].get("effects", []):
            carriers.setdefault(e["effect"], []).append(float(e.get("potency", 1)))
    shared = [eid for eid, pots in carriers.items() if len(pots) >= int(al.get("shared", 2))]
    out: list[dict] = []
    if recipe is not None:
        out = [{"effect": e["effect"], "magnitude": float(e.get("magnitude", 0)), "duration": float(e.get("duration", 0))}
               for e in recipe.get("effects", [])]
    else:
        for eid in shared:
            e = fx.get(eid, {})
            pots = carriers[eid]
            n = {**names, "potency": sum(pots) / len(pots), "potency_max": max(pots), "carriers": float(len(pots)),
                 "base_cost": float(e.get("base_cost", 1))}
            over = (al.get("effects") or {}).get(eid, {})
            mag = max(0.0, _eval(over.get("magnitude", al.get("magnitude", "1")), n))
            dur = max(0.0, _eval(over.get("duration", al.get("duration", "0")), n)) if e.get("apply") in al.get("lasting", []) else 0.0
            out.append({"effect": eid, "magnitude": mag, "duration": dur})
        out.sort(key=lambda x: (-x["magnitude"] * float(fx.get(x["effect"], {}).get("base_cost", 1)), x["effect"]))
        out = out[: int(al.get("max_effects", 4))]
    if not out:
        return {"ok": False, "detail": "Nothing in these ingredients works together.", "shared": [], "chance": chance,
                "count": count, "recipe": ""}
    harmful = bool(fx.get(out[0]["effect"], {}).get("harmful", False))
    vn = {**names, "effects": float(len(out)),
          "base_cost_total": sum(float(fx.get(x["effect"], {}).get("base_cost", 1)) for x in out),
          "magnitude_total": sum(x["magnitude"] for x in out), "duration_total": sum(x["duration"] for x in out)}
    value = int(recipe["value"]) if recipe is not None and "value" in recipe else max(0, int(math.floor(_eval(al.get("value", "1"), vn))))
    if recipe is not None and recipe.get("name"):
        name = str(recipe["name"])
    else:
        fmt = (al.get("names") or {}).get("poison" if harmful else "potion", "{effects}")
        name = str(fmt).replace("{effects}", _join([effect_name(al, fx, x["effect"]) for x in out]))
    return {"ok": True, "effects": out, "harmful": harmful, "name": name, "value": value, "count": count, "chance": chance,
            "recipe": recipe.get("id", "") if recipe else "", "shared": shared, "detail": name}


# ------------------------------------------------------------------ enchanting

def trigger_for(en: dict, kind: str, effect: dict) -> str:
    """The trigger an effect takes on an item kind ("" when it cannot go there). Harmful effects only strike on
    hit; helpful ones only work while equipped."""
    for trig, applies in ((en.get("kinds") or {}).get(kind) or {}).items():
        if effect.get("apply") in applies and bool(effect.get("harmful", False)) == (trig == "on_hit"):
            return str(trig)
    return ""


CRAFTED = ("enchantment", "infusion")


def _parts(module: dict) -> dict:
    """The rules for each crafted affix type: {enchantment: enchanting, infusion: alchemy.infuse} (switched-on ones)."""
    out = {}
    en = section(module, "enchanting")
    if en:
        out["enchantment"] = en
    inf = section(module, "alchemy").get("infuse") or {}
    if inf and inf.get("enabled", True):
        out["infusion"] = inf
    return out


def bind(module: dict, effects: dict, item: dict, adds: list[dict], names: dict, main: dict) -> dict:
    """Put crafted effects on an item. adds: [{effect, type, names?}] (magnitude by the type's formula) or
    [{effect, type, value, layers?}] (a fixed magnitude, when fusing). An effect the item already carries as a
    crafted affix stacks (module `stacking`); effects that cannot go on are skipped with a reason.
    main: the operation's rules (value, name_format). Returns {ok, affixes, changed, skipped, name, value,
    magnitude, base_cost, detail}."""
    fx = _fx(effects)
    parts = _parts(module)
    st = module.get("stacking") or {}
    affixes = copy.deepcopy(item.get("affixes") or [])
    loot = [a for a in affixes if a.get("type") not in CRAFTED]
    changed, skipped = [], []
    for add in adds:
        e = fx.get(add.get("effect"), {})
        typ = str(add.get("type", ""))
        rules = parts.get(typ, {})
        label = str((main.get("labels") or {}).get(add.get("effect")) or e.get("name", add.get("effect")))
        trig = trigger_for(rules, str(item.get("kind", "")), e) if e and rules else ""
        if not trig:
            skipped.append({"effect": add.get("effect"), "why": f"{label} cannot go on that."})
            continue
        n = {**names, "base_cost": float(e.get("base_cost", 1)), "item_level": float(item.get("item_level", 1)),
             "value": float(item.get("value", 0)), **(add.get("names") or {})}
        over = (rules.get("effects") or {}).get(e["id"], {})
        added = int(add["value"]) if "value" in add else max(1, int(math.floor(_eval(over.get("magnitude", rules.get("magnitude", "1")), n))))
        same = next((a for a in affixes if a.get("effect") == e["id"]), None)
        if same is not None:
            layers = int(same.get("layers", 1))
            if same.get("type") not in CRAFTED or not st.get("enabled", False):
                skipped.append({"effect": e["id"], "why": f"It already carries {label}."})
            elif layers >= int(st.get("max_layers", 1)):
                skipped.append({"effect": e["id"], "why": f"{label} cannot grow stronger on it."})
            else:
                same["value"] = max(1, int(math.floor(_eval(st.get("value", "current"), {"current": float(same["value"]), "added": float(added),
                                                                                         "layers": float(layers)}))))
                same["layers"] = min(int(st.get("max_layers", 1)), layers + int(add.get("layers", 1)))
                changed.append({"effect": e["id"], "added": added, "value": same["value"], "layers": same["layers"], "stacked": True,
                                "base_cost": float(e.get("base_cost", 1))})
            continue
        if loot and not rules.get("magic_items", False):
            skipped.append({"effect": e["id"], "why": "It is already magical."})
            continue
        if sum(1 for a in affixes if a.get("type") == typ) >= int(rules.get("max_per_item", 1)):
            skipped.append({"effect": e["id"], "why": f"It holds no more {typ}s."})
            continue
        affixes.append({"id": f"{typ}_{e['id']}", "type": typ, "name": label, "effect": e["id"], "trigger": trig, "value": added,
                        "layers": int(add.get("layers", 1))})
        changed.append({"effect": e["id"], "added": added, "value": added, "layers": int(add.get("layers", 1)), "stacked": False,
                        "base_cost": float(e.get("base_cost", 1))})
    if not changed:
        return {"ok": False, "detail": skipped[0]["why"] if skipped else "Nothing to put on it.", "skipped": skipped}
    mag = sum(c["added"] for c in changed)
    cost = max(c["base_cost"] for c in changed)
    n = {**names, "base_cost": cost, "item_level": float(item.get("item_level", 1)), "value": float(item.get("value", 0)),
         "magnitude": float(mag), **(main.get("names") or {})}
    first = next(a for a in affixes if a.get("effect") == changed[0]["effect"])
    name = str(item.get("name", ""))
    if not item.get("affixes"):
        name = str(main.get("name_format", "{item}")).replace("{item}", name).replace("{enchantment}", str(first.get("name", "")))
    return {"ok": True, "affixes": affixes, "changed": changed, "skipped": skipped, "name": name,
            "value": max(0, int(math.floor(_eval(main.get("value", "value"), n)))), "magnitude": mag, "base_cost": cost, "detail": name}


def enchant(module: dict, effects: dict, item: dict, effect_id: str, names: dict) -> dict:
    """Enchanting an item with an effect: bind's result plus reagent {base, count}."""
    en = section(module, "enchanting")
    if not en:
        return {"ok": False, "detail": "Enchanting is off."}
    if effect_id not in _fx(effects):
        return {"ok": False, "detail": f"No effect {effect_id}."}
    r = bind(module, effects, item, [{"effect": effect_id, "type": "enchantment"}], names,
             {"value": en.get("value", "value"), "name_format": en.get("name_format", "{item}"), "labels": en.get("names") or {}})
    if not r["ok"]:
        return r
    reagent = en.get("reagent") or {}
    n = {**names, "base_cost": r["base_cost"], "item_level": float(item.get("item_level", 1)), "value": float(item.get("value", 0)),
         "magnitude": float(r["magnitude"])}
    r["reagent"] = {"base": str(reagent.get("base", "")),
                    "count": max(0, int(math.floor(_eval(reagent.get("count", "0"), n)))) if reagent.get("base") else 0}
    return r


def infuse(module: dict, effects: dict, item: dict, potion: dict, names: dict) -> dict:
    """Infusing an item with a potion's effects (alchemy.infuse): each effect binds by the infusion formula, with
    names potion_magnitude and potion_duration."""
    al = section(module, "alchemy")
    inf = al.get("infuse") or {}
    if not al or not inf or not inf.get("enabled", True):
        return {"ok": False, "detail": "Infusing is off."}
    adds = [{"effect": x.get("effect"), "type": "infusion",
             "names": {"potion_magnitude": float(x.get("magnitude", 0)), "potion_duration": float(x.get("duration", 0))}}
            for x in potion.get("effects", [])]
    return bind(module, effects, item, adds, names, {"value": inf.get("value", "value"), "name_format": inf.get("name_format", "{item}"),
                                                     "labels": al.get("effect_names") or {}})


def fuse(module: dict, effects: dict, target: dict, source: dict, names: dict) -> dict:
    """Fusing two items (stacking.fuse): the source's crafted effects move onto the target, stacking where it
    already carries them; the source is destroyed. Loot affixes move too when fuse.loot is true (as enchantments)."""
    st = module.get("stacking") or {}
    fu = st.get("fuse") or {}
    if not st.get("enabled", False) or not fu.get("enabled", False):
        return {"ok": False, "detail": "Fusing is off."}
    adds = []
    for a in source.get("affixes") or []:
        if a.get("type") in CRAFTED:
            adds.append({"effect": a.get("effect"), "type": a["type"], "value": int(a.get("value", 1)), "layers": int(a.get("layers", 1))})
        elif fu.get("loot", False):
            adds.append({"effect": a.get("effect"), "type": "enchantment", "value": int(a.get("value", 1)), "layers": 1})
    if not adds:
        return {"ok": False, "detail": "It holds nothing to fuse."}
    return bind(module, effects, target, adds, names, {"value": fu.get("value", "value"), "name_format": "{item}",
                                                       "names": {"source_value": float(source.get("value", 0))}})


def disenchant(module: dict, effects: dict, item: dict) -> dict:
    """Taking an item apart: {ok, learns: [effect ids], reagent: {base, count}, detail}."""
    en = section(module, "enchanting")
    dis = en.get("disenchant") or {}
    if not en or not dis.get("enabled", True):
        return {"ok": False, "detail": "Disenchanting is off."}
    affixes = item.get("affixes") or []
    if not affixes:
        return {"ok": False, "detail": "It holds no magic."}
    fx = _fx(effects)
    learns = []
    if dis.get("learns", True):
        for a in affixes:
            e = fx.get(a.get("effect"), {})
            if any(trigger_for(en, k, e) for k in (en.get("kinds") or {})) and a["effect"] not in learns:
                learns.append(a["effect"])
    n = {"affixes": float(len(affixes)), "item_level": float(item.get("item_level", 1)), "value": float(item.get("value", 0))}
    base = str((en.get("reagent") or {}).get("base", ""))
    return {"ok": True, "learns": learns, "reagent": {"base": base, "count": max(0, int(math.floor(_eval(dis.get("yield", "1"), n)))) if base else 0},
            "detail": "Disenchanted."}


# ------------------------------------------------------------------ generation (GM-side, frozen)

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", text.lower()).strip("_")[:40] or "ingredient"


def generate_ingredients(module: dict, effects: dict, items_module: dict, seed: str, count: int) -> list[dict]:
    """New ingredient bases. Every effect in the pool lands on at least `coverage` ingredients (counting those the
    module already has), so each can be brewed. Names come from the first effect's theme words (else `first`) and the source's words."""
    al = module.get("alchemy") or {}
    g = al.get("generate") or {}
    fx = effects.get("effects", [])
    pool = [e["id"] for e in fx if e["id"] not in g.get("exclude", []) and e.get("apply") not in g.get("exclude_applies", [])]
    if not pool:
        raise CraftingError("no effects to put on ingredients")
    rng = item_rules.Rng(f"ingredients:{seed}")
    have = [x.get("effect") for b in ingredient_bases(items_module).values() for x in b["ingredient"].get("effects", [])]
    deck = [eid for eid in pool for _ in range(max(0, int(g.get("coverage", 2)) - have.count(eid)))]
    for i in range(len(deck) - 1, 0, -1):
        j = rng.next() % (i + 1)
        deck[i], deck[j] = deck[j], deck[i]
    taken_ids = {b["id"] for b in items_module.get("bases", [])}
    taken_names = {str(b.get("name", "")).lower() for b in items_module.get("bases", [])}
    lo, hi = g.get("effects_per", [2, 4])
    plo, phi = g.get("potency", [1, 1])
    out: list[dict] = []
    limit = max(1, int(count)) * 4 + len(deck)
    while (len(out) < int(count) or deck) and len(out) < limit:
        want = min(rng.range(lo, hi), len(pool))
        chosen: list[str] = []
        while len(chosen) < want:
            k = next((i for i, eid in enumerate(deck) if eid not in chosen), None)
            if k is not None:
                chosen.append(deck.pop(k))
            else:
                rest = [eid for eid in pool if eid not in chosen]
                chosen.append(rest[rng.next() % len(rest)])
        pots = [rng.range(int(round(plo * 100)), int(round(phi * 100))) / 100 for _ in chosen]
        source = rng.pick(g.get("sources", []), "weight", 1) or {"id": "herb", "words": ["Herb"]}
        firsts = (g.get("themes") or {}).get(chosen[0]) or g.get("first") or ["Strange"]
        words = source.get("words") or ["Herb"]
        name = ""
        for _ in range(24):
            cand = f"{firsts[rng.next() % len(firsts)]} {words[rng.next() % len(words)]}"
            if cand.lower() not in taken_names:
                name = cand
                break
        if not name:
            n = 2
            base_name = f"{firsts[0]} {words[0]}"
            while f"{base_name} {n}".lower() in taken_names:
                n += 1
            name = f"{base_name} {n}"
        bid = _slug(name)
        while bid in taken_ids:
            bid = f"{bid}_x"
        taken_ids.add(bid)
        taken_names.add(name.lower())
        vn = {"potency": sum(pots) / len(pots), "effects": float(len(chosen))}
        base = {"id": bid, "name": name, "kind": "ingredient", "slot": "", "level": rng.range(*g.get("level", [1, 1])),
                "weight": float(g.get("weight", 0.1)), "value": max(0, int(math.floor(_eval(g.get("value", "1"), vn)))),
                "rarity": rng.range(*g.get("rarity", [50, 50])), "tiers": [str(items_module["tiers"][0]["id"])], "stack": True,
                "ingredient": {"effects": [{"effect": eid, "potency": p} for eid, p in zip(chosen, pots)],
                               "source": str(source.get("id", "")), "biomes": list(source.get("biomes", []))},
                "generated": str(seed)}
        if source.get("art"):
            base["art"] = str(source["art"])
        out.append(base)
    return out


def generate_recipes(module: dict, effects: dict, items_module: dict, seed: str, names: dict) -> list[dict]:
    """New recipes until every ingredient is in `min_recipes` recipes. Each joins ingredients that brew together;
    its effects are the plain brew's at the reference skill (alchemy.recipe_generate: skill, level), reshaped by
    the magnitude, duration, and value formulas. Raises when an ingredient cannot reach the minimum."""
    al = module.get("alchemy") or {}
    g = al.get("recipe_generate") or {}
    need = int(module.get("min_recipes", 0))
    plain = copy.deepcopy(module)
    plain["alchemy"]["recipes"] = []
    ing = ingredient_bases(items_module)
    ids = sorted(ing)
    carries = {i: {x.get("effect") for x in ing[i]["ingredient"].get("effects", [])} for i in ids}
    counts = recipe_counts(module, items_module)
    taken = {tuple(sorted(r.get("ingredients", []))) for r in al.get("recipes", [])}
    used_names = {str(r.get("name", "")).lower() for r in al.get("recipes", [])}
    used_ids = {r.get("id") for r in al.get("recipes", [])}
    lo, hi = g.get("size", al.get("ingredients", [2, 3]))
    rng = item_rules.Rng(f"recipes:{seed}")
    out: list[dict] = []
    misses = 0
    while True:
        short = sorted((i for i in ids if counts[i] < need), key=lambda i: (counts[i], i))
        if not short:
            break
        if misses > 50 * len(ids):
            raise CraftingError(f"{short[0]} cannot reach {need} recipes: too few ingredients share its effects")
        combo = [short[(rng.next() % len(short)) if misses else 0]]
        size = rng.range(lo, hi)
        while len(combo) < size:
            mine = set().union(*(carries[c] for c in combo))
            cands = [b for b in ids if b not in combo and carries[b] & mine]
            pool = [b for b in cands if counts[b] < need] or cands
            if not pool:
                break
            combo.append(pool[rng.next() % len(pool)])
        key = tuple(sorted(combo))
        brewed = brew(plain, effects, items_module, combo, names) if len(combo) >= lo else {"ok": False}
        if key in taken or not brewed.get("ok"):
            misses += 1
            continue
        taken.add(key)
        words = g.get("poison_words" if brewed["harmful"] else "potion_words") or ["Brew"]
        firsts = g.get("first") or ["Old"]
        name = ""
        for _ in range(40):
            cand = str(g.get("name_format", "{first} {word}")).replace("{first}", firsts[rng.next() % len(firsts)]).replace("{word}", words[rng.next() % len(words)])
            if cand.lower() not in used_names:
                name = cand
                break
        if not name:
            name = f"{firsts[0]} {words[0]} {len(used_names) + 1}"
        used_names.add(name.lower())
        rid = _slug(name)
        while rid in used_ids:
            rid = f"{rid}_x"
        used_ids.add(rid)
        fx = []
        for x in brewed["effects"]:
            n = {"magnitude": x["magnitude"], "duration": x["duration"]}
            fx.append({"effect": x["effect"], "magnitude": round(max(0.0, _eval(g.get("magnitude", "magnitude"), n)), 2),
                       "duration": round(max(0.0, _eval(g.get("duration", "duration"), n)), 2)})
        out.append({"id": rid, "name": name, "ingredients": list(combo), "effects": fx,
                    "value": max(0, int(math.floor(_eval(g.get("value", "value"), {"value": float(brewed["value"])})))), "generated": str(seed)})
        for c in combo:
            counts[c] += 1
    return out


def generate_affixes(module: dict, effects: dict, items_module: dict) -> list[dict]:
    """New enchantment affixes for loot: a ladder of ranks for each effect that enchanting can place and no
    existing affix already carries."""
    en = module.get("enchanting") or {}
    g = en.get("generate") or {}
    have = {a.get("id") for a in items_module.get("affixes", [])}
    covered = {a.get("effect") for a in items_module.get("affixes", [])}
    out = []
    for e in effects.get("effects", []):
        if e["id"] in covered or e["id"] in g.get("exclude", []):
            continue
        by_trigger: dict[str, list[str]] = {}
        for kind in en.get("kinds") or {}:
            trig = trigger_for(en, kind, e)
            if trig:
                by_trigger.setdefault(trig, []).append(kind)
        label = str((en.get("names") or {}).get(e["id"]) or e.get("name", e["id"]))
        for trig, kinds in by_trigger.items():
            for rank in g.get("ranks", []):
                aid = f"{e['id']}_{rank['id']}" if len(by_trigger) == 1 else f"{e['id']}_{trig}_{rank['id']}"
                if aid in have:
                    continue
                v = _eval(g.get("value", "1"), {"base_cost": float(e.get("base_cost", 1)), "level": float(rank.get("level", 1)),
                                                "scale": float(rank.get("scale", 1))})
                top = max(1, int(math.floor(v)))
                low = max(1, int(math.floor(top * (1 - float(g.get("spread", 0))))))
                name = " ".join(str(g.get("name_format", "{enchantment}")).replace("{rank}", str(rank.get("name", "")))
                                .replace("{enchantment}", label).split())
                out.append({"id": aid, "type": str(g.get("type", "suffix")), "name": name, "effect": e["id"], "level": int(rank.get("level", 1)),
                            "value": [low, top], "kinds": kinds, "group": e["id"], "rarity": int(rank.get("rarity", 50)), "trigger": trig,
                            "generated": True})
    return out


# ------------------------------------------------------------------ uses (no dead-end inputs)

def uses(module: dict, items_module: dict, actions_modules: list[dict] | None = None) -> dict:
    """Every crafting input of an items module and what it is good for: {base: [uses]}. Inputs are ingredients,
    materials (kind material), the enchanting reagent, and whatever an action consumes. A use is an effect it
    brews (one that `shared` ingredients carry), a recipe it belongs to, being the enchanting reagent, or an
    action that consumes it (docs/TOOLS.md)."""
    al = section(module, "alchemy")
    en = section(module, "enchanting")
    ing = ingredient_bases(items_module)
    carriers: dict[str, int] = {}
    for b in ing.values():
        for eid in {x.get("effect") for x in b["ingredient"].get("effects", [])}:
            carriers[eid] = carriers.get(eid, 0) + 1
    out: dict[str, list[str]] = {}
    for bid, b in ing.items():
        out[bid] = [f"brews {eid}" for eid in dict.fromkeys(x.get("effect") for x in b["ingredient"].get("effects", []))
                    if al and carriers.get(eid, 0) >= int(al.get("shared", 2))]
        out[bid] += [f"recipe {r.get('id')}" for r in al.get("recipes", []) if bid in r.get("ingredients", [])] if al else []
    reagent = str((en.get("reagent") or {}).get("base", "")) if en else ""
    if reagent:
        out.setdefault(reagent, []).append("enchanting reagent")
    for b in items_module.get("bases", []):
        if b.get("kind") == "material":
            out.setdefault(b["id"], [])
    import actions
    for am in actions_modules or []:
        for bid, acts in actions.consumers(am, items_module).items():
            out.setdefault(bid, []).extend(f"action {a}" for a in acts)
    return out


def recipe_counts(module: dict, items_module: dict) -> dict:
    """How many recipes name each ingredient: {base: count}."""
    out = {bid: 0 for bid in ingredient_bases(items_module)}
    for r in (module.get("alchemy") or {}).get("recipes", []):
        for i in set(r.get("ingredients", [])):
            if i in out:
                out[i] += 1
    return out


def recipe_errors(module: dict, items_modules: list[dict]) -> list[str]:
    """Ingredients in fewer than `min_recipes` recipes."""
    need = int(module.get("min_recipes", 0))
    if need <= 0 or not section(module, "alchemy"):
        return []
    return [f"{m.get('module_id')}: {bid} is in {n} recipe{'' if n == 1 else 's'}; every ingredient needs {need} (min_recipes)"
            for m in items_modules for bid, n in recipe_counts(module, m).items() if n < need]


def stubs(module: dict, items_module: dict, actions_modules: list[dict] | None = None) -> dict:
    """Inputs with fewer than `min_uses` uses: {base: [uses]}. Each is a dead end for whoever finds it."""
    need = int(module.get("min_uses", 1))
    return {bid: u for bid, u in uses(module, items_module, actions_modules).items() if len(u) < need}


# ------------------------------------------------------------------ validation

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


def _caster(systems: list[dict]) -> set | None:
    if not systems:
        return None
    common = None
    for s in systems:
        n = {a["id"] for a in s.get("attributes", [])} | {k["id"] for k in s.get("skills", [])} | {"level"}
        common = n if common is None else common & n
    return common


def _pair(v: Any, lo: float = 0) -> bool:
    return isinstance(v, list) and len(v) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v) and lo <= v[0] <= v[1]


def _kinds(where: str, kinds: Any) -> list[str]:
    if not isinstance(kinds, dict) or not kinds:
        return [f"{where} maps item kinds to {{trigger: [applies]}}"]
    return [f"{where}.{kind}: triggers are {sorted(TRIGGERS)}, each with applies it allows" for kind, trigs in kinds.items()
            if not isinstance(trigs, dict) or any(t not in TRIGGERS or not set(a) <= set(TRIGGERS[t]) for t, a in trigs.items())]


def stub_errors(module: dict, items_modules: list[dict], actions_modules: list[dict] | None = None) -> list[str]:
    out = []
    for m in items_modules:
        for bid, u in stubs(module, m, actions_modules).items():
            out.append(f"{m.get('module_id')}: {bid} has {len(u)} crafting use{'' if len(u) == 1 else 's'} "
                       f"({', '.join(u) or 'none'}); every input needs {module.get('min_uses')} (min_uses)")
    return out


def validate_module(module: dict, effects: dict, systems: list[dict], items_modules: list[dict], actions_modules: list[dict] | None = None) -> list[str]:
    errors: list[str] = []
    fx = _fx(effects)
    caster = _caster(systems)
    skills = None if not systems else set.intersection(*[{k["id"] for k in s.get("skills", [])} for s in systems])

    tools = set().union(*(item_rules.tool_names(m) for m in items_modules)) if items_modules else set()

    def with_(extra: set) -> set | None:
        return None if caster is None else caster | extra | tools

    al = module.get("alchemy")
    if al is not None:
        if not isinstance(al, dict):
            return ["alchemy must be an object"]
        if not isinstance(al.get("enabled", True), bool):
            errors.append("alchemy.enabled must be true or false")
        if skills is not None and al.get("skill", "") and al["skill"] not in skills:
            errors.append(f"alchemy.skill: no skill {al['skill']} in a system that uses this module")
        if not (_pair(al.get("ingredients"), 1) and isinstance(al["ingredients"][0], int)):
            errors.append("alchemy.ingredients must be [min, max] whole numbers, 1 or more")
        for key in ("shared", "max_effects"):
            if not (isinstance(al.get(key), int) and al.get(key) >= 1):
                errors.append(f"alchemy.{key} must be a whole number, 1 or more")
        per = {"potency", "potency_max", "carriers", "base_cost"}
        for key, allowed in (("chance", set()), ("count", set()), ("magnitude", per), ("duration", per),
                             ("value", {"effects", "base_cost_total", "magnitude_total", "duration_total"})):
            errors += _formula(f"alchemy.{key}", al.get(key), with_(allowed))
        for eid, over in (al.get("effects") or {}).items():
            if eid not in fx:
                errors.append(f"alchemy.effects.{eid}: no such effect")
            for key in ("magnitude", "duration"):
                if key in (over or {}):
                    errors += _formula(f"alchemy.effects.{eid}.{key}", over[key], with_(per))
        for eid in al.get("effect_names") or {}:
            if eid not in fx:
                errors.append(f"alchemy.effect_names.{eid}: no such effect")
        if not isinstance(al.get("names", {}), dict) or set(al.get("names", {})) - {"potion", "poison"}:
            errors.append("alchemy.names maps potion and poison to name formats with {effects}")
        know = al.get("knowledge") or {}
        if know:
            errors += _formula("alchemy.knowledge.known", know.get("known", "0"), with_(set()))
        eat = al.get("eat") or {}
        for key in ("magnitude", "duration"):
            if eat and key in eat:
                errors += _formula(f"alchemy.eat.{key}", eat[key], {"potency", "base_cost"} | (caster or set()))
        if (al.get("poison") or {}).get("enabled"):
            errors += _formula("alchemy.poison.hits", al["poison"].get("hits", "1"), with_(set()))
        for m in items_modules:
            ids = {b["id"] for b in m.get("bases", [])}
            if al.get("potion_base") and al["potion_base"] not in ids:
                errors.append(f"alchemy.potion_base: {m.get('module_id')} has no base {al['potion_base']}")
            ing = ingredient_bases(m)
            for r in al.get("recipes", []):
                for i in r.get("ingredients", []):
                    if i not in ing:
                        errors.append(f"recipe {r.get('id')}: {m.get('module_id')} has no ingredient {i}")
        rids = set()
        for r in al.get("recipes", []):
            where = f"recipe {r.get('id')}"
            if not _ID.match(str(r.get("id", ""))) or r.get("id") in rids:
                errors.append(f"{where}: needs a unique lowercase id")
            rids.add(r.get("id"))
            if not isinstance(r.get("ingredients"), list) or len(set(r["ingredients"])) != len(r["ingredients"]) or not r["ingredients"]:
                errors.append(f"{where}: ingredients lists different ingredient ids")
            for e in r.get("effects", []) or [None]:
                if not isinstance(e, dict) or e.get("effect") not in fx or not all(isinstance(e.get(k, 0), (int, float)) and e.get(k, 0) >= 0 for k in ("magnitude", "duration")):
                    errors.append(f"{where}: effects are [{{effect, magnitude, duration}}] with known effects")
                    break
        inf = al.get("infuse")
        if inf is not None:
            names = {"base_cost", "item_level", "value", "potion_magnitude", "potion_duration"}
            errors += _kinds("alchemy.infuse.kinds", inf.get("kinds"))
            if not (isinstance(inf.get("max_per_item"), int) and inf["max_per_item"] >= 1):
                errors.append("alchemy.infuse.max_per_item must be 1 or more")
            errors += _formula("alchemy.infuse.magnitude", inf.get("magnitude"), with_(names))
            errors += _formula("alchemy.infuse.value", inf.get("value"), with_({"base_cost", "item_level", "value", "magnitude"}))
            for eid, over in (inf.get("effects") or {}).items():
                if eid not in fx:
                    errors.append(f"alchemy.infuse.effects.{eid}: no such effect")
                elif "magnitude" in (over or {}):
                    errors += _formula(f"alchemy.infuse.effects.{eid}.magnitude", over["magnitude"], with_(names))
        g = al.get("generate") or {}
        if g:
            if not _pair(g.get("effects_per"), 1) or not _pair(g.get("potency"), 0) or not _pair(g.get("level"), 1) or not _pair(g.get("rarity"), 0):
                errors.append("alchemy.generate: effects_per, potency, level, and rarity are [low, high]")
            if not isinstance(g.get("coverage", 1), int) or g.get("coverage", 1) < 1:
                errors.append("alchemy.generate.coverage must be 1 or more")
            if not g.get("sources") or not all(isinstance(s, dict) and _ID.match(str(s.get("id", ""))) and s.get("words") for s in g["sources"]):
                errors.append("alchemy.generate.sources lists {id, words, biomes?, weight?}")
            errors += _formula("alchemy.generate.value", g.get("value", "1"), {"potency", "effects"})
            for eid in (g.get("themes") or {}):
                if eid not in fx:
                    errors.append(f"alchemy.generate.themes.{eid}: no such effect")
    en = module.get("enchanting")
    if en is not None:
        if not isinstance(en, dict):
            return errors + ["enchanting must be an object"]
        if not isinstance(en.get("enabled", True), bool):
            errors.append("enchanting.enabled must be true or false")
        if skills is not None and en.get("skill", "") and en["skill"] not in skills:
            errors.append(f"enchanting.skill: no skill {en['skill']} in a system that uses this module")
        errors += _kinds("enchanting.kinds", en.get("kinds"))
        if not (isinstance(en.get("max_per_item"), int) and en["max_per_item"] >= 1):
            errors.append("enchanting.max_per_item must be 1 or more")
        names = {"base_cost", "item_level", "value"}
        errors += _formula("enchanting.magnitude", en.get("magnitude"), with_(names))
        errors += _formula("enchanting.value", en.get("value"), with_(names | {"magnitude"}))
        for eid, over in (en.get("effects") or {}).items():
            if eid not in fx:
                errors.append(f"enchanting.effects.{eid}: no such effect")
            if "magnitude" in (over or {}):
                errors += _formula(f"enchanting.effects.{eid}.magnitude", over["magnitude"], with_(names))
        reagent = en.get("reagent") or {}
        if reagent.get("base"):
            errors += _formula("enchanting.reagent.count", reagent.get("count"), with_(names | {"magnitude"}))
            for m in items_modules:
                if reagent["base"] not in {b["id"] for b in m.get("bases", [])}:
                    errors.append(f"enchanting.reagent.base: {m.get('module_id')} has no base {reagent['base']}")
        dis = en.get("disenchant") or {}
        if dis:
            errors += _formula("enchanting.disenchant.yield", dis.get("yield", "1"), {"affixes", "item_level", "value"})
        for eid in en.get("names") or {}:
            if eid not in fx:
                errors.append(f"enchanting.names.{eid}: no such effect")
        g = en.get("generate") or {}
        if g:
            if g.get("type") not in ("prefix", "suffix"):
                errors.append("enchanting.generate.type is prefix or suffix")
            errors += _formula("enchanting.generate.value", g.get("value", "1"), {"base_cost", "level", "scale"})
            if not g.get("ranks") or not all(isinstance(r, dict) and _ID.match(str(r.get("id", ""))) for r in g["ranks"]):
                errors.append("enchanting.generate.ranks lists {id, name, level, scale, rarity}")
    st = module.get("stacking")
    if st is not None:
        if not isinstance(st, dict):
            return errors + ["stacking must be an object"]
        if not isinstance(st.get("enabled", False), bool):
            errors.append("stacking.enabled must be true or false")
        if not (isinstance(st.get("max_layers"), int) and st["max_layers"] >= 1):
            errors.append("stacking.max_layers must be 1 or more")
        errors += _formula("stacking.value", st.get("value"), {"current", "added", "layers"})
        fu = st.get("fuse") or {}
        if fu:
            errors += _formula("stacking.fuse.value", fu.get("value", "value"), with_({"base_cost", "item_level", "value", "magnitude", "source_value"}))
    if not (isinstance(module.get("min_recipes", 0), int) and module.get("min_recipes", 0) >= 0):
        errors.append("min_recipes must be a whole number, 0 or more")
    else:
        errors += recipe_errors(module, items_modules)
    rg = (al or {}).get("recipe_generate")
    if rg is not None:
        if not isinstance(rg, dict):
            errors.append("alchemy.recipe_generate must be an object")
        else:
            span = (al or {}).get("ingredients", [2, 3])
            if not (_pair(rg.get("size", span), 1) and span[0] <= rg.get("size", span)[0] and rg.get("size", span)[1] <= span[1]):
                errors.append("alchemy.recipe_generate.size must be [low, high] within alchemy.ingredients")
            for key in ("skill", "level"):
                if not (isinstance(rg.get(key, 0), (int, float)) and rg.get(key, 0) >= 0):
                    errors.append(f"alchemy.recipe_generate.{key} must be 0 or more")
            for key in ("magnitude", "duration"):
                errors += _formula(f"alchemy.recipe_generate.{key}", rg.get(key, key), {"magnitude", "duration"})
            errors += _formula("alchemy.recipe_generate.value", rg.get("value", "value"), {"value"})
            for key in ("first", "potion_words", "poison_words"):
                if not (isinstance(rg.get(key), list) and rg[key] and all(isinstance(w, str) and w for w in rg[key])):
                    errors.append(f"alchemy.recipe_generate.{key} lists words")
    if not (isinstance(module.get("min_uses", 1), int) and module.get("min_uses", 1) >= 1):
        errors.append("min_uses must be a whole number, 1 or more")
    else:
        errors += stub_errors(module, items_modules, actions_modules)
        g = (al or {}).get("generate") or {}
        if g and _pair(g.get("effects_per"), 1) and g["effects_per"][0] < int(module.get("min_uses", 1)):
            errors.append(f"alchemy.generate.effects_per must start at min_uses ({module.get('min_uses')}) or more")
        if g and al and int(g.get("coverage", 1)) < int(al.get("shared", 2)):
            errors.append("alchemy.generate.coverage must be at least alchemy.shared, or generated effects brew nothing")
    if al is None and en is None:
        errors.append("a crafting module has alchemy, enchanting, or both")
    return errors


# ------------------------------------------------------------------ GM helpers

def _modules():
    import rules_modules
    return rules_modules


def for_system(root: Path, system: dict) -> tuple[dict, dict, dict]:
    """(crafting, effects, items) modules of a sheet system."""
    rm = _modules()
    mods = system.get("modules") or {}
    if not mods.get("crafting") or not mods.get("items"):
        raise CraftingError(f"{system.get('system_id')} has no crafting or items module")
    module = rm.get(root, "crafting", mods["crafting"])
    return module, rm.get(root, "effects", str(module.get("effects", ""))), rm.get(root, "items", mods["items"])


def reference_names(system: dict, module: dict) -> dict:
    """Formula names for generated recipes: attributes at 10, skills at recipe_generate.skill, its level."""
    g = (module.get("alchemy") or {}).get("recipe_generate") or {}
    names = {a["id"]: 10.0 for a in system.get("attributes", [])}
    names.update({k["id"]: float(g.get("skill", 0)) for k in system.get("skills", [])})
    names["level"] = float(g.get("level", 1))
    return names


def _write_pair(root: Path, role: str, items_module: dict, module: dict) -> None:
    """Save an items module and its crafting module together: each checks against the other, so both go to disk
    and both are checked; a failure puts the old files back."""
    rm = _modules()
    paths = [rm.path(root, "items", items_module["module_id"]), rm.path(root, "crafting", module["module_id"])]
    old = [p.read_text(encoding="utf-8") for p in paths]
    try:
        paths[1].write_text(json.dumps(module, indent=1) + "\n", encoding="utf-8")
        rm.save(root, "items", items_module, role, overwrite=True)
        errors = rm.validate(root, "crafting", module)
        if errors:
            raise CraftingError("; ".join(errors))
    except Exception:
        for p, text in zip(paths, old):
            p.write_text(text, encoding="utf-8")
        raise


def save_generated(root: Path, system: dict, what: str, role: str, seed: str = "gm", count: int = 12, save: bool = False) -> dict:
    """Generate ingredients, recipes, or enchantment affixes for a system; with save, append them (ingredients
    and affixes to its items module, recipes to its crafting module). New ingredients bring the recipes that
    min_recipes asks for. Entries already saved are never changed."""
    if save and role not in ("gm", "coding"):
        raise PermissionError("Only the gm or coding role saves generated content")
    module, effects, items_module = for_system(root, system)
    names = reference_names(system, module)
    items_new = copy.deepcopy(items_module)
    module_new = copy.deepcopy(module)
    if what == "ingredients":
        made = generate_ingredients(module, effects, items_module, seed, max(1, min(int(count), 200)))
        items_new.setdefault("bases", []).extend(made)
    elif what == "affixes":
        made = generate_affixes(module, effects, items_module)
        items_new.setdefault("affixes", []).extend(made)
    elif what != "recipes":
        raise CraftingError("what is ingredients, recipes, or affixes")
    else:
        made = []
    recipes = generate_recipes(module, effects, items_new, seed, names) if section(module, "alchemy") else []
    module_new["alchemy"]["recipes"] = list(module_new["alchemy"].get("recipes", [])) + recipes if recipes else module_new.get("alchemy", {}).get("recipes", [])
    if what == "recipes":
        made = recipes
    changed = bool(made or recipes)
    if save and changed:
        if what == "recipes":
            _modules().save(root, "crafting", module_new, role, overwrite=True)
        elif recipes:
            _write_pair(root, role, items_new, module_new)
        else:
            _modules().save(root, "items", items_new, role, overwrite=True)
    return {"made": made, "recipes": recipes, "saved": bool(save and changed), "items_module": items_module.get("module_id"),
            "crafting_module": module.get("module_id")}


def vectors(root: Path) -> dict:
    """Shared cases: the Python and Godot suites both check tests/fixtures/crafting_vectors.json."""
    rm = _modules()
    out: dict = {"format": 1, "brews": [], "enchants": []}  # enchants: enchant, infuse, and fuse cases
    for p in sorted((Path(root) / "content" / "rules" / "crafting").glob("*.json")):
        module = json.loads(p.read_text(encoding="utf-8"))
        effects = rm.get(root, "effects", module["effects"])
        for system in rm.used_by(root, "crafting", module["module_id"]):
            items_module = rm.get(root, "items", system["modules"]["items"])
            attrs = [a["id"] for a in system.get("attributes", [])]
            skills = [k["id"] for k in system.get("skills", [])]
            ing = sorted(ingredient_bases(items_module))
            for n, (base, rank, level) in enumerate(((10, 0, 1), (14, 3, 4), (18, 6, 9))):
                names = {**{a: float(base + i % 3) for i, a in enumerate(attrs)}, **{k: float(rank) for k in skills}, "level": float(level)}
                for i in range(len(ing)):
                    for size in (2, 3):
                        ids = [ing[(i + j * (n + 1)) % len(ing)] for j in range(size)]
                        if len(set(ids)) == size:
                            out["brews"].append({"module": module["module_id"], "items": items_module["module_id"], "names": names,
                                                 "ingredients": ids, "result": brew(module, effects, items_module, ids, names)})
                potions = [x["result"] for x in out["brews"][-6:] if x["result"].get("ok")]
                per_kind: dict[str, int] = {}
                for b in items_module.get("bases", []):
                    if b.get("kind") not in (module.get("enchanting") or {}).get("kinds", {}) or per_kind.get(b["kind"], 0) >= 2:
                        continue
                    per_kind[b["kind"]] = per_kind.get(b["kind"], 0) + 1
                    item = {"name": b["name"], "kind": b["kind"], "item_level": level * 2, "value": b.get("value", 0), "affixes": []}
                    for e in effects.get("effects", []):
                        r = enchant(module, effects, item, e["id"], names)
                        if not r["ok"]:
                            continue
                        out["enchants"].append({"op": "enchant", "names": names, "item": item, "effect": e["id"], "result": r})
                        again = {**item, "affixes": r["affixes"], "name": r["name"], "value": r["value"]}
                        out["enchants"].append({"op": "enchant", "names": names, "item": again, "effect": e["id"],
                                                "result": enchant(module, effects, again, e["id"], names)})
                        for pot in potions[:2]:
                            out["enchants"].append({"op": "infuse", "names": names, "item": again, "potion": pot,
                                                    "result": infuse(module, effects, again, pot, names)})
                        out["enchants"].append({"op": "fuse", "names": names, "item": again, "source": again,
                                                "result": fuse(module, effects, again, again, names)})
    return out
