"""Character appearance: the GM's pool of parts, colors, and proportions, and the looks built from them.

content/appearance/catalog.json is the pool:
- slots: draw order, bottom to top (legs, body, top, face parts, hair, headwear, accessory). Each slot
  belongs to the "body" or the "head" group; a required slot must hold a part.
- parts: {slot, name, draw, describe, matches, status}. `draw` is a list of shapes in avatar space
  (circle, rect, polygon, line, arc) colored by a channel (skin, hair, eyes, primary, secondary; optional
  shade and alpha) or a fixed color. A draw op may instead place an approved image asset
  ({"texture": asset_id, "rect": [x, y, w, h]}) from the UI asset registry: this is how pre-drawn faces and
  face parts enter the pool. `matches` ties a part to generated traits (hair style, dress, build, marks).
- channels: palettes. A channel marked "free" also accepts any #rrggbb color.
- morphs: proportions with a range (height, build, head size). 2D avatars scale by them; each also names
  the blend shape a 3D mesh would drive, so the same look works for a 3D game.
- presets: named starting looks.
- tags: a part may carry tags from the catalog's tag list (fantasy, gothic, street, ...). A tag filter
  {"allow": [...], "block": [...]} narrows the pool: a part passes when it has no blocked tag and either
  has no tags at all (it fits everywhere) or shares a tag with `allow` (an empty `allow` admits every tag).
  A template sets a filter for the characters it generates; the GM sets one per campaign
  (content/appearance/campaigns.json), which the creator, player offers, and look approval obey.

A look (spec) is {"parts": {slot: part_id}, "colors": {channel: palette id or #rrggbb}, "morphs": {id: value}}.

Who may change the pool: any authoring role proposes a part (it is saved as "submitted"); the GM approves it.
Only approved parts can be used in a look. Players build looks in the game's character creator from approved
parts; a look a player offers to the pool arrives in content/appearance/inbox/ and is filed, after validation,
as a submitted look for the GM to approve per campaign (the same hash-pinned review as templates and NPCs).
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import dice
import ui_assets
import tuning

SHAPES = ("circle", "rect", "polygon", "line", "arc")
GROUPS = ("body", "head")
PART_STATUSES = ("submitted", "approved", "rejected")
PART_ROLES = ("art", "gm", "coding", "director", "agent")
_ID = re.compile(r"^[a-z][a-z0-9_]{1,48}$")
_HEX = re.compile(r"^#[0-9a-fA-F]{6}$")


class AppearanceError(ValueError):
    pass


def catalog_path(root: Path) -> Path:
    return Path(root) / "content" / "appearance" / "catalog.json"


def get_catalog(root: Path) -> dict:
    return json.loads(catalog_path(root).read_text(encoding="utf-8"))


def has_catalog(root: Path) -> bool:
    return catalog_path(root).exists()


def _write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool) and abs(v) <= tuning.current("appearance.extent")


def _point(v: Any) -> bool:
    return isinstance(v, list) and len(v) == 2 and all(_num(x) for x in v)


def validate_part(root: Path, catalog: dict, part_id: str, part: Any) -> list[str]:
    """Problems with one part definition. Texture ops must name an approved image asset."""
    if not _ID.match(str(part_id)):
        return [f"part id {part_id!r} must be lowercase letters, digits, underscores"]
    if not isinstance(part, dict):
        return [f"{part_id}: a part is an object"]
    errors = []
    slots = [s["id"] for s in catalog.get("slots", [])]
    channels = catalog.get("channels", {})
    if part.get("slot") not in slots:
        errors.append(f"{part_id}: slot must be one of {slots}")
    if not str(part.get("name", "")).strip() or len(str(part.get("name", ""))) > tuning.current("appearance.name_max"):
        errors.append(f"{part_id}: needs a name of at most {tuning.current('appearance.name_max')} characters")
    if len(str(part.get("describe", ""))) > tuning.current("appearance.describe_max"):
        errors.append(f"{part_id}: describe is at most {tuning.current('appearance.describe_max')} characters")
    draw = part.get("draw")
    if not isinstance(draw, list) or not 1 <= len(draw) <= tuning.current("appearance.max_ops"):
        return errors + [f"{part_id}: draw must list 1 to {tuning.current("appearance.max_ops")} shapes"]
    for i, op in enumerate(draw, 1):
        at = f"{part_id} shape {i}"
        if not isinstance(op, dict):
            errors.append(f"{at}: must be an object")
            continue
        if "texture" in op:
            rect = op.get("rect")
            if not (isinstance(rect, list) and len(rect) == 4 and all(_num(x) for x in rect) and rect[2] > 0 and rect[3] > 0):
                errors.append(f"{at}: a texture needs rect [x, y, width, height]")
            try:
                ui_assets.resolve_asset(root, str(op["texture"]), ["image", "icon"])
            except Exception as exc:  # noqa: BLE001 unknown, unapproved, or wrong kind
                errors.append(f"{at}: {exc}")
        else:
            shape = op.get("shape")
            if shape not in SHAPES:
                errors.append(f"{at}: shape must be one of {SHAPES}, or use texture")
                continue
            ok = {"circle": _point(op.get("at")) and _num(op.get("r")) and op.get("r", 0) > 0,
                  "rect": isinstance(op.get("rect"), list) and len(op["rect"]) == 4 and all(_num(x) for x in op["rect"]),
                  "polygon": isinstance(op.get("points"), list) and 3 <= len(op["points"]) <= tuning.current("appearance.max_points") and all(_point(p) for p in op["points"]),
                  "line": _point(op.get("from")) and _point(op.get("to")),
                  "arc": _point(op.get("at")) and _num(op.get("r")) and op.get("r", 0) > 0 and isinstance(op.get("from"), (int, float)) and isinstance(op.get("to"), (int, float))}[shape]
            if not ok:
                errors.append(f"{at}: bad coordinates for a {shape} (all within {tuning.current("appearance.extent"):g} of the origin)")
            if shape in ("line", "arc") and not 0 < float(op.get("width", 1)) <= tuning.current("appearance.max_line_width"):
                errors.append(f"{at}: width must be above 0 and at most {tuning.current('appearance.max_line_width')}")
        if "channel" in op and op["channel"] not in channels:
            errors.append(f"{at}: unknown channel {op['channel']!r}")
        if "color" in op and not _HEX.match(str(op["color"])):
            errors.append(f"{at}: color must be #rrggbb")
        if "channel" not in op and "color" not in op and "texture" not in op:
            errors.append(f"{at}: needs a channel or a color")
        for key, (lo, hi) in (("shade", tuning.current("appearance.shade_range")), ("alpha", tuning.current("appearance.alpha_range"))):
            if key in op and not (isinstance(op[key], (int, float)) and lo <= op[key] <= hi):
                errors.append(f"{at}: {key} must be {lo} to {hi}")
    matches = part.get("matches", {})
    if not isinstance(matches, dict) or not all(isinstance(v, list) and all(isinstance(x, str) for x in v) for v in matches.values()):
        errors.append(f"{part_id}: matches maps a trait to a list of values")
    if part.get("status", "approved") not in PART_STATUSES:
        errors.append(f"{part_id}: status must be one of {PART_STATUSES}")
    known = catalog.get("tags") or {}
    tags = part.get("tags", [])
    if not isinstance(tags, list) or len(tags) > tuning.current("appearance.max_part_tags") or len(set(map(str, tags))) != len(tags):
        errors.append(f"{part_id}: tags must be a list of at most {tuning.current('appearance.max_part_tags')} different tags")
    else:
        errors += [f"{part_id}: unknown tag {t!r}; the catalog knows {sorted(known)}" for t in tags if t not in known]
    return errors


def validate_catalog(root: Path, catalog: Any) -> list[str]:
    if not isinstance(catalog, dict):
        return ["the catalog is a JSON object"]
    errors = []
    slots = catalog.get("slots")
    if not isinstance(slots, list) or not slots or not all(isinstance(s, dict) and _ID.match(str(s.get("id", ""))) and s.get("group") in GROUPS for s in slots):
        return ["slots must list {id, name, group: body | head}"]
    if len({s["id"] for s in slots}) != len(slots):
        errors.append("slot ids repeat")
    channels = catalog.get("channels")
    if not isinstance(channels, dict) or not channels:
        return errors + ["channels must be a non-empty object"]
    for cid, ch in channels.items():
        pal = ch.get("palette") if isinstance(ch, dict) else None
        if not isinstance(pal, list) or not pal or not all(isinstance(c, dict) and str(c.get("id", "")).strip() and _HEX.match(str(c.get("color", ""))) for c in pal):
            errors.append(f"channel {cid}: palette must list {{id, color: #rrggbb}}")
        elif len({c["id"] for c in pal}) != len(pal):
            errors.append(f"channel {cid}: palette ids repeat")
    for m in catalog.get("morphs", []):
        if not (isinstance(m, dict) and _ID.match(str(m.get("id", ""))) and isinstance(m.get("min"), (int, float)) and isinstance(m.get("max"), (int, float))
                and 0.5 <= m["min"] <= m.get("default", 1.0) <= m["max"] <= 2.0 and m.get("affects") in ("scale_x", "scale_y", "head_scale")):
            errors.append(f"morph {m.get('id') if isinstance(m, dict) else m}: needs id, 0.5 <= min <= default <= max <= 2, affects scale_x | scale_y | head_scale")
    tag_list = catalog.get("tags", {})
    if not isinstance(tag_list, dict) or not all(_ID.match(str(t)) and isinstance(d, str) for t, d in tag_list.items()):
        errors.append("tags must map tag ids (lowercase letters, digits, underscores) to a description")
    parts = catalog.get("parts")
    if not isinstance(parts, dict) or not parts:
        return errors + ["parts must be a non-empty object"]
    for pid, part in parts.items():
        errors += validate_part(root, catalog, pid, part)
    for slot in slots:
        if slot.get("required") and not usable_parts(catalog, slot["id"]):
            errors.append(f"required slot {slot['id']} has no approved part")
    for name, preset in (catalog.get("presets") or {}).items():
        errors += [f"preset {name}: {e}" for e in validate_spec(catalog, preset)]
    return errors


def passes(part: dict, tags: dict | None) -> bool:
    """Whether a part fits a tag filter {"allow": [...], "block": [...]}. Untagged parts fit every filter."""
    if not tags:
        return True
    own = set(part.get("tags") or [])
    if own & set(tags.get("block") or []):
        return False
    allow = set(tags.get("allow") or [])
    return not own or not allow or bool(own & allow)


def usable_parts(catalog: dict, slot: str, tags: dict | None = None) -> list[str]:
    """Approved part ids of a slot that fit the tag filter, in catalog order."""
    return [pid for pid, p in catalog.get("parts", {}).items()
            if p.get("slot") == slot and p.get("status", "approved") == "approved" and passes(p, tags)]


def validate_filter(catalog: dict, tags: Any) -> list[str]:
    """Problems with a tag filter: unknown tags, or a required slot left without any part."""
    if tags in (None, {}):
        return []
    if not isinstance(tags, dict) or set(tags) - {"allow", "block"} or not all(isinstance(tags.get(k, []), list) for k in ("allow", "block")):
        return ['a tag filter is {"allow": [tags], "block": [tags]}']
    known = set(catalog.get("tags") or {})
    errors = [f"unknown tag {t!r}; the catalog knows {sorted(known)}" for t in list(tags.get("allow", [])) + list(tags.get("block", [])) if t not in known]
    if set(tags.get("allow", [])) & set(tags.get("block", [])):
        errors.append("a tag cannot be both allowed and blocked")
    if not errors:
        errors += [f"required slot {s['id']} has no part that fits this filter" for s in catalog["slots"]
                   if s.get("required") and not usable_parts(catalog, s["id"], tags)]
    return errors


def _color_ok(channel: dict, value: Any) -> bool:
    if any(c["id"] == value for c in channel.get("palette", [])):
        return True
    return bool(channel.get("free")) and isinstance(value, str) and bool(_HEX.match(value))


def validate_spec(catalog: dict, spec: Any, tags: dict | None = None) -> list[str]:
    """Problems with a look. An empty list means every part is approved and every value is in range.
    With a tag filter, every part must also fit it."""
    if not isinstance(spec, dict):
        return ["a look is an object with parts, colors, and morphs"]
    errors = []
    parts, colors, morphs = spec.get("parts", {}), spec.get("colors", {}), spec.get("morphs", {})
    if not all(isinstance(x, dict) for x in (parts, colors, morphs)):
        return ["parts, colors, and morphs must be objects"]
    slots = {s["id"]: s for s in catalog["slots"]}
    for slot, pid in parts.items():
        if slot not in slots:
            errors.append(f"unknown slot {slot!r}")
        elif pid and pid not in usable_parts(catalog, slot):
            errors.append(f"{slot}: {pid!r} is not an approved part of that slot")
        elif pid and not passes(catalog["parts"][pid], tags):
            errors.append(f"{slot}: {pid!r} (tags {catalog['parts'][pid].get('tags', [])}) does not fit the tag filter")
    for sid, slot in slots.items():
        if slot.get("required") and not parts.get(sid):
            errors.append(f"{sid}: a part is required")
    for cid, ch in catalog["channels"].items():
        if cid not in colors:
            errors.append(f"color {cid} is missing")
        elif not _color_ok(ch, colors[cid]):
            errors.append(f"color {cid}: {colors[cid]!r} is not in the palette" + (" and is not #rrggbb" if ch.get("free") else ""))
    for cid in colors:
        if cid not in catalog["channels"]:
            errors.append(f"unknown color channel {cid!r}")
    known = {m["id"]: m for m in catalog.get("morphs", [])}
    for mid, value in morphs.items():
        m = known.get(mid)
        if m is None:
            errors.append(f"unknown morph {mid!r}")
        elif not (isinstance(value, (int, float)) and not isinstance(value, bool) and m["min"] - 1e-9 <= value <= m["max"] + 1e-9):
            errors.append(f"morph {mid} must be {m['min']} to {m['max']}")
    return errors


def normalize(catalog: dict, spec: dict) -> dict:
    """The look with empty slots dropped and missing morphs at their defaults."""
    return {"parts": {s["id"]: spec["parts"][s["id"]] for s in catalog["slots"] if spec.get("parts", {}).get(s["id"])},
            "colors": {c: spec["colors"][c] for c in catalog["channels"]},
            "morphs": {m["id"]: round(float(spec.get("morphs", {}).get(m["id"], m.get("default", 1.0))), 3) for m in catalog.get("morphs", [])}}


def random_spec(catalog: dict, rng, tags: dict | None = None) -> dict:
    """A random valid look from the parts that fit the tag filter. Optional slots are sometimes left empty."""
    parts = {}
    for slot in catalog["slots"]:
        options = usable_parts(catalog, slot["id"], tags)
        if options and (slot.get("required") or slot["id"] in tuning.current("appearance.always_dressed") or rng.random() < tuning.current("appearance.optional_part_chance")):
            parts[slot["id"]] = rng.choice(options)
    colors = {cid: rng.choice(ch["palette"])["id"] for cid, ch in catalog["channels"].items()}
    morphs = {m["id"]: round(rng.uniform(m["min"], m["max"]), 2) for m in catalog.get("morphs", [])}
    return normalize(catalog, {"parts": parts, "colors": colors, "morphs": morphs})


def from_detail(catalog: dict, detail: dict, rng, tags: dict | None = None) -> dict:
    """A look that matches a generated character's described traits (build, height, hair, eyes, skin, marks,
    dress), filled in at random where the pool has nothing that matches."""
    look = random_spec(catalog, rng, tags)
    traits = detail.get("appearance", {}) if isinstance(detail.get("appearance"), dict) else {}
    for slot in catalog["slots"]:
        sid = slot["id"]
        matching = [pid for pid in usable_parts(catalog, sid, tags)
                    if any(traits.get(trait) in values for trait, values in catalog["parts"][pid].get("matches", {}).items())]
        if matching:
            look["parts"][sid] = rng.choice(matching)
        elif sid == "accessory" or sid == "headwear":
            look["parts"].pop(sid, None)  # marks and headwear appear only when the description calls for them
        elif "marks" in catalog["parts"].get(look["parts"].get(sid, ""), {}).get("matches", {}):
            # A part that is itself a distinguishing mark (a gold tooth, a crooked nose) is not picked by chance.
            plain = [pid for pid in usable_parts(catalog, sid, tags) if "marks" not in catalog["parts"][pid].get("matches", {})]
            if plain:
                look["parts"][sid] = rng.choice(plain)
            elif not slot.get("required"):
                look["parts"].pop(sid, None)
    if traits.get("hair") == "shaved":
        look["parts"].pop("hair", None)
    for channel, trait in (("skin", "skin"), ("hair", "hair_color"), ("eyes", "eyes")):
        if channel in catalog["channels"] and any(c["id"] == traits.get(trait) for c in catalog["channels"][channel]["palette"]):
            look["colors"][channel] = traits[trait]
    for morph, table in (catalog.get("trait_morphs") or {}).items():
        if traits.get(morph) in table and morph in look["morphs"]:
            look["morphs"][morph] = table[traits[morph]]
    if "head" in look["morphs"]:
        look["morphs"]["head"] = 1.0
    return normalize(catalog, look)


def _word(morph: dict, value: float) -> str:
    words = morph.get("words") or []
    if not words:
        return ""
    span = (morph["max"] - morph["min"]) or 1.0
    return words[min(len(words) - 1, max(0, round((value - morph["min"]) / span * (len(words) - 1))))]


def describe(catalog: dict, spec: dict) -> str:
    """The look in words, for a character's brief."""
    look = normalize(catalog, spec)
    parts = catalog["parts"]
    morphs = {m["id"]: m for m in catalog.get("morphs", [])}

    def color(channel: str) -> str:
        value = str(look["colors"][channel])
        return "custom-dyed" if value.startswith("#") else value

    def text(slot: str) -> str:
        return parts.get(look["parts"].get(slot, ""), {}).get("describe", "")

    bits = []
    height = _word(morphs["height"], look["morphs"]["height"]) if "height" in morphs else ""
    build = _word(morphs["build"], look["morphs"]["build"]) if "build" in morphs else ""
    if height or build:
        bits.append(", ".join(x for x in (height, f"{build} build" if build else "") if x))
    bits.append(f"{color('skin')} skin")
    hair = parts.get(look["parts"].get("hair", ""))
    bits.append(f"{hair.get('describe') or hair['name'].lower()} ({color('hair')})" if hair else "a shaved head")
    eye_shape = text("eyes")
    bits.append(f"{eye_shape[:-5]} {color('eyes')} eyes" if eye_shape.endswith(" eyes") else f"{color('eyes')} eyes")
    bits += [text(slot) for slot in ("brows", "nose", "mouth", "facial_hair", "accessory", "headwear") if text(slot)]
    out = ", ".join(bits)
    wears = [text(s) or parts[look["parts"][s]]["name"].lower() for s in ("torso", "legs") if look["parts"].get(s)]
    if wears:
        shades = color("primary") if color("primary") == color("secondary") else f"{color('primary')} and {color('secondary')}"
        out += f"; wears {' and '.join(wears)} in {shades}"
    return out


