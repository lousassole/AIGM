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
    if not value or value in {".", ".."} or any(c in value for c in ("/", "\\", "\0")):
        raise ValueError(f"Invalid path segment: {value!r}")
    return value


def _read_json(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8") as f:
        return json.load(f)


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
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
    raw = (json.dumps(request, ensure_ascii=False) + "\n").encode("utf-8")
    with socket.create_connection(("127.0.0.1", 8765), timeout=3.0) as sock:
        sock.settimeout(5.0)
        sock.sendall(raw)
        chunks = bytearray()
        while b"\n" not in chunks:
            part = sock.recv(65536)
            if not part:
                break
            chunks.extend(part)
    if not chunks:
        raise ConnectionError("Godot bridge returned no response. Is the editor open with the plugin enabled?")
    response = json.loads(bytes(chunks).split(b"\n", 1)[0].decode("utf-8"))
    if not response.get("ok", False):
        raise RuntimeError(response.get("error", "Godot bridge operation failed"))
    return response.get("result", {})


@mcp.tool()
def list_templates() -> list[dict[str, Any]]:
    """List all available templates and their categories."""
    result = []
    if not TEMPLATES.exists():
        return result
    for path in sorted(TEMPLATES.glob("**/*.json")):
        try:
            data = _read_json(path)
            result.append({
                "template_id": data.get("template_id", path.stem),
                "category": data.get("category", path.parent.name),
                "extends": data.get("extends"),
                "description": data.get("description", "")
            })
        except Exception as exc:
            result.append({"template_id": path.stem, "error": str(exc)})
    return result


@mcp.tool()
def get_template(template_id: str) -> dict[str, Any]:
    """Get a template with inherited fields fully merged."""
    return _load_template(template_id)


@mcp.tool()
def create_template(template_id: str, category: str, definition: dict[str, Any]) -> dict[str, Any]:
    """Create a reusable JSON template. The definition should contain fields and may extend another template."""
    tid = _safe_segment(template_id)
    cat = _safe_segment(category)
    definition = dict(definition)
    definition["template_id"] = tid
    definition["category"] = cat
    definition.setdefault("version", 1)
    definition.setdefault("fields", {})
    definition.setdefault("allow_extra_fields", True)
    if definition.get("extends"):
        _load_template(str(definition["extends"]))
    path = TEMPLATES / cat / f"{tid}.json"
    if path.exists():
        raise FileExistsError(f"Template already exists: {tid}")
    _write_json(path, definition)
    return {"created": True, "template_id": tid, "path": str(path.relative_to(ROOT))}


@mcp.tool()
def create_entity(template_id: str, data: dict[str, Any], entity_id: str = "") -> dict[str, Any]:
    """Create and validate an entity from a template; saves canonical JSON content."""
    template = _load_template(template_id)
    entity = dict(data)
    for name, spec in template.get("fields", {}).items():
        if name not in entity and "default" in spec:
            entity[name] = spec["default"]
    errors = _validate(template, entity)
    if errors:
        return {"created": False, "validation_errors": errors}
    eid = _safe_segment(entity_id or f"{template_id}_{uuid.uuid4().hex[:10]}")
    entity.update({
        "id": eid,
        "template_id": template_id,
        "template_version": template.get("version", 1),
        "category": _category(template),
        "schema_version": 1
    })
    entity.setdefault("name", eid)
    entity.setdefault("tags", [])
    entity.setdefault("assets", {})
    path = _entity_path(entity["category"], eid)
    if path.exists():
        raise FileExistsError(f"Entity already exists: {eid}")
    _write_json(path, entity)
    return {"created": True, "entity": entity, "path": str(path.relative_to(ROOT))}


@mcp.tool()
def get_entity(entity_id: str, category: str = "") -> dict[str, Any]:
    """Retrieve an entity by ID, optionally narrowing by category."""
    eid = _safe_segment(entity_id)
    if category:
        path = _entity_path(category, eid)
        if not path.exists():
            raise FileNotFoundError(eid)
        return _read_json(path)
    matches = list(CONTENT.glob(f"**/{eid}.json"))
    if not matches:
        raise FileNotFoundError(eid)
    if len(matches) > 1:
        raise ValueError(f"Entity ID is ambiguous: {eid}; provide category")
    return _read_json(matches[0])


@mcp.tool()
def update_entity(entity_id: str, updates: dict[str, Any], category: str = "") -> dict[str, Any]:
    """Update an entity's fields and save it. ID, template_id and category cannot be changed here."""
    current = get_entity(entity_id, category)
    for protected in ("id", "template_id", "category"):
        updates.pop(protected, None)
    current.update(updates)
    template = _load_template(current["template_id"])
    errors = _validate(template, current)
    if errors:
        return {"updated": False, "validation_errors": errors}
    path = _entity_path(current["category"], current["id"])
    _write_json(path, current)
    return {"updated": True, "entity": current}


@mcp.tool()
def search_entities(query: str = "", category: str = "", tag: str = "") -> list[dict[str, Any]]:
    """Search saved entities by name, description, category, or tag."""
    q = query.casefold()
    result = []
    if not CONTENT.exists():
        return result
    for path in CONTENT.glob("**/*.json"):
        entity = _read_json(path)
        if category and entity.get("category") != category:
            continue
        if tag and tag not in entity.get("tags", []):
            continue
        haystack = " ".join(str(entity.get(k, "")) for k in ("id", "name", "description", "template_id")).casefold()
        if q and q not in haystack:
            continue
        result.append(entity)
    return result


@mcp.tool()
def import_asset(source_path: str, category: str, filename: str = "") -> dict[str, Any]:
    """Copy a local image/model/audio file into the Godot project's assets directory."""
    source = Path(source_path).expanduser().resolve()
    if not source.is_file():
        raise FileNotFoundError(source_path)
    cat = _safe_segment(category)
    name = _safe_segment(filename) if filename else source.name
    destination_dir = ASSETS / cat
    destination_dir.mkdir(parents=True, exist_ok=True)
    destination = destination_dir / name
    if destination.exists():
        raise FileExistsError(f"Asset already exists: {destination}")
    shutil.copy2(source, destination)
    return {
        "imported": True,
        "source": str(source),
        "project_path": "res://" + destination.relative_to(ROOT).as_posix()
    }


@mcp.tool()
def assign_asset(entity_id: str, slot: str, resource_path: str, category: str = "") -> dict[str, Any]:
    """Assign a res:// asset path to an entity slot such as portrait, sprite, model, or icon."""
    if not resource_path.startswith("res://"):
        raise ValueError("resource_path must start with res://")
    entity = get_entity(entity_id, category)
    entity.setdefault("assets", {})[_safe_segment(slot)] = resource_path
    path = _entity_path(entity["category"], entity["id"])
    _write_json(path, entity)
    return {"assigned": True, "entity": entity}


@mcp.tool()
def validate_entity(entity_id: str, category: str = "") -> dict[str, Any]:
    """Validate an existing entity against its current template."""
    entity = get_entity(entity_id, category)
    template = _load_template(entity["template_id"])
    errors = _validate(template, entity)
    return {"valid": not errors, "errors": errors, "entity_id": entity_id}


@mcp.tool()
def sync_entity_resource(entity_id: str, category: str = "") -> dict[str, Any]:
    """Ask the running Godot editor to create/update a generic .tres resource from the entity JSON."""
    entity = get_entity(entity_id, category)
    return _bridge_request("sync_entity_resource", {"entity": entity})


@mcp.tool()
def create_entity_scene(entity_id: str, scene_name: str = "", category: str = "", dimension: str = "2d") -> dict[str, Any]:
    """Create a standalone Godot scene for a saved entity (2d, 3d, or generic node)."""
    if dimension not in ("2d", "3d", "node"):
        raise ValueError("dimension must be one of: 2d, 3d, node")
    entity = get_entity(entity_id, category)
    return _bridge_request("create_entity_scene", {
        "entity": entity, "scene_name": scene_name or entity.get("name", entity_id),
        "dimension": dimension
    })


@mcp.tool()
def create_world_scene(scene_name: str, dimension: str = "2d", entity_ids: list[str] | None = None,
                       category: str = "", positions: dict[str, dict[str, float]] | None = None) -> dict[str, Any]:
    """Create a Godot scene containing multiple saved entities. positions maps IDs to x/y or x/y/z coordinates."""
    if dimension not in ("2d", "3d", "node"):
        raise ValueError("dimension must be one of: 2d, 3d, node")
    entities = [get_entity(eid, category) for eid in (entity_ids or [])]
    return _bridge_request("create_world_scene", {
        "scene_name": scene_name, "dimension": dimension,
        "entities": entities, "positions": positions or {}
    })


@mcp.tool()
def place_entity_in_scene(scene_path: str, entity_id: str, category: str = "",
                          position: dict[str, float] | None = None) -> dict[str, Any]:
    """Place a saved entity into an existing .tscn scene, preserving its current contents."""
    if not scene_path.startswith("res://") or not scene_path.endswith(".tscn"):
        raise ValueError("scene_path must be a res:// path ending in .tscn")
    entity = get_entity(entity_id, category)
    return _bridge_request("place_entity_in_scene", {
        "scene_path": scene_path, "entity": entity, "position": position or {}
    })


TILESETS = CONTENT / "tilesets"
BLUEPRINTS = CONTENT / "blueprints"
REGISTRY_ROOT = CONTENT / "registry" / "resources"


def _resource_record_path(resource_type: str, resource_id: str) -> Path:
    return REGISTRY_ROOT / _safe_segment(resource_type.lower()) / f"{_safe_segment(resource_id)}.json"


def _find_resource_records(resource_id: str) -> list[dict[str, Any]]:
    rid = _safe_segment(resource_id)
    matches = []
    if REGISTRY_ROOT.exists():
        for path in REGISTRY_ROOT.glob("**/*.json"):
            if path.stem == rid:
                record = _read_json(path)
                record["_registry_path"] = str(path.relative_to(ROOT))
                matches.append(record)
    return matches


@mcp.tool()
def register_resource(resource_id: str, resource_type: str, source_kind: str,
                      path: str = "", metadata: dict[str, Any] | None = None,
                      tags: list[str] | None = None, description: str = "") -> dict[str, Any]:
    """Register any reusable project resource under a stable ID and typed identity.

    source_kind may be json, godot_resource, scene, asset, collection, or custom.
    The registry is intentionally extensible: resource_type is not a closed enum.
    """
    rid = _safe_segment(resource_id)
    rtype = _safe_segment(resource_type.lower())
    kind = _safe_segment(source_kind.lower())
    allowed_kinds = {"json", "godot_resource", "scene", "asset", "collection", "custom"}
    if kind not in allowed_kinds:
        raise ValueError(f"source_kind must be one of {sorted(allowed_kinds)}")
    if path and not (path.startswith("res://") or path.startswith("user://")):
        raise ValueError("Resource path must use res:// or user://")
    existing = _find_resource_records(rid)
    if existing:
        raise FileExistsError(f"Resource ID already registered: {rid}; IDs are globally unique")
    record = {
        "resource_id": rid, "resource_type": rtype, "source_kind": kind,
        "path": path, "version": 1, "description": description,
        "metadata": metadata or {}, "tags": sorted(set(tags or [])),
        "references": [], "schema_version": 1
    }
    target = _resource_record_path(rtype, rid)
    _write_json(target, record)
    return {"registered": True, "resource": record, "registry_path": str(target.relative_to(ROOT))}


@mcp.tool()
def get_resource(resource_id: str, resource_type: str = "") -> dict[str, Any]:
    """Resolve a resource by stable ID, optionally requiring a matching resource type."""
    matches = _find_resource_records(resource_id)
    if resource_type:
        matches = [r for r in matches if r.get("resource_type") == resource_type.lower()]
    if not matches:
        raise FileNotFoundError(f"Resource not registered: {resource_id}")
    if len(matches) > 1:
        raise ValueError(f"Resource ID is ambiguous: {resource_id}; provide resource_type")
    record = matches[0]
    record.pop("_registry_path", None)
    return record


@mcp.tool()
def list_resources(resource_type: str = "", tag: str = "", query: str = "") -> list[dict[str, Any]]:
    """List registered resources, optionally filtering by type, tag, or text query."""
    results = []
    if not REGISTRY_ROOT.exists():
        return results
    q = query.casefold()
    for file in sorted(REGISTRY_ROOT.glob("**/*.json")):
        record = _read_json(file)
        if resource_type and record.get("resource_type") != resource_type.lower():
            continue
        if tag and tag not in record.get("tags", []):
            continue
        haystack = " ".join([record.get("resource_id", ""), record.get("resource_type", ""),
                              record.get("description", ""), " ".join(record.get("tags", []))]).casefold()
        if q and q not in haystack:
            continue
        results.append(record)
    return results


@mcp.tool()
def update_resource(resource_id: str, updates: dict[str, Any], resource_type: str = "") -> dict[str, Any]:
    """Update resource metadata transactionally; identity and source kind are immutable."""
    record = get_resource(resource_id, resource_type)
    for key in ("resource_id", "resource_type", "source_kind", "schema_version"):
        updates.pop(key, None)
    candidate = dict(record)
    candidate.update(updates)
    candidate["version"] = int(record.get("version", 1)) + 1
    if candidate.get("path") and not str(candidate["path"]).startswith(("res://", "user://")):
        raise ValueError("Resource path must use res:// or user://")
    target = _resource_record_path(record["resource_type"], record["resource_id"])
    _write_json(target, candidate)
    return {"updated": True, "resource": candidate, "saved": True}


@mcp.tool()
def resolve_resource_reference(resource_type: str, target: str) -> dict[str, Any]:
    """Resolve a typed reference and fail clearly on missing IDs or type mismatches."""
    record = get_resource(target)
    expected = resource_type.lower()
    if record["resource_type"] != expected:
        raise TypeError(f"Reference type mismatch: expected {expected}, found {record['resource_type']}")
    return {"resolved": True, "reference": {"resource_type": expected, "target": target}, "resource": record}


@mcp.tool()
def validate_resource_references(blueprint_id: str) -> dict[str, Any]:
    """Check a blueprint's typed non-blueprint references against the Resource Registry."""
    blueprint = get_blueprint(blueprint_id)
    errors = []
    checked = 0
    for ref in blueprint.get("references", []):
        if not isinstance(ref, dict):
            errors.append("Reference must be an object")
            continue
        rtype = str(ref.get("resource_type", "")).lower()
        target = ref.get("target") or ref.get("id")
        if not rtype or not target:
            errors.append(f"Malformed reference: {ref}")
            continue
        if rtype == "blueprint":
            continue
        checked += 1
        try:
            resolve_resource_reference(rtype, str(target))
        except (FileNotFoundError, TypeError, ValueError) as exc:
            errors.append(f"{rtype}:{target} — {exc}")
    return {"valid": not errors, "blueprint_id": blueprint_id, "checked_references": checked, "errors": errors}


def _definition_path(root: Path, definition_id: str) -> Path:
    return root / f"{_safe_segment(definition_id)}.json"


@mcp.tool()
def create_tileset(tileset_id: str, tiles: list[dict[str, Any]], tile_size: dict[str, float] | None = None,
                   dimension: str = "2d", description: str = "") -> dict[str, Any]:
    """Create a reusable collection of modular tile scenes. Each tile needs a unique tile_id and scene_path (res:// .tscn)."""
    if dimension not in ("2d", "3d"):
        raise ValueError("dimension must be 2d or 3d")
    tid = _safe_segment(tileset_id)
    seen: set[str] = set()
    normalized = []
    for tile in tiles:
        tile = dict(tile)
        tile_id = _safe_segment(tile.get("tile_id", ""))
        if tile_id in seen:
            raise ValueError(f"Duplicate tile_id: {tile_id}")
        seen.add(tile_id)
        scene_path = str(tile.get("scene_path", ""))
        if not scene_path.startswith("res://") or not scene_path.endswith(".tscn"):
            raise ValueError(f"Tile {tile_id} scene_path must be a res:// .tscn path")
        normalized.append({"tile_id": tile_id, "scene_path": scene_path,
                           "tags": list(tile.get("tags", [])),
                           "connectors": dict(tile.get("connectors", {})),
                           "weight": float(tile.get("weight", 1.0))})
    if not normalized:
        raise ValueError("A tileset must contain at least one tile")
    path = _definition_path(TILESETS, tid)
    if path.exists():
        raise FileExistsError(f"Tileset already exists: {tid}")
    definition = {"tileset_id": tid, "version": 1, "dimension": dimension,
                  "tile_size": tile_size or ({"x": 64, "y": 64} if dimension == "2d" else {"x": 4, "y": 4, "z": 4}),
                  "description": description, "tiles": normalized}
    _write_json(path, definition)
    return {"created": True, "tileset": definition, "path": str(path.relative_to(ROOT))}


@mcp.tool()
def get_tileset(tileset_id: str) -> dict[str, Any]:
    """Retrieve a reusable tileset definition."""
    path = _definition_path(TILESETS, tileset_id)
    if not path.exists():
        raise FileNotFoundError(tileset_id)
    return _read_json(path)


@mcp.tool()
def create_blueprint(blueprint_id: str, tileset_id: str, cells: list[dict[str, Any]],
                     dimension: str = "2d", description: str = "", metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create a grid blueprint. Each cell has x/y (and optional z), tile_id, and optional rotation/flip/name."""
    bid = _safe_segment(blueprint_id)
    tileset = get_tileset(tileset_id)
    if dimension != tileset.get("dimension"):
        raise ValueError("Blueprint dimension must match its tileset dimension")
    valid_tiles = {tile["tile_id"] for tile in tileset["tiles"]}
    occupied: set[tuple[int, int, int]] = set()
    normalized = []
    for cell in cells:
        cell = dict(cell)
        tile_id = _safe_segment(cell.get("tile_id", ""))
        if tile_id not in valid_tiles:
            raise ValueError(f"Unknown tile_id in blueprint: {tile_id}")
        x, y, z = int(cell.get("x", 0)), int(cell.get("y", 0)), int(cell.get("z", 0))
        coord = (x, y, z)
        if coord in occupied:
            raise ValueError(f"Two tiles occupy grid coordinate {coord}")
        occupied.add(coord)
        normalized.append({"x": x, "y": y, "z": z, "tile_id": tile_id,
                           "rotation": float(cell.get("rotation", 0.0)),
                           "flip_x": bool(cell.get("flip_x", False)),
                           "flip_y": bool(cell.get("flip_y", False)),
                           "name": str(cell.get("name", ""))})
    if not normalized:
        raise ValueError("A blueprint must contain at least one cell")
    path = _definition_path(BLUEPRINTS, bid)
    if path.exists():
        raise FileExistsError(f"Blueprint already exists: {bid}")
    blueprint = {"blueprint_id": bid, "version": 1, "tileset_id": tileset_id,
                 "dimension": dimension, "description": description,
                 "cells": normalized, "metadata": metadata or {}}
    _write_json(path, blueprint)
    return {"created": True, "blueprint": blueprint, "path": str(path.relative_to(ROOT))}


@mcp.tool()
def get_blueprint(blueprint_id: str) -> dict[str, Any]:
    """Retrieve a saved level blueprint."""
    path = _definition_path(BLUEPRINTS, blueprint_id)
    if not path.exists():
        raise FileNotFoundError(blueprint_id)
    return _read_json(path)



def _blueprint_graph(overrides: dict[str, dict[str, Any]] | None = None) -> dict[str, list[str]]:
    """Build blueprint-to-blueprint edges, including inheritance and typed references."""
    overrides = overrides or {}
    graph: dict[str, list[str]] = {}
    if BLUEPRINTS.exists():
        for file in BLUEPRINTS.glob("*.json"):
            data = _read_json(file)
            graph[file.stem] = _blueprint_edges(data)
    for blueprint_id, definition in overrides.items():
        graph[blueprint_id] = _blueprint_edges(definition)
    # Keep dangling targets visible; validation reports them separately.
    return graph


def _blueprint_edges(definition: dict[str, Any]) -> list[str]:
    edges: list[str] = []
    parent = definition.get("extends")
    if parent:
        edges.append(_safe_segment(parent))
    for child in definition.get("children", []):
        if isinstance(child, str):
            edges.append(_safe_segment(child))
        elif isinstance(child, dict) and child.get("blueprint_id"):
            edges.append(_safe_segment(child["blueprint_id"]))
    for ref in definition.get("references", []):
        if isinstance(ref, dict) and str(ref.get("resource_type", "")).lower() == "blueprint":
            target = ref.get("target") or ref.get("id")
            if target:
                edges.append(_safe_segment(target))
    return list(dict.fromkeys(edges))


def _validate_blueprint_graph(graph: dict[str, list[str]]) -> dict[str, Any]:
    """Return a complete DAG validation report with explicit cycle paths."""
    missing = sorted({target for edges in graph.values() for target in edges if target not in graph})
    state: dict[str, int] = {}  # 0/unseen, 1/visiting, 2/complete
    stack: list[str] = []
    cycles: list[list[str]] = []

    def visit(node: str) -> None:
        state[node] = 1
        stack.append(node)
        for target in graph.get(node, []):
            if target not in graph:
                continue
            if state.get(target, 0) == 0:
                visit(target)
            elif state.get(target) == 1:
                start = stack.index(target)
                cycle = stack[start:] + [target]
                if cycle not in cycles:
                    cycles.append(cycle)
        stack.pop()
        state[node] = 2

    for node in sorted(graph):
        if state.get(node, 0) == 0:
            visit(node)
    return {"valid": not cycles and not missing, "cycles": cycles, "missing_references": missing,
            "blueprint_count": len(graph), "edge_count": sum(len(v) for v in graph.values())}


@mcp.tool()
def create_prefab_blueprint(blueprint_id: str, definition: dict[str, Any]) -> dict[str, Any]:
    """Create a hierarchical prefab blueprint with child blueprints, typed resource references, parameters and overrides.

    Blueprint-to-blueprint references and inheritance must form a DAG. Other resource types (loot tables,
    texture/model/audio/material/entity collections, etc.) are registered as typed references.
    """
    bid = _safe_segment(blueprint_id)
    path = _definition_path(BLUEPRINTS, bid)
    if path.exists():
        raise FileExistsError(f"Blueprint already exists: {bid}")
    candidate = dict(definition)
    candidate.update({"blueprint_id": bid, "blueprint_kind": "prefab", "version": int(candidate.get("version", 1))})
    candidate.setdefault("children", [])
    candidate.setdefault("references", [])
    candidate.setdefault("parameters", {})
    candidate.setdefault("components", [])
    candidate.setdefault("metadata", {})
    for child in candidate["children"]:
        if not (isinstance(child, str) or (isinstance(child, dict) and child.get("blueprint_id"))):
            raise ValueError("Each child must be a blueprint ID or an object containing blueprint_id")
    for ref in candidate["references"]:
        if not isinstance(ref, dict) or not ref.get("resource_type") or not (ref.get("target") or ref.get("id")):
            raise ValueError("Each reference needs resource_type and target (or id)")
    report = _validate_blueprint_graph(_blueprint_graph({bid: candidate}))
    if not report["valid"]:
        raise ValueError(f"Blueprint rejected; dependency graph is invalid: {json.dumps(report)}")
    _write_json(path, candidate)
    return {"created": True, "blueprint": candidate, "dependency_validation": report, "path": str(path.relative_to(ROOT))}


@mcp.tool()
def update_prefab_blueprint(blueprint_id: str, updates: dict[str, Any]) -> dict[str, Any]:
    """Apply blueprint edits transactionally; invalid dependency changes are never written."""
    bid = _safe_segment(blueprint_id)
    path = _definition_path(BLUEPRINTS, bid)
    if not path.exists():
        raise FileNotFoundError(bid)
    current = _read_json(path)
    protected = {"blueprint_id", "blueprint_kind"}
    candidate = dict(current)
    candidate.update({k: v for k, v in updates.items() if k not in protected})
    candidate["version"] = int(current.get("version", 1)) + 1
    report = _validate_blueprint_graph(_blueprint_graph({bid: candidate}))
    if not report["valid"]:
        return {"updated": False, "dependency_validation": report, "saved": False}
    _write_json(path, candidate)
    return {"updated": True, "blueprint": candidate, "dependency_validation": report, "saved": True}


@mcp.tool()
def validate_blueprint_graph(blueprint_id: str = "") -> dict[str, Any]:
    """Validate all blueprint dependencies, or only report the reachable dependency subgraph for one blueprint."""
    graph = _blueprint_graph()
    if blueprint_id:
        bid = _safe_segment(blueprint_id)
        if bid not in graph:
            raise FileNotFoundError(bid)
        reachable: set[str] = set()
        pending = [bid]
        while pending:
            node = pending.pop()
            if node in reachable:
                continue
            reachable.add(node)
            pending.extend(target for target in graph.get(node, []) if target in graph and target not in reachable)
        graph = {node: graph[node] for node in reachable}
    return _validate_blueprint_graph(graph)


@mcp.tool()
def get_blueprint_dependencies(blueprint_id: str) -> dict[str, Any]:
    """Return direct and transitive blueprint dependencies for inspection by the AI Game Master."""
    bid = _safe_segment(blueprint_id)
    graph = _blueprint_graph()
    if bid not in graph:
        raise FileNotFoundError(bid)
    direct = graph.get(bid, [])
    visited: set[str] = set()
    pending = list(direct)
    while pending:
        node = pending.pop()
        if node in visited or node not in graph:
            continue
        visited.add(node)
        pending.extend(graph.get(node, []))
    return {"blueprint_id": bid, "direct_dependencies": direct,
            "transitive_dependencies": sorted(visited), "validation": _validate_blueprint_graph(graph)}

@mcp.tool()
def generate_blueprint_scene(blueprint_id: str, scene_name: str = "") -> dict[str, Any]:
    """Generate a Godot scene by instancing the reusable tile scenes arranged by a blueprint."""
    blueprint = get_blueprint(blueprint_id)
    tileset = get_tileset(blueprint["tileset_id"])
    return _bridge_request("generate_blueprint_scene", {
        "blueprint": blueprint, "tileset": tileset,
        "scene_name": scene_name or blueprint_id
    })


@mcp.tool()
def godot_ping() -> dict[str, Any]:
    """Check whether the Godot editor bridge is running."""
    return _bridge_request("ping")


@mcp.tool()
def godot_project_info() -> dict[str, Any]:
    """Get basic information about the currently open Godot project."""
    return _bridge_request("get_project_info")



COLLECTIONS = CONTENT / "collections"
SELECTION_STATE = CONTENT / "registry" / "selection_state"


def _collection_path(collection_id: str) -> Path:
    return _definition_path(COLLECTIONS, collection_id)


def _load_collection(collection_id: str) -> dict[str, Any]:
    path = _collection_path(collection_id)
    if not path.exists():
        raise FileNotFoundError(f"Collection not found: {collection_id}")
    return _read_json(path)


def _collection_entries(collection: dict[str, Any]) -> list[dict[str, Any]]:
    entries = collection.get("entries", [])
    if not isinstance(entries, list):
        raise ValueError("Collection entries must be a list")
    normalized = []
    seen = set()
    for entry in entries:
        if not isinstance(entry, dict) or not entry.get("resource_id") or not entry.get("resource_type"):
            raise ValueError("Each collection entry requires resource_id and resource_type")
        rid = _safe_segment(entry["resource_id"])
        rtype = _safe_segment(str(entry["resource_type"]).lower())
        key = (rtype, rid)
        if key in seen:
            raise ValueError(f"Duplicate collection entry: {rtype}:{rid}")
        seen.add(key)
        weight = float(entry.get("weight", 1.0))
        if weight < 0:
            raise ValueError(f"Entry weight cannot be negative: {rtype}:{rid}")
        normalized.append({"resource_id": rid, "resource_type": rtype, "weight": weight,
                           "tags": sorted(set(entry.get("tags", []))),
                           "metadata": entry.get("metadata", {})})
    if not normalized:
        raise ValueError("A resource collection must contain at least one entry")
    return normalized


@mcp.tool()
def create_resource_collection(collection_id: str, entries: list[dict[str, Any]],
                                description: str = "", tags: list[str] | None = None,
                                selection_defaults: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create a reusable typed collection of registered resources, such as texture/model/audio lists or loot pools.

    Each entry requires resource_id and resource_type; optional weight, tags and metadata support selection rules.
    """
    cid = _safe_segment(collection_id)
    path = _collection_path(cid)
    if path.exists():
        raise FileExistsError(f"Collection already exists: {cid}")
    collection = {"collection_id": cid, "resource_type": "resource_collection", "version": 1,
                  "description": description, "tags": sorted(set(tags or [])),
                  "selection_defaults": selection_defaults or {}, "entries": _collection_entries({"entries": entries})}
    # Resolve all entries before committing so a collection cannot contain dangling or mistyped references.
    for entry in collection["entries"]:
        resolve_resource_reference(entry["resource_type"], entry["resource_id"])
    _write_json(path, collection)
    try:
        register_resource(cid, "resource_collection", "collection",
                          path="res://" + path.relative_to(ROOT).as_posix(),
                          metadata={"entry_count": len(collection["entries"])},
                          tags=collection["tags"], description=description)
    except Exception:
        path.unlink(missing_ok=True)
        raise
    return {"created": True, "collection": collection, "path": str(path.relative_to(ROOT))}


@mcp.tool()
def get_resource_collection(collection_id: str) -> dict[str, Any]:
    """Retrieve a resource collection and its typed entries."""
    return _load_collection(collection_id)


@mcp.tool()
def update_resource_collection(collection_id: str, entries: list[dict[str, Any]] | None = None,
                               selection_defaults: dict[str, Any] | None = None,
                               description: str | None = None, tags: list[str] | None = None) -> dict[str, Any]:
    """Update a collection transactionally; all resource references are resolved before saving."""
    current = _load_collection(collection_id)
    candidate = dict(current)
    if entries is not None:
        candidate["entries"] = _collection_entries({"entries": entries})
    if selection_defaults is not None:
        candidate["selection_defaults"] = selection_defaults
    if description is not None:
        candidate["description"] = description
    if tags is not None:
        candidate["tags"] = sorted(set(tags))
    for entry in candidate["entries"]:
        resolve_resource_reference(entry["resource_type"], entry["resource_id"])
    candidate["version"] = int(current.get("version", 1)) + 1
    # Keep the registry manifest's version and summary metadata aligned with the collection definition.
    registry_record = get_resource(collection_id, "resource_collection")
    registry_updates = {"metadata": {**registry_record.get("metadata", {}),
                                     "entry_count": len(candidate["entries"])},
                        "tags": candidate.get("tags", []),
                        "description": candidate.get("description", "")}
    update_resource(collection_id, registry_updates, "resource_collection")
    _write_json(_collection_path(collection_id), candidate)
    return {"updated": True, "collection": candidate, "saved": True}


def _matches_selection(entry: dict[str, Any], resource: dict[str, Any], rules: dict[str, Any]) -> bool:
    required = set(rules.get("required_tags", []))
    excluded = set(rules.get("excluded_tags", []))
    combined_tags = set(entry.get("tags", [])) | set(resource.get("tags", []))
    if not required.issubset(combined_tags) or excluded.intersection(combined_tags):
        return False
    metadata_equals = rules.get("metadata_equals", {})
    metadata = dict(resource.get("metadata", {}))
    metadata.update(entry.get("metadata", {}))
    for key, expected in metadata_equals.items():
        if metadata.get(key) != expected:
            return False
    return True


@mcp.tool()
def select_collection_resources(collection_id: str, mode: str = "weighted_random", count: int = 1,
                                 resource_type: str = "", required_tags: list[str] | None = None,
                                 excluded_tags: list[str] | None = None,
                                 metadata_equals: dict[str, Any] | None = None,
                                 seed: str = "", fixed_ids: list[str] | None = None) -> dict[str, Any]:
    """Select resources from a collection using fixed, random, weighted_random, sequential, rule_based, or ai_selected modes.

    A supplied seed makes random selections reproducible. ai_selected returns ranked-rule candidates for the caller/AI to choose.
    """
    import random
    collection = _load_collection(collection_id)
    if mode not in {"fixed", "random", "weighted_random", "sequential", "rule_based", "ai_selected"}:
        raise ValueError("Unsupported selection mode")
    if count < 1:
        raise ValueError("count must be at least 1")
    rules = {"required_tags": required_tags or [], "excluded_tags": excluded_tags or [],
             "metadata_equals": metadata_equals or {}}
    candidates = []
    for entry in collection["entries"]:
        if resource_type and entry["resource_type"] != resource_type.lower():
            continue
        resource = get_resource(entry["resource_id"], entry["resource_type"])
        if _matches_selection(entry, resource, rules):
            candidates.append({"entry": entry, "resource": resource})
    if not candidates:
        return {"selected": [], "collection_id": collection_id, "mode": mode,
                "error": "No collection entries matched the selection rules"}

    if mode == "fixed":
        wanted = set(fixed_ids or [])
        if not wanted:
            raise ValueError("fixed mode requires fixed_ids")
        chosen = [c for c in candidates if c["entry"]["resource_id"] in wanted]
        missing = wanted - {c["entry"]["resource_id"] for c in chosen}
        if missing:
            raise ValueError(f"Fixed IDs not found among eligible collection entries: {sorted(missing)}")
        chosen = chosen[:count]
    elif mode == "ai_selected":
        chosen = sorted(candidates, key=lambda c: float(c["entry"].get("weight", 1.0)), reverse=True)[:count]
    elif mode == "rule_based":
        chosen = sorted(candidates, key=lambda c: (-float(c["entry"].get("weight", 1.0)), c["entry"]["resource_id"]))[:count]
    elif mode == "sequential":
        state_path = _definition_path(SELECTION_STATE, collection_id)
        state = _read_json(state_path) if state_path.exists() else {"cursor": 0}
        cursor = int(state.get("cursor", 0)) % len(candidates)
        chosen = [candidates[(cursor + i) % len(candidates)] for i in range(min(count, len(candidates)))]
        state["cursor"] = (cursor + len(chosen)) % len(candidates)
        _write_json(state_path, state)
    else:
        rng = random.Random(seed) if seed else random.SystemRandom()
        pool = list(candidates)
        chosen = []
        for _ in range(min(count, len(pool))):
            if mode == "weighted_random":
                weights = [max(0.0, float(c["entry"].get("weight", 1.0))) for c in pool]
                if sum(weights) <= 0:
                    break
                index = rng.choices(range(len(pool)), weights=weights, k=1)[0]
            else:
                index = rng.randrange(len(pool))
            chosen.append(pool.pop(index))
    return {"collection_id": collection_id, "collection_version": collection.get("version", 1),
            "mode": mode, "seed": seed or None,
            "selected": [{"resource_id": c["entry"]["resource_id"],
                          "resource_type": c["entry"]["resource_type"],
                          "resource_version": c["resource"].get("version", 1),
                          "source_kind": c["resource"].get("source_kind", ""),
                          "path": c["resource"].get("path", ""),
                          "metadata": c["resource"].get("metadata", {}),
                          "weight": c["entry"].get("weight", 1.0)} for c in chosen],
            "candidate_count": len(candidates)}




# Blueprint assembly and generated-instance manifests.
INSTANCES = CONTENT / "instances"


def _merge_parameters(definition: dict[str, Any], inherited: dict[str, Any],
                      overrides: dict[str, Any] | None) -> dict[str, Any]:
    """Resolve defaults, inherited values, then local overrides."""
    result: dict[str, Any] = {}
    for key, spec in definition.get("parameters", {}).items():
        if isinstance(spec, dict) and "default" in spec:
            result[key] = spec["default"]
    result.update(inherited)
    result.update(overrides or {})
    for key, value in result.items():
        spec = definition.get("parameters", {}).get(key)
        if isinstance(spec, dict):
            kind = spec.get("type", "any")
            if kind == "enum" and value not in spec.get("options", []):
                raise ValueError(f"Parameter {key!r} must be one of {spec.get('options', [])}")
            if kind == "integer" and (not isinstance(value, int) or isinstance(value, bool)):
                raise TypeError(f"Parameter {key!r} must be an integer")
            if kind == "number" and (not isinstance(value, (int, float)) or isinstance(value, bool)):
                raise TypeError(f"Parameter {key!r} must be numeric")
            if kind == "boolean" and not isinstance(value, bool):
                raise TypeError(f"Parameter {key!r} must be boolean")
            if kind == "string" and not isinstance(value, str):
                raise TypeError(f"Parameter {key!r} must be a string")
            if "min" in spec and value < spec["min"]:
                raise ValueError(f"Parameter {key!r} is below minimum {spec['min']}")
            if "max" in spec and value > spec["max"]:
                raise ValueError(f"Parameter {key!r} exceeds maximum {spec['max']}")
    return result


def _resolve_blueprint_reference(ref: dict[str, Any], seed: str) -> dict[str, Any]:
    """Resolve either a direct typed resource or a collection selection."""
    selection = ref.get("selection", {})
    if selection:
        collection_id = ref.get("collection_id") or ref.get("target") or ref.get("id")
        if not collection_id:
            raise ValueError(f"Selection reference requires collection_id or target: {ref}")
        result = select_collection_resources(
            str(collection_id),
            mode=str(selection.get("mode", "weighted_random")),
            count=int(selection.get("count", 1)),
            resource_type=str(selection.get("resource_type", "")),
            required_tags=list(selection.get("required_tags", [])),
            excluded_tags=list(selection.get("excluded_tags", [])),
            metadata_equals=dict(selection.get("metadata_equals", {})),
            seed=str(selection.get("seed") or seed),
            fixed_ids=list(selection.get("fixed_ids", [])),
        )
        if result.get("error"):
            raise ValueError(f"Could not resolve collection {collection_id}: {result['error']}")
        return {
            "kind": "selection",
            "collection_id": collection_id,
            "collection_version": result.get("collection_version"),
            "mode": result.get("mode"),
            "seed": result.get("seed"),
            "selected": result.get("selected", []),
        }

    resource_type = str(ref.get("resource_type", "")).lower()
    target = ref.get("target") or ref.get("id")
    if not resource_type or not target:
        raise ValueError(f"Malformed blueprint reference: {ref}")
    if resource_type == "blueprint":
        raise ValueError("Blueprint references are expanded through children, not resource components")
    resource = resolve_resource_reference(resource_type, str(target))["resource"]
    return {"kind": "resource", "resource_id": resource["resource_id"],
            "resource_type": resource["resource_type"], "version": resource.get("version", 1),
            "source_kind": resource.get("source_kind"), "path": resource.get("path", ""),
            "metadata": resource.get("metadata", {})}


def _load_prefab_blueprint(blueprint_id: str, seen: set[str] | None = None) -> dict[str, Any]:
    """Load a blueprint with inherited configuration and additive composition lists."""
    seen = set(seen or [])
    if blueprint_id in seen:
        raise ValueError(f"Blueprint inheritance cycle: {' -> '.join(list(seen) + [blueprint_id])}")
    path = _definition_path(BLUEPRINTS, blueprint_id)
    if not path.exists():
        raise FileNotFoundError(f"Blueprint not found: {blueprint_id}")
    child = _read_json(path)
    parent_id = child.get("extends")
    if not parent_id:
        return child
    parent = _load_prefab_blueprint(str(parent_id), seen | {blueprint_id})
    merged = dict(parent)
    merged.update(child)
    for key in ("parameters", "metadata"):
        values = dict(parent.get(key, {}))
        values.update(child.get(key, {}))
        merged[key] = values
    for key in ("children", "components", "references"):
        merged[key] = list(parent.get(key, [])) + list(child.get(key, []))
    merged["blueprint_id"] = blueprint_id
    return merged


def _compile_blueprint_instance(blueprint_id: str, instance_id: str, seed: str,
                                parameter_overrides: dict[str, Any] | None = None,
                                max_depth: int = 64) -> dict[str, Any]:
    graph_report = validate_blueprint_graph(blueprint_id)
    if not graph_report["valid"]:
        raise ValueError(f"Blueprint dependency graph is invalid: {json.dumps(graph_report)}")

    instances: list[dict[str, Any]] = []
    used_resources: dict[str, dict[str, Any]] = {}
    visited_count = 0

    def expand(bid: str, iid: str, parent_iid: str | None,
               inherited_params: dict[str, Any], local_overrides: dict[str, Any],
               transform: dict[str, Any], stack: list[str], depth: int) -> None:
        nonlocal visited_count
        if depth > max_depth:
            raise ValueError(f"Blueprint nesting exceeds max_depth={max_depth}: {' -> '.join(stack + [bid])}")
        if bid in stack:
            raise ValueError(f"Circular blueprint expansion: {' -> '.join(stack + [bid])}")
        definition = _load_prefab_blueprint(bid)
        params = _merge_parameters(definition, inherited_params, local_overrides)
        current = {
            "instance_id": iid, "blueprint_id": bid,
            "blueprint_version": int(definition.get("version", 1)),
            "parent_instance_id": parent_iid,
            "transform": transform or {},
            "parameters": params,
            "metadata": definition.get("metadata", {}),
            "dimension": definition.get("dimension", "2d"),
            "components": [], "references": [],
            "scene_path": definition.get("scene_path", ""),
        }
        # A blueprint may identify a registered scene prefab as its visual/root representation.
        prefab_ref = definition.get("prefab")
        if isinstance(prefab_ref, dict):
            current["prefab"] = _resolve_blueprint_reference(prefab_ref, f"{seed}:{iid}:prefab")
        for index, ref in enumerate(definition.get("references", [])):
            resolved = _resolve_blueprint_reference(ref, f"{seed}:{iid}:ref:{index}")
            current["references"].append(resolved)
            if resolved.get("kind") == "resource":
                used_resources[f'{resolved["resource_type"]}:{resolved["resource_id"]}'] = resolved
            else:
                for selected in resolved.get("selected", []):
                    key = f'{selected["resource_type"]}:{selected["resource_id"]}'
                    used_resources[key] = selected
        for index, component in enumerate(definition.get("components", [])):
            if not isinstance(component, dict):
                raise ValueError(f"Blueprint {bid} component {index} must be an object")
            resolved = _resolve_blueprint_reference(component, f"{seed}:{iid}:component:{index}")
            current["components"].append({**component, "resolved": resolved})
            if resolved.get("kind") == "resource":
                used_resources[f'{resolved["resource_type"]}:{resolved["resource_id"]}'] = resolved
            else:
                for selected in resolved.get("selected", []):
                    used_resources[f'{selected["resource_type"]}:{selected["resource_id"]}'] = selected
        instances.append(current)
        visited_count += 1

        for index, child in enumerate(definition.get("children", [])):
            if isinstance(child, str):
                child_def = {"blueprint_id": child}
            elif isinstance(child, dict):
                child_def = child
            else:
                raise ValueError(f"Invalid child entry in blueprint {bid}: {child!r}")
            child_bid = str(child_def.get("blueprint_id", ""))
            if not child_bid:
                raise ValueError(f"Child entry in {bid} is missing blueprint_id")
            child_iid = str(child_def.get("instance_id") or f"{iid}/{child_bid}_{index}")
            child_overrides = dict(child_def.get("parameters", child_def.get("overrides", {})))
            expand(child_bid, child_iid, iid, params, child_overrides,
                   dict(child_def.get("transform", {})), stack + [bid], depth + 1)

    expand(blueprint_id, instance_id, None, {}, parameter_overrides or {}, {}, [], 0)
    return {
        "manifest_version": 1,
        "instance_id": instance_id,
        "root_blueprint_id": blueprint_id,
        "seed": seed,
        "instances": instances,
        "resources": list(used_resources.values()),
        "summary": {"blueprint_instances": visited_count, "unique_resources": len(used_resources)},
    }


@mcp.tool()
def compile_blueprint_instance(blueprint_id: str, instance_id: str = "",
                               seed: str = "", parameters: dict[str, Any] | None = None,
                               max_depth: int = 64) -> dict[str, Any]:
    """Resolve a hierarchical blueprint into a reproducible instance manifest without creating a Godot scene.

    Expands child blueprints, resolves typed registry references and collection selections,
    applies inherited parameters and per-child overrides, and records exact resource versions.
    """
    bid = _safe_segment(blueprint_id)
    iid = _safe_segment(instance_id or f"{bid}_{uuid.uuid4().hex[:10]}")
    if max_depth < 1 or max_depth > 256:
        raise ValueError("max_depth must be between 1 and 256")
    chosen_seed = seed or uuid.uuid4().hex
    manifest = _compile_blueprint_instance(bid, iid, chosen_seed, parameters or {}, max_depth)
    path = INSTANCES / f"{iid}.json"
    if path.exists():
        raise FileExistsError(f"Instance manifest already exists: {iid}")
    _write_json(path, manifest)
    return {"compiled": True, "manifest": manifest, "path": str(path.relative_to(ROOT))}


@mcp.tool()
def get_blueprint_instance_manifest(instance_id: str) -> dict[str, Any]:
    """Retrieve a previously compiled blueprint instance manifest."""
    path = _definition_path(INSTANCES, instance_id)
    if not path.exists():
        raise FileNotFoundError(instance_id)
    return _read_json(path)


@mcp.tool()
def generate_blueprint_instance(blueprint_id: str, instance_id: str = "",
                                scene_name: str = "", seed: str = "",
                                parameters: dict[str, Any] | None = None,
                                max_depth: int = 64) -> dict[str, Any]:
    """Compile a hierarchical blueprint and ask the Godot editor bridge to generate its PackedScene.

    Existing scene paths are never overwritten. The manifest is saved alongside the generated scene.
    """
    compiled = compile_blueprint_instance(blueprint_id, instance_id, seed, parameters, max_depth)
    manifest = compiled["manifest"]
    result = _bridge_request("generate_blueprint_instance", {
        "manifest": manifest,
        "scene_name": scene_name or manifest["instance_id"],
    })
    return {"generated": True, "manifest_path": compiled["path"], "manifest": manifest,
            "godot_result": result}


# Data-driven runtime behavior components. Component schemas are game-extensible JSON.
COMPONENT_SCHEMAS = ROOT / "component_schemas"
COMPONENT_SCHEMA_VERSION = 1


def _component_schema(component_type: str) -> dict[str, Any]:
    name = _safe_segment(component_type)
    path = COMPONENT_SCHEMAS / f"{name}.json"
    if not path.exists():
        raise FileNotFoundError(f"Component schema not found: {name}")
    return _read_json(path)


def _validate_component(component_type: str, values: dict[str, Any]) -> list[str]:
    schema = _component_schema(component_type)
    errors: list[str] = []
    fields = schema.get("fields", {})
    if not schema.get("allow_extra_fields", False):
        extras = sorted(set(values) - set(fields))
        if extras:
            errors.append(f"Unknown component fields: {', '.join(extras)}")
    for key, spec in fields.items():
        if spec.get("required") and key not in values:
            errors.append(f"Missing required component field: {key}")
            continue
        if key not in values:
            continue
        value = values[key]
        kind = spec.get("type", "any")
        if kind == "enum":
            if value not in spec.get("options", []):
                errors.append(f"{key}: expected one of {spec.get('options', [])}")
        elif not _type_ok(value, kind):
            errors.append(f"{key}: expected {kind}, got {type(value).__name__}")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            if "min" in spec and value < spec["min"]:
                errors.append(f"{key}: must be >= {spec['min']}")
            if "max" in spec and value > spec["max"]:
                errors.append(f"{key}: must be <= {spec['max']}")
    return errors


@mcp.tool()
def list_component_types() -> list[dict[str, Any]]:
    """List built-in and project-defined behavior component schemas."""
    results = []
    if COMPONENT_SCHEMAS.exists():
        for path in sorted(COMPONENT_SCHEMAS.glob("*.json")):
            data = _read_json(path)
            results.append({"component_type": data.get("component_type", path.stem),
                            "version": data.get("version", 1),
                            "description": data.get("description", ""),
                            "fields": data.get("fields", {})})
    return results


@mcp.tool()
def register_component_type(component_type: str, definition: dict[str, Any]) -> dict[str, Any]:
    """Register a custom component schema. Existing schemas are never silently overwritten."""
    name = _safe_segment(component_type)
    COMPONENT_SCHEMAS.mkdir(parents=True, exist_ok=True)
    path = COMPONENT_SCHEMAS / f"{name}.json"
    if path.exists():
        raise FileExistsError(f"Component type already exists: {name}")
    data = dict(definition)
    data.update({"component_type": name, "version": int(data.get("version", 1))})
    data.setdefault("description", "")
    data.setdefault("fields", {})
    data.setdefault("allow_extra_fields", False)
    _write_json(path, data)
    return {"registered": True, "schema": data}


@mcp.tool()
def validate_component(component_type: str, values: dict[str, Any]) -> dict[str, Any]:
    """Validate component values against the registered component schema."""
    errors = _validate_component(component_type, values)
    return {"valid": not errors, "component_type": component_type, "errors": errors}


@mcp.tool()
def attach_entity_component(entity_id: str, component_type: str, values: dict[str, Any],
                            category: str = "", component_id: str = "") -> dict[str, Any]:
    """Attach a validated behavior component to an entity's canonical JSON definition."""
    entity = get_entity(entity_id, category)
    errors = _validate_component(component_type, values)
    if errors:
        return {"attached": False, "validation_errors": errors}
    schema = _component_schema(component_type)
    component = {
        "component_id": _safe_segment(component_id or f"{component_type}_{uuid.uuid4().hex[:8]}"),
        "type": component_type,
        "schema_version": schema.get("version", 1),
        "values": dict(values),
    }
    components = list(entity.get("components", []))
    if any(c.get("component_id") == component["component_id"] for c in components):
        raise FileExistsError(f"Component ID already attached: {component['component_id']}")
    components.append(component)
    entity["components"] = components
    _write_json(_entity_path(entity["category"], entity["id"]), entity)
    return {"attached": True, "entity": entity, "component": component}


@mcp.tool()
def detach_entity_component(entity_id: str, component_id: str,
                            category: str = "") -> dict[str, Any]:
    """Detach a component by component_id. Does not delete its schema or referenced resources."""
    entity = get_entity(entity_id, category)
    before = list(entity.get("components", []))
    after = [c for c in before if c.get("component_id") != component_id]
    if len(after) == len(before):
        raise FileNotFoundError(f"Component not attached: {component_id}")
    entity["components"] = after
    _write_json(_entity_path(entity["category"], entity["id"]), entity)
    return {"detached": True, "entity_id": entity_id, "component_id": component_id}


@mcp.tool()
def list_entity_components(entity_id: str, category: str = "") -> list[dict[str, Any]]:
    """List components attached to an entity."""
    return list(get_entity(entity_id, category).get("components", []))


@mcp.tool()
def validate_entity_components(entity_id: str, category: str = "") -> dict[str, Any]:
    """Validate all components currently attached to an entity."""
    entity = get_entity(entity_id, category)
    errors = []
    for index, component in enumerate(entity.get("components", [])):
        ctype = component.get("type", "")
        errors.extend([f"components[{index}]: {e}" for e in _validate_component(ctype, component.get("values", {}))])
    return {"valid": not errors, "entity_id": entity_id, "errors": errors}


# Godot runtime adapter catalog and portable runtime manifests.
RUNTIME_ADAPTERS_FILE = ROOT / "runtime_adapters.json"
RUNTIME_MANIFESTS = CONTENT / "runtime_manifests"

@mcp.tool()
def get_runtime_adapter_catalog() -> dict[str, Any]:
    """List executable Godot runtime adapters and their capabilities."""
    if not RUNTIME_ADAPTERS_FILE.exists():
        raise FileNotFoundError("Runtime adapter catalog is missing")
    return _read_json(RUNTIME_ADAPTERS_FILE)

@mcp.tool()
def build_entity_runtime_manifest(entity_id: str, category: str = "", strict: bool = True) -> dict[str, Any]:
    """Build a portable runtime manifest from an entity's component definitions.

    The manifest is consumed by GMEntityRuntime in Godot. Strict mode rejects component
    types without an installed runtime adapter rather than silently ignoring them.
    """
    entity = get_entity(entity_id, category)
    catalog = get_runtime_adapter_catalog()
    adapters = catalog.get("adapters", {})
    components = []
    unsupported = []
    for component in entity.get("components", []):
        ctype = str(component.get("type", ""))
        if ctype not in adapters:
            unsupported.append(ctype)
            continue
        errors = _validate_component(ctype, component.get("values", {}))
        if errors:
            raise ValueError(f"Invalid {ctype} component {component.get('component_id', '')}: {errors}")
        components.append({
            "component_id": component.get("component_id", ctype),
            "type": ctype,
            "schema_version": component.get("schema_version", 1),
            "values": component.get("values", {})
        })
    if strict and unsupported:
        raise ValueError(f"No runtime adapter installed for component types: {sorted(set(unsupported))}")
    manifest = {
        "manifest_version": 1,
        "entity_id": entity["id"],
        "entity_category": entity.get("category", ""),
        "entity_name": entity.get("name", entity["id"]),
        "template_id": entity.get("template_id", ""),
        "components": components,
        "unsupported_components": sorted(set(unsupported)),
        "adapter_catalog_version": catalog.get("runtime_adapter_version", 1)
    }
    RUNTIME_MANIFESTS.mkdir(parents=True, exist_ok=True)
    path = RUNTIME_MANIFESTS / f"{_safe_segment(entity['id'])}.json"
    _write_json(path, manifest)
    return {"built": True, "manifest": manifest, "path": str(path.relative_to(ROOT))}


# World Director profiles are canonical JSON definitions, independent of Godot runtime state.
DIRECTOR_PROFILES = ROOT / "content" / "director_profiles"

@mcp.tool()
def list_director_profiles() -> list[dict[str, Any]]:
    """List available World Director personality and permission profiles."""
    DIRECTOR_PROFILES.mkdir(parents=True, exist_ok=True)
    return [_read_json(path) for path in sorted(DIRECTOR_PROFILES.glob("*.json"))]

@mcp.tool()
def get_director_profile(profile_id: str) -> dict[str, Any]:
    """Retrieve a World Director profile by ID."""
    path = DIRECTOR_PROFILES / f"{_safe_segment(profile_id)}.json"
    if not path.exists():
        raise FileNotFoundError(f"Director profile not found: {profile_id}")
    return _read_json(path)

@mcp.tool()
def create_director_profile(profile_id: str, definition: dict[str, Any], overwrite: bool = False) -> dict[str, Any]:
    """Create or update a Director profile. Permissions default to least privilege."""
    pid = _safe_segment(profile_id)
    data = dict(definition)
    data["profile_id"] = pid
    data.setdefault("version", 1)
    data.setdefault("name", pid.replace("_", " ").title())
    data.setdefault("personality", {})
    data.setdefault("permissions", {
        "broadcast": True, "propose_quest": True, "request_encounter": False,
        "modify_world": False, "issue_agent_instruction": False
    })
    allowed = {"broadcast", "propose_quest", "request_encounter", "modify_world", "issue_agent_instruction"}
    unknown = set(data["permissions"]) - allowed
    if unknown:
        raise ValueError(f"Unknown Director permissions: {sorted(unknown)}")
    if any(not isinstance(value, bool) for value in data["permissions"].values()):
        raise ValueError("Director permissions must be booleans")
    path = DIRECTOR_PROFILES / f"{pid}.json"
    if path.exists() and not overwrite:
        raise FileExistsError(f"Director profile already exists: {pid}")
    _write_json(path, data)
    return {"created": True, "profile_id": pid, "path": str(path.relative_to(ROOT)), "profile": data}



# Platform-independent community content packages. Steam Workshop is intentionally
# kept behind a future provider adapter; local packages work without Steam.
COMMUNITY_EXPORTS = ROOT / "exports" / "community_packages"

@mcp.tool()
def workshop_create_package(package_id: str, metadata: dict[str, Any], file_paths: list[str]) -> dict[str, Any]:
    """Build a portable .gmpackage from project-relative files. No content is published externally."""
    return community.create_archive(ROOT, COMMUNITY_EXPORTS, package_id, metadata, file_paths)

@mcp.tool()
def workshop_validate_package(package_path: str) -> dict[str, Any]:
    """Validate a local package archive's manifest, paths, hashes, JSON, and safety limits."""
    rel = Path(package_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("package_path must be project-relative and may not traverse directories")
    path = (ROOT / rel).resolve()
    if ROOT.resolve() not in path.parents:
        raise ValueError("Package path must remain inside the project")
    return community.validate_archive(path)

@mcp.tool()
def workshop_install(package_path: str) -> dict[str, Any]:
    """Install a validated package locally as inactive, untrusted content; scripts never run."""
    rel = Path(package_path)
    if rel.is_absolute() or ".." in rel.parts:
        raise ValueError("package_path must be project-relative and may not traverse directories")
    return community.install_archive(ROOT, ROOT / rel)

@mcp.tool()
def workshop_uninstall(package_id: str, version: str = "") -> dict[str, Any]:
    """Uninstall a local package version; refuses removal when installed packages depend on it."""
    return community.uninstall_package(ROOT, package_id, version)

@mcp.tool()
def workshop_list_installed() -> list[dict[str, Any]]:
    """List locally installed community packages and their trust/activation state."""
    return community.list_installed(ROOT)

@mcp.tool()
def workshop_search(query: str = "", category: str = "", tags: list[str] | None = None) -> list[dict[str, Any]]:
    """Search the local installed package catalog by text, category, and required tags."""
    return community.search_installed(ROOT, query, category, tags)

@mcp.tool()
def workshop_get_dependencies(package_id: str, version: str = "") -> dict[str, Any]:
    """Inspect a package's declared dependencies and whether installed versions satisfy them."""
    return community.get_dependencies(ROOT, package_id, version)


@mcp.tool()
def workshop_inspect_package(package_id: str, version: str = "") -> dict[str, Any]:
    """Inspect installed package metadata, files, dependencies, integrity, and trust state before approval."""
    return community.inspect_installed_package(ROOT, package_id, version)

@mcp.tool()
def workshop_set_package_trust_state(package_id: str, action: str, version: str = "", reason: str = "") -> dict[str, Any]:
    """Explicitly approve/activate, disable, or quarantine installed community content. Activation never executes scripts."""
    return community.set_package_trust_state(ROOT, package_id, action, version, reason)


# Versioned curated community collections. These reference local packages and
# generate a GM review plan; they never download or activate content.
@mcp.tool()
def workshop_create_collection(collection_id: str, definition: dict[str, Any], overwrite: bool = False) -> dict[str, Any]:
    """Create a versioned curated collection that references package IDs and version constraints."""
    return curated.create_collection(ROOT, collection_id, definition, overwrite)

@mcp.tool()
def workshop_list_collections() -> list[dict[str, Any]]:
    """List locally defined curated community collections."""
    return curated.list_collections(ROOT)

@mcp.tool()
def workshop_get_collection(collection_id: str) -> dict[str, Any]:
    """Retrieve a curated collection definition."""
    return curated.get_collection(ROOT, collection_id)

@mcp.tool()
def workshop_resolve_collection(collection_id: str) -> dict[str, Any]:
    """Resolve installed package dependencies and report missing, conflicting, or unapproved content; no changes are applied."""
    return curated.resolve_collection(ROOT, collection_id)

@mcp.tool()
def workshop_compare_collection_update(collection_id: str, proposed_definition: dict[str, Any]) -> dict[str, Any]:
    """Compare a proposed collection revision with the saved version; never applies the update."""
    return curated.compare_collections(ROOT, collection_id, proposed_definition)


# Advisory, deterministic local-catalog discovery. These tools never install,
# activate, execute, or import recommended content.
@mcp.tool()
def workshop_recommend_content(profile: dict[str, Any], query: str = "", limit: int | None = None,
                                include_untrusted: bool = True) -> dict[str, Any]:
    """Recommend locally installed community packages using Game Genesis Profile metadata and explainable matches."""
    limit = tuning.current("tools.recommend_limit") if limit is None else limit
    return discovery.recommend_content(ROOT, profile, query, limit, include_untrusted)

@mcp.tool()
def workshop_explain_content_match(package_id: str, profile: dict[str, Any], version: str = "") -> dict[str, Any]:
    """Explain why an installed package matches a Game Genesis Profile and flag compatibility/trust gaps."""
    return discovery.explain_package_match(ROOT, package_id, profile, version)


# Game Genesis: conversational intake and Prompt-to-Game profile creation.
@mcp.tool()
def genesis_start_interview(profile_id: str, session_id: str = "") -> dict[str, Any]:
    """Start a new guided Game Genesis interview. Returns the first open-ended question."""
    return genesis.start_interview(ROOT, profile_id, session_id)

@mcp.tool()
def genesis_get_next_question(session_id: str) -> dict[str, Any]:
    """Get the next unanswered Game Genesis question; only one question is returned at a time."""
    return genesis.get_next_question(ROOT, session_id)

@mcp.tool()
def genesis_answer_question(session_id: str, question_id: str, answer: Any,
                            confidence: str = "confirmed", notes: str = "") -> dict[str, Any]:
    """Record a confirmed decision or explicitly marked assumption in an interview."""
    return genesis.answer_question(ROOT, session_id, question_id, answer, confidence, notes)

@mcp.tool()
def genesis_add_follow_up_question(session_id: str, parent_question_id: str, prompt: str,
                                  section: str, field: str, why: str = "") -> dict[str, Any]:
    """Add a targeted adaptive follow-up when an answer needs clarification or deeper detail."""
    return genesis.add_follow_up_question(ROOT, session_id, parent_question_id, prompt, section, field, why)

@mcp.tool()
def genesis_skip_question(session_id: str, question_id: str, reason: str = "") -> dict[str, Any]:
    """Skip an interview question without inventing an answer."""
    return genesis.skip_question(ROOT, session_id, question_id, reason)

@mcp.tool()
def genesis_revise_decision(profile_id: str, question_id: str, value: Any, reason: str = "") -> dict[str, Any]:
    """Revise a profile decision while preserving a versioned decision history."""
    return genesis.revise_decision(ROOT, profile_id, question_id, value, reason)

@mcp.tool()
def genesis_get_profile(profile_id: str) -> dict[str, Any]:
    """Retrieve a Game Genesis Profile, including decisions, assumptions, and unresolved questions."""
    return genesis.get_profile(ROOT, profile_id)

@mcp.tool()
def genesis_finalize_profile(profile_id: str, allow_unresolved: bool = True) -> dict[str, Any]:
    """Prepare a profile for GM review; this never authorizes automatic game generation."""
    return genesis.finalize_profile(ROOT, profile_id, allow_unresolved)

@mcp.tool()
def genesis_start_from_prompt(profile_id: str, initial_prompt: str, parsed_profile: dict[str, Any],
                              session_id: str = "") -> dict[str, Any]:
    """Create a Game Genesis Profile from an AI-structured prompt interpretation, then ask only missing questions."""
    return genesis.start_from_prompt(ROOT, profile_id, initial_prompt, parsed_profile, session_id)


# Multi-model creative services: providers are capability-based adapters.
@mcp.tool()
def creative_list_capabilities() -> dict[str, Any]:
    """List supported creative generation capabilities and locally registered trusted adapters."""
    return creative.list_capabilities()

@mcp.tool()
def creative_register_provider(provider_id: str, display_name: str, capabilities: list[str],
                               adapter_id: str = "manual_handoff", models: list[str] | None = None,
                               secret_env_vars: list[str] | None = None,
                               settings: dict[str, Any] | None = None, enabled: bool = True) -> dict[str, Any]:
    """Register provider metadata; store environment-variable names only, never API keys or secrets."""
    return creative.register_provider(ROOT, provider_id, display_name, capabilities, adapter_id,
                                      models, secret_env_vars, settings, enabled)

@mcp.tool()
def creative_list_providers(capability: str = "") -> dict[str, Any]:
    """List registered creative providers, optionally filtered by capability."""
    return creative.list_providers(ROOT, capability)

@mcp.tool()
def creative_create_job(provider_id: str, capability: str, prompt: str, model_id: str = "",
                         negative_prompt: str = "", parameters: dict[str, Any] | None = None,
                         input_assets: list[str] | None = None, output_formats: list[str] | None = None,
                         context: dict[str, Any] | None = None) -> dict[str, Any]:
    """Create a persistent image/audio/3D/voice generation job without executing it."""
    return creative.create_job(ROOT, provider_id, capability, prompt, model_id, negative_prompt,
                               parameters, input_assets, output_formats, context)

@mcp.tool()
def creative_submit_job(job_id: str) -> dict[str, Any]:
    """Submit a queued job through its trusted adapter, or create a provider-neutral manual handoff."""
    return creative.submit_job(ROOT, job_id)

@mcp.tool()
def creative_get_job(job_id: str) -> dict[str, Any]:
    """Inspect a creative generation job, its progress, handoff details, and artifacts."""
    return creative.get_job(ROOT, job_id)

@mcp.tool()
def creative_list_jobs(status: str = "", limit: int | None = None) -> dict[str, Any]:
    """List recent creative jobs, optionally filtered by lifecycle status."""
    limit = tuning.current("tools.creative_jobs_limit") if limit is None else limit
    return creative.list_jobs(ROOT, status, limit)

@mcp.tool()
def creative_complete_job(job_id: str, artifact_paths: list[str], provider_job_id: str = "",
                           provider_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Attach externally generated files from the incoming folder and queue them for GM review."""
    return creative.complete_job(ROOT, job_id, artifact_paths, provider_job_id, provider_metadata)

@mcp.tool()
def creative_review_job(job_id: str, decision: str, reason: str = "") -> dict[str, Any]:
    """Approve and import reviewed artifacts with provenance, or reject them; never activates them in a running world."""
    return creative.review_job(ROOT, job_id, decision, reason)

@mcp.tool()
def creative_cancel_job(job_id: str, reason: str = "") -> dict[str, Any]:
    """Cancel a local creative job; provider-side cancellation is not assumed."""
    return creative.cancel_job(ROOT, job_id, reason)


# User-controlled model endpoints and per-capability routing.
@mcp.tool()
def models_register_endpoint(endpoint_id: str, display_name: str, endpoint_kind: str,
                              base_url: str, model_ids: list[str], capabilities: list[str],
                              credential_env_var: str = "", notes: str = "") -> dict[str, Any]:
    """Register a user-supplied local or hosted model endpoint; only an environment-variable name may be stored for credentials."""
    return models.register_endpoint(ROOT, endpoint_id, display_name, endpoint_kind, base_url,
                                    model_ids, capabilities, credential_env_var, notes)

@mcp.tool()
def models_list_endpoints() -> dict[str, Any]:
    """List configured model endpoints and capability routes."""
    return models.list_endpoints(ROOT)

@mcp.tool()
def models_set_capability_route(capability: str, endpoint_id: str, model_id: str) -> dict[str, Any]:
    """Choose the model endpoint used for one reasoning, agent, Director, image, audio, or speech capability."""
    return models.set_route(ROOT, capability, endpoint_id, model_id)

@mcp.tool()
def models_resolve_capability_route(capability: str) -> dict[str, Any]:
    """Resolve the configured model for a capability without making a provider request."""
    return models.resolve_route(ROOT, capability)

@mcp.tool()
def models_create_local_setup_plan(plan_id: str, display_name: str, model_repository: str,
                                   revision: str, license_name: str, license_url: str,
                                   download_url: str, sha256: str, size_bytes: int,
                                   runtime: str = "ollama", capabilities: list[str] | None = None) -> dict[str, Any]:
    """Create a pinned, reviewable local-model setup plan; does not download weights."""
    return models.create_local_setup_plan(ROOT, plan_id, display_name, model_repository, revision,
                                          license_name, license_url, download_url, sha256,
                                          size_bytes, runtime, capabilities)

@mcp.tool()
def models_review_local_setup_plan(plan_id: str, accept_license: bool, confirm_install: bool) -> dict[str, Any]:
    """Record explicit GM license acceptance and installation approval for a local model setup plan."""
    return models.review_local_setup_plan(ROOT, plan_id, accept_license, confirm_install)



# On-demand skill library and bounded ComfyUI integration.
SKILL_ROOT = Path(__file__).resolve().parent

@mcp.tool()
def skills_list() -> dict[str, Any]:
    """List bundled and user-installed skills with their enabled state."""
    return skills.list_skills(SKILL_ROOT)

@mcp.tool()
def skills_get(skill_id: str, include_references: bool = False) -> dict[str, Any]:
    """Load a skill's instructions on demand; optionally include its Markdown references."""
    return skills.get_skill(SKILL_ROOT, skill_id, include_references)

@mcp.tool()
def skills_set_enabled(skill_id: str, enabled: bool) -> dict[str, Any]:
    """Enable or disable a skill. Enabling exposes instructions; it does not execute scripts."""
    return skills.set_skill_enabled(SKILL_ROOT, skill_id, enabled)

@mcp.tool()
def skills_install_archive(archive_path: str, approve_untrusted: bool = False) -> dict[str, Any]:
    """Install a local .gmskill/.zip package after explicit trust approval; scripts remain inert."""
    return skills.install_skill_archive(SKILL_ROOT, archive_path, approve_untrusted)

@mcp.tool()
def skills_uninstall(skill_id: str) -> dict[str, Any]:
    """Remove a user-installed skill; bundled skills cannot be removed."""
    return skills.uninstall_skill(SKILL_ROOT, skill_id)

@mcp.tool()
def skills_hermes_catalog() -> dict[str, Any]:
    """List curated Hermes Agent skills and recommended game-development bundles."""
    return skills.hermes_catalog()

@mcp.tool()
def skills_hermes_preview(skill_id: str) -> dict[str, Any]:
    """Fetch upstream skill instructions and a file inventory for inspection without installing."""
    return skills.hermes_preview(skill_id, os.environ.get("GITHUB_TOKEN", ""))

@mcp.tool()
def skills_hermes_import(skill_id: str, approve_untrusted: bool = False) -> dict[str, Any]:
    """Import a curated Hermes skill inactive after explicit approval; license and content reviews are required."""
    return skills.import_hermes_skill(SKILL_ROOT, skill_id, approve_untrusted, os.environ.get("GITHUB_TOKEN", ""))

@mcp.tool()
def skills_hermes_import_bundle(bundle_id: str, approve_untrusted: bool = False) -> dict[str, Any]:
    """Import a recommended Hermes skill bundle; every imported skill remains disabled pending separate reviews."""
    return skills.import_hermes_bundle(SKILL_ROOT, bundle_id, approve_untrusted, os.environ.get("GITHUB_TOKEN", ""))

@mcp.tool()
def skills_review_license(skill_id: str, license_name: str, accepted: bool) -> dict[str, Any]:
    """Record the GM's per-skill license review; accepted licenses are required before enabling."""
    return skills.review_skill_license(SKILL_ROOT, skill_id, license_name, accepted)

@mcp.tool()
def skills_review_content(skill_id: str, reviewed_and_approved: bool) -> dict[str, Any]:
    """Record explicit review of imported Hermes instructions before enabling the skill."""
    return skills.review_skill_content(SKILL_ROOT, skill_id, reviewed_and_approved)

@mcp.tool()
def comfyui_status(base_url: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Check local ComfyUI connectivity, system stats and queue state."""
    return comfyui.status(base_url)

@mcp.tool()
def comfyui_get_node_info(node_type: str = "", base_url: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Inspect ComfyUI node metadata; empty node_type returns the available node catalog."""
    return comfyui.object_info(base_url, node_type)

@mcp.tool()
def comfyui_submit_workflow(workflow_path: str, client_id: str = "") -> dict[str, Any]:
    """Submit an API-format workflow located inside the Godot project's workflows directory."""
    return comfyui.submit_workflow(ROOT, workflow_path, client_id)

@mcp.tool()
def comfyui_get_history(prompt_id: str, base_url: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Retrieve execution status and output metadata for a ComfyUI prompt ID."""
    return comfyui.history(prompt_id, base_url)

@mcp.tool()
def comfyui_hardware_check(check_pytorch: bool = False) -> dict[str, Any]:
    """Inspect the MCP host's GPU and disk; this does not install anything."""
    return comfyui.hardware_check(check_pytorch)

@mcp.tool()
def comfyui_setup_guidance() -> dict[str, Any]:
    """Return platform-appropriate official ComfyUI installation options without executing installers."""
    return comfyui.setup_guidance()

@mcp.tool()
def comfyui_extract_workflow_schema(workflow_path: str) -> dict[str, Any]:
    """Extract node classes, literal inputs and editable dotted parameter paths from an API workflow."""
    return comfyui.extract_workflow_schema(ROOT, workflow_path)

@mcp.tool()
def comfyui_check_workflow_dependencies(workflow_path: str, base_url: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Compare workflow node types and exposed model choices against a running local ComfyUI instance."""
    return comfyui.check_workflow_dependencies(ROOT, workflow_path, base_url)

@mcp.tool()
def comfyui_submit_batch(workflow_path: str, count: int, overrides: dict[str, Any] | None = None,
                         seed_path: str = "", seed_start: int = 1, client_id: str = "") -> dict[str, Any]:
    """Submit 1-32 workflow variations using dotted node.input overrides and optional incrementing seed."""
    return comfyui.submit_batch(ROOT, workflow_path, count, overrides, seed_path, seed_start, client_id)

@mcp.tool()
def comfyui_monitor_progress(prompt_id: str, client_id: str = "", base_url: str = "http://127.0.0.1:8188",
                            timeout_seconds: int = 15) -> dict[str, Any]:
    """Listen briefly for live ComfyUI WebSocket progress events for a prompt."""
    return comfyui.monitor_progress(prompt_id, client_id, base_url, timeout_seconds)

@mcp.tool()
def comfyui_stage_outputs(prompt_id: str, creative_job_id: str, capability: str = "image.generate",
                          base_url: str = "http://127.0.0.1:8188") -> dict[str, Any]:
    """Download matching completed ComfyUI outputs into Creative Services incoming and queue explicit GM review."""
    return comfyui.stage_outputs(ROOT, prompt_id, creative_job_id, capability, base_url)


# ---------------------------------------------------------------- agent framework

@mcp.tool()
def agent_create_profile(agent_id: str, definition: dict[str, Any], overwrite: bool = False) -> dict[str, Any]:
    """Create or version an independent agent profile (identity, goals, risk tolerance, reasoning route, memory policy)."""
    return agents.create_profile(ROOT, agent_id, definition, overwrite)


@mcp.tool()
def agent_get_profile(agent_id: str) -> dict[str, Any]:
    """Retrieve an agent profile."""
    return agents.get_profile(ROOT, agent_id)


@mcp.tool()
def agent_list_profiles() -> dict[str, Any]:
    """List agent profiles."""
    return agents.list_profiles(ROOT)


@mcp.tool()
def agent_resolve_capabilities(definition_id: str) -> dict[str, Any]:
    """Show which agent actions an entity or blueprint definition exposes through its components."""
    return agents.resolve_capabilities(ROOT, definition_id)


@mcp.tool()
def agent_assign(agent_id: str, entity_id: str, control_mode: str = "gm_directed",
                 definition_id: str = "", reason: str = "") -> dict[str, Any]:
    """Bind an agent to a stable entity ID. Modes: autonomous, gm_directed, player_controlled, scripted.
    The agent needs a character sheet first: cast it with npc_cast or npc_cast_from_pool, which also assign it."""
    if characters.load_canon(ROOT, agents._safe_id(agent_id)) is None:
        raise ValueError(f"{agent_id} has no character sheet; an agent-played NPC needs one. Cast it with npc_cast or npc_cast_from_pool")
    return agents.assign_agent(ROOT, agent_id, entity_id, control_mode, definition_id, reason)


@mcp.tool()
def agent_set_control_mode(agent_id: str, control_mode: str, reason: str = "") -> dict[str, Any]:
    """Change who drives an inhabited entity. The change is recorded in assignment history."""
    return agents.set_control_mode(ROOT, agent_id, control_mode, reason)


@mcp.tool()
def agent_unassign(agent_id: str, reason: str = "") -> dict[str, Any]:
    """Release an agent from its entity. The profile and memories remain."""
    return agents.unassign_agent(ROOT, agent_id, reason)


@mcp.tool()
def agent_request_action(agent_id: str, action: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    """Validate an agent action against its entity's components and control mode. Records the decision; does not execute it."""
    return agents.request_action(ROOT, agent_id, action, params)


@mcp.tool()
def agent_resolve_pending_action(agent_id: str, request_id: str, approve: bool, note: str = "",
                                 role_token: str | None = None) -> dict[str, Any]:
    """GM approval or rejection of an action held in gm_directed mode. An approved action is sent to Godot
    to run on the agent's NPC. Once role tokens exist, a gm role_token is required."""
    role_tokens.require_gm(ROOT, role_token)
    entry = agents.resolve_pending_action(ROOT, agent_id, request_id, approve, note)
    return {**entry, "dispatched": agent_runtime.dispatch_approved(ROOT, entry, agent_id)}


@mcp.tool()
def agent_get_action_log(agent_id: str, status: str = "", limit: int | None = None) -> dict[str, Any]:
    """Inspect recent agent action decisions, optionally filtered by status."""
    limit = tuning.current("tools.action_log_limit") if limit is None else limit
    return agents.get_action_log(ROOT, agent_id, status, limit)


@mcp.tool()
def agent_add_memory(agent_id: str, text: str, kind: str = "observation", importance: int = 1) -> dict[str, Any]:
    """Store a memory within the agent's memory policy. Lowest-importance entries evict first."""
    return agents.add_memory(ROOT, agent_id, text, kind, importance)


@mcp.tool()
def agent_get_memories(agent_id: str, limit: int | None = None) -> dict[str, Any]:
    """Read recent agent memories."""
    limit = tuning.current("tools.memories_limit") if limit is None else limit
    return agents.get_memories(ROOT, agent_id, limit)


@mcp.tool()
def agent_clear_memories(agent_id: str) -> dict[str, Any]:
    """GM action: erase all memories for an agent."""
    return agents.clear_memories(ROOT, agent_id)


@mcp.tool()
def agent_receive_director_instruction(agent_id: str, instruction: str, director_profile_id: str) -> dict[str, Any]:
    """Deliver an advisory World Director instruction. Requires the Director profile's issue_agent_instruction permission."""
    return agents.receive_director_instruction(ROOT, agent_id, instruction, director_profile_id)


@mcp.tool()
def agent_get_inbox(agent_id: str) -> dict[str, Any]:
    """Read Director instructions delivered to an agent."""
    return agents.get_inbox(ROOT, agent_id)


# ------------------------------------------------------------------- UI blueprints
# UI is declarative data: themes, widgets, screens. Roles limit which field classes a caller may
# change (art: style+media, gm: layout+content+logic, coding: everything). The role argument is
# caller-declared; this server cannot authenticate it. The host must gate review and revoke tools.

@mcp.tool()
def ui_catalog() -> dict[str, Any]:
    """List primitives, data providers, actions, permissions, and role field classes agents may use."""
    return ui.get_catalog(ROOT)


@mcp.tool()
def ui_list(kind: str) -> dict[str, Any]:
    """List UI documents of one kind: theme, widget, or screen."""
    return ui.list_docs(ROOT, kind)


@mcp.tool()
def ui_get(kind: str, doc_id: str) -> dict[str, Any]:
    """Read one UI document (theme, widget, or screen)."""
    return ui.get_doc(ROOT, kind, doc_id)


@mcp.tool()
def ui_create(kind: str, doc_id: str, definition: dict[str, Any], role: str = "", overwrite: bool = False,
              role_token: str | None = None) -> dict[str, Any]:
    """Create a UI document after validation. Fields outside the role's classes are refused. Screens compile on save.
    Once role tokens exist, the role comes from role_token."""
    return ui.create_doc(ROOT, kind, doc_id, definition, role_tokens.resolve(ROOT, role, role_token), overwrite)


@mcp.tool()
def ui_update(kind: str, doc_id: str, patch: dict[str, Any], role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Apply a JSON merge patch (null deletes a key). Changed fields are classified and checked against the role.
    An update that breaks a screen that compiled before is rolled back. Once role tokens exist, the role comes from role_token."""
    return ui.update_doc(ROOT, kind, doc_id, patch, role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def ui_validate(kind: str = "", doc_id: str = "") -> dict[str, Any]:
    """Validate one document, or every document when kind is empty. Reports all errors without writing."""
    return ui.validate(ROOT, kind, doc_id)


@mcp.tool()
def ui_compile(screen_id: str) -> dict[str, Any]:
    """Compile one screen to its manifest: tokens resolved, assets pinned, contrast and focus checked."""
    return ui.compile_screen(ROOT, screen_id)


@mcp.tool()
def ui_compile_all() -> dict[str, Any]:
    """Compile every screen. Failures are reported per screen."""
    return ui.compile_all(ROOT)


@mcp.tool()
def ui_asset_register(asset_id: str, kind: str, source_path: str, license: dict[str, Any], provenance: dict[str, Any],
                      style_tags: list[str] | None = None, role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Stage a UI asset as pending. The source must sit in generated_resources/creative_services/incoming.
    Animated or multi-frame media (GIF, APNG, animated WebP) and files with trailing data are refused.
    Once role tokens exist, the role comes from role_token."""
    acting = role_tokens.resolve(ROOT, role, role_token) or "art"
    return ui_assets.register_asset(ROOT, asset_id, kind, source_path, license, provenance, style_tags, acting)


@mcp.tool()
def ui_asset_get(asset_id: str) -> dict[str, Any]:
    """Read an asset record: status, hash, license, provenance, review history."""
    return ui_assets.get_asset(ROOT, asset_id)


@mcp.tool()
def ui_asset_list(status: str = "", kind: str = "") -> dict[str, Any]:
    """List UI assets, optionally filtered by status or kind."""
    return ui_assets.list_assets(ROOT, status, kind)


@mcp.tool()
def ui_asset_review(asset_id: str, decision: str, notes: str = "", reviewed_by_gm: bool = False,
                    rights_confirmed: bool = False, allow_near_match: bool = False,
                    role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Approve or reject a pending asset after viewing the file. Approval pins the SHA-256.
    Rejection denylists the bytes and the perceptual hash. A near match to a denied image needs
    allow_near_match=true after comparing both. The caller is not authenticated here: the host must
    require human confirmation before it lets this tool run, unless role tokens are on: then a gm role_token is required."""
    role_tokens.require_gm(ROOT, role_token)
    return ui_assets.review_asset(ROOT, asset_id, decision, notes, reviewed_by_gm, rights_confirmed, allow_near_match)


@mcp.tool()
def ui_asset_revoke(asset_id: str, reason: str, reviewed_by_gm: bool = False, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Revoke an approved asset and denylist its bytes. Screens that use it stop compiling.
    The host must require human confirmation before it lets this tool run, unless role tokens are on:
    then a gm role_token is required."""
    role_tokens.require_gm(ROOT, role_token)
    return ui_assets.revoke_asset(ROOT, asset_id, reason, reviewed_by_gm)


@mcp.tool()
def ui_asset_verify(asset_id: str = "") -> dict[str, Any]:
    """Re-hash approved assets against their pinned SHA-256. Mismatches are quarantined. Empty id checks all."""
    return ui_assets.verify_asset(ROOT, asset_id) if asset_id else ui_assets.verify_all(ROOT)


# -------------------------------------------------------------- Steam Input actions
# One action file drives the Godot fallback bindings and the Steam Input manifest.

@mcp.tool()
def input_get_actions() -> dict[str, Any]:
    """Read content/input/actions.json: action sets, sticks, triggers, buttons, and fallback bindings."""
    return input_defs.load(ROOT)


@mcp.tool()
def input_validate_actions() -> dict[str, Any]:
    """Validate the action file. Steam requires action names to be unique across all sets."""
    errors = input_defs.validate(input_defs.load(ROOT))
    return {"ok": not errors, "errors": errors}


@mcp.tool()
def input_update_actions(patch: dict[str, Any]) -> dict[str, Any]:
    """Apply a JSON merge patch (null deletes a key). Invalid results are refused. Regenerates the Steam manifest."""
    return input_defs.update(ROOT, patch)


@mcp.tool()
def input_generate_steam_manifest() -> dict[str, Any]:
    """Write steam_input/game_actions_<app_id>.vdf from the action file. Upload it in Steamworks, Steam Input, Custom."""
    return input_defs.write_vdf(ROOT)

# ---- Lore: a seeded history simulation. Text is derived from simulated facts. ----

@mcp.tool()
def lore_generate(seed: int, years: int | None = None, civ_count: int | None = None, violence: float | None = None,
                  hardship: float | None = None, mythic: float | None = None, races: list[str] | None = None,
                  world_id: str = "main") -> dict[str, Any]:
    """Simulate a world history year by year and save it. The same seed and parameters give the same world.
    Parameters left out take the campaign's lore.default_* values."""
    return lore.generate(ROOT, seed, {"years": years, "civ_count": civ_count, "violence": violence, "hardship": hardship,
                                      "mythic": mythic, "races": races or [], "world_id": world_id})


@mcp.tool()
def lore_advance(years: int, world_id: str | None = None) -> dict[str, Any]:
    """Continue the simulation of a saved world by N years (for example, as the campaign clock moves)."""
    return lore.advance(ROOT, years, world_id)


@mcp.tool()
def lore_summary(world_id: str | None = None) -> dict[str, Any]:
    """Summarize a saved world: active civilizations, rulers, and counts."""
    return lore.summary(lore.load(ROOT, world_id))


@mcp.tool()
def lore_query(kind: str, civ: str | None = None, type: str | None = None, year_from: int | None = None,
               year_to: int | None = None, min_importance: int = 1, figure: str | None = None, site: str | None = None,
               alive_only: bool = False, limit: int | None = None, world_id: str | None = None) -> list[dict[str, Any]]:
    """Query civs, sites, figures, events, wars, or beasts. Events carry a text line built from recorded facts."""
    limit = tuning.current("tools.lore_query_limit") if limit is None else limit
    return lore.query(lore.load(ROOT, world_id), kind, civ, type, year_from, year_to, min_importance, figure, site, alive_only, limit)


@mcp.tool()
def lore_quest_hooks(limit: int | None = None, world_id: str | None = None) -> list[dict[str, Any]]:
    """Quest seeds from history: ruins, feuds, lost heirs, unpunished murders, living beasts."""
    limit = tuning.current("tools.quest_hooks_limit") if limit is None else limit
    return lore.quest_hooks(lore.load(ROOT, world_id), limit)


@mcp.tool()
def lore_sites(world_id: str | None = None) -> list[dict[str, Any]]:
    """Settlements with coordinates (0-1000) for procedural world placement."""
    return lore.sites_export(lore.load(ROOT, world_id))


@mcp.tool()
def lore_seed_agent_memory(agent_id: str, figure_id: str, limit: int | None = None, world_id: str | None = None) -> dict[str, Any]:
    """Give an agent the memories of a historical figure: events witnessed and events heard. Respects the memory policy."""
    limit = tuning.current("tools.lore_memories_limit") if limit is None else limit
    return lore.seed_agent_memories(ROOT, lore.load(ROOT, world_id), agent_id, figure_id, limit)


@mcp.tool()
def lore_director_brief(write: bool = True, world_id: str | None = None) -> dict[str, Any]:
    """Compact world state for the Director. Optionally writes content/lore/director_brief.json."""
    h = lore.load(ROOT, world_id)
    if write:
        lore.write_director_brief(ROOT, h)
    return lore.director_brief(h)


@mcp.tool()
def lore_write_books(year_written: int | None = None, world_id: str | None = None) -> dict[str, Any]:
    """Print in-game books (chronicles, war histories, biographies, gazetteer). A book mentions nothing after year_written.
    Printed books are permanent: existing books are never rewritten, so books printed before a retcon keep the old
    version. Printing in a later year adds new books (ids end in _y<year>) beside the old ones."""
    return lore.write_books(ROOT, lore.load(ROOT, world_id), year_written)


@mcp.tool()
def lore_params_from_genesis(answer: str, base: dict[str, Any] | None = None) -> dict[str, Any]:
    """Map Game Genesis interview text to simulation parameters, with the reason for each rule that fired."""
    return lore.params_from_genesis(answer, base)


@mcp.tool()
def lore_narration_request(min_importance: int | None = None, limit: int | None = None, world_id: str | None = None) -> list[dict[str, Any]]:
    """Events awaiting richer prose. Rewrite each from its facts only, then submit with lore_narration_set."""
    min_importance = tuning.current("lore.local_news_importance") if min_importance is None else min_importance
    limit = tuning.current("tools.narration_limit") if limit is None else limit
    return lore_txt.narration_request(lore.load(ROOT, world_id), min_importance, limit)


@mcp.tool()
def lore_narration_set(narrations: dict[str, str], world_id: str | None = None) -> dict[str, Any]:
    """Store rewritten event prose. Text naming unknown entities or future years is rejected."""
    h = lore.load(ROOT, world_id)
    result = lore_txt.narration_set(h, lore.load_tables(ROOT), narrations)
    lore.save(ROOT, h)
    return result

# ---- Director memory: wings, rooms, and entries with recall ranked by match, importance, and recency. ----

@mcp.tool()
def director_memory_remember(director_id: str, wing: str, room: str, text: str, importance: int | None = None, tick: int = 0,
                             tags: list[str] | None = None, links: list[str] | None = None, pinned: bool = False,
                             caller: str | None = None, token: str | None = None) -> dict[str, Any]:
    """Store one fact. Wing is a domain (a civ id, world, a plot). Room is a topic. Links are entity ids such as fig_0001.
    Pass caller (and token for an enforced wing) to be checked against wing readers."""
    importance = tuning.current("director.decision_importance") if importance is None else importance
    return dmem.remember(ROOT, director_id, wing, room, text, importance, tick, tags, links, "decision", None, pinned, caller, token)


@mcp.tool()
def director_memory_recall(director_id: str, query: str = "", wing: str | None = None, room: str | None = None,
                           link: str | None = None, limit: int = 8, now: int | None = None, semantic: bool = True,
                           caller: str | None = None, token: str | None = None) -> dict[str, Any]:
    """Recall entries. Keywords are stemmed and weighted by rarity. Entity ids in the query count as links.
    With an embeddings route and embedded entries, meaning-based similarity joins the score (mode "semantic").
    Falls back to keywords when no route exists or the endpoint fails (mode "keyword", with the reason)."""
    embed, model, note = None, "", None
    if semantic:
        try:
            pair = embeddings.endpoint_embedder(ROOT)
            if pair:
                embed, model = pair
        except Exception as exc:  # noqa: BLE001 report, then fall back
            note = f"embeddings unavailable: {exc}"
    try:
        hits = dmem.recall(ROOT, director_id, query, wing, room, link, limit, now, caller=caller, embedder=embed, model_id=model, token=token)
    except OSError as exc:
        note = f"embeddings unavailable: {exc}"
        hits = dmem.recall(ROOT, director_id, query, wing, room, link, limit, now, caller=caller, token=token)
        embed = None
    mode = "semantic" if embed is not None and any("similarity" in h for h in hits) else "keyword"
    return {"mode": mode, "note": note, "hits": hits}


@mcp.tool()
def director_memory_embed(director_id: str, limit: int | None = None) -> dict[str, Any]:
    """Embed entries that lack a vector, through the loopback "embeddings" model route. Repeat until remaining is 0."""
    limit = tuning.current("tools.embed_limit") if limit is None else limit
    pair = embeddings.endpoint_embedder(ROOT)
    if pair is None:
        return {"configured": False, "message": "No embeddings route. Register a loopback endpoint and set_route 'embeddings'."}
    return {"configured": True, **dmem.embed_missing(ROOT, director_id, pair[0], pair[1], limit)}


@mcp.tool()
def director_memory_restrict(director_id: str, wing: str, readers: list[str] | None = None, enforce: bool = False) -> dict[str, Any]:
    """Limit a wing to the listed readers. Omit readers to lift the limit.
    With enforce, each reader receives a secret token, shown once and stored hashed. Every caller of that wing,
    the owner included, must then pass caller and token. Without enforce, caller ids are labels only.
    Run again to rotate tokens. Hand each token only to its agent."""
    return dmem.restrict_wing(ROOT, director_id, wing, readers, enforce)


@mcp.tool()
def director_memory_map(director_id: str, caller: str | None = None, token: str | None = None) -> dict[str, Any]:
    """List wings and rooms with entry counts and gists. Read this first, then recall within one room."""
    return dmem.palace_map(ROOT, director_id, caller, token)


@mcp.tool()
def director_memory_forget(director_id: str, entry_id: str, caller: str | None = None, token: str | None = None) -> dict[str, Any]:
    """Delete one entry."""
    return dmem.forget(ROOT, director_id, entry_id, caller, token)


@mcp.tool()
def director_memory_pin(director_id: str, entry_id: str, pinned: bool = True, caller: str | None = None,
                        token: str | None = None) -> dict[str, Any]:
    """Pinned entries never fold into a gist."""
    return dmem.set_pinned(ROOT, director_id, entry_id, pinned, caller, token)


@mcp.tool()
def director_memory_eval(director_id: str | None = None, cases: list[dict[str, Any]] | None = None, k: int | None = None) -> dict[str, Any]:
    """Score recall quality (recall@k, MRR) for keyword and, with an embeddings route, semantic mode.
    Without cases, runs a built-in paraphrase set in a throwaway palace. With cases
    ([{"query": str, "expected": [entry ids]}]) and director_id, scores that real palace without changing it."""
    k = tuning.current("tools.eval_k") if k is None else k
    pair = embeddings.endpoint_embedder(ROOT)
    embed, model = pair if pair else (None, "")
    if cases is None:
        return memory_eval.evaluate_builtin(k, embed, model)
    if not director_id:
        raise ValueError("director_id is required with custom cases")
    return memory_eval.evaluate(ROOT, director_id, cases, k, embed, model)


@mcp.tool()
def director_think(director_id: str = "default_director", max_batches: int | None = None) -> dict[str, Any]:
    """One reasoning pass. Reads observation batches from Godot, files them in Director memory, recalls related
    memories and the lore brief, asks the world_director model route for a decision, validates it, and writes it
    for Godot to apply. Without a route it observes only. Run tools/director_loop.py to repeat this automatically."""
    max_batches = tuning.current("director.max_batches") if max_batches is None else max_batches
    return director_brain.think(ROOT, director_id, max_batches, *_director_models(director_id))


def _director_models(director_id: str) -> tuple:
    chat, model = None, ""
    pair = director_brain.chat_caller(ROOT, director_brain.load_profile(ROOT, director_id))
    if pair:
        chat, model = pair
    embed, embed_model = None, ""
    try:
        epair = embeddings.endpoint_embedder(ROOT)
        if epair:
            embed, embed_model = epair
    except ValueError:
        pass
    return chat, model, embed, embed_model


@mcp.tool()
def director_bridge_status() -> dict[str, Any]:
    """Pending observation batches, unapplied decisions, rejected files, and the last decisions."""
    return director_brain.status(ROOT)


@mcp.tool()
def retcon_propose(type: str, target: str, new: Any, field: str | None = None, reason: str = "",
                   witnesses: list[str] | None = None, props: list[str] | None = None, large: bool = False,
                   world_id: str | None = None) -> dict[str, Any]:
    """Propose a change to canon that some witnesses will not follow (a Mandela effect). Types:
    rename (lore entity id; at most 3 character edits), detail (event id + field cause|deed|casus|kind|what),
    event_year (event id; move 1-2 years if history stays valid), text (key from content/canon/texts.json).
    Witnesses are agent ids that keep the old version. Props are GM-attested in-game residue.
    The proposal is pending until the GM approves it with retcon_review."""
    return retcon.propose(ROOT, type, target, new, field, reason, witnesses, props, "tool", large, world_id)


@mcp.tool()
def retcon_review(retcon_id: str, decision: str, reviewed_by_gm: bool = False, notes: str = "",
                  role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Approve or reject a pending retcon. Approval changes canon, rewrites the memories of
    non-witness agents, keeps printed books and witnesses as residue, and refuses if no residue would survive.
    Once role tokens exist, a gm role_token is required."""
    role_tokens.require_gm(ROOT, role_token)
    return retcon.review(ROOT, retcon_id, decision, reviewed_by_gm, notes)


@mcp.tool()
def retcon_list(status: str | None = None) -> dict[str, Any]:
    """List retcons (pending, applied, rejected), the pause flag, and the daily limit."""
    return retcon.listing(ROOT, status)


@mcp.tool()
def retcon_pause(paused: bool, max_per_day: int | None = None, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Pause or resume retcons and set the daily limit (0-20)."""
    role_tokens.require_gm(ROOT, role_token)
    return retcon.set_paused(ROOT, paused, max_per_day)


@mcp.tool()
def canon_state() -> dict[str, Any]:
    """Current canon overrides that Godot reads (content/canon/state.json), and the retconnable game texts."""
    return {"state": retcon.state(ROOT), "texts": retcon.texts(ROOT)}


@mcp.tool()
def agent_think() -> dict[str, Any]:
    """One pass of the NPC agent runtime. Reads observation batches from Godot, records them as agent memories,
    asks each assigned agent's model route for actions and a spoken reply, gates every action through its
    control mode, and sends accepted actions to Godot. NPCs without an agent or a model keep their component AI.
    Run tools/agent_loop.py to repeat this automatically."""
    return agent_runtime.think(ROOT, lambda profile: agent_runtime.chat_caller(ROOT, profile))


@mcp.tool()
def agent_bridge_status() -> dict[str, Any]:
    """Pending NPC observation batches, unapplied commands, and rejected files."""
    return agent_runtime.status(ROOT)


@mcp.tool()
def npc_take_control(entity_id: str, reason: str, timeout_sec: float | None = None, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY, and only when direct control is necessary. Takes an NPC away from its agent and its component AI.
    The reason is logged and told to the agent on release. Control ends by itself after timeout_sec (agents.gm_control_timeout; limits in agents.gm_control_timeout_range)."""
    role_tokens.require_gm(ROOT, role_token)
    return agent_runtime.gm_take_control(ROOT, entity_id, reason, timeout_sec)


@mcp.tool()
def npc_command(entity_id: str, action: str, args: dict[str, Any] | None = None, mode: str = "queue",
                role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Add an action to a controlled NPC's queue: move {x, y | toward}, attack {target},
    speak {text, vocalize, emote, voice}, wait {seconds}, or a game action. mode "now" interrupts and goes first.
    The queue runs in order with the in-progress item on top, and survives saves and checkpoints.
    Godot refuses it unless npc_take_control is active for that NPC."""
    role_tokens.require_gm(ROOT, role_token)
    return agent_runtime.gm_command(ROOT, entity_id, action, args, mode)


@mcp.tool()
def npc_queue(entity_id: str, op: str, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. op "skip" drops the in-progress action; "clear" empties the NPC's GM action queue."""
    role_tokens.require_gm(ROOT, role_token)
    return agent_runtime.gm_queue(ROOT, entity_id, op)


@mcp.tool()
def npc_status() -> dict[str, Any]:
    """GM-controlled NPCs as Godot last reported them: reason, idle time left, and the action queue (in-progress first)."""
    return agent_runtime.npc_status(ROOT)


@mcp.tool()
def npc_cast(role_id: str, entity_id: str, blueprint_id: str | None = None, agent_id: str | None = None, name: str | None = None,
             position: list[float] | None = None, control_mode: str | None = None, spawn: bool = False,
             schedule: dict[str, Any] | None = None, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Fit an agent into a role (content/roles) and an avatar entity. Creates the agent from the role, or
    reuses agent_id. spawn=true also spawns the avatar in Godot from its blueprint at position [x, y]. schedule
    (see schedule_assign) gives the avatar a daily routine."""
    role_tokens.require_gm(ROOT, role_token)
    return casting.cast(ROOT, role_id, entity_id, blueprint_id, agent_id, name, position, control_mode, spawn, schedule)


@mcp.tool()
def npc_uncast(entity_id: str, despawn: bool = False, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Remove an avatar's agent, returning it to component AI. despawn=true also removes the avatar."""
    role_tokens.require_gm(ROOT, role_token)
    return casting.uncast(ROOT, entity_id, despawn)


@mcp.tool()
def npc_roles() -> list[dict[str, Any]]:
    """Roles available for casting (content/roles)."""
    return casting.list_roles(ROOT)


@mcp.tool()
def npc_release(entity_id: str, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Return an NPC to its agent (or component AI). The agent remembers what its body did meanwhile."""
    role_tokens.require_gm(ROOT, role_token)
    return agent_runtime.gm_release(ROOT, entity_id)


@mcp.tool()
def feedback_list(status: str | None = None, kind: str | None = None, limit: int | None = None) -> dict[str, Any]:
    """Player messages to the GM (bug, issue, question, request, idea), newest first, with counts by status.
    Files new messages from the game first."""
    limit = tuning.current("tools.feedback_limit") if limit is None else limit
    return feedback.list_items(ROOT, status, kind, limit)


@mcp.tool()
def feedback_get(item_id: str) -> dict[str, Any]:
    """One player message with its context: scene, build, player position, recent events, latest checkpoint."""
    return feedback.get(ROOT, item_id)


@mcp.tool()
def feedback_reply(item_id: str, text: str, status: str = "answered", role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Answer a player. The reply appears in game as an announcement. Sets the status (default answered)."""
    role_tokens.require_gm(ROOT, role_token)
    return feedback.reply(ROOT, item_id, text, status)


@mcp.tool()
def feedback_update(item_id: str, status: str, note: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Set a message's status: open, acknowledged, answered, resolved, wont_fix."""
    role_tokens.require_gm(ROOT, role_token)
    return feedback.update(ROOT, item_id, status, note)


@mcp.tool()
def worldgen_rules_get() -> dict[str, Any]:
    """The rules GMRegions generates regions from: region size, biomes (noise range, ground, dungeon_chance,
    scatter, encounters, loot), and dungeon settings."""
    return worldgen.get_rules(ROOT)


@mcp.tool()
def worldgen_rules_validate(rules: dict[str, Any]) -> dict[str, Any]:
    """Check rules without saving. Placement entries: {blueprint, count: [min, max], where: open|room|near_wall, min_spacing}."""
    problems = worldgen.validate_rules(ROOT, rules)
    return {"valid": not problems, "problems": problems}


@mcp.tool()
def worldgen_rules_save(rules: dict[str, Any], role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Replace the rules (gm or coding role). Frozen regions keep their layout; only new regions use the change."""
    return worldgen.save_rules(ROOT, rules, role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def region_list(world_id: str) -> list[dict[str, Any]]:
    """Frozen regions of a world: key, biome, kind (overworld, dungeon, sea, or level), place name, visited, spawn
    count, whether it is a settlement, buildings, road exits, resident slots (total and filled), elevation, coast and
    river edges, landmark, depth (levels are r_<x>_<y>_d<depth>), and levels below."""
    return worldgen.list_regions(ROOT, world_id)


@mcp.tool()
def region_get(world_id: str, key: str) -> dict[str, Any]:
    """One frozen region manifest (walls, rooms, doors, entrances, spawns, grid, buildings, roads, residents, terrain,
    landmark, stairs). A level below a dungeon or cave has the key r_<x>_<y>_d<depth>."""
    return worldgen.get_region(ROOT, world_id, key)


@mcp.tool()
def region_preview(world_id: str, key: str) -> str:
    """A region as text: # wall, . open, + entrance, D doorway, letters for spawns."""
    return worldgen.preview(worldgen.get_region(ROOT, world_id, key))


@mcp.tool()
def region_discard(world_id: str, key: str, role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Delete an unvisited region so it regenerates under the current rules (gm role). Visited regions are refused."""
    return worldgen.discard_region(ROOT, world_id, key, role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def region_pregenerate(world_id: str, seed: int, x0: int, y0: int, x1: int, y1: int) -> dict[str, Any]:
    """Generate and freeze up to 400 regions without visiting them, through headless Godot (needs GODOT)."""
    return worldgen.pregenerate(ROOT, world_id, seed, x0, y0, x1, y1)


@mcp.tool()
def region_populate(world_id: str, key: str | None = None, campaign: str | None = None, role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Fill the resident slots of unvisited settlement regions (one region by key, or every region of the
    world) with characters generated from each slot's template. The template must be approved for the campaign.
    Each character gets a sheet, a look that fits the template's or campaign's tags, and a place in the campaign's
    pool; in the game the resident spawns as that character, and npc_cast_from_pool with the slot id as entity_id
    puts an agent in it. Pregenerate first (region_pregenerate): a region a player has visited is skipped."""
    return worldgen.populate(ROOT, world_id, role_tokens.resolve(ROOT, role, role_token), key, campaign)


@mcp.tool()
def quest_templates_get() -> dict[str, Any]:
    """The quest kinds residents offer (content/quests/templates.json): title, pitch, which roles give them, the
    target they look for near the giver (camp, levels, settlement, relic, beast), objectives, reward, time limit."""
    return quests.get_templates(ROOT)


@mcp.tool()
def quest_templates_save(templates: dict[str, Any], role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Replace the quest templates (gm or coding role). Refused with the problems listed when they do not validate."""
    return quests.save_templates(ROOT, templates, role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def quest_list(state: str = "") -> dict[str, Any]:
    """The quests in the running game as Godot last reported them: giver, objectives with progress, reward,
    state (offered, active, done, failed, declined, abandoned). state filters."""
    return quests.live_quests(ROOT, state)


@mcp.tool()
def quest_offer(giver: str, kind: str = "", role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM or Director: have a resident (its entity id, such as res_0_0_4) prepare a quest offer, of one kind or any
    kind its role may give. The player hears it on talking to the giver. The resident's region must be loaded."""
    return quests.offer(ROOT, giver, kind, role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def schedule_routines_get() -> dict[str, Any]:
    """Suggested daily routines per resident role and the town events (content/schedules/routines.json). A routine is
    advice the NPC's agent may change as needed; a mandatory event is one the NPC must make a best effort to attend."""
    return quests.get_routines(ROOT)


@mcp.tool()
def schedule_routines_save(routines: dict[str, Any], role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Replace the routines and events (gm or coding role). Every routine must cover the whole day."""
    return quests.save_routines(ROOT, routines, role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def schedule_assign(entity_id: str, routine: str = "", places: dict[str, Any] | None = None,
                    blocks: list[dict[str, Any]] | None = None, clear: bool = False, role: str = "",
                    role_token: str | None = None) -> dict[str, Any]:
    """GM or Director: give any entity an agent can control a daily schedule, or clear it (clear=true).
    routine: a routine id from schedule_routines_get; it is also the entity's role for town events. blocks: the
    entity's own time blocks [{from, to, at, doing}] instead, covering the whole day. places: {name: [x, y] | [x, y,
    w, h] | [[x, y], ...] | building id}; names blocks use but places lacks fall back to the town, then to where
    the entity stood when first scheduled. The agent may still change its day as needed; mandatory events apply."""
    return quests.assign_schedule(ROOT, role_tokens.resolve(ROOT, role, role_token), entity_id, routine, places, blocks, clear)


@mcp.tool()
def sheet_award(entity_id: str, amount: float, reason: str = "", role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM or Director: give a character in the game experience (its sheet's system decides what levels and points
    follow). The game reports experience_gained and level_up; the agent's living sheet syncs from the game."""
    r = role_tokens.resolve(ROOT, role, role_token)
    if r not in ("gm", "director"):
        raise PermissionError("Only the gm or director role awards experience")
    if not 0 < float(amount) <= 1e6:
        raise ValueError("amount must be above 0 and at most 1000000")
    cmd = {"kind": "gm_award", "entity_id": agents._safe_id(entity_id), "amount": float(amount), "reason": str(reason)[:80]}
    return {"queued": agent_runtime.write_commands(ROOT, [cmd]), "command": cmd}


@mcp.tool()
def sheet_advance_decide(entity_id: str, approve: bool, index: int = 0, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Approve or reject a raise an agent asked for, when its system's advancement.approval is "gm". The
    agent's state lists waiting raises (sheet.progress.pending); index picks one. Approval re-checks the price."""
    role_tokens.require_gm(ROOT, role_token)
    cmd = {"kind": "gm_advance", "entity_id": agents._safe_id(entity_id), "op": "approve" if approve else "reject", "index": int(index)}
    return {"queued": agent_runtime.write_commands(ROOT, [cmd]), "command": cmd}


@mcp.tool()
def clock_set(op: str, day: int | None = None, hour: int | None = None, minute: int = 0,
              minutes_per_second: float | None = None, role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Change game time: op set (day from 1, hour, minute), rate (game minutes per real second; 1 makes a
    day last 24 real minutes), pause, or run."""
    return quests.clock(ROOT, role_tokens.resolve(ROOT, role, role_token), op, day, hour, minute, minutes_per_second)


@mcp.tool()
def sheet_systems() -> list[dict[str, Any]]:
    """Character sheet systems (content/characters/systems): attributes, generation method, check style."""
    return characters.list_systems(ROOT)


@mcp.tool()
def sheet_system_get(system_id: str) -> dict[str, Any]:
    """One sheet system: attributes, generation, skills, archetypes, trackers, derived formulas, component mapping, checks."""
    return characters.get_system(ROOT, system_id)


@mcp.tool()
def sheet_system_validate(system: dict[str, Any]) -> dict[str, Any]:
    """Check a sheet system without saving: formulas, names, component fields, generation, and the check rule."""
    problems = characters.validate_system(ROOT, system)
    return {"valid": not problems, "problems": problems}


@mcp.tool()
def sheet_system_save(system: dict[str, Any], role: str = "", overwrite: bool = False, role_token: str | None = None) -> dict[str, Any]:
    """Save a sheet system (gm or coding role). generation.method: dice (dice, e.g. 4d6dl1), array (values), point_buy
    (base, budget), or manual; any method may add pool, cap, floor, assign {attr: points}, transfers [[from, to, n]].
    Leftover pool points go to the first unassigned attribute up to cap."""
    return characters.save_system(ROOT, system, role_tokens.resolve(ROOT, role, role_token), overwrite)


@mcp.tool()
def tuning_list(prefix: str = "", campaign: str = "") -> list[dict[str, Any]]:
    """Every tunable value (docs/TUNING.md) under a key prefix, for a campaign (default: the active one):
    key, value, default, whether the campaign overrides it, type, limits, unit, and meaning. Groups include
    agents., items., inventory., schedules., quests., clock., regions., worldgen., ui., director., limits.,
    and components.<type>.<field> (the component schema defaults)."""
    return tuning.list_values(ROOT, prefix, campaign or None)


@mcp.tool()
def tuning_set(key: str, value: Any, role: str = "", campaign: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM: override one value for a campaign. Checked against its type and limits. The running game picks it
    up within a second (tuning.poll_seconds); most values apply at once, a few (named in the doc) at the next
    start. Item and inventory rules, tiers, bag and chest sizes, and weight formulas live in rules modules
    (rules_module_save); one entity's own values change with entity_configure."""
    return tuning.set_value(ROOT, key, value, role_tokens.resolve(ROOT, role, role_token), campaign or None)


@mcp.tool()
def tuning_reset(key: str, role: str = "", campaign: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM: drop a campaign's override, back to the registry's value."""
    return tuning.reset(ROOT, key, role_tokens.resolve(ROOT, role, role_token), campaign or None)


@mcp.tool()
def entity_configure(entity_id: str, component: str, values: dict[str, Any], role: str = "",
                     role_token: str | None = None) -> dict[str, Any]:
    """GM: change one live entity's component values, keeping its state, and save them with it: a bigger pack
    or chest (inventory grid), another carry weight or module, a faster guard (movement speed). Only the
    fields given change; each is checked against the component schema. The game reports gm_configure.result."""
    if role_tokens.resolve(ROOT, role, role_token) != "gm":
        raise PermissionError("Only the gm role configures entities")
    if not values:
        raise ValueError("values must name at least one field")
    errors = [e for e in _validate_component(component, values) if "required" not in e.lower() and "missing" not in e.lower()]
    if errors:
        return {"queued": False, "validation_errors": errors}
    cmd = {"kind": "gm_configure", "entity_id": agents._safe_id(entity_id), "component": _safe_segment(component), "values": values}
    return {"queued": agent_runtime.write_commands(ROOT, [cmd]), "command": cmd}


@mcp.tool()
def rules_modules_list(kind: str = "") -> list[dict[str, Any]]:
    """Rules modules (content/rules/<kind>): pieces of game rules sheet systems pick by name in their `modules`.
    kind: effects (the magic effect library), items (tiers, bases and their art, affixes, uniques,
    identification, durability), or inventory (the grid, turning, carry weight, bags, containers); empty: all."""
    return rules_modules.list_modules(ROOT, kind)


@mcp.tool()
def rules_module_get(kind: str, module_id: str) -> dict[str, Any]:
    """One rules module, with the sheet systems that use it."""
    module = rules_modules.get(ROOT, kind, module_id)
    return {"module": module, "used_by": [s.get("system_id") for s in rules_modules.used_by(ROOT, kind, module_id)]}


@mcp.tool()
def rules_module_validate(kind: str, module: dict[str, Any]) -> dict[str, Any]:
    """Check a rules module without saving: ids, effects, formulas, and fit with the systems that use it."""
    problems = rules_modules.validate(ROOT, kind, module)
    return {"valid": not problems, "problems": problems}


@mcp.tool()
def rules_module_save(kind: str, module: dict[str, Any], role: str = "", overwrite: bool = False,
                      role_token: str | None = None) -> dict[str, Any]:
    """Save a rules module (gm or coding role). A system uses it once its `modules` names it (sheet_system_save).
    Every feature has an `enabled` switch (identification, durability), so a campaign can turn one off. The
    game reads modules at start; restart it to pick up a change."""
    return rules_modules.save(ROOT, kind, module, role_tokens.resolve(ROOT, role, role_token), overwrite)


@mcp.tool()
def item_generate(module_id: str, item_level: int = 1, seed: str = "preview", base: str = "", kinds: list[str] | None = None,
                  tier: str = "", count: int = 1) -> list[dict[str, Any]]:
    """Preview items an items module makes, as the game would make them for the same seed: each item and the
    lines a player reads about it once identified. kinds: base kinds (default all but consumables); tier: force one."""
    module = rules_modules.get(ROOT, "items", module_id)
    effects = rules_modules.get(ROOT, "effects", str(module.get("effects", "")))
    out = []
    for i in range(max(1, min(int(count), 20))):
        item = item_rules.generate(module, item_level, f"{seed}:{i}", base, kinds, tier)
        if item:
            out.append({"item": item, "text": item_rules.describe({**item, "identified": True}, module, effects)})
    return out


@mcp.tool()
def item_shape(items_module: str, base: str, inventory_module: str = "") -> dict[str, Any]:
    """The cells a base item covers on a grid inventory, unturned, from its approved art's alpha channel:
    rows of "#" (covered) and "." (free). inventory_module sets the cell size (default: the first system using
    the items module). Turned shapes come from the same art in the game, at any angle the module allows."""
    module = rules_modules.get(ROOT, "items", items_module)
    found = next((b for b in module.get("bases", []) if b.get("id") == base), None)
    if found is None:
        raise ValueError(f"{items_module} has no base {base}")
    if not found.get("art"):
        raise ValueError(f"{base} has no art; it takes the inventory module's default_cells rectangle")
    inv_id = inventory_module or next(((s.get("modules") or {}).get("inventory") for s in rules_modules.used_by(ROOT, "items", items_module)
                                       if (s.get("modules") or {}).get("inventory")), "")
    if not inv_id:
        raise ValueError("name an inventory_module; no system pairs one with this items module")
    inv = rules_modules.get(ROOT, "inventory", inv_id)
    cell = int(inv["grid"]["cell_px"])
    return {"base": base, "art": found["art"], "inventory": inv_id, "cell_px": cell,
            **inventory_rules.shape(inventory_rules.art_bytes(ROOT, found["art"]), cell)}


@mcp.tool()
def item_give(entity_id: str, item: dict[str, Any] | None = None, module_id: str = "", item_level: int = 1, base: str = "",
              kinds: list[str] | None = None, tier: str = "", seed: str = "", take_uid: str = "", role: str = "",
              role_token: str | None = None) -> dict[str, Any]:
    """GM or Director: put an item in a character's inventory (a reward, a plant, a gift), or take one away
    (take_uid). Give a whole item (from item_generate), or let the game generate one: module_id (default the
    character's system's items module), item_level, base, kinds, tier, seed. The game reports gm_item.result."""
    r = role_tokens.resolve(ROOT, role, role_token)
    if r not in ("gm", "director"):
        raise PermissionError("Only the gm or director role gives items")
    eid = agents._safe_id(entity_id)
    if take_uid:
        cmd: dict[str, Any] = {"kind": "gm_item", "entity_id": eid, "op": "take", "uid": str(take_uid)[:40]}
    elif item:
        cmd = {"kind": "gm_item", "entity_id": eid, "op": "give", "item": item}
    else:
        gen: dict[str, Any] = {"item_level": max(1, min(int(item_level), item_rules.MAX_LEVEL))}
        if module_id:
            rules_modules.get(ROOT, "items", module_id)
            gen["module"] = module_id
        for k, v in (("base", base), ("tier", tier), ("seed", seed)):
            if v:
                gen[k] = str(v)
        if kinds:
            gen["kinds"] = [str(k) for k in kinds]
        cmd = {"kind": "gm_item", "entity_id": eid, "op": "give", "generate": gen}
    return {"queued": agent_runtime.write_commands(ROOT, [cmd]), "command": cmd}


@mcp.tool()
def combat_preview(agent_id: str, weapon: str = "", worn: list[str] | None = None) -> dict[str, Any]:
    """d20 combat numbers for a living character (docs/COMBAT.md): armor class, attack and damage bonus, damage dice,
    proficiency, and save bonuses. weapon and worn name bases of the system's items module, to try gear on paper."""
    import rules_modules as rm
    sheet = characters.load_living(ROOT, agents._safe_id(agent_id))
    if sheet is None:
        raise ValueError(f"{agent_id} has no living sheet")
    system = characters.get_system(ROOT, sheet["system_id"])
    mods = system.get("modules") or {}
    if not mods.get("combat"):
        return {"combat": None, "detail": f"{sheet['system_id']} has no combat module"}
    bases = {b["id"]: b for b in rm.get(ROOT, "items", mods["items"]).get("bases", [])} if mods.get("items") else {}
    eff = characters.effective(sheet)
    profs = sheet.get("proficiencies") or next((a.get("proficiencies", {}) for a in system.get("archetypes", []) if a.get("id") == sheet.get("archetype")), {})
    unknown = [b for b in [weapon] + list(worn or []) if b and b not in bases]
    if unknown:
        raise ValueError(f"unknown bases: {unknown}")
    return combat.summary(rm.get(ROOT, "combat", mods["combat"]), eff, [bases[b] for b in worn or []], bases.get(weapon), profs)


@mcp.tool()
def spell_validate(module_id: str, spell: dict[str, Any]) -> dict[str, Any]:
    """Check a spell against a magic module (docs/MAGIC.md): its effects, parameters, delivery, shape, and saves."""
    problems = magic.validate(ROOT, module_id, spell)
    return {"valid": not problems, "problems": problems}


@mcp.tool()
def spell_save(module_id: str, spell: dict[str, Any], role: str = "", overwrite: bool = False,
               role_token: str | None = None) -> dict[str, Any]:
    """GM: write a spell into a magic module. Characters learn it through spell_grant, an archetype, or a template.
    Restart the game after saving (rules modules load at start)."""
    return magic.save_spell(ROOT, module_id, spell, role_tokens.resolve(ROOT, role, role_token), overwrite)


@mcp.tool()
def spell_preview(module_id: str, spell: dict[str, Any] | str, agent_id: str = "") -> dict[str, Any]:
    """A spell's cost and school, by definition or by id. With agent_id (a living character), also its chance to
    cast it, what a failure costs, its resource, whether it can pay, and the spellmaking price."""
    sheet = characters.load_living(ROOT, agents._safe_id(agent_id)) if agent_id else None
    if agent_id and sheet is None:
        raise ValueError(f"{agent_id} has no living sheet")
    return magic.preview(ROOT, module_id, spell, characters.effective(sheet) if sheet else None)


@mcp.tool()
def spell_grant(entity_id: str, spell_id: str, revoke: bool = False, role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM or Director: teach a live character a spell of its system's magic module, or take it away (revoke).
    The game reports gm_spell.result."""
    r = role_tokens.resolve(ROOT, role, role_token)
    if r not in ("gm", "director"):
        raise PermissionError("Only the gm or director role grants spells")
    if not re.match(r"^[a-z][a-z0-9_]{0,47}$", str(spell_id)):
        raise ValueError("spell_id must be lowercase letters, digits, underscores")
    cmd = {"kind": "gm_spell", "entity_id": agents._safe_id(entity_id), "op": "revoke" if revoke else "grant", "spell": spell_id}
    return {"queued": agent_runtime.write_commands(ROOT, [cmd]), "command": cmd}


@mcp.tool()
def crafting_generate(system_id: str, what: str = "ingredients", count: int = 12, seed: str = "gm", save: bool = False,
                      role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Generate crafting content for a sheet system (docs/CRAFTING.md). what: "ingredients" (new ingredient bases:
    names, effects, potencies, level, value, biomes; every effect lands on enough ingredients to be brewable; they
    bring the recipes min_recipes asks for), "recipes" (recipes until every ingredient is in min_recipes), or
    "affixes" (enchantment affix ladders for loot, for effects no affix carries yet). Previews unless save (gm or
    coding role), which appends them to the items and crafting modules. Existing entries never change; edit any
    generated value afterwards with rules_module_save."""
    system = characters.get_system(ROOT, str(system_id))
    r = role_tokens.resolve(ROOT, role, role_token) if save else ""
    return crafting.save_generated(ROOT, system, what, r, seed, count, save)


@mcp.tool()
def crafting_audit(system_id: str) -> dict[str, Any]:
    """Every crafting input of a sheet system (ingredients and the enchanting reagent) with what it is good for,
    the dead ends (fewer than min_uses uses), and each ingredient's recipe count against min_recipes. Saves
    refuse both; crafting_generate what=recipes fills recipe shortfalls."""
    system = characters.get_system(ROOT, str(system_id))
    module, _effects, items_module = crafting.for_system(ROOT, system)
    counts = crafting.recipe_counts(module, items_module)
    need = int(module.get("min_recipes", 0))
    acts = rules_modules._actions_of(ROOT, [system])
    return {"min_uses": int(module.get("min_uses", 1)), "uses": crafting.uses(module, items_module, acts), "dead_ends": crafting.stubs(module, items_module, acts),
            "min_recipes": need, "recipes": counts, "short_of_recipes": {k: v for k, v in counts.items() if v < need},
            "tools": item_rules.tool_uses(items_module, rules_modules.formulas_text(ROOT, [system], items_module),
                                          set().union(*[action_rules.tool_functions_used(a) for a in acts]) if acts else set())}


def _crafting_names(system: dict, agent_id: str, skills: dict[str, int] | None) -> dict[str, float]:
    if agent_id:
        sheet = characters.load_living(ROOT, agents._safe_id(agent_id))
        if sheet is None:
            raise ValueError(f"{agent_id} has no living sheet")
        eff = characters.effective(sheet)
        names = {**{k: float(v) for k, v in eff.get("attributes", {}).items()}, **{k: float(v) for k, v in eff.get("skills", {}).items()}}
        names["level"] = float(eff.get("level", 1))
        return names
    names = {a["id"]: 10.0 for a in system.get("attributes", [])}
    names.update({k["id"]: 0.0 for k in system.get("skills", [])})
    names["level"] = 1.0
    names.update({k: float(v) for k, v in (skills or {}).items()})
    return names


@mcp.tool()
def brew_preview(system_id: str, ingredients: list[str], agent_id: str = "", skills: dict[str, int] | None = None) -> dict[str, Any]:
    """What a set of ingredient bases brews into (docs/CRAFTING.md): effects with magnitude and duration, name,
    value, count, and chance. For a living character (agent_id), or a plain one with the given skills and level
    (skills: {"alchemy": 3, "level": 4})."""
    system = characters.get_system(ROOT, str(system_id))
    module, effects, items_module = crafting.for_system(ROOT, system)
    return crafting.brew(module, effects, items_module, list(ingredients), _crafting_names(system, agent_id, skills))


@mcp.tool()
def enchant_preview(system_id: str, base: str, effect: str = "", potion_ingredients: list[str] | None = None, item_level: int = 1,
                    agent_id: str = "", skills: dict[str, int] | None = None) -> dict[str, Any]:
    """What enchanting (effect) or infusing (the potion potion_ingredients brew) a fresh item of a base makes:
    affixes with magnitudes and layers, name, value, and reagents (docs/CRAFTING.md)."""
    system = characters.get_system(ROOT, str(system_id))
    module, effects, items_module = crafting.for_system(ROOT, system)
    found = next((b for b in items_module.get("bases", []) if b.get("id") == base), None)
    if found is None:
        raise ValueError(f"no base {base}")
    names = _crafting_names(system, agent_id, skills)
    item = {"name": found.get("name", base), "kind": found.get("kind", ""), "item_level": int(item_level), "value": found.get("value", 0), "affixes": []}
    if potion_ingredients:
        potion = crafting.brew(module, effects, items_module, list(potion_ingredients), names)
        return {"potion": potion, "result": crafting.infuse(module, effects, item, potion, names) if potion.get("ok") else potion}
    return crafting.enchant(module, effects, item, effect, names)


@mcp.tool()
def crafting_teach(entity_id: str, enchantments: list[str] | None = None, ingredients: dict[str, list[str]] | None = None,
                   role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM or Director: teach a live character enchantments (effect ids) and ingredient effects ({base: [effect ids]}).
    The game reports gm_crafting.result."""
    r = role_tokens.resolve(ROOT, role, role_token)
    if r not in ("gm", "director"):
        raise PermissionError("Only the gm or director role teaches crafting")
    ok = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
    ench = [str(e) for e in enchantments or []]
    ing = {str(k): [str(e) for e in v] for k, v in (ingredients or {}).items()}
    if not all(ok.match(x) for x in ench + list(ing) + [e for v in ing.values() for e in v]):
        raise ValueError("ids are lowercase letters, digits, underscores")
    cmd = {"kind": "gm_crafting", "entity_id": agents._safe_id(entity_id), "op": "teach", "enchantments": ench, "ingredients": ing}
    return {"queued": agent_runtime.write_commands(ROOT, [cmd]), "command": cmd}


@mcp.tool()
def character_templates(campaign: str | None = None) -> list[dict[str, Any]]:
    """Character templates with status and whether each is approved for the campaign (default: the active lore world)."""
    return characters.list_templates(ROOT, campaign)


@mcp.tool()
def character_template_get(template_id: str) -> dict[str, Any]:
    """One character template."""
    return characters.get_template(ROOT, template_id)


@mcp.tool()
def character_template_validate(template: dict[str, Any]) -> dict[str, Any]:
    """Check a template without saving."""
    problems = characters.validate_template(ROOT, template)
    return {"valid": not problems, "problems": problems}


@mcp.tool()
def character_template_save(template: dict[str, Any], role: str = "", overwrite: bool = False, role_token: str | None = None) -> dict[str, Any]:
    """Draft or edit a template (art, gm, coding, director, or agent role). Fields: template_id, system_id, name,
    archetype, priorities, generation (overrides), level [min, max], skills {pick, ranks}, detail {facets/values:
    {id: [low, high]}, fears, speech, age}, names {race | list}, blueprint_id, faction, goals, gear, reflex_lines.
    Saving returns it to draft; earlier approvals stop counting."""
    return characters.save_template(ROOT, template, role_tokens.resolve(ROOT, role, role_token), overwrite)


@mcp.tool()
def character_submit(kind: str, item_id: str, role: str = "", note: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Submit a template (kind=templates), a character (kind=npcs), or a saved look (kind=looks) for GM review."""
    if kind not in ("templates", "npcs", "looks"):
        raise ValueError("kind must be templates, npcs, or looks")
    return characters.submit(ROOT, kind, item_id, role_tokens.resolve(ROOT, role, role_token), note)


@mcp.tool()
def character_template_review(template_id: str, samples: int | None = None, seed: int = 1) -> dict[str, Any]:
    """What the GM reviews: validation, sample characters with stats and briefs, and attribute ranges across samples."""
    samples = tuning.current("tools.review_samples") if samples is None else samples
    return characters.review_template(ROOT, template_id, samples, seed)


@mcp.tool()
def character_decide(kind: str, item_id: str, decision: str, campaign: str | None = None, note: str = "",
                     role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. kind: templates, npcs, or looks. decision: approve (for the campaign), promote (global pool),
    reject, quarantine, or release. Approval pins the content hash; any later edit needs approval again."""
    if kind not in ("templates", "npcs", "looks"):
        raise ValueError("kind must be templates, npcs, or looks")
    return characters.decide(ROOT, kind, item_id, decision, role_tokens.resolve(ROOT, role, role_token), campaign, note)


@mcp.tool()
def npc_generate(template_id: str, count: int = 1, seed: int = 1, campaign: str | None = None,
                 generation: dict[str, Any] | None = None, preview: bool = False, role: str = "",
                 role_token: str | None = None, look_id: str = "") -> dict[str, Any]:
    """Generate characters from a template approved for the campaign. They are saved as drafts for GM review.
    generation overrides the roll method for this batch (for example {"method": "dice", "dice": "4d6dl1",
    "pool": 4, "cap": 18, "assign": {"STR": 2}}). preview=true returns full characters without saving.
    Each character gets a look matching its described traits; look_id gives them an approved saved look instead."""
    return characters.generate(ROOT, template_id, count, seed, campaign, generation,
                               role_tokens.resolve(ROOT, role, role_token), preview, look_id)


@mcp.tool()
def npc_pool(campaign: str | None = None, system_id: str = "", archetype: str = "", faction: str = "", text: str = "",
             include_drafts: bool = False) -> list[dict[str, Any]]:
    """Characters this campaign may cast: approved for it or promoted to the global pool. Filters narrow it."""
    return characters.pool(ROOT, campaign, system_id, archetype, faction, text, include_drafts)


@mcp.tool()
def npc_get(npc_id: str) -> dict[str, Any]:
    """One character with its full sheet and the brief its agent would play from."""
    npc = characters.get_npc(ROOT, npc_id)
    return {**npc, "brief": characters.brief({**npc, "journal": {}}, characters.get_system(ROOT, npc["system_id"]))}


@mcp.tool()
def npc_cast_from_pool(npc_id: str, entity_id: str, campaign: str | None = None, agent_id: str | None = None,
                       position: list[float] | None = None, control_mode: str = "autonomous", spawn: bool = False,
                       schedule: dict[str, Any] | None = None, role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Cast an approved character: creates its agent and living sheet, assigns it to the avatar, and with
    spawn=true spawns the avatar with stats, sheet, and effects from the character sheet. schedule (see
    schedule_assign) gives the avatar a daily routine."""
    role_tokens.require_gm(ROOT, role_token)
    return casting.cast_npc(ROOT, npc_id, entity_id, campaign, agent_id, position, control_mode, spawn, schedule)


@mcp.tool()
def character_sheet(agent_id: str) -> dict[str, Any]:
    """An agent's living sheet, assembled from its files: sheet.json (canon; gm and director write it), body.json
    (what the game reports), and the agent's append-only logs (journal folded, recent monologue and activity).
    Returns the sheet and the brief the agent plays from."""
    sheet = characters.load_living(ROOT, agent_id)
    if sheet is None:
        raise ValueError(f"{agent_id} has no living sheet")
    return {"sheet": sheet, "brief": characters.brief(sheet)}


@mcp.tool()
def character_sheet_override(agent_id: str, path: str, value: Any = None, reason: str = "", role: str = "",
                             role_token: str | None = None) -> dict[str, Any]:
    """GM OR DIRECTOR. Override a sheet value (attributes.X, skills.X, trackers.X, detail.facets.X, detail.values.X,
    name) or impose a fact (path "facts", value = the fact). value null removes an override. The agent reads
    these as true and cannot change them."""
    return characters.override(ROOT, agent_id, path, value, reason, role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def character_memory(agent_id: str, text: str = "", importance: int = 3, promote_seq: int | None = None,
                     remove_index: int | None = None, role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM OR DIRECTOR. Curate the significant memories on a character's sheet: add one (text, importance 1-5),
    promote one of the agent's own journal entries by its seq, or remove one by index. The agent cannot write here."""
    return characters.significant_memory(ROOT, agent_id, role_tokens.resolve(ROOT, role, role_token), text, importance,
                                         promote_seq, remove_index)


@mcp.tool()
def character_log(agent_id: str, log: str, limit: int | None = None) -> list[dict[str, Any]]:
    """Read one of an agent's append-only logs: journal (its own notes), monologue (inner thoughts), or activity
    (what it said and did, results, checks). Each entry has a seq."""
    limit = tuning.current("tools.character_log_limit") if limit is None else limit
    return characters.read_log(ROOT, agent_id, log, max(1, min(tuning.current("tools.page_max"), limit)))


@mcp.tool()
def character_log_edit(agent_id: str, log: str, seq: int, text: str | None = None, reason: str = "", role: str = "",
                       role_token: str | None = None) -> dict[str, Any]:
    """GM OR DIRECTOR. Amend a log entry's text, or remove it (omit text). The edit is itself appended to the log.
    Agents can only append; they cannot edit or remove what is written."""
    return characters.edit_log(ROOT, agent_id, log, seq, role_tokens.resolve(ROOT, role, role_token), text, reason)


@mcp.tool()
def appearance_pool(campaign: str | None = None, allow: list[str] | None = None, block: list[str] | None = None) -> dict[str, Any]:
    """The appearance pool the GM curates: the tag list, approved parts per slot with their tags (body, clothing,
    face parts, hair, headwear, accessories), color palettes, proportion morphs (each names the blend shape a 3D
    mesh would use), presets, and parts waiting for review. campaign narrows it to that campaign's tag filter;
    allow/block narrow it to a filter you name."""
    tags = {"allow": allow or [], "block": block or []} if (allow or block) else (
        appearance.campaign_tags(ROOT, characters.campaign_id(ROOT, campaign)) if campaign is not None else None)
    return appearance.summary(ROOT, tags)


@mcp.tool()
def appearance_tag(tag: str, description: str = "", remove: bool = False, role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Add a tag to the appearance tag list (noble, uniform, night_court, ...) or reword it, so parts and
    filters may use it. remove deletes a tag that no part or campaign filter uses."""
    return appearance.set_tag(ROOT, tag, description, role_tokens.resolve(ROOT, role, role_token), remove)


@mcp.tool()
def appearance_campaign_tags(campaign: str | None = None, allow: list[str] | None = None, block: list[str] | None = None,
                             role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Read a campaign's appearance tag filter, or set it (GM ONLY) by passing allow and/or block. A part fits when
    it has no blocked tag and is untagged or shares a tag with allow. The character creator, player offers, look
    approval for the campaign, and templates without their own appearance_tags all obey it. Two empty lists
    remove the filter. A filter that leaves a required slot without parts is refused."""
    camp = characters.campaign_id(ROOT, campaign)
    if allow is None and block is None:
        return {"campaign": camp, "tags": appearance.campaign_tags(ROOT, camp)}
    return appearance.set_campaign_tags(ROOT, camp, allow or [], block or [], role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def appearance_part_get(part_id: str) -> dict[str, Any]:
    """One part of the pool with its draw shapes."""
    part = appearance.get_catalog(ROOT)["parts"].get(part_id)
    if part is None:
        raise ValueError(f"Unknown part: {part_id}")
    return part


@mcp.tool()
def appearance_part_save(part_id: str, part: dict[str, Any], role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """Propose a part for the pool (art, gm, coding, director, or agent role). part: {slot, name, describe,
    tags [from the catalog's tag list; none = fits every setting], matches {trait: [values]}, draw: [shapes]}. A shape is {"shape": circle|rect|polygon|line|arc, coordinates,
    "channel": skin|hair|eyes|primary|secondary or "color": "#rrggbb", optional shade, alpha}, or an approved
    image asset {"texture": asset_id, "rect": [x, y, w, h]} for pre-drawn art. Avatar space: x right, y down,
    head centered at (0, -12). The part is saved as submitted; the GM approves it before any look may use it."""
    return appearance.save_part(ROOT, part_id, part, role_tokens.resolve(ROOT, role, role_token))


@mcp.tool()
def appearance_part_decide(part_id: str, decision: str, note: str = "", role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. approve, reject, or remove a part of the pool."""
    return appearance.decide_part(ROOT, part_id, decision, role_tokens.resolve(ROOT, role, role_token), note)


@mcp.tool()
def appearance_look_check(spec: dict[str, Any] | None = None, random_seed: str = "", campaign: str | None = None) -> dict[str, Any]:
    """Validate a look {parts {slot: part_id}, colors {channel: palette id or #rrggbb}, morphs {id: value}} and
    describe it in words. With random_seed and no spec, returns a random valid look. campaign also applies that
    campaign's tag filter."""
    catalog = appearance.get_catalog(ROOT)
    tags = appearance.campaign_tags(ROOT, characters.campaign_id(ROOT, campaign)) if campaign is not None else None
    if spec is None:
        spec = appearance.random_spec(catalog, dice.rng_for(random_seed or "look", "random"), tags)
    problems = appearance.validate_spec(catalog, spec, tags)
    return {"valid": not problems, "problems": problems, "spec": spec,
            "describe": appearance.describe(catalog, spec) if not problems else ""}


@mcp.tool()
def appearance_looks(campaign: str | None = None, include_waiting: bool = False) -> list[dict[str, Any]]:
    """Saved looks the campaign may use, described in words. include_waiting adds drafts and submissions,
    including looks players offered from the character creator."""
    return characters.looks(ROOT, campaign, include_waiting)


@mcp.tool()
def appearance_look_save(look: dict[str, Any], role: str = "", overwrite: bool = False, role_token: str | None = None) -> dict[str, Any]:
    """Draft a saved look {look_id, name, spec, note} (any authoring role). Submit it with character_submit
    (kind=looks); the GM approves it with character_decide (kind=looks)."""
    return characters.save_look(ROOT, look, role_tokens.resolve(ROOT, role, role_token), overwrite)


@mcp.tool()
def appearance_collect() -> dict[str, Any]:
    """File the looks players offered to the pool from the in-game character creator. Valid ones become
    submitted looks (author "player") awaiting GM review; invalid ones are dropped with the reason."""
    return appearance.collect_submissions(ROOT)


@mcp.tool()
def character_appearance(agent_id: str, spec: dict[str, Any] | None = None, look_id: str = "", campaign: str | None = None,
                         role: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM OR DIRECTOR. Change how a cast character looks (clothes, hair, a new scar) from a spec or an approved
    look. The look must fit the campaign's appearance tags. Updates its sheet and brief, and the avatar in the game."""
    result = characters.set_appearance(ROOT, agent_id, role_tokens.resolve(ROOT, role, role_token), spec, look_id, campaign)
    assignment = agents.find_assignment(ROOT, agent_id)
    queued = agent_runtime.write_commands(ROOT, [{"kind": "gm_appearance", "entity_id": assignment["entity_id"],
                                                  "spec": result["appearance"]}]) if assignment else None
    return {**result, "queued": queued}


@mcp.tool()
def npc_effect(entity_id: str, effect: dict[str, Any] | None = None, remove_id: str = "", role_token: str | None = None) -> dict[str, Any]:
    """GM ONLY. Apply or remove a buff, debuff, or status on an avatar with an effects component. effect:
    {id, name, kind: buff|debuff|status, duration (seconds, 0 = until removed), modifiers: {"movement.speed": {"mul": 0.5},
    "attr.STR": {"add": -2}}, tick: {"health": -1 per second}}. The character's agent sees it on its sheet."""
    role_tokens.require_gm(ROOT, role_token)
    if remove_id:
        cmd = {"kind": "gm_effect", "entity_id": entity_id, "op": "remove", "effect_id": remove_id}
    elif isinstance(effect, dict) and effect.get("id"):
        cmd = {"kind": "gm_effect", "entity_id": entity_id, "op": "add", "effect": effect}
    else:
        raise ValueError("pass effect (with an id) or remove_id")
    return {"queued": agent_runtime.write_commands(ROOT, [cmd])}


@mcp.tool()
def dice_roll(expr: str, seed: str = "gm", label: str = "roll") -> dict[str, Any]:
    """Roll dice: terms like 4d6dl1, 1d20+3, 2d6!+1d4-1 (dl/dh drop, kl/kh keep, ! explodes). Same seed and label, same roll."""
    return dice.roll(expr, dice.rng_for(seed, label))


def _subject(ref: str) -> tuple[dict, str | None]:
    if ref.startswith("agent:"):
        sheet = characters.load_living(ROOT, ref[6:])
        if sheet is None:
            raise ValueError(f"{ref[6:]} has no living sheet")
        return sheet, ref[6:]
    return characters.get_npc(ROOT, ref), None


@mcp.tool()
def character_check(subject: str, attribute: str, skill: str = "", dc: float | None = None, difficulty: int | None = None,
                    bonus: float = 0, seed: str = "gm", label: str = "check") -> dict[str, Any]:
    """Resolve a check for an NPC (npc_id) or a cast agent ("agent:<id>", using its current body, effects, and
    overrides) with its sheet system's rule. Checks on agents are logged on their sheet."""
    sheet, agent = _subject(subject)
    spec = {"attribute": attribute, "skill": skill, "bonus": bonus, **({"dc": dc} if dc is not None else {}),
            **({"difficulty": difficulty} if difficulty is not None else {})}
    result = characters.check(ROOT, sheet, spec, seed, label)
    if agent:
        characters.append_log(ROOT, agent, "activity", {"kind": "check", "text": result["text"], "label": label[:60]}, by="gm")
    return result


@mcp.tool()
def character_opposed(subject_a: str, attribute_a: str, subject_b: str, attribute_b: str, skill_a: str = "",
                      skill_b: str = "", seed: str = "gm", label: str = "opposed") -> dict[str, Any]:
    """Opposed check between two characters of the same sheet system. The higher score wins; ties go to b (the defender)."""
    a, _ = _subject(subject_a)
    b, _ = _subject(subject_b)
    return characters.opposed(ROOT, a, {"attribute": attribute_a, "skill": skill_a}, b, {"attribute": attribute_b, "skill": skill_b}, seed, label)


@mcp.tool()
def macro_list() -> list[dict[str, Any]]:
    """Reusable autopilot macros for NPC avatars (content/macros), with their parameters."""
    return macros.list_macros(ROOT)


@mcp.tool()
def macro_get(macro_id: str) -> dict[str, Any]:
    """One macro definition."""
    return macros.get(ROOT, macro_id)


@mcp.tool()
def macro_validate(definition: dict[str, Any]) -> dict[str, Any]:
    """Check a macro without saving it. Returns the problems found (empty when it can run)."""
    problems = macros.validate(definition, ROOT)
    return {"valid": not problems, "problems": problems}


@mcp.tool()
def macro_save(definition: dict[str, Any], role: str = "", overwrite: bool = False, role_token: str | None = None) -> dict[str, Any]:
    """Save a macro (gm or coding role). Steps: move/navigate_to {x,y | toward, direct}, speak {text, vocalize, emote},
    attack {target}, observe, wait {seconds}, steer {dx, dy, seconds}, routine {kind, ...} with for_seconds or until_event,
    run_macro {macro_id, params} (nested; bound a looping one with for_seconds, until_event, or timeout; never circular).
    Use "$param" to insert parameters; $self, $origin_x, $origin_y are built in. "loop": true repeats it."""
    return macros.save(ROOT, definition, role_tokens.resolve(ROOT, role, role_token), overwrite)


@mcp.tool()
def director_memory_seed_from_lore(director_id: str, min_importance: int | None = None, world_id: str | None = None) -> dict[str, Any]:
    """File major events of a saved world into the palace. Repeating the call adds only new events."""
    min_importance = tuning.current("lore.local_news_importance") if min_importance is None else min_importance
    return dmem.seed_from_lore(ROOT, director_id, lore.load(ROOT, world_id), min_importance)


if __name__ == "__main__":
    mcp.run(transport="stdio")
