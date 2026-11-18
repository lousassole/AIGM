"""World generation tooling: the rules GMRegions generates from, and the frozen region manifests.

Placement entries may carry "faction", "name", "overrides" ({component type: values}), and "lore_ref".
Lore entries can use $civ, $civ_name, $site_name, $beast, $beast_name, $beast_kind.

Godot generates regions (GMRegionGenerator) the first time a region is needed, then freezes each manifest
at content/regions/<world_id>/<key>.json. A frozen region never regenerates. This module authors and
validates the rules, reads and previews manifests, discards unvisited ones (so new rules can apply),
and pregenerates regions by running headless Godot.

Settlements (rules.settlement): building kinds and the residents of each, by character template. A generated
settlement lists one resident slot per person. populate() fills the slots of unvisited regions with characters
generated from those templates; a slot left empty spawns its fallback blueprint. Roads come from the lore
map (lore_api.roads).

Terrain (rules.terrain): elevation noise decides sea regions, coasts, rivers, and the mountain biome.
Landmarks (rules.landmarks): stone rings, shrines, camps, and caves in open country. Levels: a dungeon
(dungeon.levels_below) or a cave (its kind's levels_below) has stairs down to closed floors, frozen as
r_<x>_<y>_d<depth>.json beside the surface region.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import zlib
from pathlib import Path
from typing import Any
import tuning

WHERE = ("open", "room", "near_wall")
_ID = re.compile(r"^[a-z0-9_]{1,64}$")
_KEY = re.compile(r"^r_-?\d{1,6}_-?\d{1,6}(_d\d{1,2})?$")


class WorldgenError(ValueError):
    pass


def rules_path(root: Path) -> Path:
    return Path(root) / "content" / "worldgen" / "rules.json"


def get_rules(root: Path) -> dict:
    return json.loads(rules_path(root).read_text(encoding="utf-8"))


def _blueprint(root: Path, bp: str) -> dict | None:
    if not _ID.match(bp):
        return None
    p = Path(root) / "content" / "blueprints" / f"{bp}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


def _check_table(root: Path, where: str, table: Any, placement: bool) -> list[str]:
    if not isinstance(table, list):
        return [f"{where} must be a list"]
    errors = []
    for i, entry in enumerate(table, 1):
        at = f"{where}[{i}]"
        if not isinstance(entry, dict):
            errors.append(f"{at} must be an object")
            continue
        count = entry.get("count", [1, 1])
        if not (isinstance(count, list) and len(count) == 2 and all(isinstance(v, int) for v in count) and 0 <= count[0] <= count[1] <= tuning.current("limits.worldgen_table_count")):
            errors.append(f"{at}: count must be [min, max] with 0 <= min <= max <= {tuning.current('limits.worldgen_table_count')}")
        if placement:
            bp = _blueprint(root, str(entry.get("blueprint", "")))
            if bp is None:
                errors.append(f"{at}: unknown blueprint {entry.get('blueprint')!r}")
            elif not str(bp.get("metadata", {}).get("runtime_scene", "")).startswith("res://"):
                errors.append(f"{at}: blueprint {entry['blueprint']} has no metadata.runtime_scene")
            if entry.get("where", "open") not in WHERE:
                errors.append(f"{at}: where must be one of {WHERE}")
        else:
            size = entry.get("size", [32, 32])
            if not (isinstance(size, list) and len(size) == 2 and all(isinstance(v, (int, float)) and v > 0 for v in size)):
                errors.append(f"{at}: size must be [width, height] in pixels")
    return errors


def _check_settlement(root: Path, conf: Any) -> list[str]:
    if not isinstance(conf, dict):
        return ["settlement must be an object"]
    if not conf:
        return []
    errors = []
    count = conf.get("buildings", [0, 0])
    if not (isinstance(count, list) and len(count) == 2 and all(isinstance(v, int) for v in count) and 0 <= count[0] <= count[1] <= tuning.current("limits.worldgen_buildings")):
        errors.append(f"settlement.buildings must be [min, max] with 0 <= min <= max <= {tuning.current('limits.worldgen_buildings')}")
    if not 0 <= float(conf.get("wild_chance", 0)) <= 1:
        errors.append("settlement.wild_chance must be 0 to 1")
    if not isinstance(conf.get("start_settlement", False), bool):
        errors.append("settlement.start_settlement must be true or false")
    names = conf.get("names", [])
    if not (isinstance(names, list) and all(isinstance(n, str) and 0 < len(n) <= tuning.current("limits.worldgen_name_chars") for n in names)):
        errors.append("settlement.names must be a list of short names")
    fallback = conf.get("fallback_blueprint")
    if fallback is not None:
        errors += _check_table(root, "settlement.fallback_blueprint", [{"blueprint": fallback}], True)

    def residents(where: str, table: Any) -> list[str]:
        if not isinstance(table, list):
            return [f"{where} must be a list"]
        out = _check_table(root, where, table, False)
        for i, entry in enumerate(table, 1):
            if not isinstance(entry, dict):
                continue
            if not _ID.match(str(entry.get("role", "resident"))):
                out.append(f"{where}[{i}]: role must be lowercase letters, digits, underscores")
            services = entry.get("services", [])
            if not (isinstance(services, list) and all(isinstance(x, str) and _ID.match(x) for x in services)):
                out.append(f"{where}[{i}]: services must be a list of ids (spellmaking, ...)")
            tid = str(entry.get("template", ""))
            tpath = Path(root) / "content" / "characters" / "templates" / f"{tid}.json"
            if not _ID.match(tid) or not tpath.exists():
                out.append(f"{where}[{i}]: unknown character template {tid!r}")
            else:
                bp = _blueprint(root, str(json.loads(tpath.read_text(encoding="utf-8")).get("blueprint_id", "")))
                if (bp is None or not str(bp.get("metadata", {}).get("runtime_scene", "")).startswith("res://")) and fallback is None:
                    out.append(f"{where}[{i}]: template {tid} has no spawnable blueprint and there is no settlement.fallback_blueprint")
        return out

    kinds = conf.get("kinds", [])
    if not isinstance(kinds, list):
        errors.append("settlement.kinds must be a list")
        kinds = []
    for i, kind in enumerate(kinds, 1):
        at = f"settlement.kinds[{i}]"
        if not isinstance(kind, dict) or not _ID.match(str(kind.get("kind", ""))):
            errors.append(f"{at} needs a kind id")
            continue
        size = kind.get("size", [4, 6])
        lo, hi = tuning.current("limits.worldgen_building_cells")
        if not (isinstance(size, list) and len(size) == 2 and all(isinstance(v, int) for v in size) and lo <= size[0] <= size[1] <= hi):
            errors.append(f"{at}: size must be [min, max] cells, {lo} to {hi} (walls included)")
        if float(kind.get("weight", 1)) < 0 or not isinstance(kind.get("max", 99), int):
            errors.append(f"{at}: weight must be 0 or more and max a whole number")
        errors += residents(f"{at}.residents", kind.get("residents", []))
    errors += residents("settlement.street", conf.get("street", []))
    return errors


def _check_terrain(conf: Any, biomes: dict) -> list[str]:
    if not isinstance(conf, dict):
        return ["terrain must be an object"]
    if not conf:
        return []
    errors = []
    for name, lo, hi in (("scale", 0.01, 2), ("sea_level", -1, 1), ("mountain_level", -1, 2), ("river_chance", 0, 1),
                         ("river_source_level", -1, 1)):
        v = conf.get(name)
        if v is not None and not (isinstance(v, (int, float)) and lo <= v <= hi):
            errors.append(f"terrain.{name} must be {lo} to {hi}")
    for name, lo, hi in (("max_river", 1, 32), ("keep_land", 0, 8)):
        v = conf.get(name)
        if v is not None and not (isinstance(v, int) and lo <= v <= hi):
            errors.append(f"terrain.{name} must be a whole number {lo} to {hi}")
    mb = conf.get("mountain_biome")
    if mb is not None and mb not in biomes:
        errors.append(f"terrain.mountain_biome {mb!r} names no biome")
    if isinstance(conf.get("sea_level"), (int, float)) and isinstance(conf.get("river_source_level"), (int, float)) \
            and conf["river_source_level"] <= conf["sea_level"]:
        errors.append("terrain.river_source_level must be above sea_level")
    return errors


def _check_landmarks(root: Path, conf: Any) -> list[str]:
    if not isinstance(conf, dict):
        return ["landmarks must be an object"]
    if not conf:
        return []
    errors = []
    if not 0 <= float(conf.get("chance", 0)) <= 1:
        errors.append("landmarks.chance must be 0 to 1")
    shapes = conf.get("shapes", {})
    if not isinstance(shapes, dict):
        return errors + ["landmarks.shapes maps shape names to rows"]
    for name, rows in shapes.items():
        if not (_ID.match(str(name)) and isinstance(rows, list) and rows and all(isinstance(r, str) and len(r) == len(rows[0]) for r in rows)
                and 1 <= len(rows) <= tuning.current("limits.landmark_cells") and 1 <= len(rows[0]) <= tuning.current("limits.landmark_cells")):
            errors.append(f"landmarks.shapes.{name} must be 1 to {tuning.current('limits.landmark_cells')} rows of equal length, 1 to {tuning.current('limits.landmark_cells')} characters")
    kinds = conf.get("kinds", [])
    if not isinstance(kinds, list):
        return errors + ["landmarks.kinds must be a list"]
    for i, kind in enumerate(kinds, 1):
        at = f"landmarks.kinds[{i}]"
        if not isinstance(kind, dict) or not _ID.match(str(kind.get("kind", ""))):
            errors.append(f"{at} needs a kind id")
            continue
        if kind.get("shape") not in shapes:
            errors.append(f"{at}: shape must be one of landmarks.shapes {sorted(shapes)}")
        names = kind.get("names", [])
        if not (isinstance(names, list) and all(isinstance(n, str) and 0 < len(n) <= tuning.current("limits.worldgen_name_chars") for n in names)):
            errors.append(f"{at}: names must be a list of short names")
        below = kind.get("levels_below", [1, 1])
        stairs = any("S" in r for r in shapes.get(kind.get("shape"), []) if isinstance(r, str))
        if stairs and not (isinstance(below, list) and len(below) == 2 and all(isinstance(v, int) for v in below) and 1 <= below[0] <= below[1] <= tuning.current("limits.dungeon_levels")):
            errors.append(f"{at}: levels_below must be [min, max] with 1 <= min <= max <= {tuning.current('limits.dungeon_levels')}")
        errors += _check_table(root, f"{at}.encounters", kind.get("encounters", []), True)
        errors += _check_table(root, f"{at}.loot", kind.get("loot", []), True)
    return errors


def _check_layout(root: Path, layout: Any) -> list[str]:
    """A world's layout block overrides worldgen.* tuning keys for that world."""
    import tuning
    if not isinstance(layout, dict):
        return ["layout must be an object of worldgen tuning keys"]
    reg = tuning.registry(root) if tuning.defaults_path(root).exists() else tuning.registry(tuning.BUNDLED)
    errors = []
    for k, v in layout.items():
        d = reg.get(f"worldgen.{k}")
        if d is None:
            errors.append(f"layout.{k}: not a worldgen key (see tuning_list worldgen.)")
        elif tuning.check(d, v):
            errors.append(f"layout.{k} {tuning.check(d, v)}")
    return errors