# ---------------------------------------------------------------- the pool

def campaigns_path(root: Path) -> Path:
    return Path(root) / "content" / "appearance" / "campaigns.json"


def campaign_tags(root: Path, campaign: str) -> dict:
    """The tag filter the GM set for a campaign, or {} (no filter)."""
    p = campaigns_path(root)
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
    f = data.get("campaigns", {}).get(campaign, {})
    return {"allow": list(f.get("allow", [])), "block": list(f.get("block", []))} if f else {}


def set_campaign_tags(root: Path, campaign: str, allow: list[str], block: list[str], role: str) -> dict:
    """GM: set which part tags a campaign uses. Empty lists remove the filter."""
    if role != "gm":
        raise PermissionError("Only the gm role sets a campaign's appearance tags")
    if not re.match(r"^[A-Za-z0-9_.-]{1,64}$", str(campaign)):
        raise AppearanceError(f"Invalid campaign id: {campaign}")
    tags = {"allow": sorted(set(allow or [])), "block": sorted(set(block or []))}
    errors = validate_filter(get_catalog(root), tags)
    if errors:
        raise AppearanceError("; ".join(errors))
    p = campaigns_path(root)
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"format": 1, "campaigns": {}}
    if tags["allow"] or tags["block"]:
        data["campaigns"][campaign] = tags
    else:
        data["campaigns"].pop(campaign, None)
    _write(p, data)
    return {"campaign": campaign, "tags": campaign_tags(root, campaign)}


