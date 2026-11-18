"""Storage, queries, and consumers for simulated history."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import agent_framework as agents
import lore_sim as sim
import lore_text as text
import tuning

_ID = re.compile(r"^[A-Za-z0-9_-]{1,40}$")


class LoreError(ValueError):
    pass


def lore_dir(root: Path) -> Path:
    return Path(root) / "content" / "lore"


def world_dir(root: Path, world_id: str) -> Path:
    if not _ID.match(str(world_id)):
        raise LoreError("world_id must be 1-40 letters, digits, underscores, or hyphens")
    return lore_dir(root) / "worlds" / world_id


def load_tables(root: Path) -> dict:
    return json.loads((lore_dir(root) / "tables.json").read_text(encoding="utf-8"))


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def worldmap(h: dict) -> dict:
    """What Godot's GMRegions needs to place lore in generated regions: sites, civilizations (with their
    wars), and living beasts with a lair. Coordinates run 0 to tuning.current("lore.map_size"). A lair sits a fixed, id-derived
    offset from the site the beast haunts, so it never moves between exports."""
    import math
    sites = [{**s, "civ_name": h["civs"][s["civ"]]["name"] if s["civ"] else "",
              "race": h["civs"][s["civ"]]["race"] if s["civ"] else ""} for s in sites_export(h)]
    civs = {cid: {"name": c["name"], "race": c["race"], "capital": c["capital"], "fallen": c["fallen"],
                  "at_war_with": sorted(o for o in h["civs"] if o != cid and sim.at_war(h, cid, o))}
            for cid, c in h["civs"].items()}
    beasts = []
    for b in h["beasts"].values():
        near = h["sites"].get(b["near"])
        if near is None:
            continue
        n = int(b["id"].split("_")[-1])
        angle = n * 2.39996  # golden angle: lairs of different beasts spread out
        reach = tuning.current("lore.lair_distance")
        lair = [round(near["x"] + math.cos(angle) * reach, 1), round(near["y"] + math.sin(angle) * reach, 1)]
        beasts.append({"id": b["id"], "name": b["name"], "kind": b["kind"], "near": b["near"], "lair": lair,
                       "alive": b["slain"] is None})
    return {"format": 1, "world_id": h["world_id"], "year": h["year"], "map_size": tuning.current("lore.map_size"), "sites": sites,
            "civs": civs, "beasts": beasts, "roads": roads(sites)}


def roads(sites: list[dict]) -> list[list[str]]:
    """Roads between standing sites: the shortest set that joins them all (a minimum spanning tree), as pairs
    of site ids. Ties break by id, so the same sites always give the same roads."""
    standing = sorted((s for s in sites if not s.get("ruin") and s.get("destroyed") is None and s.get("civ")), key=lambda s: s["id"])
    if len(standing) < 2:
        return []
    joined, out = [standing[0]], []
    rest = standing[1:]
    while rest:
        _, a, b = min(((a["x"] - b["x"]) ** 2 + (a["y"] - b["y"]) ** 2, a["id"], b["id"]) for a in joined for b in rest)
        out.append([a, b])
        nxt = next(s for s in rest if s["id"] == b)
        joined.append(nxt)
        rest.remove(nxt)
    return out


def save(root: Path, h: dict) -> Path:
    path = world_dir(root, h["world_id"]) / "history.json"
    _write(path, h)
    _write(world_dir(root, h["world_id"]) / "worldmap.json", worldmap(h))
    _write(lore_dir(root) / "active.json", {"world_id": h["world_id"]})
    return path


def load(root: Path, world_id: str | None = None) -> dict:
    if world_id is None:
        active = lore_dir(root) / "active.json"
        if not active.exists():
            raise LoreError("No active world. Call lore_generate first.")
        world_id = json.loads(active.read_text(encoding="utf-8"))["world_id"]
    path = world_dir(root, world_id) / "history.json"
    if not path.exists():
        raise LoreError(f"World not found: {world_id}")
    h = json.loads(path.read_text(encoding="utf-8"))
    if h.get("format") != sim.FORMAT:
        raise LoreError(f"Unsupported history format {h.get('format')}")
    return h


def generate(root: Path, seed: int, params: dict | None = None) -> dict:
    tables = load_tables(root)
    h = sim.new_world(int(seed), params or {}, tables)
    problems = sim.validate_history(h)
    if problems:
        raise LoreError("Simulation broke invariants: " + "; ".join(problems[:5]))
    save(root, h)
    return summary(h)


def advance(root: Path, years: int, world_id: str | None = None) -> dict:
    h = load(root, world_id)
    sim.advance(h, years, load_tables(root))
    problems = sim.validate_history(h)
    if problems:
        raise LoreError("Simulation broke invariants: " + "; ".join(problems[:5]))
    save(root, h)
    return summary(h)


def summary(h: dict) -> dict:
    act = sim.active_civs(h)
    return {"world_id": h["world_id"], "seed": h["seed"], "year": h["year"], "civs_total": len(h["civs"]),
            "civs_active": [{"id": c["id"], "name": c["name"], "race": c["race"], "government": c["government"],
                             "population": c["population"], "ruler": text.fig_ref(h, c["ruler"]) if c["ruler"] else None}
                            for c in act],
            "figures": len(h["figures"]), "sites": len(h["sites"]), "wars": len(h["wars"]), "events": len(h["events"]),
            "params": h["params"]}


# --------------------------------------------------------------------- queries

def query(h: dict, kind: str, civ: str | None = None, type: str | None = None, year_from: int | None = None,
          year_to: int | None = None, min_importance: int = 1, figure: str | None = None, site: str | None = None,
          alive_only: bool = False, limit: int = 50) -> list[dict]:
    limit = max(1, min(int(limit), tuning.current("tools.page_max")))
    if kind == "events":
        out = [e for e in h["events"] if e["importance"] >= min_importance
               and (civ is None or civ in e["civs"]) and (type is None or e["type"] == type)
               and (figure is None or figure in e["figures"]) and (site is None or site in e["sites"])
               and (year_from is None or e["year"] >= year_from) and (year_to is None or e["year"] <= year_to)]
        return [{**e, "text": text.line(h, e)} for e in out[:limit]]
    if kind == "figures":
        out = [f for f in h["figures"].values() if (civ is None or f["civ"] == civ) and (type is None or f["role"] == type)
               and (not alive_only or f["death"] is None)]
        return out[:limit]
    if kind == "sites":
        out = [s for s in h["sites"].values() if (civ is None or s["civ"] == civ) and (type is None or s["type"] == type)]
        return out[:limit]
    if kind == "civs":
        return [c for c in h["civs"].values() if not alive_only or c["fallen"] is None][:limit]
    if kind == "wars":
        return [w for w in h["wars"].values() if civ is None or civ in (w["aggressor"], w["defender"])][:limit]
    if kind == "beasts":
        return [b for b in h["beasts"].values() if not alive_only or b["slain"] is None][:limit]
    raise LoreError("kind must be civs, sites, figures, events, wars, or beasts")


def sites_export(h: dict) -> list[dict]:
    """Settlement list for procedural world placement. Coordinates run 0-1000."""
    return [{"id": s["id"], "name": s["name"], "type": s["type"], "civ": s["civ"], "x": s["x"], "y": s["y"],
             "population": s["population"], "ruin": s["type"] == "ruin", "founded": s["founded"],
             "destroyed": s["destroyed"]} for s in h["sites"].values()]


# ------------------------------------------------------------------ quest hooks

def quest_hooks(h: dict, limit: int = 20) -> list[dict]:
    hooks: list[dict] = []
    for s in h["sites"].values():
        if s["type"] == "ruin":
            former = text.civ_ref(h, s["former_civ"])
            hooks.append({"id": f"ruin_{s['id']}", "kind": "ruin", "year": s["destroyed"], "sites": [s["id"]],
                          "civs": [s["former_civ"]] if s["former_civ"] else [], "figures": [],
                          "summary": f"{s['name']}, once held by {former}, lies in ruins since year {s['destroyed']} ({s.get('ruin_cause', 'unknown cause')}).",
                          "weight": tuning.current("lore.hook_ruin") + (tuning.current("lore.hook_old_ruin_bonus") if s["founded"] and s["destroyed"] - s["founded"] > tuning.current("lore.hook_old_ruin_years") else 0)})
    for w in h["wars"].values():
        if w["winner"] and w["outcome"] in ("cession", "tribute"):
            loser = w["defender"] if w["winner"] == w["aggressor"] else w["aggressor"]
            if h["civs"][loser]["fallen"] is None:
                hooks.append({"id": f"feud_{w['id']}", "kind": "feud", "year": w["ended"], "sites": [], "civs": [w["aggressor"], w["defender"]],
                              "figures": [], "summary": f"{text.civ_ref(h, loser)} still resents the {w['outcome']} imposed in year {w['ended']}.", "weight": tuning.current("lore.hook_feud")})
    for f in h["figures"].values():
        civ = h["civs"][f["civ"]]
        if f["death"] is None and civ["fallen"] is not None and f["role"] == "noble":
            hooks.append({"id": f"heir_{f['id']}", "kind": "lost_heir", "year": civ["fallen"], "sites": [], "civs": [civ["id"]], "figures": [f["id"]],
                          "summary": f"{text.fig_ref(h, f['id'])} survives the fall of {civ['name']} in year {civ['fallen']}.", "weight": tuning.current("lore.hook_lost_heir")})
    for e in h["events"]:
        if e["type"] == "assassination":
            killer = h["figures"][e["figures"][1]]
            if killer["death"] is None:
                hooks.append({"id": f"vengeance_{e['id']}", "kind": "vengeance", "year": e["year"], "sites": e["sites"], "civs": e["civs"],
                              "figures": e["figures"], "summary": f"{text.fig_ref(h, killer['id'])} murdered {text.fig_ref(h, e['figures'][0])} in year {e['year']} and was never brought to account.", "weight": tuning.current("lore.hook_vengeance")})
    for b in h["beasts"].values():
        if b["slain"] is None:
            hooks.append({"id": f"beast_{b['id']}", "kind": "beast", "year": b["appeared"], "sites": [b["near"]], "civs": [], "figures": [],
                          "summary": f"The {b['kind']} {b['name']} still lives and prowls near {text.site_ref(h, b['near'])}.", "weight": tuning.current("lore.hook_beast")})
    hooks.sort(key=lambda x: (-x["weight"], -(x["year"] or 0), x["id"]))
    return hooks[: max(1, min(int(limit), tuning.current("tools.quest_hooks_max")))]


# --------------------------------------------------------------- agent memories

def agent_memory_items(h: dict, figure_id: str, limit: int = 25) -> list[dict]:
    """Memories a figure would hold: events they lived through, split into witnessed and heard."""
    if figure_id not in h["figures"]:
        raise LoreError(f"Unknown figure: {figure_id}")
    f = h["figures"][figure_id]
    end = f["death"] if f["death"] is not None else h["year"]
    family = {x for x in f["parents"] + f["children"] + [f["spouse"]] if x}
    items = []
    for e in h["events"]:
        if e["year"] < f["birth"] or e["year"] > end:
            continue
        if figure_id in e["figures"]:
            mode, imp = "witnessed", min(5, e["importance"] + tuning.current("lore.witnessed_bonus"))
        elif family & set(e["figures"]) and e["importance"] >= tuning.current("lore.family_news_importance"):
            mode, imp = "heard", e["importance"]
        elif (f["home"] in e["sites"] or f["civ"] in e["civs"]) and e["importance"] >= tuning.current("lore.local_news_importance"):
            mode, imp = "heard", e["importance"]
        elif e["type"] == "legend" and e["year"] - f["birth"] >= tuning.current("lore.legend_heard_age"):
            mode, imp = "heard", tuning.current("lore.legend_heard_importance")
        else:
            continue
        items.append({"event": e["id"], "year": e["year"], "mode": mode, "importance": imp,
                      "text": f"[{mode}] {text.line(h, e)}"})
    items.sort(key=lambda m: (-m["importance"], -m["year"]))
    return sorted(items[: max(1, min(int(limit), tuning.current("tools.lore_memories_max")))], key=lambda m: m["year"])


def seed_agent_memories(root: Path, h: dict, agent_id: str, figure_id: str, limit: int = 25) -> dict:
    items = agent_memory_items(h, figure_id, limit)
    f = h["figures"][figure_id]
    intro = (f"You are {text.fig_ref(h, figure_id)}, a {f['race']} of {text.civ_ref(h, f['civ'])}, born in year {f['birth']}. "
             f"Traits: {', '.join(f['traits'])}.")
    stored = 0
    try:
        agents.add_memory(Path(root), agent_id, intro, "lore", tuning.current("lore.identity_importance"))
        stored += 1
        for m in items:
            agents.add_memory(Path(root), agent_id, m["text"], "lore", m["importance"])
            stored += 1
    except PermissionError as exc:
        return {"stored": stored, "skipped": len(items) + 1 - stored, "reason": str(exc)}
    return {"stored": stored, "skipped": 0, "figure": figure_id, "year": h["year"]}


# -------------------------------------------------------------- director brief

def director_brief(h: dict, recent: int | None = None) -> dict:
    """Compact world state for a Director. Facts only, no prose beyond event lines."""
    recent = tuning.current("lore.brief_events") if recent is None else recent
    act = sim.active_civs(h)
    hostile = []
    for i, a in enumerate(act):
        for b in act[i + 1:]:
            r = sim.relation(h, a["id"], b["id"])
            if r <= tuning.current("lore.tension_relation") or sim.at_war(h, a["id"], b["id"]):
                hostile.append({"civs": [a["id"], b["id"]], "relation": r, "at_war": bool(sim.at_war(h, a["id"], b["id"]))})
    major = [e for e in h["events"] if e["importance"] >= tuning.current("lore.local_news_importance")][-recent:]
    return {"world_id": h["world_id"], "year": h["year"],
            "civs": [{"id": c["id"], "name": c["name"], "race": c["race"], "government": c["government"], "values": c["values"],
                      "stability": c["stability"], "population": c["population"],
                      "ruler": text.fig_ref(h, c["ruler"]) if c["ruler"] else None} for c in act],
            "fallen": [{"id": c["id"], "name": c["name"], "year": c["fallen"]} for c in h["civs"].values() if c["fallen"] is not None],
            "tensions": hostile, "alliances": h["alliances"],
            "active_beasts": [b["id"] for b in h["beasts"].values() if b["slain"] is None],
            "recent_events": [text.line(h, e) for e in major],
            "hooks": [x["summary"] for x in quest_hooks(h, tuning.current("lore.brief_hooks"))]}


def write_director_brief(root: Path, h: dict) -> Path:
    path = lore_dir(root) / "director_brief.json"
    _write(path, director_brief(h))
    return path


# ----------------------------------------------------------------------- books

def write_books(root: Path, h: dict, year_written: int | None = None) -> dict:
    """Print books. A printed book is permanent: an existing book file is never rewritten, so books
    printed before a retcon keep the old version. Book ids carry the year written, so printing again
    in a later year adds new books beside the old ones."""
    books = text.make_books(h, year_written)
    out = world_dir(root, h["world_id"]) / "books"
    index_path = out / "index.json"
    index = json.loads(index_path.read_text(encoding="utf-8"))["books"] if index_path.exists() else []
    known = {b["id"] for b in index}
    printed = 0
    for b in books:
        b["id"] = f"{b['id']}_y{b['year_written']}"
        path = out / f"{b['id']}.json"
        if path.exists():
            continue
        _write(path, b)
        printed += 1
        if b["id"] not in known:
            index.append({"id": b["id"], "title": b["title"], "kind": b["kind"], "pages": len(b["pages"]),
                          "year_written": b["year_written"]})
    _write(index_path, {"world_id": h["world_id"], "books": index})
    _write(lore_dir(root) / "active.json", {"world_id": h["world_id"]})
    return {"world_id": h["world_id"], "books": len(index), "printed": printed, "dir": str(out)}


# --------------------------------------------------------------------- genesis

def _rules() -> list:
    """Interview words and the parameters they set (keys lore.tone_*)."""
    old, young = tuning.current("lore.tone_ancient_years"), tuning.current("lore.tone_young_years")
    many, few = tuning.current("lore.tone_crowded_civs"), tuning.current("lore.tone_isolated_civs")
    return [
        (r"\b(war|grim|brutal|dark|bloody|violent)\w*", {"violence": tuning.current("lore.tone_grim_violence"), "hardship": tuning.current("lore.tone_grim_hardship")},
         "grim tone raises violence and hardship"),
        (r"\b(peace|cozy|gentle|pastoral|calm|quiet)\w*", {"violence": tuning.current("lore.tone_gentle_violence"), "hardship": tuning.current("lore.tone_gentle_hardship")},
         "gentle tone lowers violence and hardship"),
        (r"\b(myth|dragon|magic|fantasy|monster|beast)\w*", {"mythic": tuning.current("lore.tone_mythic")}, "mythic elements raise beast frequency"),
        (r"\b(realistic|grounded|low fantasy|no monsters|no magic)\b", {"mythic": 0.0}, "grounded setting removes beasts"),
        (r"\b(ancient|old world|long history|millennia|centuries)\b", {"years": old}, f"deep history sets {old} years"),
        (r"\b(young|new world|frontier|recent|colony)\b", {"years": young}, f"young setting sets {young} years"),
        (r"\b(empire|empires|many nations|crowded|kingdoms)\b", {"civ_count": many}, f"many powers set {many} civilizations"),
        (r"\b(isolated|small world|remote|lonely)\b", {"civ_count": few}, f"isolation sets {few} civilizations"),
    ]
_RACES = ("human", "dwarf", "elf", "goblin")


def params_from_genesis(answer: str, base: dict | None = None) -> dict:
    """Map free-text interview answers to simulation parameters. Returns params and the reasons."""
    low = str(answer).lower()
    params: dict[str, Any] = dict(base or {})
    reasons = []
    for pattern, values, why in _rules():
        if re.search(pattern, low):
            params.update(values)
            reasons.append(why)
    races = [r for r in _RACES if re.search(rf"\b{r}s?\b", low)]
    if races:
        params["races"] = races
        params["civ_count"] = max(int(params.get("civ_count", tuning.current("lore.default_civ_count"))), len(races))
        reasons.append("named races restrict the cast: " + ", ".join(races))
    return {"params": params, "reasons": reasons}
