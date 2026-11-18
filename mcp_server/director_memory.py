"""Director memory: a palace of wings, rooms, and entries.

A wing is a domain (a civilization id, "world", a plot line). A room is a topic inside a wing.
An entry is one remembered fact with importance, a game-time tick, tags, and links to entity ids.

Recall ranks by stemmed keyword match weighted by rarity, linked entity ids, importance, and recency.
An optional embedder adds meaning-based similarity. A wing may list readers; a caller outside the
list neither sees nor writes it. The caller id is a convention, not authentication.
Rooms hold at most tuning.current("memory.room_cap") entries; the least important old entries fold into a short gist.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import secrets
from pathlib import Path
from typing import Any, Callable

import agent_framework as agents
import embeddings
import integrity
import world_lock
import tuning

FORMAT = 1
_NAME = re.compile(r"^[A-Za-z0-9_-]{1,40}$")
_TOKEN = re.compile(r"[a-z0-9']{3,}")
_ENTITY = re.compile(r"\b(?:civ_\d+|site_\d+|fig_\d+|war_\d+|ev_\d+|beast_\d+)\b")

ROOMS = {
    "rulers": ("ruler_accession", "ruler_death", "assassination", "succession_crisis", "ruler_deposed", "civ_split"),
    "wars": ("war_declared", "battle", "peace", "war_end", "alliance", "alliance_broken", "site_conquered"),
    "sites": ("site_destroyed", "site_grew", "site_founded"),
    "calamity": ("plague", "famine", "disaster", "beast_appears", "beast_attack", "beast_slain", "civ_fell", "civil_war"),
    "heroes": ("legend", "hero_deed", "hero_rises", "hero_fell", "death", "discovery"),
    "families": ("marriage", "birth"),
}


class MemoryError_(ValueError):
    pass


def _dir(root: Path) -> Path:
    return Path(root) / "content" / "director_memory"


def _path(root: Path, director_id: str) -> Path:
    return _dir(root) / f"{agents._safe_id(director_id)}.json"


def _name(value: str, what: str) -> str:
    if not _NAME.match(str(value)):
        raise MemoryError_(f"{what} must be 1-40 letters, digits, underscores, or hyphens")
    return str(value)


def _load(root: Path, director_id: str) -> dict:
    path = _path(root, director_id)
    world_lock.note_read(path)
    if path.exists():
        palace = json.loads(path.read_text(encoding="utf-8"))
        try:
            integrity.verify(palace, f"Director memory {director_id!r}")
        except integrity.IntegrityError as exc:
            raise MemoryError_(str(exc)) from exc
    else:
        palace = {"format": FORMAT, "director_id": director_id, "counter": 0, "wings": {}}
    palace.setdefault("access", {})
    return palace


def _save(root: Path, palace: dict) -> None:
    path = _path(root, palace["director_id"])
    world_lock.check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(integrity.sign(palace), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


# ------------------------------------------------------------------------ access
# A wing is open, limited, or enforced.
#   open:     no entry in palace["access"]. Everyone may use it.
#   limited:  a list of reader ids. Caller ids are honest labels, not proof. The owner omits the caller.
#   enforced: reader ids with secret tokens (stored as hashes). Every caller, owner included,
#             must present a valid caller and token. Only the store's own seeding code bypasses this.

def _hash(token: str) -> str:
    return hashlib.sha256(str(token).encode()).hexdigest()


def _acl(palace: dict, wing: str) -> dict | None:
    entry = palace["access"].get(wing)
    if entry is None:
        return None
    return entry if isinstance(entry, dict) else {"readers": list(entry), "tokens": {}}


def _can(palace: dict, wing: str, caller: str | None, token: str | None = None, trusted: bool = False) -> bool:
    acl = _acl(palace, wing)
    if trusted or acl is None:
        return True
    if acl["tokens"]:
        stored = acl["tokens"].get(caller or "")
        return bool(stored and token and hmac.compare_digest(stored, _hash(token)))
    return caller is None or caller in acl["readers"]


def _require(palace: dict, wing: str, caller: str | None, token: str | None = None, trusted: bool = False) -> None:
    if not _can(palace, wing, caller, token, trusted):
        raise MemoryError_(f"{caller!r} may not use wing {wing!r}")


def restrict_wing(root: Path, director_id: str, wing: str, readers: list[str] | None,
                  enforce: bool = False) -> dict[str, Any]:
    """Limit a wing to the listed readers. None lifts the limit.
    With enforce, each reader gets a secret token, returned once and stored hashed. Calling again rotates every token.
    Without enforce, caller ids are labels that cooperating agents honor."""
    palace = _load(root, director_id)
    wing = _name(wing, "wing")
    tokens: dict[str, str] = {}
    if readers is None:
        palace["access"].pop(wing, None)
    else:
        ids = sorted({_name(r, "reader") for r in readers})
        if enforce:
            if not ids:
                raise MemoryError_("an enforced wing needs at least one reader")
            tokens = {r: secrets.token_urlsafe(18) for r in ids}
            palace["access"][wing] = {"readers": ids, "tokens": {r: _hash(t) for r, t in tokens.items()}}
        else:
            palace["access"][wing] = ids
    _save(root, palace)
    acl = _acl(palace, wing)
    return {"wing": wing, "readers": acl["readers"] if acl else None, "enforced": bool(acl and acl["tokens"]), "tokens": tokens}


# ------------------------------------------------------------------------ writes

def _room(palace: dict, wing: str, room: str, create: bool) -> dict | None:
    wings = palace["wings"]
    if wing not in wings:
        if not create:
            return None
        if len(wings) >= tuning.current("memory.max_wings"):
            raise MemoryError_("too many wings")
        wings[wing] = {}
    rooms = wings[wing]
    if room not in rooms:
        if not create:
            return None
        if len(rooms) >= tuning.current("memory.max_rooms"):
            raise MemoryError_("too many rooms in wing")
        rooms[room] = {"entries": [], "gist": []}
    return rooms[room]


def _fold(room: dict) -> int:
    over = len(room["entries"]) - tuning.current("memory.room_cap")
    if over <= 0:
        return 0
    movable = sorted((e for e in room["entries"] if not e["pinned"]), key=lambda e: (e["importance"], e["tick"], e["id"]))
    drop = movable[:over]
    if not drop:
        return 0
    ids = {e["id"] for e in drop}
    room["entries"] = [e for e in room["entries"] if e["id"] not in ids]
    pool = room["gist"] + [{"importance": e["importance"], "tick": e["tick"], "text": e["text"][:tuning.current("memory.gist_chars")]} for e in drop]
    pool.sort(key=lambda g: (-g["importance"], -g["tick"], g["text"]))
    room["gist"] = pool[:tuning.current("memory.gist_lines")]
    return len(drop)


def _add(palace: dict, wing: str, room: str, text: str, importance: int, tick: int, tags, links, source: str,
         entry_id: str | None, pinned: bool, caller: str | None = None, token: str | None = None,
         trusted: bool = False) -> dict[str, Any]:
    if not str(text).strip():
        raise MemoryError_("text must not be empty")
    if not isinstance(importance, int) or isinstance(importance, bool) or not 1 <= importance <= 5:
        raise MemoryError_("importance must be an integer from 1 to 5")
    wing, room_name = _name(wing, "wing"), _name(room, "room")
    _require(palace, wing, caller, token, trusted)
    r = _room(palace, wing, room_name, True)
    if entry_id is not None:
        if any(e["id"] == entry_id for e in r["entries"]):
            return {"stored": False, "reason": "duplicate", "id": entry_id}
    else:
        palace["counter"] += 1
        entry_id = "m_%05d" % palace["counter"]
    r["entries"].append({"id": entry_id, "tick": int(tick), "text": str(text)[:tuning.current("memory.max_text")], "importance": importance,
                         "tags": [str(t)[:tuning.current("memory.tag_chars")] for t in (tags or [])][:tuning.current("memory.max_tags")], "links": [str(x)[:tuning.current("agents.name_chars")] for x in (links or [])][:tuning.current("director.max_links")],
                         "source": str(source)[:20], "pinned": bool(pinned)})
    return {"stored": True, "id": entry_id, "wing": wing, "room": room_name, "folded": _fold(r)}


def remember(root: Path, director_id: str, wing: str, room: str, text: str, importance: int = 2, tick: int = 0,
             tags: list[str] | None = None, links: list[str] | None = None, source: str = "decision",
             entry_id: str | None = None, pinned: bool = False, caller: str | None = None,
             token: str | None = None) -> dict[str, Any]:
    palace = _load(root, director_id)
    out = _add(palace, wing, room, text, importance, tick, tags, links, source, entry_id, pinned, caller, token)
    if out["stored"]:
        _save(root, palace)
    return out


# ----------------------------------------------------------------------- recall

def stem(word: str) -> str:
    """Strip common English suffixes so that 'besieged', 'besieging', and 'besiege' match."""
    w = word.lower()
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    for suffix in ("ingly", "edly", "ing", "ed", "es", "ly", "s"):
        if w.endswith(suffix) and len(w) - len(suffix) >= 3 and not (suffix == "s" and w.endswith("ss")):
            w = w[: -len(suffix)]
            break
    if len(w) > 3 and w.endswith("e"):
        w = w[:-1]
    return w


def _tokens(text: str) -> set[str]:
    return {stem(t) for t in _TOKEN.findall(str(text).lower())}


def _visible(palace: dict, wing: str | None, room: str | None, caller: str | None, token: str | None = None):
    for w, rooms in sorted(palace["wings"].items()):
        if (wing and w != wing) or not _can(palace, w, caller, token):
            continue
        for rn, data in sorted(rooms.items()):
            if room and rn != room:
                continue
            for e in data["entries"]:
                yield w, rn, e


def recall(root: Path, director_id: str, query: str = "", wing: str | None = None, room: str | None = None,
           link: str | None = None, limit: int = 8, now: int | None = None, half_life: float | None = None,
           caller: str | None = None, embedder: Callable[[list[str]], list[list[float]]] | None = None,
           model_id: str = "", token: str | None = None) -> list[dict]:
    half_life = tuning.current("memory.recall_half_life") if half_life is None else half_life
    palace = _load(root, director_id)
    entries = list(_visible(palace, wing, room, caller, token))
    if now is None:
        now = max((e["tick"] for _, _, e in entries), default=0)
    q = _tokens(_ENTITY.sub(" ", str(query)))
    wanted_links = set(_ENTITY.findall(str(query))) | ({link} if link else set())
    docs = [(w, rn, e, _tokens(e["text"]) | {stem(t) for t in e["tags"]}) for w, rn, e in entries]
    n = max(1, len(docs))
    df: dict[str, int] = {}
    for _, _, _, toks in docs:
        for t in toks:
            df[t] = df.get(t, 0) + 1
    qvec = None
    if embedder is not None and query.strip():
        qvec = embedder([query])[0]
    out = []
    for w, rn, e, toks in docs:
        matched = q & toks
        keyword = sum(1.0 + math.log(1.0 + n / df[t]) for t in matched)
        linked = len(wanted_links & set(e["links"]))
        sim = None
        if qvec is not None and e.get("vec") and e.get("vec_model") == model_id:
            sim = embeddings.cosine(qvec, e["vec"])
        semantic_hit = sim is not None and sim >= tuning.current("memory.semantic_floor")
        if (q or wanted_links) and not matched and not linked and not semantic_hit:
            continue
        recency = 0.5 ** (max(0, now - e["tick"]) / half_life)
        score = (tuning.current("memory.keyword_weight") * keyword + tuning.current("memory.link_weight") * linked + e["importance"]
                 + tuning.current("memory.recency_weight") * recency + (tuning.current("memory.pinned_bonus") if e["pinned"] else 0.0))
        if semantic_hit:
            score += tuning.current("memory.semantic_weight") * sim
        item = {k: v for k, v in e.items() if k not in ("vec", "vec_model")}
        item.update({"wing": w, "room": rn, "score": round(score, 3)})
        if sim is not None:
            item["similarity"] = round(sim, 3)
        out.append(item)
    out.sort(key=lambda m: (-m["score"], m["id"]))
    return out[: max(1, min(int(limit), tuning.current("tools.recall_max")))]


def embed_missing(root: Path, director_id: str, embedder: Callable[[list[str]], list[list[float]]], model_id: str,
                  limit: int = 200) -> dict[str, Any]:
    """Embed entries that lack a vector for this model. Run again to continue past the limit."""
    palace = _load(root, director_id)
    todo = [e for rooms in palace["wings"].values() for d in rooms.values() for e in d["entries"]
            if e.get("vec_model") != model_id or not e.get("vec")][: max(1, int(limit))]
    if todo:
        vecs = embedder([e["text"] for e in todo])
        for e, v in zip(todo, vecs):
            e["vec"] = [round(x, 4) for x in v]
            e["vec_model"] = model_id
        _save(root, palace)
    remaining = sum(1 for rooms in palace["wings"].values() for d in rooms.values() for e in d["entries"]
                    if e.get("vec_model") != model_id or not e.get("vec"))
    return {"embedded": len(todo), "remaining": remaining, "model": model_id}


# --------------------------------------------------------------------- the rest

def palace_map(root: Path, director_id: str, caller: str | None = None, token: str | None = None) -> dict[str, Any]:
    palace = _load(root, director_id)
    wings = {}
    for w, rooms in sorted(palace["wings"].items()):
        if not _can(palace, w, caller, token):
            continue
        wings[w] = {rn: {"entries": len(d["entries"]), "gist": [g["text"] for g in d["gist"]]} for rn, d in sorted(rooms.items())}
    return {"director_id": director_id, "wings": wings}


def _find(palace: dict, entry_id: str, caller: str | None, token: str | None = None):
    for w, rooms in palace["wings"].items():
        for data in rooms.values():
            for e in data["entries"]:
                if e["id"] == entry_id:
                    _require(palace, w, caller, token)
                    return data, e
    raise MemoryError_(f"Unknown entry: {entry_id}")


def forget(root: Path, director_id: str, entry_id: str, caller: str | None = None,
           token: str | None = None) -> dict[str, Any]:
    palace = _load(root, director_id)
    data, e = _find(palace, entry_id, caller, token)
    data["entries"] = [x for x in data["entries"] if x["id"] != entry_id]
    _save(root, palace)
    return {"forgot": entry_id}


def set_pinned(root: Path, director_id: str, entry_id: str, pinned: bool, caller: str | None = None,
               token: str | None = None) -> dict[str, Any]:
    palace = _load(root, director_id)
    _, e = _find(palace, entry_id, caller, token)
    e["pinned"] = bool(pinned)
    _save(root, palace)
    return {"id": entry_id, "pinned": bool(pinned)}


def room_for(event_type: str) -> str:
    for room, types in ROOMS.items():
        if event_type in types:
            return room
    return "realm"


def seed_from_lore(root: Path, director_id: str, history: dict, min_importance: int = 3) -> dict[str, Any]:
    """File major simulated events into the palace. A per-world cursor makes repeats and advances cheap."""
    import lore_text as text

    palace = _load(root, director_id)
    world = f"{history['world_id']}:{history['seed']}"
    cursor = palace.get("lore_cursor") or {}
    last = cursor.get("id", "") if cursor.get("world") == world else ""
    stored = 0
    for e in history["events"]:
        if e["id"] <= last:
            continue
        last = e["id"]
        if e["importance"] < min_importance:
            continue
        wing = e["civs"][0] if e["civs"] else "world"
        bump = 1 if e["type"] in ("legend", "civ_fell", "civ_split") else 0
        links = list(dict.fromkeys(e["civs"] + e["figures"] + e["sites"] + ([e["war"]] if e["war"] else [])))
        if _add(palace, wing, room_for(e["type"]), text.describe(history, e), min(5, e["importance"] + bump),
                e["year"], [e["type"]], links, "lore", "lore_" + e["id"], False, trusted=True)["stored"]:
            stored += 1
    palace["lore_cursor"] = {"world": world, "id": last}
    _save(root, palace)
    return {"stored": stored, "cursor": last, "year": history["year"]}
