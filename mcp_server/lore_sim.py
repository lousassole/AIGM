"""Seeded history simulation. The simulation is the source of truth for lore.

Text, books, memories, and quest hooks are derived from the facts this module records, so they
cannot contradict each other. The whole state lives in one JSON-safe dictionary. That makes a
world saveable, diffable, and extendable with advance(). Every year draws from its own random
stream (seed + year), so a given seed always produces the same world.
"""
from __future__ import annotations

import hashlib
import math
import random
from typing import Any
import tuning

FORMAT = 1


class _Tuned:
    """The simulation's values (docs/TUNING.md, keys lore.*), read as t[key]."""
    def __getitem__(self, key: str) -> Any:
        return tuning.current(key)


t = _Tuned()


def defaults() -> dict:
    """A new world's parameters when the GM gives none."""
    return {"years": t["lore.default_years"], "civ_count": t["lore.default_civ_count"], "violence": t["lore.default_violence"],
            "hardship": t["lore.default_hardship"], "mythic": t["lore.default_mythic"], "races": [], "world_id": "main"}


def site_cap(stype: str) -> int:
    """The population a settlement of this type grows toward."""
    return {"hamlet": t["lore.site_cap_hamlet"], "town": t["lore.site_cap_town"], "city": t["lore.site_cap_city"]}[stype]


class Rng:
    def __init__(self, seed: int, label: str):
        digest = hashlib.sha256(f"{seed}:{label}".encode()).digest()
        self.r = random.Random(int.from_bytes(digest[:8], "big"))

    def chance(self, p: float) -> bool:
        return self.r.random() < p

    def int(self, a: int, b: int) -> int:
        return a + int(self.r.random() * (b - a + 1))

    def uniform(self, a: float, b: float) -> float:
        return a + self.r.random() * (b - a)

    def pick(self, seq):
        return seq[int(self.r.random() * len(seq))]

    def weighted(self, pairs):
        total = sum(w for _, w in pairs)
        roll = self.r.random() * total
        for item, weight in pairs:
            roll -= weight
            if roll <= 0:
                return item
        return pairs[-1][0]

    def shuffle(self, items: list) -> list:
        for i in range(len(items) - 1, 0, -1):
            j = self.int(0, i)
            items[i], items[j] = items[j], items[i]
        return items


# ------------------------------------------------------------------------- names

def _roman(n: int) -> str:
    out = ""
    for value, sym in ((10, "X"), (9, "IX"), (5, "V"), (4, "IV"), (1, "I")):
        while n >= value:
            out += sym
            n -= value
    return out


def _unique(h: dict, name: str) -> str:
    used = h["used_names"]
    base, n = name, 1
    while name.lower() in used:
        n += 1
        name = f"{base} {_roman(n)}"
    used[name.lower()] = 1
    return name


def person_name(h: dict, rng: Rng, race: dict) -> str:
    for _ in range(40):
        parts = []
        for i in range(rng.int(*t["lore.name_syllables"])):
            onset = "" if i > 0 and rng.chance(t["lore.name_open_syllable_chance"]) else rng.pick(race["onset"])
            parts.append(onset + rng.pick(race["vowel"]))
        name = ("".join(parts) + rng.pick(race["coda"])).capitalize()
        if t["lore.name_length"][0] <= len(name) <= t["lore.name_length"][1] and name.lower() not in h["used_names"]:
            return _unique(h, name)
    return _unique(h, name)


def place_name(h: dict, rng: Rng, race: dict) -> str:
    stem = person_name(h, rng, race)
    del h["used_names"][stem.lower()]
    return _unique(h, stem + rng.pick(race["place_suffix"]))


# ----------------------------------------------------------------------- helpers

def emit(h: dict, etype: str, year: int, importance: int, civs=(), figures=(), sites=(), war: str | None = None, **data) -> dict:
    h["counters"]["ev"] += 1
    event = {"id": "ev_%05d" % h["counters"]["ev"], "year": year, "type": etype, "importance": importance,
             "civs": list(dict.fromkeys(civs)), "figures": list(dict.fromkeys(figures)),
             "sites": list(dict.fromkeys(sites)), "war": war, "data": data}
    h["events"].append(event)
    return event


def alive(fig: dict | None) -> bool:
    return fig is not None and fig["death"] is None


def active_civs(h: dict) -> list[dict]:
    return [h["civs"][k] for k in sorted(h["civs"]) if h["civs"][k]["fallen"] is None]


def civ_sites(h: dict, civ_id: str) -> list[dict]:
    return [h["sites"][s] for s in sorted(h["civs"][civ_id]["sites"])]


def living(h: dict, civ_id: str, roles=("noble", "hero")) -> list[dict]:
    return [f for k, f in sorted(h["figures"].items()) if alive(f) and f["civ"] == civ_id and f["role"] in roles]


def pair_key(a: str, b: str) -> str:
    return "|".join(sorted((a, b)))


def dist(a: dict, b: dict) -> float:
    return math.hypot(a["x"] - b["x"], a["y"] - b["y"])


def civ_distance(h: dict, a: str, b: str) -> float:
    sa, sb = civ_sites(h, a), civ_sites(h, b)
    return min((dist(x, y) for x in sa for y in sb), default=9999.0)


def relation(h: dict, a: str, b: str) -> int:
    return int(h["civs"][a]["relations"].get(b, 0))


def add_relation(h: dict, a: str, b: str, delta: float) -> None:
    for x, y in ((a, b), (b, a)):
        v = h["civs"][x]["relations"].get(y, 0) + delta
        h["civs"][x]["relations"][y] = int(max(-100, min(100, round(v))))


def at_war(h: dict, a: str, b: str) -> dict | None:
    for war in h["wars"].values():
        if war["ended"] is None and {war["aggressor"], war["defender"]} == {a, b}:
            return war
    return None


def allied(h: dict, a: str, b: str) -> bool:
    return pair_key(a, b) in h["alliances"]


def title_for(h: dict, tables: dict, civ: dict, fig: dict) -> str:
    return tables["titles"][civ["government"]][fig["sex"]]


def new_figure(h: dict, rng: Rng, tables: dict, civ_id: str, birth: int, role: str, parents=(None, None),
               home: str | None = None, race: str | None = None, traits: list | None = None) -> dict:
    civ = h["civs"][civ_id]
    race_name = race or civ["race"]
    race_t = tables["races"][race_name]
    h["counters"]["fig"] += 1
    fid = "fig_%04d" % h["counters"]["fig"]
    if traits is None:
        pool = list(tables["traits"])
        traits = []
        for parent in parents:
            if parent and rng.chance(t["lore.trait_inherit_chance"]):
                inherited = h["figures"][parent]["traits"]
                if inherited:
                    traits.append(rng.pick(inherited))
        while len(traits) < t["lore.min_traits"]:
            traits.append(rng.pick(pool))
        traits = list(dict.fromkeys(traits))[:t["lore.max_traits"]]
    fig = {"id": fid, "name": person_name(h, rng, race_t), "epithet": None, "race": race_name,
           "sex": rng.pick(["m", "f"]), "civ": civ_id, "birth": birth, "death": None, "cause": None,
           "life": rng.int(*race_t["lifespan"]), "traits": traits, "role": role,
           "parents": [parents[0], parents[1]], "spouse": None, "children": [],
           "home": home or (parents[0] and h["figures"][parents[0]]["home"]) or civ["capital"],
           "deeds": 0, "renown": 0, "legendary": False, "deposed": None}
    h["figures"][fid] = fig
    for parent in parents:
        if parent:
            h["figures"][parent]["children"].append(fid)
    return fig


