"""Retcons: approved changes to the canonical record that some witnesses do not follow.

A retcon edits canon (the lore history or a game text). It is small by design, a spelling, a
detail, a year, because small changes read as wrongness and large ones read as bugs.
On approval:
- canon changes: history, stored narration, and content/canon/state.json for Godot;
- agents not listed as witnesses have their memories rewritten to match the record;
- witness agents, printed books, and the player's checkpointed journal keep the old version;
- the Director records both versions in a pinned memory.
Approval needs at least one surviving piece of residue (a printed book, a witness who remembers,
or a prop the GM attests to), so every retcon can be discovered. The ledger lives outside the
checkpoint snapshot, so restoring a checkpoint never undoes a retcon.
"""
from __future__ import annotations

import copy
import json
import re
import time
from pathlib import Path
from typing import Any

import agent_framework as agents
import director_memory as dm
import integrity
import lore_api
import lore_sim
import lore_text
import tuning

FORMAT = 1
TYPES = ("rename", "detail", "event_year", "text")
DETAIL_FIELDS = ("cause", "deed", "casus", "kind", "what")
DAY = 86400.0


class RetconError(ValueError):
    pass


# ------------------------------------------------------------------------ storage

def canon_dir(root: Path) -> Path:
    return Path(root) / "content" / "canon"


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _ledger(root: Path) -> dict:
    p = canon_dir(root) / "ledger.json"
    if not p.exists():
        return {"format": FORMAT, "counter": 0, "paused": False, "limits": {"max_per_day": tuning.current("canon.retcons_per_day")}, "retcons": []}
    data = json.loads(p.read_text(encoding="utf-8"))
    try:
        integrity.verify(data, "The canon ledger")
    except integrity.IntegrityError as exc:
        raise RetconError(str(exc)) from exc
    data.setdefault("limits", {"max_per_day": tuning.current("canon.retcons_per_day")})
    return data


def _save_ledger(root: Path, ledger: dict) -> None:
    _write(canon_dir(root) / "ledger.json", integrity.sign(ledger))


def texts(root: Path) -> dict[str, str]:
    """Game texts that retcons may change, with their authored defaults (content/canon/texts.json)."""
    p = canon_dir(root) / "texts.json"
    return json.loads(p.read_text(encoding="utf-8")).get("texts", {}) if p.exists() else {}


def state(root: Path) -> dict:
    p = canon_dir(root) / "state.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"format": FORMAT, "version": 0, "values": {}}


def _write_state(root: Path, ledger: dict) -> dict:
    values: dict[str, dict] = {}
    for r in ledger["retcons"]:
        if r["status"] == "applied":
            values[r["key"]] = {"value": r["new"], "old": r["old"], "retcon": r["id"]}
    current = state(root)
    data = {"format": FORMAT, "version": int(current.get("version", 0)) + 1, "values": values}
    _write(canon_dir(root) / "state.json", data)
    return data


# ----------------------------------------------------------------------- targets

