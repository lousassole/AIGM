"""Casting: the GM spawns NPC avatars and fits agents into roles.

Every NPC an agent plays has a character sheet: it is how the agent knows who it plays. A role names a
`template_id`; casting from a role generates the character's sheet from that template (seeded by the agent
and entity), creates its living sheet, and gives the avatar its sheet, effects, and look. An avatar that
already exists receives them through the gm_sheet command. NPCs nobody casts are background NPCs.

A role (content/roles/<role_id>.json) is an authored template: persona, temperament, voice,
reflex lines, a default blueprint, and a default control mode. Casting creates the agent from the
role (or reuses an existing agent), assigns it to an avatar entity, and can ask Godot to spawn that
avatar from its blueprint. Uncasting releases the avatar to its component AI and can despawn it.
"""
from __future__ import annotations

import json
import re
import zlib
from pathlib import Path
from typing import Any

import agent_framework as af
import agent_runtime as rt
import characters as chars
import quests

PERSONA_KEYS = ("name", "personality", "background", "motivations", "goals", "communication_style", "risk_tolerance",
                "temperament", "voice", "reflex_lines", "memory_policy", "reasoning")


class CastingError(ValueError):
    pass


def roles_dir(root: Path) -> Path:
    return Path(root) / "content" / "roles"


def list_roles(root: Path) -> list[dict]:
    d = roles_dir(root)
    out = []
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        r = json.loads(p.read_text(encoding="utf-8"))
        out.append({"role_id": r.get("role_id", p.stem), "name": r.get("name"), "blueprint_id": r.get("blueprint_id")})
    return out