def kill(h: dict, fig: dict, year: int, cause: str) -> None:
    fig["death"] = year
    fig["cause"] = cause
    if fig["spouse"]:
        pass  # the surviving spouse keeps the link; marriage checks use alive()
    civ = h["civs"].get(fig["civ"])
    if civ and civ["ruler"] == fig["id"]:
        civ["ruler"] = None
        if civ["rulers"]:
            civ["rulers"][-1]["to"] = year


def civ_pop(h: dict, civ_id: str) -> int:
    return sum(s["population"] for s in civ_sites(h, civ_id))


def sync_pop(h: dict, civ_id: str) -> None:
    h["civs"][civ_id]["population"] = civ_pop(h, civ_id)


def lose_people(h: dict, civ_id: str, n: int) -> None:
    sites = sorted(civ_sites(h, civ_id), key=lambda s: (-s["population"], s["id"]))
    total = sum(s["population"] for s in sites) or 1
    for s in sites:
        s["population"] = max(0, s["population"] - int(n * s["population"] / total))
    sync_pop(h, civ_id)


def soldiers(h: dict, civ_id: str) -> float:
    civ = h["civs"][civ_id]
    rate = tuning.current("lore.military_rate") * (t["lore.martial_bonus"] if "martial" in civ["values"] else 1.0)
    return civ_pop(h, civ_id) * rate * (t["lore.soldier_base_morale"] + t["lore.soldier_stability_morale"] * civ["stability"] / 100)


# --------------------------------------------------------------------- creation

def _place(h: dict, rng: Rng, min_dist: float | None = None, near: dict | None = None) -> tuple[int, int]:
    min_dist = t["lore.site_spacing"] if min_dist is None else min_dist
    size, margin, edge = tuning.current("lore.map_size"), t["lore.map_margin"], t["lore.map_edge"]
    for _ in range(80):
        if near:
            ang = rng.uniform(0, 6.283)
            r = rng.uniform(*t["lore.colony_distance"])
            x, y = int(near["x"] + math.cos(ang) * r), int(near["y"] + math.sin(ang) * r)
        else:
            x, y = rng.int(margin, size - margin), rng.int(margin, size - margin)
        x, y = max(edge, min(size - edge, x)), max(edge, min(size - edge, y))
        if all(math.hypot(x - s["x"], y - s["y"]) >= min_dist * (t["lore.colony_spacing_factor"] if near else 1.0) for s in h["sites"].values()):
            return x, y
    return rng.int(edge, size - edge), rng.int(edge, size - edge)


def new_site(h: dict, rng: Rng, tables: dict, civ_id: str, stype: str, pop: int, year: int, near: dict | None = None) -> dict:
    civ = h["civs"][civ_id]
    h["counters"]["site"] += 1
    x, y = _place(h, rng, near=near)
    site = {"id": "site_%03d" % h["counters"]["site"], "name": place_name(h, rng, tables["races"][civ["race"]]),
            "type": stype, "civ": civ_id, "x": x, "y": y, "population": pop, "founded": year,
            "destroyed": None, "owners": [{"civ": civ_id, "from": year, "to": None}], "former_civ": None}
    h["sites"][site["id"]] = site
    civ["sites"].append(site["id"])
    return site


def _new_civ(h: dict, rng: Rng, tables: dict, race: str, year: int, government: str | None = None) -> dict:
    race_t = tables["races"][race]
    h["counters"]["civ"] += 1
    cid = "civ_%02d" % h["counters"]["civ"]
    stem = place_name(h, rng, race_t)
    gov = government or rng.pick(race_t["governments"])
    pattern = rng.pick(race_t["civ_patterns"])
    civ = {"id": cid, "name": _unique(h, pattern.replace("{X}", stem)), "short": stem, "race": race,
           "government": gov, "values": rng.shuffle(list(tables["values"]))[:2], "capital": None,
           "sites": [], "population": 0, "wealth": t["lore.start_wealth"], "stability": t["lore.start_stability"], "ruler": None, "rulers": [],
           "relations": {}, "founded": year, "fallen": None, "parent": None}
    h["civs"][cid] = civ
    return civ


def _install_ruler(h: dict, rng: Rng, tables: dict, civ: dict, fig: dict, year: int, how: str, predecessor: str | None) -> None:
    civ["ruler"] = fig["id"]
    civ["rulers"].append({"figure": fig["id"], "from": year, "to": None})
    emit(h, "ruler_accession", year, 3, [civ["id"]], [fig["id"]] + ([predecessor] if predecessor else []),
         [civ["capital"]], how=how, title=title_for(h, tables, civ, fig), predecessor=predecessor)


def new_world(seed: int, params: dict[str, Any], tables: dict) -> dict:
    p = {**defaults(), **{k: v for k, v in params.items() if v is not None}}
    p["civ_count"] = max(t["lore.min_civs"], min(t["lore.max_civs"], int(p["civ_count"])))
    p["years"] = max(0, min(t["lore.max_years"], int(p["years"])))
    race_pool = [r for r in (p["races"] or sorted(tables["races"])) if r in tables["races"]] or sorted(tables["races"])
    h: dict[str, Any] = {
        "format": FORMAT, "seed": int(seed), "world_id": str(p["world_id"]), "year": 0, "params": p,
        "tables_hash": tables_hash(tables), "civs": {}, "sites": {}, "figures": {}, "wars": {}, "beasts": {},
        "events": [], "alliances": [], "truces": {}, "used_names": {},
        "counters": {"ev": 0, "fig": 0, "site": 0, "civ": 0, "war": 0, "beast": 0}}
    rng = Rng(seed, "genesis")
    for i in range(p["civ_count"]):
        race = race_pool[i % len(race_pool)] if i < len(race_pool) else rng.pick(race_pool)
        civ = _new_civ(h, rng, tables, race, 0)
        capital = new_site(h, rng, tables, civ["id"], "city", rng.int(*t["lore.capital_population"]), 0)
        civ["capital"] = capital["id"]
        for _ in range(rng.int(*t["lore.start_sites"])):
            new_site(h, rng, tables, civ["id"], "town" if rng.chance(t["lore.start_town_chance"]) else "hamlet", rng.int(*t["lore.start_site_population"]), 0, near=capital)
        sync_pop(h, civ["id"])
        emit(h, "civ_founded", 0, 3, [civ["id"]], [], [civ["capital"]], race=race)
        first = new_figure(h, rng, tables, civ["id"], -rng.int(*t["lore.founder_age"]), "noble", home=civ["capital"])
        first["parents"] = [None, None]
        _install_ruler(h, rng, tables, civ, first, 0, "founding", None)
        for _ in range(rng.int(*t["lore.start_nobles"])):
            new_figure(h, rng, tables, civ["id"], -rng.int(*t["lore.start_noble_age"]), "noble", home=civ["capital"])
    ids = sorted(h["civs"])
    for i, a in enumerate(ids):
        for b in ids[i + 1:]:
            base = _affinity(tables, h["civs"][a]["race"], h["civs"][b]["race"])
            v = int(max(-100, min(100, base + rng.int(*t["lore.initial_relation_jitter"]))))
            h["civs"][a]["relations"][b] = v
            h["civs"][b]["relations"][a] = v
    for _ in range(p["years"]):
        step_year(h, tables)
    return h


