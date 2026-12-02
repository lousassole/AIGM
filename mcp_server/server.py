from __future__ import annotations

import json
import re
import os
import shutil
import socket
import uuid
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

import community_content as community
import curated_collections as curated
import content_discovery as discovery
import game_genesis as genesis
import creative_services as creative
import model_registry as models
import skill_manager as skills
import comfyui_client as comfyui
import agent_framework as agents
import ui_assets
import ui_blueprints as ui
import input_actions as input_defs
import lore_api as lore
import lore_text as lore_txt
import director_memory as dmem
import embeddings
import role_tokens
import director_brain
import retcon
import agent_runtime
import casting
import feedback
import macros
import appearance
import characters
import dice
import worldgen
import quests
import rules_modules
import tuning
import ticking_system
import items as item_rules
import inventory as inventory_rules
import memory_eval
import magic
import combat
import crafting
import actions as action_rules

ROOT = Path(os.environ.get(
    "GODOT_GAME_MASTER_PROJECT",
    Path(__file__).resolve().parents[1] / "godot_project"
)).expanduser().resolve()
tuning.set_root(ROOT)  # the server's own limits follow the project's campaign tuning

TEMPLATES = ROOT / "templates"
CONTENT = ROOT / "content"
ASSETS = ROOT / "assets"
RESOURCES = ROOT / "generated_resources"

mcp = FastMCP("godot-game-master")

# World Initialization Hook
from .world_bootstrap import bootstrap_world
from .world_state import get_world

@mcp.tool()
def initialize_world(world_id: str = "default") -> dict[str, Any]:
    \"\"\"Explicitly synchronize lore sites into the physical world state.\"\"\"
    success = bootstrap_world(ROOT, world_id)
    return {"success": success, "world_id": world_id}

def _safe_segment(value: str) -> str:
    value = str(value).strip()
    if not value or value in {".", ".."} or any(c in value for c in ("/", "\\", "\\0")):
        raise ValueError(f"Invalid path segment: {value!r}")
    return value

def _read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)

def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\\n", encoding="utf-8")
    temp.replace(path)

def _template_path(template_id: str) -> Path:
    tid = _safe_segment(template_id)
    matches = list(TEMPLATES.glob(f"**/{tid}.json"))
    if not matches:
        raise FileNotFoundError(f"Template not found: {tid}")
    if len(matches) > 1:
        raise ValueError(f"Template ID is ambiguous: {tid}")
    return matches[0]

def _load_template(template_id: str, seen: set[str] | None = None) -> dict[str, Any]:
    seen = seen or set()
    if template_id in seen:
        raise ValueError(f"Template inheritance cycle detected at {template_id}")
    seen.add(template_id)
    path = _template_path(template_id)
    child = _read_json(path)
    parent_id = child.get("extends")
    if not parent_id:
        return child
    parent = _load_template(parent_id, seen)
    merged = dict(parent)
    merged_fields = dict(parent.get("fields", {}))
    merged_fields.update(child.get("fields", {}))
    merged.update(child)
    merged["fields"] = merged_fields
    merged["template_id"] = child.get("template_id", template_id)
    return merged

def _type_ok(value: Any, field_type: str) -> bool:
    if field_type in ("any", "asset"):
        return True
    if field_type == "string":
        return isinstance(value, str)
    if field_type == "number":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if field_type == "integer":
        return isinstance(value, int) and not isinstance(value, bool)
    if field_type == "boolean":
        return isinstance(value, bool)
    if field_type == "object":
        return isinstance(value, dict)
    if field_type == "array":
        return isinstance(value, list)
    if field_type == "enum":
        return value in []
    return True

