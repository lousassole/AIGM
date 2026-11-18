"""Quests, game time, and resident schedules: the content the GM edits and the commands sent to Godot.

Godot owns the live state (GMClock, GMSchedules, GMQuests). This module:
- validates and saves the quest templates (content/quests/templates.json) and the routines
  (content/schedules/routines.json);
- reads the live quest list that Godot writes to content/agent_bridge/quests.json while an agent runtime runs;
- queues GM commands through the agent bridge: a quest offer from a resident (gm_quest) and clock changes
  (gm_clock).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import tuning
import agent_runtime as rt

_ID = re.compile(r"^[a-z0-9_]{1,64}$")
_ENTITY = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")
_CLOCK = re.compile(r"^([01]\d|2[0-4]):[0-5]\d$")
TARGETS = ("camp", "levels", "settlement", "relic", "beast")
OBJECTIVES = ("destroy", "collect", "reach_bottom", "talk")
PLACES = ("home", "work", "street", "square", "patrol", "tavern", "watch_house", "shop")
WORDS = ("$target", "$direction", "$distance", "$person", "$beast", "$giver")
EDIT_ROLES = ("gm", "coding")


class QuestError(ValueError):
    pass


def templates_path(root: Path) -> Path:
    return Path(root) / "content" / "quests" / "templates.json"


def routines_path(root: Path) -> Path:
    return Path(root) / "content" / "schedules" / "routines.json"


def get_templates(root: Path) -> dict:
    return json.loads(templates_path(root).read_text(encoding="utf-8"))


def get_routines(root: Path) -> dict:
    return json.loads(routines_path(root).read_text(encoding="utf-8"))


def _item_errors(where: str, items: Any) -> list[str]:
    if not isinstance(items, list):
        return [f"{where} must be a list"]
    errors = []
    for i, item in enumerate(items, 1):
        if not (isinstance(item, dict) and _ID.match(str(item.get("id", ""))) and isinstance(item.get("name"), str)
                and isinstance(item.get("weight", 0), (int, float)) and 0 <= item.get("weight", 0) <= tuning.current("limits.quest_weight")):
            errors.append(f"{where}[{i}] must be {{id, kind, name, weight 0-50}}")
    return errors


def validate_templates(data: Any) -> list[str]:
    """Problems with quest templates. An empty list means Godot can offer quests from them."""
    if not isinstance(data, dict) or not isinstance(data.get("kinds"), dict) or not data["kinds"]:
        return ["templates need a non-empty kinds object"]
    errors = []
    lo, hi = tuning.current("quests.search_radius")
    if not (isinstance(data.get("search_radius", 4), int) and lo <= data.get("search_radius", 4) <= hi):
        errors.append(f"search_radius must be {lo} to {hi} regions")
    for kid, k in data["kinds"].items():
        at = f"kind {kid}"
        if not _ID.match(kid) or not isinstance(k, dict):
            errors.append(f"{at}: invalid id or definition")
            continue
        if k.get("target") not in TARGETS:
            errors.append(f"{at}: target must be one of {TARGETS}")
        for name in ("title", "pitch"):
            if not (isinstance(k.get(name), str) and 0 < len(k[name]) <= tuning.current("limits.quest_text_chars")):
                errors.append(f"{at}: {name} must be text up to {tuning.current('limits.quest_text_chars')} characters")
        for text in (str(k.get("title", "")), str(k.get("pitch", ""))):
            for word in re.findall(r"\$[a-z_]+", text):
                if word not in WORDS:
                    errors.append(f"{at}: unknown placeholder {word}; use {WORDS}")
        objectives = k.get("objectives")
        if not (isinstance(objectives, list) and 1 <= len(objectives) <= tuning.current("limits.quest_objectives")):
            errors.append(f"{at}: objectives must be a list of 1 to {tuning.current('limits.quest_objectives')}")
        else:
            for i, o in enumerate(objectives, 1):
                if not isinstance(o, dict) or o.get("type") not in OBJECTIVES:
                    errors.append(f"{at}.objectives[{i}]: type must be one of {OBJECTIVES}")
                elif not isinstance(o.get("text", ""), str) or not o.get("text"):
                    errors.append(f"{at}.objectives[{i}]: needs text")
                elif o["type"] == "talk" and k.get("target") != "settlement":
                    errors.append(f"{at}.objectives[{i}]: talk needs the settlement target (someone to talk to)")
                elif o["type"] == "reach_bottom" and k.get("target") != "levels":
                    errors.append(f"{at}.objectives[{i}]: reach_bottom needs the levels target")
                elif o["type"] in ("destroy", "collect") and k.get("target") not in ("camp", "relic", "beast"):
                    errors.append(f"{at}.objectives[{i}]: {o['type']} needs a camp, relic, or beast target")
        givers = k.get("givers", [])
        if not (isinstance(givers, list) and all(isinstance(g, str) and _ID.match(g) for g in givers)):
            errors.append(f"{at}: givers must be a list of resident roles")
        if not (isinstance(k.get("hours", 0), int) and 0 <= k.get("hours", 0) <= tuning.current("limits.quest_hours")):
            errors.append(f"{at}: hours must be 0 (no limit) to {tuning.current('limits.quest_hours')}")
        if not isinstance(k.get("return", False), bool):
            errors.append(f"{at}: return must be true or false")
        reward = k.get("reward", {})
        if not isinstance(reward, dict) or not isinstance(reward.get("text", ""), str):
            errors.append(f"{at}: reward must be {{text, items, experience}}")
        elif not (isinstance(reward.get("experience", 1), (int, float)) and 0 <= reward.get("experience", 1) <= tuning.current("limits.quest_experience_scale")):
            errors.append(f"{at}: reward.experience scales the system's quest award, 0 to {tuning.current('limits.quest_experience_scale')}")
        else:
            errors += _item_errors(f"{at}.reward.items", reward.get("items", []))
        errors += _item_errors(f"{at}.give", k.get("give", []))
        take = k.get("take", "")
        if take and take not in [g.get("id") for g in k.get("give", []) if isinstance(g, dict)]:
            errors.append(f"{at}: take must name an item from give")
    return errors


def validate_routines(data: Any) -> list[str]:
    """Problems with routines and events. An empty list means GMSchedules can run them."""
    if not isinstance(data, dict) or not isinstance(data.get("routines"), dict):
        return ["routines must be an object of role -> blocks"]
    errors = []

    def clock(where: str, value: Any) -> None:
        if not (isinstance(value, str) and _CLOCK.match(value) and (value[:2] != "24" or value == "24:00")):
            errors.append(f"{where} must be a time like 06:30")

    for role, blocks in data["routines"].items():
        if not _ID.match(role) or not isinstance(blocks, list) or not blocks:
            errors.append(f"routine {role!r}: needs a role id and a list of blocks")
            continue
        covered = [False] * 1440
        for i, b in enumerate(blocks, 1):
            at = f"routine {role}[{i}]"
            if not isinstance(b, dict):
                errors.append(f"{at} must be an object")
                continue
            clock(f"{at}.from", b.get("from"))
            clock(f"{at}.to", b.get("to"))
            if b.get("at") not in PLACES:
                errors.append(f"{at}.at must be one of {PLACES}")
            if not (isinstance(b.get("doing"), str) and 0 < len(b["doing"]) <= tuning.current("limits.routine_doing_chars")):
                errors.append(f"{at}.doing must be a short phrase")
            if isinstance(b.get("from"), str) and isinstance(b.get("to"), str) and _CLOCK.match(b["from"]) and _CLOCK.match(b["to"]):
                start = int(b["from"][:2]) * 60 + int(b["from"][3:])
                end = int(b["to"][:2]) * 60 + int(b["to"][3:])
                for k in range((end - start) % 1440 or 1440):  # a span may wrap past midnight
                    covered[(start + k) % 1440] = True
        gaps = covered.count(False)
        if gaps:
            first = covered.index(False)
            errors.append(f"routine {role}: {gaps} minutes of the day have no block (first at {first // 60:02d}:{first % 60:02d})")
    events = data.get("events", [])
    if not isinstance(events, list):
        return errors + ["events must be a list"]
    seen = set()
    for i, e in enumerate(events, 1):
        at = f"events[{i}]"
        if not isinstance(e, dict) or not _ID.match(str(e.get("id", ""))):
            errors.append(f"{at} needs an id")
            continue
        if e["id"] in seen:
            errors.append(f"{at}: duplicate id {e['id']}")
        seen.add(e["id"])
        clock(f"{at}.from", e.get("from"))
        clock(f"{at}.to", e.get("to"))
        if e.get("at") not in PLACES:
            errors.append(f"{at}.at must be one of {PLACES}")
        if not (isinstance(e.get("every_days", 1), int) and 1 <= e.get("every_days", 1) <= 365):
            errors.append(f"{at}.every_days must be 1 to 365")
        if not isinstance(e.get("day_offset", 0), int):
            errors.append(f"{at}.day_offset must be a whole number")
        if not isinstance(e.get("mandatory", False), bool):
            errors.append(f"{at}.mandatory must be true or false")
        if not (isinstance(e.get("roles", []), list) and all(isinstance(r, str) for r in e.get("roles", []))):
            errors.append(f"{at}.roles must be a list of roles (empty: everyone)")
    return errors


def _save(path: Path, data: dict, role: str, errors: list[str]) -> dict:
    if role not in EDIT_ROLES:
        raise PermissionError(f"Only the {' or '.join(EDIT_ROLES)} role edits this")
    if errors:
        raise QuestError("; ".join(errors))
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)
    return {"saved": True, "applies_to": "the next start of the game (quests already offered keep their text)"}


def save_templates(root: Path, data: dict, role: str) -> dict:
    return _save(templates_path(root), data, role, validate_templates(data))


def validate_schedule(root: Path, routine: str, places: Any, blocks: Any) -> list[str]:
    """Problems with a schedule assignment for one entity."""
    errors = []
    if blocks is None:
        if routine not in get_routines(root).get("routines", {}):
            errors.append(f"unknown routine {routine!r}; give one from schedule_routines_get, or blocks of its own")
    else:
        # an entity's own blocks may name its own places, as long as places defines them
        errors += [e.replace("routine own", "blocks") for e in validate_routines({"routines": {"own": blocks}}) if ".at must be" not in e]
        named = set(places) if isinstance(places, dict) else set()
        for i, b in enumerate(blocks if isinstance(blocks, list) else [], 1):
            if isinstance(b, dict) and b.get("at") not in PLACES and b.get("at") not in named:
                errors.append(f"blocks[{i}].at {b.get('at')!r} is neither a known place {PLACES} nor one of places")
    if routine and not _ID.match(routine):
        errors.append("routine must be lowercase letters, digits, underscores")
    if places is not None:
        if not isinstance(places, dict) or len(places) > tuning.current("limits.schedule_places"):
            errors.append(f"places must map up to {tuning.current('limits.schedule_places')} names to places")
        else:
            for name, value in places.items():
                ok = (isinstance(value, str) and re.match(r"^bld_-?\d+_-?\d+_\d+$", value)) or (
                    isinstance(value, list) and (
                        (len(value) in (2, 4) and all(isinstance(v, (int, float)) for v in value)) or
                        (1 <= len(value) <= tuning.current("limits.schedule_path_points") and all(isinstance(p, list) and len(p) == 2 and all(isinstance(v, (int, float)) for v in p) for p in value))))
                if not _ID.match(str(name)) or not ok:
                    errors.append(f"place {name!r}: give [x, y], [x, y, w, h], up to 8 points [[x, y], ...], or a building id")
    return errors


def schedule_command(root: Path, entity_id: str, routine: str = "", places: Any = None, blocks: Any = None, clear: bool = False) -> dict:
    """The bridge command that sets (or clears) one entity's schedule. Raises QuestError when it does not validate."""
    if not _ENTITY.match(str(entity_id)):
        raise QuestError(f"invalid entity id {entity_id!r}")
    if clear:
        return {"kind": "gm_schedule", "entity_id": entity_id, "op": "clear"}
    errors = validate_schedule(root, routine, places, blocks)
    if errors:
        raise QuestError("; ".join(errors))
    spec: dict[str, Any] = {"routine": routine or "own", "places": places or {}}
    if blocks is not None:
        spec["blocks"] = blocks
    return {"kind": "gm_schedule", "entity_id": entity_id, "op": "set", "schedule": spec}