def _affinity(tables: dict, a: str, b: str) -> int:
    aff = tables["affinity"]
    return int(aff.get(f"{a}:{b}", aff.get(f"{b}:{a}", 0)))


def tables_hash(tables: dict) -> str:
    import json
    return hashlib.sha256(json.dumps(tables, sort_keys=True).encode()).hexdigest()[:16]


def advance(h: dict, years: int, tables: dict) -> dict:
    for _ in range(max(0, min(t["lore.max_years"], int(years)))):
        step_year(h, tables)
    return h


# --------------------------------------------------------------------- the year

def step_year(h: dict, tables: dict) -> None:
    h["year"] += 1
    y = h["year"]
    rng = Rng(h["seed"], f"year:{y}")
    v, hard = float(h["params"]["violence"]), float(h["params"]["hardship"])
    _deaths(h, rng, tables, y, v)
    _succession(h, rng, tables, y)
    _families(h, rng, tables, y)
    for civ in active_civs(h):
        _economy(h, rng, tables, y, civ)
    for civ in active_civs(h):
        _fortune(h, rng, tables, y, civ, hard)
    _beasts(h, rng, tables, y)
    _diplomacy(h, rng, tables, y, v)
    _wars(h, rng, tables, y, v)
    _unrest(h, rng, tables, y)
    _collapse(h, rng, tables, y)


def _deaths(h, rng, tables, y, violence) -> None:
    for fid in sorted(h["figures"]):
        fig = h["figures"][fid]
        if not alive(fig):
            continue
        age = y - fig["birth"]
        life = fig["life"]
        if age >= life:
            p = 1.0
        elif age > t["lore.old_age_onset"] * life:
            p = ((age - t["lore.old_age_onset"] * life) / (t["lore.old_age_ramp"] * life)) ** 2 * t["lore.old_age_peak_chance"]
        else:
            p = t["lore.early_death_chance"]
        if not rng.chance(p):
            continue
        cause = "old age" if age >= t["lore.old_age_cause_from"] * life else rng.weighted(
            list(zip(("a wasting illness", "an accident", "a hunting accident", "a sudden fever"), t["lore.death_cause_weights"])))
        civ = h["civs"].get(fig["civ"])
        was_ruler = civ is not None and civ["ruler"] == fid
        kill(h, fig, y, cause)
        if was_ruler:
            emit(h, "ruler_death", y, 3, [fig["civ"]], [fid], [civ["capital"]], cause=cause)
        elif fig["role"] == "hero" or fig["legendary"]:
            emit(h, "death", y, 3 if fig["legendary"] else 2, [fig["civ"]], [fid], [], cause=cause)
    # Assassination of rulers.
    for civ in active_civs(h):
        ruler = h["figures"].get(civ["ruler"]) if civ["ruler"] else None
        if ruler is None or not alive(ruler):
            continue
        if rng.chance(t["lore.assassination_chance"] * violence * (1.0 + (100 - civ["stability"]) / t["lore.assassination_unrest_scale"])):
            rivals = [f for f in living(h, civ["id"]) if f["id"] != ruler["id"] and "ambitious" in f["traits"] and y - f["birth"] >= tables["races"][f["race"]]["adult"]]
            if rivals:
                killer = rng.pick(rivals)
                kill(h, ruler, y, "assassination")
                civ["stability"] = max(0, civ["stability"] - t["lore.assassination_stability_loss"])
                emit(h, "assassination", y, 4, [civ["id"]], [ruler["id"], killer["id"]], [civ["capital"]])


def _candidates(h, tables, civ, y) -> list[dict]:
    out = []
    for f in living(h, civ["id"], ("noble", "hero")):
        if f["deposed"] is not None:
            continue
        if y - f["birth"] >= tables["races"][f["race"]]["adult"]:
            out.append(f)
    return out


def _succession(h, rng, tables, y) -> None:
    for civ in active_civs(h):
        if civ["ruler"]:
            continue
        previous = civ["rulers"][-1]["figure"] if civ["rulers"] else None
        cands = _candidates(h, tables, civ, y)
        how = "inheritance"
        if not cands:
            heir = new_figure(h, rng, tables, civ["id"], y - t["lore.usurper_age"], "noble", traits=["ambitious", rng.pick(tables["traits"])], home=civ["capital"])
            how = "usurpation"
        elif civ["government"] == "monarchy":
            kids = sorted([c for c in cands if previous and previous in c["parents"]], key=lambda f: (f["birth"], f["id"]))
            sibs = []
            if previous:
                pp = h["figures"][previous]["parents"]
                sibs = sorted([c for c in cands if any(p and p in c["parents"] for p in pp) and c["id"] != previous], key=lambda f: (f["birth"], f["id"]))
            if kids:
                heir = kids[0]
            elif sibs:
                heir, how = sibs[0], "succession of a sibling"
            else:
                heir = max(cands, key=lambda f: (f["renown"], f["id"]))
                how = "disputed succession"
                civ["stability"] = max(0, civ["stability"] - t["lore.succession_crisis_stability_loss"])
                emit(h, "succession_crisis", y, 3, [civ["id"]], [heir["id"]], [civ["capital"]])
        elif civ["government"] == "elective":
            heir = max(cands, key=lambda f: (f["renown"] + rng.int(*t["lore.succession_luck"]) + (t["lore.election_wise_bonus"] if "wise" in f["traits"] else 0), f["id"]))
            how = "election"
        else:
            heir = max(cands, key=lambda f: (f["renown"] + rng.int(*t["lore.succession_luck"]) + (t["lore.warband_bonus"] if "brave" in f["traits"] or "cruel" in f["traits"] else 0), f["id"]))
            how = "seizure of the war-banner"
        _install_ruler(h, rng, tables, civ, heir, y, how, previous if previous and h["figures"][previous]["death"] is not None else None)


def _related(h: dict, a: dict, b: dict) -> bool:
    if a["id"] in b["parents"] or b["id"] in a["parents"]:
        return True
    return any(p and p in b["parents"] for p in a["parents"])