def set_tag(root: Path, tag: str, description: str, role: str, remove: bool = False) -> dict:
    """GM: add a tag to the catalog's tag list (or reword it), or remove one that no part or campaign uses."""
    if role != "gm":
        raise PermissionError("Only the gm role edits the tag list")
    if not _ID.match(str(tag)):
        raise AppearanceError("a tag id is lowercase letters, digits, and underscores")
    cat = get_catalog(root)
    tag_list = cat.setdefault("tags", {})
    if remove:
        users = [pid for pid, p in cat["parts"].items() if tag in (p.get("tags") or [])]
        p = campaigns_path(root)
        camps = json.loads(p.read_text(encoding="utf-8")).get("campaigns", {}) if p.exists() else {}
        users += [f"campaign {c}" for c, f in camps.items() if tag in f.get("allow", []) + f.get("block", [])]
        if users:
            raise AppearanceError(f"tag {tag} is still used by {users[:8]}")
        tag_list.pop(tag, None)
    else:
        if len(tag_list) >= tuning.current("appearance.max_tags") and tag not in tag_list:
            raise AppearanceError(f"the tag list holds at most {tuning.current('appearance.max_tags')} tags")
        tag_list[tag] = " ".join(str(description).split())[:tuning.current("characters.list_personality_chars")]
    _write(catalog_path(root), cat)
    return {"tags": tag_list}


