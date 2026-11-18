"""Independent Agent Framework (GDD section 6).

An agent is an identity that may inhabit an entity. Profiles, assignments,
memory, and instructions are stored as JSON under ``content/agents/``.
Agents act only through capabilities that the inhabited entity's components
expose, and the control mode decides who may drive. This module records and
validates requests; it never executes them in the engine.
"""
from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import world_lock
import tuning

SCHEMA_VERSION = 1
CONTROL_MODES = ("autonomous", "gm_directed", "player_controlled", "scripted")
RISK_LEVELS = ("low", "medium", "high")
MEMORY_MODES = ("none", "summary", "full")

# Component type -> actions an agent may request through that component.
COMPONENT_CAPABILITIES: dict[str, tuple[str, ...]] = {
    "movement": ("move", "steer", "stop", "routine", "run_macro", "interact", "schedule"),
    "combat": ("attack",),
    "dialogue": ("speak", "offer_quest"),
    "interaction": ("interact",),
    "inventory": ("use_item", "pick_up", "drop_item", "equip", "unequip", "identify", "repair", "move_item", "take", "put"),
    "navigation": ("navigate_to",),
    "perception": ("observe",),
    "sheet": ("attempt", "advance", "cast", "make_spell", "rest", "brew", "coat", "enchant", "infuse", "disenchant", "fuse", "work", "build"),
}

_ID = re.compile(r"^[A-Za-z0-9_.-]{1,64}$")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _safe_id(value: str) -> str:
    value = str(value).strip()
    if not _ID.fullmatch(value) or value in {".", ".."}:
        raise ValueError(f"Invalid ID: {value!r}")
    return value


def _base(root: Path) -> Path:
    return Path(root) / "content" / "agents"


def _read(path: Path) -> dict[str, Any]:
    world_lock.note_read(path)
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict[str, Any]) -> None:
    world_lock.check_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def _profile_path(root: Path, agent_id: str) -> Path:
    return _base(root) / "profiles" / f"{_safe_id(agent_id)}.json"


def _assignment_path(root: Path, entity_id: str) -> Path:
    return _base(root) / "assignments" / f"{_safe_id(entity_id)}.json"


def _state_path(root: Path, agent_id: str) -> Path:
    return _base(root) / "state" / f"{_safe_id(agent_id)}.json"


def _load_state(root: Path, agent_id: str) -> dict[str, Any]:
    path = _state_path(root, agent_id)
    if path.exists():
        return _read(path)
    return {"agent_id": agent_id, "memories": [], "inbox": [], "action_log": []}


def _save_state(root: Path, state: dict[str, Any]) -> None:
    state["memories"] = state["memories"][-tuning.current("agents.max_memories"):]
    state["inbox"] = state["inbox"][-tuning.current("agents.max_inbox"):]
    state["action_log"] = state["action_log"][-tuning.current("agents.max_log"):]
    _write(_state_path(root, state["agent_id"]), state)


def _require_profile(root: Path, agent_id: str) -> dict[str, Any]:
    path = _profile_path(root, agent_id)
    if not path.exists():
        raise FileNotFoundError(f"Agent profile not found: {agent_id}")
    return _read(path)


def _string_list(value: Any, field: str) -> list[str]:
    if not isinstance(value, list) or any(not isinstance(v, str) for v in value):
        raise ValueError(f"{field} must be a list of strings")
    return value


# ---------------------------------------------------------------- profiles

def create_profile(root: Path, agent_id: str, definition: dict[str, Any], overwrite: bool = False) -> dict[str, Any]:
    aid = _safe_id(agent_id)
    path = _profile_path(root, aid)
    existing = _read(path) if path.exists() else None
    if existing and not overwrite:
        raise FileExistsError(f"Agent profile already exists: {aid}")
    data = dict(definition)
    data["agent_id"] = aid
    data["schema_version"] = SCHEMA_VERSION
    data["version"] = (existing["version"] + 1) if existing else 1
    data.setdefault("name", aid.replace("_", " ").title())
    for field in ("personality", "background", "communication_style"):
        data.setdefault(field, "")
        if not isinstance(data[field], str):
            raise ValueError(f"{field} must be a string")
    for field in ("motivations", "goals"):
        data[field] = _string_list(data.get(field, []), field)
    risk = data.setdefault("risk_tolerance", "medium")
    if risk not in RISK_LEVELS:
        raise ValueError(f"risk_tolerance must be one of {RISK_LEVELS}")
    reasoning = data.setdefault("reasoning", {"capability_route": "agent_dialogue"})
    if not isinstance(reasoning, dict) or not isinstance(reasoning.get("capability_route", ""), str):
        raise ValueError("reasoning must be an object with a string capability_route")
    policy = data.setdefault("memory_policy", {"mode": "summary", "max_entries": tuning.current("agents.default_memory_entries")})
    if policy.get("mode") not in MEMORY_MODES:
        raise ValueError(f"memory_policy.mode must be one of {MEMORY_MODES}")
    limit = policy.get("max_entries", tuning.current("agents.default_memory_entries"))
    if not isinstance(limit, int) or isinstance(limit, bool) or not 0 <= limit <= tuning.current("agents.max_memories"):
        raise ValueError(f"memory_policy.max_entries must be an integer from 0 to {tuning.current("agents.max_memories")}")
    data["updated_at"] = _now()
    _write(path, data)
    return {"saved": True, "profile": data}