def _families(h, rng, tables, y) -> None:
    ally_of: dict[str, list[str]] = {}
    for key in h["alliances"]:
        a, b = key.split("|")
        ally_of.setdefault(a, []).append(b)
        ally_of.setdefault(b, []).append(a)
    for civ in active_civs(h):
        adult = tables["races"][civ["race"]]["adult"]
        singles = [f for f in living(h, civ["id"]) if f["spouse"] is None and y - f["birth"] >= adult]
        paired: set[str] = set()
        for f in singles:
            if f["id"] in paired or not rng.chance(t["lore.marriage_chance"]):
                continue
            pool = [g for g in singles if g["id"] not in paired and g["sex"] != f["sex"] and g["id"] != f["id"]
                    and not _related(h, f, g) and abs(g["birth"] - f["birth"]) <= t["lore.marriage_age_gap"]]
            cross = False
            if not pool:
                for ally in ally_of.get(civ["id"], []):
                    if ally in h["civs"] and h["civs"][ally]["fallen"] is None:
                        pool += [g for g in living(h, ally) if g["spouse"] is None and g["sex"] != f["sex"]
                                 and y - g["birth"] >= tables["races"][g["race"]]["adult"] and abs(g["birth"] - f["birth"]) <= t["lore.marriage_age_gap"]]
                cross = bool(pool)
            if not pool:
                continue
            mate = rng.pick(pool)
            f["spouse"], mate["spouse"] = mate["id"], f["id"]
            paired.update((f["id"], mate["id"]))
            ruler = civ["ruler"]
            notable = ruler in (f["id"], mate["id"]) or any(ruler in x["parents"] for x in (f, mate))
            if cross:
                add_relation(h, f["civ"], mate["civ"], t["lore.cross_marriage_relation"])
            if notable or cross:
                emit(h, "marriage", y, 3 if cross else 2, [f["civ"], mate["civ"]], [f["id"], mate["id"]], [], cross_civ=cross)
            else:
                emit(h, "marriage", y, 1, [f["civ"]], [f["id"], mate["id"]], [])
        count = len(living(h, civ["id"]))
        for mother in living(h, civ["id"]):
            if mother["sex"] != "f" or not mother["spouse"] or count >= tuning.current("lore.max_living_nobles"):
                continue
            father = h["figures"][mother["spouse"]]
            if not alive(father):
                continue
            age = y - mother["birth"]
            race_t = tables["races"][mother["race"]]
            if not (race_t["adult"] <= age <= race_t["adult"] + t["lore.fertile_span"] * mother["life"]) or len(mother["children"]) >= t["lore.max_children"]:
                continue
            if rng.chance(race_t["fertility"] * (1 - len(mother["children"]) / t["lore.max_children"])):
                child = new_figure(h, rng, tables, mother["civ"], y, "noble", (father["id"], mother["id"]), home=mother["home"])
                count += 1
                if civ["ruler"] in (father["id"], mother["id"]):
                    emit(h, "birth", y, 2, [civ["id"]], [child["id"], father["id"], mother["id"]], [], heir=True)


def _economy(h, rng, tables, y, civ) -> None:
    for s in civ_sites(h, civ["id"]):
        cap = site_cap(s["type"])
        growth = t["lore.growth_rate"] * (t["lore.growth_base"] + civ["stability"] / t["lore.growth_stability_scale"]) * (1 - s["population"] / cap)
        s["population"] = max(0, int(s["population"] * (1 + growth + rng.uniform(-t["lore.growth_jitter"], t["lore.growth_jitter"]))))
        if s["type"] == "hamlet" and s["population"] >= t["lore.site_promote_at"] * cap:
            s["type"] = "town"
            emit(h, "site_grew", y, 2, [civ["id"]], [], [s["id"]], to="town")
        elif s["type"] == "town" and s["population"] >= t["lore.site_promote_at"] * cap:
            s["type"] = "city"
            emit(h, "site_grew", y, 2, [civ["id"]], [], [s["id"]], to="city")
    civ["stability"] = int(max(0, min(100, civ["stability"] + (t["lore.stability_equilibrium"] - civ["stability"]) * t["lore.stability_drift"] + rng.uniform(-t["lore.stability_jitter"], t["lore.stability_jitter"]))))
    ruler = h["figures"].get(civ["ruler"]) if civ["ruler"] else None
    if ruler:
        civ["stability"] = int(max(0, min(100, civ["stability"] + (t["lore.ruler_trait_stability"] if "wise" in ruler["traits"] else 0) - (t["lore.ruler_trait_stability"] if "cruel" in ruler["traits"] else 0))))
        ruler["renown"] += 1 if y % t["lore.ruler_renown_years"] == 0 else 0
    civ["wealth"] = int(civ["wealth"] + civ_pop(h, civ["id"]) * t["lore.wealth_rate"] * (t["lore.mercantile_bonus"] if "mercantile" in civ["values"] else 1.0))
    sync_pop(h, civ["id"])
    capacity = sum(site_cap(s["type"]) for s in civ_sites(h, civ["id"]))
    if len(civ["sites"]) < t["lore.max_sites"] and civ["population"] > t["lore.colonize_at"] * capacity and rng.chance(
            t["lore.colonize_chance_expansionist"] if "expansionist" in civ["values"] else t["lore.colonize_chance"]):
        parent = rng.pick(civ_sites(h, civ["id"]))
        if parent["population"] > t["lore.colony_parent_min"]:
            parent["population"] -= t["lore.colony_settlers"]
            colony = new_site(h, rng, tables, civ["id"], "hamlet", t["lore.colony_settlers"], y, near=parent)
            emit(h, "site_founded", y, 2, [civ["id"]], [], [colony["id"], parent["id"]])
            sync_pop(h, civ["id"])