def summary(root: Path, tags: dict | None = None) -> dict:
    """The pool as a creator or an agent needs it: approved parts per slot (those fitting the tag filter, when
    one is given), each with its tags; the tag list; palettes, morphs, presets."""
    cat = get_catalog(root)
    return {"tags": cat.get("tags", {}), "filter": tags or {},
            "slots": [{**s, "parts": [{"id": pid, "name": cat["parts"][pid]["name"], "tags": cat["parts"][pid].get("tags", [])}
                                      for pid in usable_parts(cat, s["id"], tags)]} for s in cat["slots"]],
            "channels": {cid: {"name": ch.get("name", cid), "free": bool(ch.get("free")), "colors": [c["id"] for c in ch["palette"]]} for cid, ch in cat["channels"].items()},
            "morphs": cat.get("morphs", []),
            "presets": sorted(n for n, p in cat.get("presets", {}).items() if not validate_spec(cat, p, tags)),
            "waiting_for_review": sorted(pid for pid, p in cat["parts"].items() if p.get("status") == "submitted")}


def save_part(root: Path, part_id: str, part: dict, role: str) -> dict:
    """Propose or edit a part. It is saved as submitted; only the GM's approval makes it usable. Editing an
    approved part returns it to submitted (looks that use it stop validating until it is approved again)."""
    if role not in PART_ROLES:
        raise PermissionError(f"Proposing a part needs one of the roles {PART_ROLES}")
    cat = get_catalog(root)
    errors = validate_part(root, cat, part_id, part)
    if errors:
        raise AppearanceError("; ".join(errors))
    old = cat["parts"].get(part_id, {})
    cat["parts"][part_id] = {**{k: v for k, v in part.items() if k not in ("status", "author", "review")},
                             "status": "submitted", "author": old.get("author", role)}
    _write(catalog_path(root), cat)
    return {"part_id": part_id, "status": "submitted"}