def get_profile(root: Path, agent_id: str) -> dict[str, Any]:
    return _require_profile(root, agent_id)


def list_profiles(root: Path) -> dict[str, Any]:
    folder = _base(root) / "profiles"
    items = []
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        p = _read(path)
        items.append({"agent_id": p["agent_id"], "name": p.get("name"), "version": p.get("version")})
    return {"count": len(items), "profiles": items}


# ------------------------------------------------------------- capabilities

def resolve_capabilities(root: Path, definition_id: str) -> dict[str, Any]:
    """Derive agent-usable actions from the components of an entity or blueprint definition."""
    did = _safe_id(definition_id)
    content = Path(root) / "content"
    matches = [p for p in content.glob(f"**/{did}.json") if not {"agents", "characters"} & set(p.relative_to(content).parts)]
    for path in matches:
        data = _read(path)
        components = data.get("components")
        if isinstance(components, list):
            types = sorted({c.get("type") for c in components if isinstance(c, dict) and c.get("type")})
            actions = sorted({a for t in types for a in COMPONENT_CAPABILITIES.get(t, ())})
            return {"definition_id": did, "found": True, "component_types": types, "actions": actions}
    return {"definition_id": did, "found": False, "component_types": [], "actions": []}


# -------------------------------------------------------------- assignments

def assign_agent(root: Path, agent_id: str, entity_id: str, control_mode: str = "gm_directed",
                 definition_id: str = "", reason: str = "", extra_component_types: tuple[str, ...] = ()) -> dict[str, Any]:
    _require_profile(root, agent_id)
    if control_mode not in CONTROL_MODES:
        raise ValueError(f"control_mode must be one of {CONTROL_MODES}")
    eid = _safe_id(entity_id)
    current = _assignment_path(root, eid)
    if current.exists() and _read(current)["agent_id"] != agent_id:
        raise ValueError(f"Entity {eid} is already inhabited by {_read(current)['agent_id']}; unassign first")
    for other in (_base(root) / "assignments").glob("*.json") if (_base(root) / "assignments").exists() else []:
        record = _read(other)
        if record["agent_id"] == agent_id and record["entity_id"] != eid:
            raise ValueError(f"Agent {agent_id} already inhabits {record['entity_id']}; unassign first")
    caps = resolve_capabilities(root, definition_id or eid)
    if extra_component_types:
        types = sorted(set(caps["component_types"]) | set(extra_component_types))
        caps = {**caps, "component_types": types,
                "actions": sorted({a for t in types for a in COMPONENT_CAPABILITIES.get(t, ())})}
    record = {
        "schema_version": SCHEMA_VERSION, "agent_id": agent_id, "entity_id": eid,
        "definition_id": definition_id or eid, "control_mode": control_mode,
        "capabilities": caps, "history": (_read(current)["history"] if current.exists() else []),
    }
    record["history"].append({"at": _now(), "event": "assigned", "control_mode": control_mode, "reason": reason})
    _write(current, record)
    return {"assigned": True, "assignment": record}


def find_assignment(root: Path, agent_id: str) -> dict[str, Any] | None:
    folder = _base(root) / "assignments"
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        record = _read(path)
        if record["agent_id"] == agent_id:
            return record
    return None


def set_control_mode(root: Path, agent_id: str, control_mode: str, reason: str = "") -> dict[str, Any]:
    if control_mode not in CONTROL_MODES:
        raise ValueError(f"control_mode must be one of {CONTROL_MODES}")
    record = find_assignment(root, agent_id)
    if record is None:
        raise FileNotFoundError(f"Agent {agent_id} has no assignment")
    record["history"].append({"at": _now(), "event": "mode_changed", "from": record["control_mode"],
                              "control_mode": control_mode, "reason": reason})
    record["control_mode"] = control_mode
    _write(_assignment_path(root, record["entity_id"]), record)
    return {"updated": True, "assignment": record}


def unassign_agent(root: Path, agent_id: str, reason: str = "") -> dict[str, Any]:
    record = find_assignment(root, agent_id)
    if record is None:
        raise FileNotFoundError(f"Agent {agent_id} has no assignment")
    _assignment_path(root, record["entity_id"]).unlink()
    return {"unassigned": True, "agent_id": agent_id, "entity_id": record["entity_id"], "reason": reason}


# ------------------------------------------------------------------ actions