def _fortune(h, rng, tables, y, civ, hardship) -> None:
    cid = civ["id"]
    if rng.chance(t["lore.plague_chance"] * hardship):
        frac = rng.uniform(*t["lore.plague_toll"])
        before = civ["population"]
        for s in civ_sites(h, cid):
            s["population"] = int(s["population"] * (1 - frac))
        victims = []
        for f in living(h, cid):
            if rng.chance(t["lore.plague_noble_death"]):
                kill(h, f, y, "plague")
                victims.append(f["id"])
        sync_pop(h, cid)
        emit(h, "plague", y, 3, [cid], victims[:t["lore.event_figure_limit"]], [], deaths=before - civ["population"], noble_deaths=len(victims))
    if rng.chance(t["lore.famine_chance"] * hardship):
        civ["stability"] = max(0, civ["stability"] - t["lore.famine_stability_loss"])
        for s in civ_sites(h, cid):
            s["population"] = int(s["population"] * rng.uniform(*t["lore.famine_survivors"]))
        sync_pop(h, cid)
        emit(h, "famine", y, 2, [cid], [], [])
    if rng.chance(t["lore.disaster_chance"] * hardship) and civ["sites"]:
        site = rng.pick(civ_sites(h, cid))
        kind = rng.pick(tables["disasters"])
        if site["type"] == "hamlet" and rng.chance(t["lore.disaster_ruin_chance"]) and site["id"] != civ["capital"]:
            _ruin(h, site, y, f"a {kind}")
            sync_pop(h, cid)
            emit(h, "site_destroyed", y, 3, [cid], [], [site["id"]], cause=kind)
        else:
            site["population"] = int(site["population"] * t["lore.disaster_survivors"])
            sync_pop(h, cid)
            emit(h, "disaster", y, 2, [cid], [], [site["id"]], kind=kind)
    if rng.chance(t["lore.prosperity_chance"]):
        civ["wealth"] += t["lore.prosperity_wealth"]
        civ["stability"] = min(100, civ["stability"] + t["lore.prosperity_stability"])
        emit(h, "prosperity", y, 1, [cid], [], [])
    heroes = [f for f in living(h, cid, ("hero",))]
    martial = t["lore.martial_bonus"] if "martial" in civ["values"] else 1.0
    if len(heroes) < t["lore.max_heroes"] and rng.chance(t["lore.hero_chance"] * martial):
        hero = new_figure(h, rng, tables, cid, y - rng.int(*t["lore.hero_age"]), "hero", home=rng.pick(civ["sites"]))
        hero["renown"] = t["lore.hero_start_renown"]
        emit(h, "hero_rises", y, 2, [cid], [hero["id"]], [hero["home"]])
        heroes.append(hero)
    scholars = living(h, cid, ("scholar",))
    if len(scholars) < t["lore.max_scholars"] and rng.chance(t["lore.scholar_chance_scholarly"] if "scholarly" in civ["values"] else t["lore.scholar_chance"]):
        new_figure(h, rng, tables, cid, y - rng.int(*t["lore.scholar_age"]), "scholar", home=civ["capital"],
                   traits=[rng.pick(tables["traits"]), "wise" if rng.chance(t["lore.scholar_wise_chance"]) else rng.pick(tables["traits"])])
    for scholar in scholars:
        if rng.chance(t["lore.discovery_chance"]):
            scholar["renown"] += t["lore.discovery_renown"]
            emit(h, "discovery", y, 2, [cid], [scholar["id"]], [civ["capital"]], what=rng.pick(tables["discoveries"]))
    for hero in heroes:
        if not alive(hero) or not rng.chance(t["lore.deed_chance"]):
            continue
        hero["deeds"] += 1
        hero["renown"] += t["lore.deed_renown"]
        emit(h, "hero_deed", y, 2, [cid], [hero["id"]], [hero["home"]] if hero["home"] in h["sites"] else [], deed=rng.pick(tables["deeds"]))
        if hero["deeds"] >= t["lore.legend_deeds"] and not hero["legendary"]:
            _legend(h, tables, hero, y)


def _legend(h, tables, fig, y) -> None:
    fig["legendary"] = True
    if fig["epithet"] is None:
        fig["epithet"] = tables["epithets"][fig["traits"][0]]
    emit(h, "legend", y, 3, [fig["civ"]], [fig["id"]], [], epithet=fig["epithet"])


def _ruin(h: dict, site: dict, y: int, why: str) -> None:
    civ_id = site["civ"]
    site["former_civ"] = civ_id
    site["civ"] = None
    site["type"] = "ruin"
    site["population"] = 0
    site["destroyed"] = y
    if site["owners"]:
        site["owners"][-1]["to"] = y
    if civ_id and site["id"] in h["civs"][civ_id]["sites"]:
        h["civs"][civ_id]["sites"].remove(site["id"])
    site["ruin_cause"] = why


def _beasts(h, rng, tables, y) -> None:
    mythic = float(h["params"]["mythic"])
    if mythic <= 0:
        return
    active = [b for b in h["beasts"].values() if b["slain"] is None]
    if len(active) < t["lore.max_beasts"] and rng.chance(t["lore.beast_chance"] * mythic):
        race = {"onset": tables["beast_names"]["onset"], "vowel": [""], "coda": tables["beast_names"]["tail"], "place_suffix": [""]}
        h["counters"]["beast"] += 1
        sites = [s for s in h["sites"].values() if s["civ"]]
        if not sites:
            return
        target = rng.pick(sorted(sites, key=lambda s: s["id"]))
        name = _unique(h, rng.pick(race["onset"]) + rng.pick(race["coda"]))
        beast = {"id": "beast_%02d" % h["counters"]["beast"], "name": name, "kind": rng.pick(tables["beast_kinds"]),
                 "appeared": y, "slain": None, "slain_by": None, "kills": 0, "near": target["id"], "razed": []}
        h["beasts"][beast["id"]] = beast
        emit(h, "beast_appears", y, 3, [target["civ"]], [], [target["id"]], beast=beast["id"])
        active.append(beast)
    for beast in [b for b in active]:
        near = h["sites"][beast["near"]]
        if near["civ"] is None:
            options = sorted([s for s in h["sites"].values() if s["civ"]], key=lambda s: (dist(s, near), s["id"]))
            if not options:
                continue
            beast["near"] = options[0]["id"]
            near = options[0]
        if rng.chance(t["lore.beast_attack_chance"]):
            civ_id = near["civ"]
            loss = rng.uniform(*t["lore.beast_toll"])
            near["population"] = int(near["population"] * (1 - loss))
            beast["kills"] += 1
            if near["type"] == "hamlet" and rng.chance(t["lore.beast_raze_chance"]) and near["id"] != h["civs"][civ_id]["capital"]:
                beast["razed"].append(near["id"])
                _ruin(h, near, y, f"the beast {beast['name']}")
                sync_pop(h, civ_id)
                emit(h, "site_destroyed", y, 4, [civ_id], [], [near["id"]], cause="beast", beast=beast["id"])
            else:
                sync_pop(h, civ_id)
                emit(h, "beast_attack", y, 3, [civ_id], [], [near["id"]], beast=beast["id"])
        civ_id = near["civ"]
        if civ_id and h["civs"][civ_id]["fallen"] is None and rng.chance(t["lore.beast_hunt_chance"]):
            heroes = [f for f in living(h, civ_id, ("hero",))]
            if heroes:
                hero = max(heroes, key=lambda f: (f["renown"], f["id"]))
                odds = t["lore.hunt_base"] + t["lore.hunt_brave"] * ("brave" in hero["traits"]) + t["lore.hunt_renown"] * hero["renown"]
                if rng.chance(min(t["lore.hunt_max"], odds)):
                    beast["slain"], beast["slain_by"] = y, hero["id"]
                    hero["deeds"] += t["lore.beast_deeds"]
                    hero["renown"] += t["lore.beast_renown"]
                    died = rng.chance(t["lore.slayer_death_chance"])
                    emit(h, "beast_slain", y, 4, [civ_id], [hero["id"]], [near["id"]], beast=beast["id"], hero_died=died)
                    if died:
                        kill(h, hero, y, f"wounds taken slaying {beast['name']}")
                    if not hero["legendary"]:
                        _legend(h, tables, hero, y)
                    if tables["monster_epithet"].get(beast["kind"]) and hero["epithet"] != tables["monster_epithet"][beast["kind"]]:
                        hero["epithet"] = tables["monster_epithet"][beast["kind"]]
                elif rng.chance(t["lore.hunter_death_chance"]):
                    kill(h, hero, y, f"wounds taken fighting {beast['name']}")
                    emit(h, "hero_fell", y, 3, [civ_id], [hero["id"]], [near["id"]], beast=beast["id"])