def decide_part(root: Path, part_id: str, decision: str, role: str, note: str = "") -> dict:
    """GM decision on a part: approve, reject, or remove (delete it from the pool)."""
    if role != "gm":
        raise PermissionError("Only the gm role approves, rejects, or removes parts")
    cat = get_catalog(root)
    if part_id not in cat["parts"]:
        raise AppearanceError(f"Unknown part: {part_id}")
    if decision == "approve":
        errors = validate_part(root, cat, part_id, cat["parts"][part_id])
        if errors:
            raise AppearanceError("cannot approve: " + "; ".join(errors))
        cat["parts"][part_id]["status"] = "approved"
    elif decision == "reject":
        cat["parts"][part_id]["status"] = "rejected"
    elif decision == "remove":
        del cat["parts"][part_id]
    else:
        raise AppearanceError("decision must be approve, reject, or remove")
    if decision != "remove":
        cat["parts"][part_id]["review"] = {"decision": decision, "note": note[:tuning.current("limits.review_note")]}
    for slot in cat["slots"]:
        if slot.get("required") and not usable_parts(cat, slot["id"]):
            raise AppearanceError(f"that would leave the required slot {slot['id']} without an approved part")
    _write(catalog_path(root), cat)
    return {"part_id": part_id, "decision": decision}