def assign_schedule(root: Path, role: str, entity_id: str, routine: str = "", places: Any = None, blocks: Any = None,
                    clear: bool = False) -> dict:
    """GM or Director: give any agent-controllable entity a schedule. Godot publishes gm_schedule.result."""
    if role not in ("gm", "director"):
        raise PermissionError("Only the gm or director role assigns schedules")
    cmd = schedule_command(root, entity_id, routine, places, blocks, clear)
    return {"queued": rt.write_commands(root, [cmd]), "command": cmd}


def save_routines(root: Path, data: dict, role: str) -> dict:
    return _save(routines_path(root), data, role, validate_routines(data))


def live_quests(root: Path, state: str = "") -> dict:
    """The quests Godot reported last (written while an agent runtime runs). state filters by quest state."""
    p = rt.bridge(root) / "quests.json"
    if not p.exists():
        return {"reported": False, "quests": [], "note": "Godot writes quests.json only while content/agent_bridge/outbox exists"}
    data = json.loads(p.read_text(encoding="utf-8"))
    quests = [q for q in data.get("quests", []) if not state or q.get("state") == state]
    return {"reported": True, "quests": quests}


def offer(root: Path, giver: str, kind: str, role: str) -> dict:
    """GM or Director: have a resident prepare a quest offer; the player hears it on talking to them."""
    if role not in ("gm", "director"):
        raise PermissionError("Only the gm or director role offers quests")
    if not _ENTITY.match(giver):
        raise QuestError(f"invalid entity id {giver!r}")
    if kind and kind not in get_templates(root).get("kinds", {}):
        raise QuestError(f"unknown quest kind {kind!r}")
    cmd = {"kind": "gm_quest", "entity_id": giver, "quest_kind": kind}
    return {"queued": rt.write_commands(root, [cmd]), "command": cmd,
            "result": "Godot publishes gm_quest.result with ok and detail; the offer waits for the player to talk to the giver"}


def clock(root: Path, role: str, op: str, day: int | None = None, hour: int | None = None, minute: int = 0,
          minutes_per_second: float | None = None) -> dict:
    """GM: set the game time (op set), the speed (op rate, game minutes per real second), or pause and run."""
    if role != "gm":
        raise PermissionError("Only the gm role changes the clock")
    cmd: dict[str, Any] = {"kind": "gm_clock", "entity_id": "world", "op": op}
    if op == "set":
        if day is None or hour is None or not (1 <= day <= 100000 and 0 <= hour <= 23 and 0 <= minute <= 59):
            raise QuestError("set needs day (from 1), hour 0-23, and minute 0-59")
        cmd.update(day=day, hour=hour, minute=minute)
    elif op == "rate":
        if minutes_per_second is None or not 0 <= minutes_per_second <= tuning.current("limits.clock_rate"):
            raise QuestError(f"rate needs minutes_per_second, 0 to {tuning.current('limits.clock_rate')}")
        cmd["minutes_per_second"] = minutes_per_second
    elif op not in ("pause", "run"):
        raise QuestError("op must be set, rate, pause, or run")
    return {"queued": rt.write_commands(root, [cmd]), "command": cmd}