def _diplomacy(h, rng, tables, y, violence) -> None:
    civs = active_civs(h)
    for i, ca in enumerate(civs):
        for cb in civs[i + 1:]:
            a, b = ca["id"], cb["id"]
            base = _affinity(tables, ca["race"], cb["race"])
            drift = (base - relation(h, a, b)) * t["lore.relation_drift"] + rng.uniform(-t["lore.relation_jitter"], t["lore.relation_jitter"])
            if civ_distance(h, a, b) < t["lore.border_distance"] and ("expansionist" in ca["values"] or "expansionist" in cb["values"]):
                drift -= t["lore.border_tension"]
            add_relation(h, a, b, drift)
            key = pair_key(a, b)
            rel = relation(h, a, b)
            if key in h["alliances"]:
                if rel < t["lore.alliance_break_below"] or at_war(h, a, b):
                    h["alliances"].remove(key)
                    emit(h, "alliance_broken", y, 2, [a, b], [], [])
            elif rel > t["lore.alliance_above"] and not at_war(h, a, b) and rng.chance(t["lore.alliance_chance"]):
                h["alliances"].append(key)
                emit(h, "alliance", y, 3, [a, b], [], [])
    for key in [k for k, until in h["truces"].items() if until <= y]:
        del h["truces"][key]
    for ca in civs:
        for cb in civs:
            if ca["id"] == cb["id"]:
                continue
            a, b = ca["id"], cb["id"]
            if at_war(h, a, b) or pair_key(a, b) in h["truces"] or allied(h, a, b) or civ_distance(h, a, b) > t["lore.war_distance"]:
                continue
            lo, hi = t["lore.war_strength_ratio"]
            ratio = max(lo, min(hi, soldiers(h, a) / max(1.0, soldiers(h, b))))
            p = t["lore.war_chance"] * violence * (1 + max(0, -relation(h, a, b)) / t["lore.war_hatred_scale"]) * (
                t["lore.war_martial_bonus"] if "martial" in ca["values"] or "expansionist" in ca["values"] else 1.0) * ratio
            if "isolationist" in ca["values"]:
                p *= t["lore.isolationist_factor"]
            ruler = h["figures"].get(ca["ruler"]) if ca["ruler"] else None
            if ruler and ("ambitious" in ruler["traits"] or "cruel" in ruler["traits"]):
                p *= t["lore.ambitious_ruler_factor"]
            if rng.chance(min(p, t["lore.war_chance_max"])):
                h["counters"]["war"] += 1
                wid = "war_%02d" % h["counters"]["war"]
                casus = rng.pick(tables["casus"])
                h["wars"][wid] = {"id": wid, "aggressor": a, "defender": b, "started": y, "ended": None, "casus": casus,
                                  "score": 0, "battles": 0, "outcome": None, "winner": None}
                add_relation(h, a, b, -t["lore.war_relation_loss"])
                emit(h, "war_declared", y, 4, [a, b], [x for x in (ca["ruler"], cb["ruler"]) if x], [], war=wid, casus=casus)


def _best_general(h, civ_id):
    pool = [f for f in living(h, civ_id) if f["deposed"] is None and h["year"] - f["birth"] >= t["lore.general_age"]]
    if not pool:
        return None
    return max(pool, key=lambda f: (f["role"] == "hero", "brave" in f["traits"], f["renown"], f["id"]))


def _sack(h, rng, site, y, victims_out: list) -> None:
    for f in living(h, h["sites"][site["id"]]["former_civ"] or site["civ"] or "", ("noble", "hero", "scholar")) if False else []:
        pass
    for f in [x for x in h["figures"].values() if alive(x) and x["home"] == site["id"]]:
        if rng.chance(t["lore.sack_death_chance"]):
            kill(h, f, y, f"the fall of {site['name']}")
            victims_out.append(f["id"])
        else:
            civ = h["civs"].get(f["civ"])
            if civ and civ["capital"] and civ["capital"] != site["id"] and h["sites"][civ["capital"]]["civ"] == civ["id"]:
                f["home"] = civ["capital"]
            elif civ and civ["sites"]:
                f["home"] = sorted(civ["sites"])[0]


def _attack(h, rng, tables, y, war, att_id, def_id, violence) -> None:
    att, dfn = h["civs"][att_id], h["civs"][def_id]
    if att["fallen"] is not None or dfn["fallen"] is not None or not att["sites"] or not dfn["sites"]:
        return
    a_sites, d_sites = civ_sites(h, att_id), civ_sites(h, def_id)
    target = min(d_sites, key=lambda s: (min(dist(s, x) for x in a_sites), s["id"]))
    general = _best_general(h, att_id)
    ruler = h["figures"].get(att["ruler"]) if att["ruler"] else None
    if ruler and alive(ruler) and ("brave" in ruler["traits"] or "ambitious" in ruler["traits"]) and rng.chance(t["lore.ruler_leads_chance"]):
        general = ruler
    defender_general = _best_general(h, def_id)
    a_str = soldiers(h, att_id) * (1 + (t["lore.general_brave_bonus"] if general and "brave" in general["traits"] else 0)
                                   + (t["lore.general_hero_bonus"] if general and general["role"] == "hero" else 0))
    d_str = soldiers(h, def_id) * (t["lore.defense_bonus"] + (t["lore.capital_defense_bonus"] if target["id"] == dfn["capital"] else 0)) * (
        1 + (t["lore.general_hero_bonus"] if defender_general and defender_general["role"] == "hero" else 0))
    roll = (a_str * rng.uniform(*t["lore.battle_luck"])) / max(1.0, d_str * rng.uniform(*t["lore.battle_luck"]))
    attacker_wins = roll > 1.0
    a_loss = int(soldiers(h, att_id) * rng.uniform(*(t["lore.attacker_losses_won"] if attacker_wins else t["lore.attacker_losses_lost"])))
    d_loss = int(soldiers(h, def_id) * rng.uniform(*(t["lore.defender_losses_lost"] if attacker_wins else t["lore.defender_losses_won"])))
    lose_people(h, att_id, a_loss)
    lose_people(h, def_id, d_loss)
    war["battles"] += 1
    war["score"] += (1 if attacker_wins else -1) * (1 if att_id == war["aggressor"] else -1)
    fallen = []
    for fig, winner_side in ((general, attacker_wins), (defender_general, not attacker_wins)):
        if fig and alive(fig) and rng.chance((t["lore.general_death_won"] if winner_side else t["lore.general_death_lost"]) * violence):
            was_ruler = h["civs"][fig["civ"]]["ruler"] == fig["id"]
            kill(h, fig, y, f"battle at {target['name']}")
            fallen.append(fig["id"])
            if was_ruler:
                h["civs"][fig["civ"]]["stability"] = max(0, h["civs"][fig["civ"]]["stability"] - t["lore.ruler_battle_death_stability"])
    emit(h, "battle", y, 4 if fallen else 3, [att_id, def_id], [f for f in (general and general["id"], defender_general and defender_general["id"]) if f], [target["id"]],
         war=war["id"], attacker=att_id, winner=att_id if attacker_wins else def_id, fallen=fallen,
         attacker_losses=a_loss, defender_losses=d_loss)
    if attacker_wins and (roll > t["lore.rout_ratio"] or rng.chance(t["lore.take_site_chance"])):
        _take_site(h, rng, y, war, att_id, def_id, target, violence)