# -------------------------------------------------------------------- looks

def validate_look(root: Path, look: Any, tags: dict | None = None) -> list[str]:
    """A saved look: {look_id, name, spec, note}. With a tag filter, its parts must fit it."""
    if not isinstance(look, dict):
        return ["a look is a JSON object"]
    errors = []
    if not _ID.match(str(look.get("look_id", ""))):
        errors.append("look_id must be lowercase letters, digits, underscores")
    name = str(look.get("name", ""))
    if not name.strip() or len(name) > tuning.current("appearance.name_max") or re.search(r"[\x00-\x1f]", name):
        errors.append(f"name must be 1 to {tuning.current('appearance.name_max')} printable characters")
    if len(str(look.get("note", ""))) > tuning.current("characters.note_chars"):
        errors.append(f"note is at most {tuning.current('characters.note_chars')} characters")
    return errors + validate_spec(get_catalog(root), look.get("spec"), tags)


def collect_submissions(root: Path) -> dict:
    """File the looks players offered from the game's character creator. Each valid one becomes a submitted
    look (author "player") for the GM to review; invalid ones are dropped with the reason."""
    import characters  # late import: characters imports this module
    inbox = Path(root) / "content" / "appearance" / "inbox"
    tags = campaign_tags(root, characters.campaign_id(root))  # offers must fit the campaign being played
    accepted, rejected = [], []
    for p in sorted(inbox.glob("look_*.json")) if inbox.is_dir() else []:
        problems: list[str] = []
        data: Any = None
        if p.stat().st_size > tuning.current("appearance.max_inbox_bytes"):
            problems = ["file too large"]
        else:
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                problems = ["not valid JSON"]
        if not problems:
            name = " ".join(re.sub(r"[\x00-\x1f]", " ", str(data.get("name", ""))).split())[:tuning.current("appearance.name_max")] if isinstance(data, dict) else ""
            base = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:30] or "look"
            look_id = f"player_{base}"
            n = 2
            while characters._path(root, "looks", look_id).exists():
                look_id = f"player_{base}_{n}"
                n += 1
            look = {"look_id": look_id, "name": name, "spec": data.get("spec") if isinstance(data, dict) else None,
                    "note": " ".join(str(data.get("note", "")).split())[:tuning.current("characters.note_chars")] if isinstance(data, dict) else "",
                    "submitted_by": re.sub(r"[^A-Za-z0-9_.-]", "", str(data.get("profile", "")))[:64] if isinstance(data, dict) else ""}
            problems = validate_look(root, look, tags)
            if not problems:
                look["spec"] = normalize(get_catalog(root), look["spec"])
                characters._write(characters._path(root, "looks", look_id),
                                  {**look, "author": "player", "status": "submitted", "approvals": {}, "global": None,
                                   "history": [{"action": "submitted", "by": "player"}]})
                accepted.append({"look_id": look_id, "name": name})
        if problems:
            rejected.append({"file": p.name, "problems": problems})
        p.unlink()
    return {"accepted": accepted, "rejected": rejected}