def levenshtein(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _small(old: str, new: str, large: bool) -> None:
    if old == new:
        raise RetconError("The new value equals the current one")
    limit = min(tuning.current("canon.max_edit"), max(1, len(old) // 3))
    if not large and levenshtein(old.lower(), new.lower()) > limit:
        raise RetconError(f"A retcon should be small: at most {limit} character edits from {old!r}. "
                          "Pass large=true only if the GM wants an obvious change")


def _entity(h: dict, target: str) -> dict:
    for table in ("figures", "sites", "civs", "beasts"):
        if target in h[table]:
            return h[table][target]
    raise RetconError(f"Unknown lore entity: {target}")


def _event(h: dict, target: str) -> dict:
    ev = next((e for e in h["events"] if e["id"] == target), None)
    if ev is None:
        raise RetconError(f"Unknown event: {target}")
    return ev


def resolve(root: Path, rtype: str, target: str, new: Any, field: str | None, large: bool,
            world_id: str | None) -> dict:
    """Validate a retcon against current canon. Returns key, old, new, and what the old value looks like in text."""
    if rtype not in TYPES:
        raise RetconError(f"type must be one of {TYPES}")
    if rtype == "text":
        known = texts(root)
        if target not in known:
            raise RetconError(f"Unknown game text key: {target}. Declare it in content/canon/texts.json")
        current = state(root)["values"].get(f"text.{target}", {}).get("value", known[target])
        new = str(new).strip()[:tuning.current("canon.max_value")]
        _small(current, new, large)
        return {"key": f"text.{target}", "old": current, "new": new, "old_text": current, "new_text": new}
    h = lore_api.load(root, world_id)
    if rtype == "rename":
        ent = _entity(h, target)
        new = str(new).strip()[:tuning.current("appearance.name_max")]
        if not re.fullmatch(r"[A-Za-z][A-Za-z' -]{1,39}", new):
            raise RetconError("A name must be letters, spaces, apostrophes, or hyphens")
        _small(ent["name"], new, large)
        if new.lower() in h["used_names"]:
            raise RetconError(f"The name {new!r} already belongs to someone else")
        return {"key": f"lore.{target}.name", "old": ent["name"], "new": new, "old_text": ent["name"], "new_text": new,
                "world": h["world_id"]}
    ev = _event(h, target)
    if rtype == "detail":
        if field not in DETAIL_FIELDS or not isinstance(ev["data"].get(field), str):
            raise RetconError(f"field must be one of {DETAIL_FIELDS} and present on the event")
        new = str(new).strip()[:tuning.current("canon.max_value")]
        _small(ev["data"][field], new, large)
        return {"key": f"lore.{target}.{field}", "old": ev["data"][field], "new": new,
                "old_text": ev["data"][field], "new_text": new, "world": h["world_id"]}
    # event_year
    try:
        year = int(new)
    except (TypeError, ValueError) as exc:
        raise RetconError("event_year needs an integer year") from exc
    if year == ev["year"] or abs(year - ev["year"]) > 2:
        raise RetconError("An event may move by one or two years")
    trial = copy.deepcopy(h)
    _event(trial, target)["year"] = year
    problems = lore_sim.validate_history(trial)
    if problems:
        raise RetconError("Moving the event breaks history: " + problems[0])
    desc = lore_text.describe(h, ev)
    return {"key": f"lore.{target}.year", "old": ev["year"], "new": year, "old_text": f"Year {ev['year']}: {desc}",
            "new_text": f"Year {year}: {desc}", "world": h["world_id"]}


# ------------------------------------------------------------------------ residue

def _agent_ids(root: Path) -> list[str]:
    d = agents._base(root) / "state"
    return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []


def _mentions(text: str, needle: str) -> bool:
    return bool(re.search(r"(?<![A-Za-z])" + re.escape(needle) + r"(?![A-Za-z])", text))


def find_residue(root: Path, resolved: dict, witnesses: list[str], props: list[str]) -> list[dict]:
    old = str(resolved["old_text"])
    found: list[dict] = []
    world = resolved.get("world")
    if world:
        books = lore_api.world_dir(root, world) / "books"
        for p in sorted(books.glob("*.json")) if books.is_dir() else []:
            if p.name != "index.json" and _mentions(p.read_text(encoding="utf-8"), old):
                found.append({"kind": "book", "id": p.stem})
    for agent_id in witnesses:
        try:
            mems = agents._load_state(root, agent_id)["memories"]
        except (ValueError, FileNotFoundError, KeyError):
            continue
        if any(_mentions(m["text"], old) for m in mems):
            found.append({"kind": "witness", "id": agent_id})
    found += [{"kind": "prop", "note": str(n)[:tuning.current("characters.reason_chars")]} for n in props if str(n).strip()]
    return found


# ------------------------------------------------------------------------- flow

def propose(root: Path, rtype: str, target: str, new: Any, field: str | None = None, reason: str = "",
            witnesses: list[str] | None = None, props: list[str] | None = None, proposed_by: str = "gm",
            large: bool = False, world_id: str | None = None) -> dict:
    """Stage a retcon as pending. Shows the residue that approval would leave behind."""
    ledger = _ledger(root)
    if sum(1 for r in ledger["retcons"] if r["status"] == "pending") >= tuning.current("canon.max_pending"):
        raise RetconError("Too many pending retcons; review some first")
    witnesses = [agents._safe_id(w) for w in (witnesses or [])][:tuning.current("canon.max_witnesses")]
    resolved = resolve(root, rtype, target, new, field, large, world_id)
    ledger["counter"] += 1
    entry = {"id": "r_%04d" % ledger["counter"], "status": "pending", "type": rtype, "target": target, "field": field,
             "key": resolved["key"], "old": resolved["old"], "new": resolved["new"], "world": resolved.get("world"),
             "reason": str(reason)[:tuning.current("limits.review_note")], "witnesses": witnesses,
             "props": [str(p)[:tuning.current("characters.reason_chars")] for p in (props or [])][:tuning.current("canon.max_props")],
             "large": bool(large), "proposed_by": str(proposed_by)[:tuning.current("agents.name_chars")], "proposed_at": time.time(),
             "residue_preview": find_residue(root, resolved, witnesses, props or [])}
    ledger["retcons"].append(entry)
    _save_ledger(root, ledger)
    return entry


def review(root: Path, retcon_id: str, decision: str, reviewed_by_gm: bool = False, notes: str = "",
           now: float | None = None) -> dict:
    if reviewed_by_gm is not True:
        raise PermissionError("Only the GM reviews retcons: pass reviewed_by_gm=true after reading the proposal")
    ledger = _ledger(root)
    entry = next((r for r in ledger["retcons"] if r["id"] == retcon_id), None)
    if entry is None or entry["status"] != "pending":
        raise RetconError(f"No pending retcon {retcon_id}")
    if decision == "reject":
        entry.update(status="rejected", reviewed_at=time.time(), notes=str(notes)[:tuning.current("limits.review_note")])
        _save_ledger(root, ledger)
        return entry
    if decision != "approve":
        raise RetconError("decision must be approve or reject")
    now = time.time() if now is None else now
    if ledger.get("paused"):
        raise RetconError("Retcons are paused")
    recent = [r for r in ledger["retcons"] if r["status"] == "applied" and now - r.get("applied_at", 0) < DAY]
    if len(recent) >= int(ledger["limits"].get("max_per_day", tuning.current("canon.retcons_per_day"))):
        raise RetconError(f"Daily limit reached: {len(recent)} retcons in the last 24 hours")
    # Canon may have moved since the proposal: validate again against the present.
    resolved = resolve(root, entry["type"], entry["target"], entry["new"], entry["field"], entry["large"], entry["world"])
    if resolved["old"] != entry["old"]:
        raise RetconError("Canon changed since this proposal; propose it again")
    residue = find_residue(root, resolved, entry["witnesses"], entry["props"])
    if not residue:
        raise RetconError("No residue would survive: nothing would remember the old version. "
                          "Name a witness who remembers it, keep a printed book, or attest to a prop")
    result = _apply(root, entry, resolved)
    entry.update(status="applied", applied_at=now, residue=residue, result=result, notes=str(notes)[:tuning.current("limits.review_note")])
    _save_ledger(root, ledger)
    _write_state(root, ledger)
    return entry


def _apply(root: Path, entry: dict, resolved: dict) -> dict:
    old_text, new_text = str(resolved["old_text"]), str(resolved["new_text"])
    if entry["type"] != "text":
        h = lore_api.load(root, entry["world"])
        if entry["type"] == "rename":
            ent = _entity(h, entry["target"])
            h["used_names"].pop(ent["name"].lower(), None)
            h["used_names"][entry["new"].lower()] = 1
            ent["name"] = entry["new"]
        elif entry["type"] == "detail":
            _event(h, entry["target"])["data"][entry["field"]] = entry["new"]
        else:
            _event(h, entry["target"])["year"] = int(entry["new"])
        pattern = re.compile(r"(?<![A-Za-z])" + re.escape(old_text) + r"(?![A-Za-z])")
        for eid, prose in list(h.get("narration", {}).items()):
            h["narration"][eid] = pattern.sub(new_text, prose)
        h.setdefault("retcons", []).append(entry["id"])
        problems = lore_sim.validate_history(h)
        if problems:
            raise RetconError("Retcon broke history: " + problems[0])
        lore_api.save(root, h)
    converted, kept = [], []
    pattern = re.compile(r"(?<![A-Za-z])" + re.escape(old_text) + r"(?![A-Za-z])")
    for agent_id in _agent_ids(root):
        st = agents._load_state(root, agent_id)
        if not any(pattern.search(m["text"]) for m in st["memories"]):
            continue
        if agent_id in entry["witnesses"]:
            kept.append(agent_id)
            continue
        for m in st["memories"]:
            m["text"] = pattern.sub(new_text, m["text"])
        agents._save_state(root, st)
        converted.append(agent_id)
    note = (f"Retcon {entry['id']}: the record now says {entry['new']!r} where it said {entry['old']!r} "
            f"({entry['key']}). Witnesses who still remember the old version: {', '.join(kept) or 'none'}.")
    for director_id in _director_ids(root):
        try:
            dm.remember(root, director_id, "canon", "retcons", note, 5, 0, ["retcon"], [entry["target"]], "retcon",
                        entry["id"], pinned=True)
        except dm.MemoryError_:
            pass
    return {"agents_converted": converted, "witnesses_kept": kept}


def _director_ids(root: Path) -> list[str]:
    d = Path(root) / "content" / "director_profiles"
    return sorted(p.stem for p in d.glob("*.json")) if d.is_dir() else []


def listing(root: Path, status: str | None = None) -> dict:
    ledger = _ledger(root)
    items = [r for r in ledger["retcons"] if status is None or r["status"] == status]
    return {"paused": ledger.get("paused", False), "limits": ledger["limits"], "retcons": items}


def set_paused(root: Path, paused: bool, max_per_day: int | None = None) -> dict:
    ledger = _ledger(root)
    ledger["paused"] = bool(paused)
    if max_per_day is not None:
        ledger["limits"]["max_per_day"] = max(0, min(int(max_per_day), tuning.current("canon.max_retcons_per_day")))
    _save_ledger(root, ledger)
    return {"paused": ledger["paused"], "limits": ledger["limits"]}