def _take_site(h, rng, y, war, att_id, def_id, site, violence) -> None:
    victims: list[str] = []
    war["score"] += t["lore.conquest_score"] * (1 if att_id == war["aggressor"] else -1)
    razed = rng.chance(t["lore.raze_chance"] * violence)
    was_capital = h["civs"][def_id]["capital"] == site["id"]
    if razed:
        _sack(h, rng, site, y, victims)
        _ruin(h, site, y, f"the army of {h['civs'][att_id]['short']}")
        sync_pop(h, def_id)
        emit(h, "site_destroyed", y, 4, [att_id, def_id], victims[:t["lore.event_figure_limit"]], [site["id"]], war=war["id"], cause="war", by=att_id)
    else:
        _sack(h, rng, site, y, victims)
        h["civs"][def_id]["sites"].remove(site["id"])
        site["owners"][-1]["to"] = y
        site["civ"] = att_id
        site["owners"].append({"civ": att_id, "from": y, "to": None})
        site["population"] = int(site["population"] * t["lore.conquered_survivors"])
        h["civs"][att_id]["sites"].append(site["id"])
        sync_pop(h, def_id)
        sync_pop(h, att_id)
        emit(h, "site_conquered", y, 4, [att_id, def_id], victims[:t["lore.event_figure_limit"]], [site["id"]], war=war["id"], by=att_id, lost_by=def_id)
    if was_capital:
        dfn = h["civs"][def_id]
        dfn["stability"] = max(0, dfn["stability"] - t["lore.capital_lost_stability"])
        remaining = [s for s in dfn["sites"] if h["sites"][s]["civ"] == def_id]
        if remaining:
            dfn["capital"] = sorted(remaining, key=lambda s: -h["sites"][s]["population"])[0]
            for f in h["figures"].values():
                if alive(f) and f["civ"] == def_id and f["home"] == site["id"]:
                    f["home"] = dfn["capital"]
    ruler_id = h["civs"][def_id]["ruler"]
    if ruler_id and not alive(h["figures"][ruler_id]):
        h["civs"][def_id]["ruler"] = None
        if h["civs"][def_id]["rulers"]:
            h["civs"][def_id]["rulers"][-1]["to"] = y
        emit(h, "ruler_death", y, 4, [def_id], [ruler_id], [site["id"]], cause=h["figures"][ruler_id]["cause"])


def _wars(h, rng, tables, y, violence) -> None:
    for wid in sorted(h["wars"]):
        war = h["wars"][wid]
        if war["ended"] is not None:
            continue
        a, d = war["aggressor"], war["defender"]
        if h["civs"][a]["fallen"] is not None or h["civs"][d]["fallen"] is not None:
            continue
        if rng.chance(t["lore.attack_chance"]):
            _attack(h, rng, tables, y, war, a, d, violence)
        if war["ended"] is None and rng.chance(t["lore.counterattack_chance"]):
            _attack(h, rng, tables, y, war, d, a, violence)
        duration = y - war["started"]
        if duration >= t["lore.min_war_years"] and h["civs"][a]["fallen"] is None and h["civs"][d]["fallen"] is None:
            p = min(t["lore.peace_max"], t["lore.peace_per_year"] * duration + (t["lore.peace_decisive_bonus"] if abs(war["score"]) >= t["lore.decisive_score"] else 0.0))
            if rng.chance(p):
                _peace(h, rng, y, war)


def _peace(h, rng, y, war) -> None:
    a, d = war["aggressor"], war["defender"]
    if war["score"] > t["lore.victory_score"]:
        winner, loser = a, d
    elif war["score"] < -t["lore.victory_score"]:
        winner, loser = d, a
    else:
        winner = loser = None
    terms = "white peace"
    ceded = None
    if winner:
        spare = [s for s in civ_sites(h, loser) if s["id"] != h["civs"][loser]["capital"]]
        if spare and rng.chance(t["lore.cession_chance"]) and abs(war["score"]) >= t["lore.cession_score"]:
            ceded = max(spare, key=lambda s: (s["population"], s["id"]))
            terms = "cession"
            h["civs"][loser]["sites"].remove(ceded["id"])
            ceded["owners"][-1]["to"] = y
            ceded["civ"] = winner
            ceded["owners"].append({"civ": winner, "from": y, "to": None})
            h["civs"][winner]["sites"].append(ceded["id"])
            sync_pop(h, winner)
            sync_pop(h, loser)
            for f in h["figures"].values():
                if alive(f) and f["home"] == ceded["id"] and f["civ"] == loser:
                    f["home"] = h["civs"][loser]["capital"]
        else:
            terms = "tribute"
            pay = min(h["civs"][loser]["wealth"], t["lore.tribute"])
            h["civs"][loser]["wealth"] -= pay
            h["civs"][winner]["wealth"] += pay
    war["ended"] = y
    war["winner"] = winner
    war["outcome"] = terms if winner else "stalemate"
    h["truces"][pair_key(a, d)] = y + rng.int(*t["lore.truce_years"])
    add_relation(h, a, d, t["lore.peace_relation"])
    emit(h, "peace", y, 3, [a, d], [x for x in (h["civs"][a]["ruler"], h["civs"][d]["ruler"]) if x],
         [ceded["id"]] if ceded else [], war=war["id"], terms=terms, winner=winner)


def _unrest(h, rng, tables, y) -> None:
    for civ in active_civs(h):
        if civ["stability"] >= t["lore.unrest_below"] or not rng.chance(t["lore.unrest_chance"]):
            continue
        cid = civ["id"]
        lose_people(h, cid, int(civ["population"] * t["lore.civil_war_toll"]))
        civ["stability"] = t["lore.civil_war_stability"]
        emit(h, "civil_war", y, 4, [cid], [civ["ruler"]] if civ["ruler"] else [], [civ["capital"]])
        if len(civ["sites"]) >= t["lore.split_min_sites"] and len(h["civs"]) < t["lore.max_civs_total"] and rng.chance(t["lore.split_chance"]):
            _split(h, rng, tables, y, civ)
        elif civ["ruler"]:
            ruler = h["figures"][civ["ruler"]]
            ruler["deposed"] = y
            civ["rulers"][-1]["to"] = y
            civ["ruler"] = None
            emit(h, "ruler_deposed", y, 3, [cid], [ruler["id"]], [civ["capital"]])