def load_role(root: Path, role_id: str) -> dict:
    p = roles_dir(root) / f"{af._safe_id(role_id)}.json"
    if not p.exists():
        raise CastingError(f"Unknown role: {role_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def _blueprint(root: Path, blueprint_id: str) -> dict:
    p = Path(root) / "content" / "blueprints" / f"{af._safe_id(blueprint_id)}.json"
    if not p.exists():
        raise CastingError(f"Unknown blueprint: {blueprint_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def cast(root: Path, role_id: str, entity_id: str, blueprint_id: str | None = None, agent_id: str | None = None,
         name: str | None = None, position: list[float] | None = None, control_mode: str | None = None,
         spawn: bool = False, schedule: dict | None = None) -> dict[str, Any]:
    """Fit an agent into a role and an avatar. spawn=True also creates the avatar in Godot at position.
    schedule {routine, places?, blocks?} gives the avatar a daily routine (see quests.schedule_command); without
    one, the template's `schedule` applies."""
    role = load_role(root, role_id)
    eid = af._safe_id(entity_id)
    if not role.get("template_id"):
        raise CastingError(f"role {role_id} needs a template_id: an agent-played NPC needs a character sheet")
    try:
        template = chars.get_template(root, str(role["template_id"]))
    except chars.CharacterError as exc:
        raise CastingError(str(exc)) from exc
    scheduled = _schedule(root, eid, schedule or template.get("schedule"))
    bp_id = blueprint_id or role.get("blueprint_id")
    if not bp_id:
        raise CastingError("No blueprint: pass blueprint_id or set one in the role")
    bp = _blueprint(root, bp_id)
    scene = bp.get("metadata", {}).get("runtime_scene")
    if spawn:
        if not isinstance(scene, str) or not scene.startswith("res://"):
            raise CastingError(f"Blueprint {bp_id} has no metadata.runtime_scene to spawn")
        if not (isinstance(position, (list, tuple)) and len(position) == 2 and all(isinstance(v, (int, float)) for v in position)):
            raise CastingError("spawn needs position [x, y]")
    aid = af._safe_id(agent_id or re.sub(r"[^A-Za-z0-9_.-]", "_", f"{role_id}_{eid}")[:64])
    profile_path = af._profile_path(root, aid)
    created = False
    if not profile_path.exists():
        definition = {k: role[k] for k in PERSONA_KEYS if k in role}
        definition["role_id"] = role.get("role_id", role_id)
        if name:
            definition["name"] = str(name)[:60]
        af.create_profile(root, aid, definition)
        created = True
    existing = rt.assignment_for_entity(root, eid)
    if existing and existing["agent_id"] != aid:
        raise CastingError(f"{eid} is already played by {existing['agent_id']}; uncast it first")
    sheet = chars.load_living(root, aid)
    sheet_created = sheet is None
    if sheet is None:  # the character this agent plays: generated once, then its own
        npc = {"npc_id": aid, **chars.generate_npc(root, template, zlib.crc32(f"{aid}|{eid}".encode()) & 0x7FFFFFFF)}
        given = str(name or role.get("name") or "")[:60]
        if given:
            npc["name"] = given
            npc.setdefault("persona", {})["name"] = given
        sheet = chars.create_living(root, aid, npc)
    components = chars.runtime_components(root, sheet)
    assignment = af.assign_agent(root, aid, eid, control_mode or role.get("control_mode", "autonomous"), bp_id,
                                 f"cast as {role_id}", ("sheet", "effects"))["assignment"]
    commands: list[dict] = []
    if spawn:
        commands.append({"kind": "gm_spawn", "entity_id": eid, "blueprint_id": bp_id, "scene": scene, "name": sheet["name"],
                         "position": [float(position[0]), float(position[1])], "role_id": role_id, "components": components})
    else:
        commands.append({"kind": "gm_sheet", "entity_id": eid, "components": components, "name": sheet["name"]})
    commands.append({"kind": "refresh_assignments", "entity_id": eid})
    if scheduled:
        commands.append(scheduled)
    return {"agent_id": aid, "entity_id": eid, "profile_created": created, "sheet_created": sheet_created, "name": sheet["name"],
            "control_mode": assignment["control_mode"], "capabilities": assignment["capabilities"]["actions"],
            "queued": rt.write_commands(root, commands)}


def cast_npc(root: Path, npc_id: str, entity_id: str, campaign: str | None = None, agent_id: str | None = None,
             position: list[float] | None = None, control_mode: str = "autonomous", spawn: bool = False,
             schedule: dict | None = None) -> dict[str, Any]:
    """Cast a character from the pool. The NPC must be approved for the campaign (or globally). The agent gets the
    character's persona and a living sheet; a spawned avatar takes its stats, sheet, and effects from the sheet.
    schedule {routine, places?, blocks?} gives the avatar a daily routine; without one, the character's template's
    `schedule` applies."""
    npc = chars.get_npc(root, npc_id)
    if schedule is None and npc.get("template_id"):
        try:
            schedule = chars.get_template(root, str(npc["template_id"])).get("schedule")
        except (chars.CharacterError, OSError, ValueError):
            schedule = None  # the template is gone; the character keeps no default routine
    scheduled = _schedule(root, af._safe_id(entity_id), schedule)
    camp = chars.campaign_id(root, campaign)
    if not chars.approved_for(npc, camp):
        raise CastingError(f"{npc_id} is not in the {camp} pool; the GM approves characters first")
    eid = af._safe_id(entity_id)
    bp_id = npc.get("blueprint_id") or ""
    bp = _blueprint(root, bp_id) if bp_id else {}
    scene = bp.get("metadata", {}).get("runtime_scene")
    if spawn and (not isinstance(scene, str) or not (isinstance(position, (list, tuple)) and len(position) == 2)):
        raise CastingError("spawn needs a blueprint with metadata.runtime_scene and position [x, y]")
    aid = af._safe_id(agent_id or npc_id)
    created = False
    if not af._profile_path(root, aid).exists():
        definition = {k: v for k, v in npc["persona"].items() if k in PERSONA_KEYS}
        definition["npc_id"] = npc_id
        af.create_profile(root, aid, definition)
        created = True
    sheet = chars.load_living(root, aid) or chars.create_living(root, aid, npc)
    existing = rt.assignment_for_entity(root, eid)
    if existing and existing["agent_id"] != aid:
        raise CastingError(f"{eid} is already played by {existing['agent_id']}; uncast it first")
    assignment = af.assign_agent(root, aid, eid, control_mode, bp_id, f"cast from pool as {npc_id}", ("sheet", "effects"))["assignment"]
    commands: list[dict] = []
    if spawn:
        commands.append({"kind": "gm_spawn", "entity_id": eid, "blueprint_id": bp_id, "scene": scene, "name": npc["name"],
                         "position": [float(position[0]), float(position[1])], "role_id": npc.get("template_id", ""),
                         "components": chars.runtime_components(root, sheet)})
    else:  # an avatar already in the world (a resident, an encounter) takes on the character
        commands.append({"kind": "gm_sheet", "entity_id": eid, "components": chars.runtime_components(root, sheet), "name": npc["name"]})
    commands.append({"kind": "refresh_assignments", "entity_id": eid})
    if scheduled:
        commands.append(scheduled)
    return {"agent_id": aid, "entity_id": eid, "npc_id": npc_id, "name": npc["name"], "profile_created": created,
            "capabilities": assignment["capabilities"]["actions"], "queued": rt.write_commands(root, commands)}


def _schedule(root: Path, eid: str, schedule: dict | None) -> dict | None:
    """The schedule command for a cast, checked before anything is written."""
    if not schedule:
        return None
    if not isinstance(schedule, dict) or set(schedule) - {"routine", "places", "blocks"}:
        raise CastingError("schedule must be {routine, places?, blocks?}")
    try:
        return quests.schedule_command(root, eid, str(schedule.get("routine", "")), schedule.get("places"), schedule.get("blocks"))
    except quests.QuestError as exc:
        raise CastingError(f"schedule: {exc}") from exc


def uncast(root: Path, entity_id: str, despawn: bool = False) -> dict[str, Any]:
    eid = af._safe_id(entity_id)
    existing = rt.assignment_for_entity(root, eid)
    if existing:
        af.unassign_agent(root, existing["agent_id"], "uncast")
    commands = ([{"kind": "gm_despawn", "entity_id": eid}] if despawn else []) + [{"kind": "refresh_assignments", "entity_id": eid}]
    return {"entity_id": eid, "agent_id": existing["agent_id"] if existing else None, "despawn": despawn,
            "queued": rt.write_commands(root, commands)}