def validate_rules(root: Path, rules: Any) -> list[str]:
    """Problems with a rules definition. An empty list means GMRegions can generate from it."""
    if not isinstance(rules, dict):
        return ["rules must be a JSON object"]
    errors = []
    size, cell = rules.get("region_size"), rules.get("cell")
    lo, hi = tuning.current("limits.region_cells")
    if not (isinstance(size, int) and isinstance(cell, int) and cell >= tuning.current("limits.min_cell_px") and size % cell == 0 and lo <= size // cell <= hi):
        errors.append(f"region_size must be a multiple of cell (cell {tuning.current("limits.min_cell_px")} px or more), {lo} to {hi} cells wide")
    biomes = rules.get("biomes")
    if not isinstance(biomes, dict) or not biomes:
        return errors + ["biomes must be a non-empty object"]
    spans = []
    for bid, b in biomes.items():
        if not _ID.match(bid) or not isinstance(b, dict):
            errors.append(f"biome {bid!r}: invalid id or definition")
            continue
        noise = b.get("noise")
        if b.get("terrain_only") is True:
            pass  # chosen by elevation (terrain.mountain_biome), not by noise
        elif not (isinstance(noise, list) and len(noise) == 2 and all(isinstance(v, (int, float)) for v in noise) and noise[0] < noise[1]):
            errors.append(f"biome {bid}: noise must be [low, high]")
        else:
            spans.append((noise[0], noise[1], bid))
        if not 0 <= float(b.get("dungeon_chance", 0)) <= 1:
            errors.append(f"biome {bid}: dungeon_chance must be 0 to 1")
        errors += _check_table(root, f"biome {bid}.scatter", b.get("scatter", []), False)
        errors += _check_table(root, f"biome {bid}.encounters", b.get("encounters", []), True)
        errors += _check_table(root, f"biome {bid}.loot", b.get("loot", []), True)
    spans.sort()
    if spans and (spans[0][0] > -1 or max(s[1] for s in spans) <= 1):
        errors.append("biome noise ranges must cover -1 to 1 (noise values reach both ends)")
    for (lo1, hi1, a), (lo2, hi2, b) in zip(spans, spans[1:]):
        if lo2 > hi1:
            errors.append(f"biome noise has a gap between {a} and {b}")
        elif lo2 < hi1:
            errors.append(f"biome noise of {a} and {b} overlaps")
    dungeon = rules.get("dungeon", {})
    if not isinstance(dungeon, dict):
        errors.append("dungeon must be an object")
    else:
        for name in ("rooms", "room_size"):
            v = dungeon.get(name, [4, 7])
            if not (isinstance(v, list) and len(v) == 2 and all(isinstance(x, int) for x in v) and 1 <= v[0] <= v[1]):
                errors.append(f"dungeon.{name} must be [min, max]")
        if isinstance(size, int) and isinstance(cell, int) and cell and isinstance(dungeon.get("room_size"), list) \
                and dungeon["room_size"][-1] > size // cell - tuning.current("limits.dungeon_room_margin"):
            errors.append("dungeon.room_size is too large for the region")
        if dungeon.get("corridor_width", 2) not in (1, 2, 3):
            errors.append("dungeon.corridor_width must be 1, 2, or 3")
        errors += _check_table(root, "dungeon.encounters", dungeon.get("encounters", []), True)
        errors += _check_table(root, "dungeon.loot", dungeon.get("loot", []), True)
        if not 0 <= float(dungeon.get("locked_door_chance", 0)) <= 1:
            errors.append("dungeon.locked_door_chance must be 0 to 1")
        below = dungeon.get("levels_below", [0, 0])
        if not (isinstance(below, list) and len(below) == 2 and all(isinstance(v, int) for v in below) and 0 <= below[0] <= below[1] <= tuning.current("limits.dungeon_levels")):
            errors.append(f"dungeon.levels_below must be [min, max] with 0 <= min <= max <= {tuning.current('limits.dungeon_levels')}")
        errors += _check_table(root, "dungeon.deep_encounters", dungeon.get("deep_encounters", []), True)
        errors += _check_table(root, "dungeon.bottom_loot", dungeon.get("bottom_loot", []), True)
        key = dungeon.get("key_blueprint")
        if key is not None:
            errors += _check_table(root, "dungeon.key_blueprint", [{"blueprint": key}], True)
    errors += _check_settlement(root, rules.get("settlement", {}))
    errors += _check_terrain(rules.get("terrain", {}), biomes)
    errors += _check_landmarks(root, rules.get("landmarks", {}))
    errors += _check_layout(root, rules.get("layout", {}))
    lore = rules.get("lore", {})
    if not isinstance(lore, dict):
        errors.append("lore must be an object")
    elif lore:
        if not isinstance(lore.get("enabled", False), bool):
            errors.append("lore.enabled must be true or false")
        lo, hi = tuning.current("limits.map_units_per_region")
        if not lo <= float(lore.get("map_units_per_region", 40)) <= hi:
            errors.append(f"lore.map_units_per_region must be {lo} to {hi}")
        for name in ("ruin_dungeon_chance", "lair_dungeon_chance"):
            if not 0 <= float(lore.get(name, 0.5)) <= 1:
                errors.append(f"lore.{name} must be 0 to 1")
        errors += _check_table(root, "lore.settlement_encounters", lore.get("settlement_encounters", []), True)
        beast = lore.get("beast_encounter")
        if beast is not None:
            errors += _check_table(root, "lore.beast_encounter", [beast], True)
            if not isinstance(beast.get("overrides", {}), dict):
                errors.append("lore.beast_encounter.overrides must map component types to values")
    return errors


def save_rules(root: Path, rules: dict, role: str) -> dict:
    """Replace the rules (gm or coding role). Frozen regions keep their old layout; new regions use these."""
    if role not in ("gm", "coding"):
        raise PermissionError("Only the gm or coding role changes world generation rules")
    errors = validate_rules(root, rules)
    if errors:
        raise WorldgenError("; ".join(errors))
    p = rules_path(root)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rules, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return {"saved": True, "applies_to": "regions generated from now on; frozen regions keep their layout"}


def world_dir(root: Path, world_id: str) -> Path:
    if not _ID.match(world_id):
        raise WorldgenError(f"Invalid world id: {world_id}")
    return Path(root) / "content" / "regions" / world_id


def list_regions(root: Path, world_id: str) -> list[dict]:
    d = world_dir(root, world_id)
    out = []
    for p in sorted(d.glob("r_*.json")) if d.is_dir() else []:
        m = json.loads(p.read_text(encoding="utf-8"))
        slots = m.get("residents", [])
        lm = m.get("landmark") or {}
        out.append({"key": m.get("key", p.stem), "region": m.get("region"), "biome": m.get("biome"), "kind": m.get("kind"),
                    "visited": bool(m.get("visited")), "spawns": len(m.get("spawns", [])), "place": m.get("place_name", ""),
                    "settlement": bool(m.get("settlement")), "buildings": len(m.get("buildings", [])),
                    "roads": [r["dir"] for r in m.get("roads", [])], "residents": len(slots),
                    "residents_filled": sum(1 for s in slots if s.get("npc")), "depth": m.get("depth", 0),
                    "levels_below": m.get("below", 0), "elevation": m.get("elevation"), "coast": m.get("coast", []),
                    "rivers": m.get("rivers", []), "landmark": lm.get("name", ""), "landmark_kind": lm.get("kind", "")})
    return out


def get_region(root: Path, world_id: str, key: str) -> dict:
    if not _KEY.match(key):
        raise WorldgenError(f"Invalid region key: {key}")
    p = world_dir(root, world_id) / f"{key}.json"
    if not p.exists():
        raise WorldgenError(f"Region {key} of {world_id} does not exist yet")
    return json.loads(p.read_text(encoding="utf-8"))


def preview(manifest: dict) -> str:
    """The region as text: # wall, ~ water, . open, = road, + entrance, D door, > stairs down, < stairs up, R resident,
    letters for spawns (legend below)."""
    rows = [list(r) for r in manifest["grid"]]
    n, cell = len(rows), float(manifest["cell"])
    ox, oy = manifest["origin"]

    def mark(x: float, y: float, ch: str) -> None:
        cx, cy = int((x - ox) // cell), int((y - oy) // cell)
        if 0 <= cx < n and 0 <= cy < n:
            rows[cy][cx] = ch

    for wall in manifest.get("walls", []):
        if wall.get("kind") == "water":
            x0, y0, w, h = wall["rect"]
            for cy in range(int(h // cell)):
                for cx in range(int(w // cell)):
                    mark(x0 + cx * cell, y0 + cy * cell, "~")
    for road in manifest.get("roads", []):
        x0, y0, w, h = road["rect"]
        for cy in range(int(h // cell)):
            for cx in range(int(w // cell)):
                mark(x0 + cx * cell, y0 + cy * cell, "=")
    for x, y in manifest.get("entrances", []):
        mark(x, y, "+")
    for door in manifest.get("doors", []):
        x, y = (door["rect"][0], door["rect"][1]) if isinstance(door, dict) else door  # generator 1 stored points
        mark(x, y, "D")
    for slot in manifest.get("residents", []):
        mark(*slot["position"], "R")
    for stair in manifest.get("stairs", []):
        mark(stair["rect"][0], stair["rect"][1], ">" if stair["dir"] == "down" else "<")
    letters: dict[str, str] = {}
    for s in manifest.get("spawns", []):
        letters.setdefault(s["blueprint"], "abcefghijklmnopqrstuvwxyz"[len(letters) % 25])
        mark(*s["position"], letters[s["blueprint"]])
    legend = ", ".join(f"{ch} {bp}" for bp, ch in letters.items())
    head = f"{manifest['key']} {manifest['biome']} {manifest['kind']}" + (f" {manifest['place_name']}" if manifest.get("place_name") else "") \
        + (" (visited)" if manifest.get("visited") else "")
    tail = [f"legend: {legend}"] if legend else []
    tail += [f"{b['id']} {b['name']} ({b['kind']})" for b in manifest.get("buildings", [])]
    if manifest.get("landmark"):
        tail.append(f"landmark: {manifest['landmark']['name']} ({manifest['landmark']['kind']})")
    tail += [f"{s['id']} to depth {s['to']}" for s in manifest.get("stairs", [])]
    tail += [f"{s['id']} {s['role']}: {s['name']}" + ("" if s.get("npc") else " (unfilled)") for s in manifest.get("residents", [])]
    return "\n".join([head] + ["".join(r) for r in rows] + tail)


def discard_region(root: Path, world_id: str, key: str, role: str) -> dict:
    """Delete an unvisited manifest so it regenerates under the current rules. Visited regions are canon."""
    if role != "gm":
        raise PermissionError("Only the gm role discards regions")
    m = get_region(root, world_id, key)
    if m.get("visited"):
        raise WorldgenError(f"{key} has been visited; what players saw stays (see retcons for changing canon)")
    (world_dir(root, world_id) / f"{key}.json").unlink()
    return {"discarded": key}


def pregenerate(root: Path, world_id: str, seed: int, x0: int, y0: int, x1: int, y1: int,
                godot: str | None = None, timeout: int = 300) -> dict:
    """Generate and freeze regions in a rectangle through headless Godot (GODOT env var or `godot`)."""
    world_dir(root, world_id)
    area = (abs(x1 - x0) + 1) * (abs(y1 - y0) + 1)
    if area > tuning.current("worldgen.max_pregen"):
        raise WorldgenError(f"At most {tuning.current("worldgen.max_pregen")} regions per run")
    binary = godot or os.environ.get("GODOT", "")
    if not binary or not Path(binary).exists():
        raise WorldgenError("Set GODOT to a Godot 4.5 binary to pregenerate regions")
    root = Path(root).resolve()
    if not (root / ".godot").exists():
        subprocess.run([binary, "--headless", "--path", str(root), "--import"], capture_output=True, timeout=timeout)
    args = [binary, "--headless", "--path", str(root), "--script", "res://tools/pregen_regions.gd", "--",
            f"world={world_id}", f"seed={int(seed)}", f"from={int(x0)},{int(y0)}", f"to={int(x1)},{int(y1)}",
            f"root={(root / 'content' / 'regions').as_posix()}", f"rules={rules_path(root).as_posix()}"]
    run = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
    for line in reversed(run.stdout.splitlines()):
        if line.startswith("{"):
            return json.loads(line)
    raise WorldgenError(f"Godot gave no result (exit {run.returncode}): {run.stderr[-400:]}")


def populate(root: Path, world_id: str, role: str, key: str | None = None, campaign: str | None = None) -> dict:
    """GM: fill the resident slots of unvisited settlements with characters generated from each slot's template.
    A filled slot spawns that character (sheet, look, name) and the character joins the campaign's pool, so an
    agent can be cast onto it. Slots whose template is not approved for the campaign stay empty and are reported.
    Visited regions are skipped: the people players met stay as they were."""
    import characters  # late import: keeps rule editing free of the character modules
    if role != "gm":
        raise PermissionError("Only the gm role populates settlements")
    camp = characters.campaign_id(root, campaign)
    keys = [key] if key else [r["key"] for r in list_regions(root, world_id) if r["residents"]]
    filled, skipped, regions = [], [], []
    for k in keys:
        m = get_region(root, world_id, k)
        if m.get("visited"):
            skipped.append({"region": k, "reason": "visited"})
            continue
        changed = False
        for slot in m.get("residents", []):
            if slot.get("npc"):
                continue
            tid = str(slot.get("template", ""))
            try:
                template = characters.get_template(root, tid)
            except (characters.CharacterError, OSError, ValueError):
                skipped.append({"slot": slot["id"], "reason": f"unknown template {tid!r}"})
                continue
            if not characters.approved_for(template, camp):
                skipped.append({"slot": slot["id"], "reason": f"template {tid} is not approved for campaign {camp}"})
                continue
            seed = zlib.crc32(f"{m.get('world_seed', 0)}|{world_id}|{slot['id']}".encode()) & 0x7FFFFFFF
            try:
                made = characters.generate(root, tid, 1, seed, camp, role="gm")["characters"][0]
                characters.submit(root, "npcs", made["npc_id"], "gm", f"resident {slot['id']} of {world_id}")
                characters.decide(root, "npcs", made["npc_id"], "approve", "gm", camp, f"resident {slot['id']} of {world_id}")
            except characters.CharacterError as exc:
                skipped.append({"slot": slot["id"], "reason": str(exc)})
                continue
            npc = characters.get_npc(root, made["npc_id"])
            components = characters.runtime_components(root, npc)
            components.pop("appearance", None)  # the slot carries the look
            slot["npc"] = {"npc_id": npc["npc_id"], "name": npc["name"], "blueprint_id": npc.get("blueprint_id", ""), "components": components}
            slot["name"] = npc["name"]
            if npc.get("appearance"):
                slot["appearance"] = npc["appearance"]
            filled.append({"slot": slot["id"], "region": k, "npc_id": npc["npc_id"], "name": npc["name"], "role": slot.get("role", "")})
            changed = True
        if changed:
            p = world_dir(root, world_id) / f"{k}.json"
            tmp = p.with_suffix(".json.tmp")
            tmp.write_text(json.dumps(m, indent=2) + "\n", encoding="utf-8")
            tmp.replace(p)
            regions.append(k)
    return {"world_id": world_id, "campaign": camp, "filled": filled, "skipped": skipped, "regions": regions}