def _split(h, rng, tables, y, parent) -> None:
    others = sorted([h["sites"][s] for s in parent["sites"] if s != parent["capital"]],
                    key=lambda s: (-dist(s, h["sites"][parent["capital"]]), s["id"]))
    take = others[: rng.int(*t["lore.split_sites"])]
    child = _new_civ(h, rng, tables, parent["race"], y, government=rng.pick(["elective", "tribal", "monarchy"]))
    child["parent"] = parent["id"]
    for s in take:
        parent["sites"].remove(s["id"])
        s["owners"][-1]["to"] = y
        s["civ"] = child["id"]
        s["owners"].append({"civ": child["id"], "from": y, "to": None})
        child["sites"].append(s["id"])
    child["capital"] = max(take, key=lambda s: (s["population"], s["id"]))["id"]
    child["stability"] = t["lore.split_stability"]
    sync_pop(h, parent["id"])
    sync_pop(h, child["id"])
    for other in h["civs"].values():
        if other["id"] != child["id"]:
            v = int(max(-100, min(100, relation(h, parent["id"], other["id"]) + rng.int(*t["lore.split_relation_jitter"])))) if other["id"] != parent["id"] else t["lore.split_parent_relation"]
            child["relations"][other["id"]] = v
            other["relations"][child["id"]] = v
    members = [f for f in living(h, parent["id"], ("noble",)) if f["home"] in {s["id"] for s in take} and f["id"] != parent["ruler"]]
    for f in members:
        f["civ"] = child["id"]
    leader_pool = [f for f in members if y - f["birth"] >= tables["races"][f["race"]]["adult"]]
    if leader_pool:
        leader = max(leader_pool, key=lambda f: (f["renown"], f["id"]))
    else:
        leader = new_figure(h, rng, tables, child["id"], y - t["lore.rebel_leader_age"], "noble", home=child["capital"], traits=["ambitious", "brave"])
    for f in members:
        if f["spouse"] and alive(h["figures"][f["spouse"]]) and h["figures"][f["spouse"]]["civ"] == parent["id"]:
            pass
    emit(h, "civ_split", y, 4, [parent["id"], child["id"]], [leader["id"]], [s["id"] for s in take], parent=parent["id"], child=child["id"])
    _install_ruler(h, rng, tables, child, leader, y, "rebellion", None)


def _collapse(h, rng, tables, y) -> None:
    for civ in active_civs(h):
        sites = [s for s in civ["sites"] if h["sites"][s]["civ"] == civ["id"]]
        if sites and civ_pop(h, civ["id"]) >= t["lore.collapse_population"]:
            continue
        lost = list(sites)
        for sid in lost:
            _ruin(h, h["sites"][sid], y, "abandonment")
        civ["fallen"] = y
        civ["population"] = 0
        last_ruler = civ["ruler"]
        if last_ruler:
            civ["rulers"][-1]["to"] = y
            civ["ruler"] = None
        civ["sites"] = []
        emit(h, "civ_fell", y, 4, [civ["id"]], [last_ruler] if last_ruler else [], lost)
        for key in [k for k in h["alliances"] if civ["id"] in k.split("|")]:
            h["alliances"].remove(key)
        for war in h["wars"].values():
            if war["ended"] is None and civ["id"] in (war["aggressor"], war["defender"]):
                other = war["defender"] if war["aggressor"] == civ["id"] else war["aggressor"]
                war["ended"] = y
                war["winner"] = other if h["civs"][other]["fallen"] is None else None
                war["outcome"] = "conquest"
                emit(h, "war_end", y, 3, [war["aggressor"], war["defender"]], [], [], war=war["id"], winner=war["winner"], reason="the fall of " + civ["name"])


# -------------------------------------------------------------------- validation

def validate_history(h: dict) -> list[str]:
    """Return a list of invariant violations. An empty list means the history is coherent."""
    bad: list[str] = []
    civs, sites, figs, wars = h["civs"], h["sites"], h["figures"], h["wars"]
    last_id, last_year = "", -10**9
    for e in h["events"]:
        if e["id"] <= last_id:
            bad.append(f"event id order {e['id']}")
        if e["year"] < last_year:
            bad.append(f"event year order {e['id']}")
        last_id, last_year = e["id"], e["year"]
        for key, table in (("civs", civs), ("figures", figs), ("sites", sites)):
            for ref in e[key]:
                if ref not in table:
                    bad.append(f"{e['id']} unknown {key[:-1]} {ref}")
        if e["war"] and e["war"] not in wars:
            bad.append(f"{e['id']} unknown war {e['war']}")
        skip = e["data"].get("predecessor")
        for fid in e["figures"]:
            fig = figs.get(fid)
            if fig and fig["death"] is not None and e["year"] > fig["death"] and fid != skip:
                bad.append(f"{e['id']} {e['type']} figure {fid} acts after death")
            if fig and e["year"] < fig["birth"]:
                bad.append(f"{e['id']} figure {fid} acts before birth")
    for fid, f in figs.items():
        if f["death"] is not None and f["death"] < f["birth"]:
            bad.append(f"{fid} dies before birth")
        for p in f["parents"]:
            if p:
                par = figs.get(p)
                if par is None or par["birth"] >= f["birth"] or fid not in par["children"]:
                    bad.append(f"{fid} lineage broken at {p}")
        for c in f["children"]:
            if c not in figs or fid not in figs[c]["parents"]:
                bad.append(f"{fid} child link {c}")
        if f["spouse"] and figs[f["spouse"]]["spouse"] != fid:
            bad.append(f"{fid} spouse not reciprocal")
        if f["home"] not in sites:
            bad.append(f"{fid} home {f['home']} unknown")
        if f["civ"] not in civs:
            bad.append(f"{fid} civ unknown")
    for cid, c in civs.items():
        if c["fallen"] is not None:
            if c["sites"] or c["ruler"]:
                bad.append(f"{cid} fell but keeps sites or ruler")
            continue
        if not c["sites"]:
            bad.append(f"{cid} active without sites")
        if c["capital"] not in c["sites"]:
            bad.append(f"{cid} capital not owned")
        for sid in c["sites"]:
            if sites[sid]["civ"] != cid:
                bad.append(f"{cid} lists {sid} owned by {sites[sid]['civ']}")
        if c["ruler"]:
            r = figs[c["ruler"]]
            if r["death"] is not None or r["civ"] != cid:
                bad.append(f"{cid} ruler {c['ruler']} dead or foreign")
    for sid, s in sites.items():
        if s["population"] < 0:
            bad.append(f"{sid} negative population")
        if s["type"] == "ruin" and (s["civ"] or s["population"]):
            bad.append(f"{sid} ruin is inhabited")
        if s["civ"] and sid not in civs[s["civ"]]["sites"]:
            bad.append(f"{sid} owner does not list it")
        for a, b in zip(s["owners"], s["owners"][1:]):
            if a["to"] is None or a["to"] > b["from"]:
                bad.append(f"{sid} ownership overlap")
    for wid, w in wars.items():
        if w["ended"] is not None and w["ended"] < w["started"]:
            bad.append(f"{wid} ends before start")
    return bad