def _validate(template: dict[str, Any], data: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    fields = template.get("fields", {})
    if not template.get("allow_extra_fields", True):
        extras = sorted(set(data) - set(fields))
        if extras:
            errors.append(f"Unknown fields: {', '.join(extras)}")
    for name, spec in fields.items():
        if spec.get("required") and name not in data:
            errors.append(f"Missing required field: {name}")
            continue
        if name not in data:
            continue
        value = data[name]
        kind = spec.get("type", "any")
        if kind == "enum":
            if value not in spec.get("options", []):
                errors.append(f"{name}: expected one of {spec.get('options', [])}")
        elif not _type_ok(value, kind):
            errors.append(f"{name}: expected {kind}, got {type(value).__name__}")
        elif kind == "array" and "items" in spec:
            item_type = spec["items"]
            for i, item in enumerate(value):
                if not _type_ok(item, item_type):
                    errors.append(f"{name}[{i}]: expected {item_type}")
    return errors

def _category(template: dict[str, Any]) -> str:
    return _safe_segment(template.get("category", "custom"))

def _entity_path(category: str, entity_id: str) -> Path:
    return CONTENT / _safe_segment(category) / f"{_safe_segment(entity_id)}.json"

def _bridge_request(command: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    request = {"command": command, "payload": payload or {}}
    raw = (json.dumps(request, ensure_ascii=False) + "\\n").encode("utf-8")
    with socket.create_connection(("127.0.0.1", 8765), timeout=3.0) as sock:
        sock.settimeout(5.0)
        sock.sendall(raw)
        chunks = bytearray()
        while b"\\n" not in chunks:
            part = sock.recv(65536)
            if not part:
                break
            chunks.extend(part)
    if not chunks:
        raise ConnectionError("Godot bridge returned no response. Is the editor open with the plugin enabled?")
    response = json.loads(bytes(chunks).split(b"\\n", 1)[0].decode("utf-8"))
    if not response.get("ok", False):
        raise RuntimeError(response.get("error", "Godot bridge operation failed"))
    return response.get("result", {})

@mcp.tool()
def list_templates() -> list[dict[str, Any]]:
    \"\"\"List all available templates and their categories.\"\"\"
    result = []
    if not TEMPLATES.exists():
        return result
    for path in sorted(TEMPLATES.glob(\"**/*.json\")):
        try:
            data = _read_json(path)
            result.append({
                \"template_id\": data.get(\"template_id\", path.stem),
                \"category\": data.get(\"category\", path.parent.name),
                \"extends\": data.get(\"extends\"),
                \"description\": data.get(\"description\", \"\")
            })
        except Exception as exc:
            result.append({\"template_id\": path.stem, \"error\": str(exc)})
    return result

@mcp.tool()
def get_template(template_id: str) -> dict[str, Any]:
    \"\"\"Get a template with inherited fields fully merged.\"\"\"
    return _load_template(template_id)

@mcp.tool()
def create_template(template_id: str, category: str, definition: dict[str, Any]) -> dict[str, Any]:
    \"\"\"Create a reusable JSON template. The definition should contain fields and may extend another template.\"\"\"
    tid = _safe_segment(template_id)
    cat = _safe_segment(category)
    definition = dict(definition)
    definition[\"template_id\"] = tid
    definition[\"category\"] = cat
    definition.setdefault(\"version\", 1)
    definition.setdefault(\"fields\", {})
    definition.setdefault(\"allow_extra_fields\", True)
    if definition.get(\"extends\"):
        _load_template(str(definition[\"extends\"]))
    path = TEMPLATES / cat / f\"{tid}.json\"
    if path.exists():
        raise FileExistsError(f\"Template already exists: {tid}\")
    _write_json(path, definition)
    return {\"created\": True, \"template_id\": tid, \"path\": str(path.relative_to(ROOT))}

@mcp.tool()
def create_entity(template_id: str, data: dict[str, Any], entity_id: str = \"\") -> dict[str, Any]:
    \"\"\"Create and validate an entity from a template; saves canonical JSON content.\"\"\"
    template = _load_template(template_id)
    entity = dict(data)
    for name, spec in template.get(\"fields\", {}).items():
        if name not in entity and \"default\" in spec:
            entity[name] = spec[\"default\"]
    errors = _validate(template, entity)
    if errors:
        return {\"created\": False, \"validation_errors\": errors}
    eid = _safe_segment(entity_id or f\"{template_id}_{uuid.uuid4().hex[:10]}\")
    entity.update({
        \"id\": eid,
        \"template_id\": template_id,
        \"template_version\": template.get(\"version\", 1),
        \"category\": _category(template),
        \"schema_version\": 1
    })
    entity.setdefault(\"name\", eid)
    entity.setdefault(\"tags\", [])
    entity.setdefault(\"assets\", {})
    path = _entity_path(entity[\"category\"], eid)
    if path.exists():
        raise FileExistsError(f\"Entity already exists: {eid}\")
    _write_json(path, entity)
    return {\"created\": True, \"entity\": entity, \"path\": str(path.relative_to(ROOT))}

@mcp.tool()
def get_entity(entity_id: str, category: str = \"\") -> dict[str, Any]:
    \"\"\"Retrieve an entity by ID, optionally narrowing by category.\"\"\"
    eid = _safe_segment(entity_id)
    if category:
        path = _entity_path(category, eid)
        if not path.exists():
            raise FileNotFoundError(eid)
        return _read_json(path)
    matches = list(CONTENT.glob(f\"**/{eid}.json\"))
    if not matches:
        raise FileNotFoundError(eid)
    if len(matches) > 1:
        raise ValueError(f\"Entity ID is ambiguous: {eid}; provide category\")
    return _read_json(matches[0])

@mcp.tool()
def update_entity(entity_id: str, updates: dict[str, Any], category: str = \"\") -> dict[str, Any]:
    \"\"\"Update an entity's fields and save it. ID, template_id and category cannot be changed here.\"\"\"
    current = get_entity(entity_id, category)
    for protected in (\"id\", \"template_id\", \"category\"):
        updates.pop(protected, None)
    current.update(updates)
    template = _load_template(current[\"template_id\"])
    errors = _validate(template, current)
    if errors:
        return {\"updated\": False, \"validation_errors\": errors}
    path = _entity_path(current[\"category\"], current[\"id\"])
    _write_json(path, current)
    return {\"updated\": True, \"entity\": current}

@mcp.tool()
def search_entities(query: str = \"\", category: str = \"\", tag: str = \"\") -> list[dict[str, Any]]:
    \"\"\"Search saved entities by name, description, category, or tag.\"\"\"
    q = query.casefold()
    result = []
    if not CONTENT.exists():
        return result
    for path in CONTENT.glob(\"**/*.json\"):
        entity = _read_json(path)
        if category and entity.get(\"category\") != category:
            continue
        if tag and tag not in entity.get(\"tags\", []):
            continue
        haystack = \" \".join(str(entity.get(k, \"\")) for k in (\"id\", \"name\", \"description\", \"template_id\")).casefold()
        if q and q not in haystack:
            continue
        result.append(entity)
    return result

@mcp.tool()
def import_asset(source_path: str, category: str, filename: str = \"\") -> dict[str, Any]:
    \"\"\"Copy a local image/model/audio file into the Godot project's assets directory.\"\"\"
    source = Path(source_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source_path)
    cat = _safe_segment(category)
    name = _safe_segment(filename) if filename else source.name
    destination_dir = ASSETS / cat
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / name
    if destination.exists():
        raise FileExistsError(f\"Asset already exists: {destination}\")
    shutil.copy2(source, destination)
    return {
        \"imported\": True,
        \"source\": str(source),
        \"project_path\": \"res://\" + destination.relative_to(ROOT).as_posix()
    }

@mcp.tool()
def assign_asset(entity_id: str, slot: str, resource_path: str, category: str = \"\") -> dict[str, Any]:
    \"\"\"Assign a res:// asset path to an entity slot such as portrait, sprite, model, or icon.\"\"\"
    if not resource_path.startswith(\"res://\"):
        raise ValueError(\"resource_path must start with res://\")
    entity = get_entity(entity_id, category)
    entity.setdefault(\"assets\", {})[_safe_segment(slot)] = resource_path
    path = _entity_path(entity[\"category\"], entity[\"id\"])
    _write_json(path, entity)
    return {\"assigned\": True, \"entity\": entity}

@mcp.tool()
def validate_entity(entity_id: str, category: str = \"\") -> dict[str, Any]:
    \"\"\"Validate an existing entity against its current template.\"\"\"
    entity = get_entity(entity_id, category)
    template = _load_template(entity[\"template_id\"])
    errors = _validate(template, entity)
    return {\"valid\": not errors, \"errors\": errors, \"entity_id\": entity_id}

@mcp.tool()
def sync_entity_resource(entity_id: str, category: str = \"\") -> dict[str, Any]:
    \"\"\"Ask the running Godot editor to create/update a generic .tres resource from the entity JSON.\"\"\"
    entity = get_entity(entity_id, category)
    return _bridge_request(\"sync_entity_resource\", {\"entity\": entity})

@mcp.tool()
def create_entity_scene(entity_id: str, scene_name: str = \"\", category: str = \"\", dimension: str = \"2d\") -> dict[str, Any]:
    \"\"\"Create a standalone Godot scene for a saved entity (2d, 3d, or generic node).\"\"\"
    if dimension not in (\"2d\", \"3d\", \"node\"):
        raise ValueError(\"dimension must be one of: 2d, 3d, node\")
    entity = get_entity(entity_id, category)
    return _bridge_request(\"create_entity_scene\", {
        \"entity\": entity, \"scene_name\": scene_name or entity.get(\"name\", entity_id),
        \"dimension\": dimension
    })

@mcp.tool()
def create_world_scene(scene_name: str, dimension: str = \"2d\", entity_ids: list[str] | None = None,
                       category: str = \"\", positions: dict[str, dict[str, float]] | None = None) -> dict[str, Any]:
    \"\"\"Create a Godot scene containing multiple saved entities. positions maps IDs to x/y or x/y/z coordinates.\"\"\"
    if dimension not in (\"2d\", \"3d\", \"node\"):
        raise ValueError(\"dimension must be one of: 2d, 3d, node\")
    entities = [get_entity(eid, category) for eid in (entity_ids or [])]
    return _bridge_request(\"create_world_scene\", {
        \"scene_name\": scene_name, \"dimension\": dimension,
        \"entities\": entities, \"positions\": positions or {}
    })

@mcp.tool()
def place_entity_in_scene(scene_path: str, entity_id: str, category: str = \"\",
                          position: dict[str, float] | None = None) -> dict[str, Any]:
    \"\"\"Place a saved entity into an existing .tscn scene, preserving its current contents.\"\"\"
    if not scene_path.startswith(\"res://\") or not scene_path.endswith(\".tscn\"):
        raise ValueError(\"scene_path must be a res:// path ending in .tscn\")
    entity = get_entity(entity_id, category)
    return _bridge_request(\"place_entity_in_scene\", {
        \"scene_path\": scene_path, \"entity\": entity, \"position\": position or {}
    })

TILESETS = CONTENT / \"tilesets\"
BLUEPRINTS = CONTENT / \"blueprints\"
REGISTRY_ROOT = CONTENT / \"registry\" / \"resources\"

def _resource_record_path(resource_type: str, resource_id: str) -> Path:
    return REGISTRY_ROOT / _safe_segment(resource_type.lower()) / f\"{_safe_segment(resource_id)}.json\"

def _find_resource_records(resource_id: str) -> list[dict[str, Any]]:
    rid = _safe_segment(resource_id)
    matches = []
    if REGISTRY_ROOT.exists():
        for path in REGISTRY_ROOT.glob(\"**/*.json\"):
            if path.stem == rid:
                record = _read_json(path)
                record[\"_registry_path\"] = str(path.relative_to(ROOT))
                matches.append(record)
    return matches

@mcp.tool()
def register_resource(resource_id: str, resource_type: str, source_kind: str,
                      path: str = \"\", metadata: dict[str, Any] | None = None,
                      tags: list[str] | None = None, description: str = \"\") -> dict[str, Any]:
    \"\"\"Register any reusable project resource under a stable ID and typed identity.

    source_kind may be json, godot_resource, scene, asset, collection, or custom.
    The registry is intentionally extensible: resource_type is not a closed enum.
    \"\"\"
    rid = _safe_segment(resource_id)
    rtype = _safe_segment(resource_type.lower())
    kind = _safe_segment(source_kind.lower())
    allowed_kinds = {\"json\", \"godot_resource\", \"scene\", \"asset\", \"collection\", \"custom\"}
    if kind not in allowed_kinds:
        raise ValueError(f\"source_kind must be one of {sorted(allowed_kinds)}\")
    if path and not (path.startswith(\"res://\") or path.startswith(\"user://\")):
        raise ValueError(\"Resource path must use res:// or user://\")
    existing = _find_resource_records(rid)
    if existing:
        raise FileExistsError(f\"Resource ID already registered: {rid}; IDs are globally unique\")
    record = {
        \"resource_id\": rid, \"resource_type\": rtype, \"source_kind\": kind,
        \"path\": path, \"version\": 1, \"description\": description,
        \"metadata\": metadata or {}, \"tags\": sorted(set(tags or [])),
        \"references\": [], \"schema_version\": 1
    }
    target = _resource_record_path(rtype, rid)
    _write_json(target, record)
    return {\"registered\": True, \"resource\": record, \"registry_path\": str(target.relative_to(ROOT))}

@mcp.tool()
def get_resource(resource_id: str, resource_type: str = \"\") -> dict[str, Any]:
    \"\"\"Resolve a resource by stable ID, optionally requiring a matching resource type.\"\"\"
    matches = _find_resource_records(resource_id)
    if resource_type:
        matches = [r for r in matches if r.get(\"resource_type\") == resource_type.lower()]
    if not matches:
        raise FileNotFoundError(f\"Resource not registered: {resource_id}\")
    if len(matches) > 1:
        raise ValueError(f\"Resource ID is ambiguous: {resource_id}; provide resource_type\")
    record = matches[0]
    record.pop(\"_registry_path\", None)
    return record

@mcp.tool()
def list_resources(resource_type: str = \"\", tag: str = \"\", query: str = \"\") -> list[dict[str, Any]]:
    \"\"\"List registered resources, optionally filtering by type, tag, or text query.\"\"\"
    results = []
    if not REGISTRY_ROOT.exists():
        return results
    q = query.casefold()
    for file in sorted(REGISTRY_ROOT.glob(\"**/*.json\")):
        record = _read_json(file)
        if resource_type and record.get(\"resource_type\") != resource_type.lower():
            continue
        if tag and tag not in record.get(\"tags\", []):
            continue
        haystack = \" \".join([record.get(\"resource_id\", \"\"), record.get(\"resource_type\", \"\"),
                              record.get(\"description\", \"\"), \" \".join(record.get(\"tags\", []))]).casefold()
        if q and q not in haystack:
            continue
        results.append(record)
    return results

@mcp.tool()
def update_resource(resource_id: str, updates: dict[str, Any], resource_type: str = \"\") -> dict[str, Any]:
    \"\"\"Update resource metadata transactionally; identity and source kind are immutable.\"\"\"
    record = get_resource(resource_id, resource_type)
    for key in (\"resource_id\", \"resource_type\", \"source_kind\", \"schema_version\"):
        updates.pop(key, None)
    candidate = dict(record)