def request_action(root: Path, agent_id: str, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate an agent action against its inhabited entity. Records the decision; never executes."""
    _require_profile(root, agent_id)
    state = _load_state(root, agent_id)
    record = find_assignment(root, agent_id)
    status, reason = "rejected", ""
    if record is None:
        reason = "agent_not_inhabiting_entity"
    elif action not in record["capabilities"]["actions"]:
        reason = "action_not_exposed_by_entity_components"
    elif record["control_mode"] == "player_controlled":
        reason = "player_controls_entity"
    elif record["control_mode"] == "scripted":
        reason = "script_controls_entity"
    elif record["control_mode"] == "gm_directed":
        status, reason = "pending_gm_approval", "gm_directed_mode"
    else:
        status, reason = "accepted", "autonomous_mode"
    entry = {"request_id": uuid.uuid4().hex[:12], "at": _now(), "action": action,
             "params": params or {}, "status": status, "reason": reason,
             "entity_id": record["entity_id"] if record else None}
    state["action_log"].append(entry)
    _save_state(root, state)
    return entry


def resolve_pending_action(root: Path, agent_id: str, request_id: str, approve: bool, note: str = "") -> dict[str, Any]:
    state = _load_state(root, agent_id)
    for entry in state["action_log"]:
        if entry["request_id"] == request_id:
            if entry["status"] != "pending_gm_approval":
                raise ValueError(f"Request {request_id} is {entry['status']}, not pending")
            entry["status"] = "accepted" if approve else "rejected"
            entry["reason"] = "gm_approved" if approve else "gm_rejected"
            entry["gm_note"] = note
            _save_state(root, state)
            return entry
    raise FileNotFoundError(f"Request not found: {request_id}")


def get_action_log(root: Path, agent_id: str, status: str = "", limit: int = 20) -> dict[str, Any]:
    _require_profile(root, agent_id)
    entries = _load_state(root, agent_id)["action_log"]
    if status:
        entries = [e for e in entries if e["status"] == status]
    return {"agent_id": agent_id, "entries": entries[-max(1, min(limit, tuning.current("agents.max_log"))):]}


# ------------------------------------------------------------------- memory

def add_memory(root: Path, agent_id: str, text: str, kind: str = "observation", importance: int = 1) -> dict[str, Any]:
    profile = _require_profile(root, agent_id)
    policy = profile["memory_policy"]
    if policy["mode"] == "none":
        raise PermissionError("Memory policy is 'none'; this agent keeps no memories")
    if not str(text).strip():
        raise ValueError("Memory text must not be empty")
    if not isinstance(importance, int) or isinstance(importance, bool) or not 1 <= importance <= 5:
        raise ValueError("importance must be an integer from 1 to 5")
    state = _load_state(root, agent_id)
    state["memories"].append({"memory_id": uuid.uuid4().hex[:12], "at": _now(), "kind": kind,
                              "importance": importance, "text": str(text)[:tuning.current("agents.memory_chars")]})
    limit = policy["max_entries"]
    if len(state["memories"]) > limit:
        # Evict lowest importance first, oldest first within a tier.
        order = sorted(range(len(state["memories"])), key=lambda i: (state["memories"][i]["importance"], i))
        drop = set(order[:len(state["memories"]) - limit])
        state["memories"] = [m for i, m in enumerate(state["memories"]) if i not in drop]
    _save_state(root, state)
    return {"stored": True, "count": len(state["memories"]), "limit": limit}


def get_memories(root: Path, agent_id: str, limit: int = 20) -> dict[str, Any]:
    _require_profile(root, agent_id)
    memories = _load_state(root, agent_id)["memories"]
    return {"agent_id": agent_id, "count": len(memories), "memories": memories[-max(1, min(limit, tuning.current("agents.max_memories"))):]}


def clear_memories(root: Path, agent_id: str) -> dict[str, Any]:
    _require_profile(root, agent_id)
    state = _load_state(root, agent_id)
    removed = len(state["memories"])
    state["memories"] = []
    _save_state(root, state)
    return {"cleared": removed}


# -------------------------------------------------- World Director instructions

def receive_director_instruction(root: Path, agent_id: str, instruction: str, director_profile_id: str) -> dict[str, Any]:
    """Queue an advisory Director instruction. Requires the profile's issue_agent_instruction permission.

    Instructions never rewrite identity, goals, or memory. The agent may decline them.
    """
    _require_profile(root, agent_id)
    director_path = Path(root) / "content" / "director_profiles" / f"{_safe_id(director_profile_id)}.json"
    if not director_path.exists():
        raise FileNotFoundError(f"Director profile not found: {director_profile_id}")
    if not _read(director_path).get("permissions", {}).get("issue_agent_instruction", False):
        raise PermissionError(f"Director profile {director_profile_id} lacks issue_agent_instruction permission")
    if not str(instruction).strip():
        raise ValueError("Instruction must not be empty")
    record = find_assignment(root, agent_id)
    status = "pending_gm_approval" if record and record["control_mode"] == "gm_directed" else "delivered"
    state = _load_state(root, agent_id)
    item = {"instruction_id": uuid.uuid4().hex[:12], "at": _now(), "source": f"director:{director_profile_id}",
            "instruction": str(instruction)[:tuning.current("agents.memory_chars")], "status": status, "advisory": True}
    state["inbox"].append(item)
    _save_state(root, state)
    return item


def get_inbox(root: Path, agent_id: str) -> dict[str, Any]:
    _require_profile(root, agent_id)
    return {"agent_id": agent_id, "inbox": _load_state(root, agent_id)["inbox"]}
