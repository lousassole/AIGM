"""UI asset governance.

UI blueprints never contain file paths or URLs. They reference assets by ID, and an asset
resolves only when it has passed this lifecycle:

    register (agent, pending)  ->  review (GM, approved or rejected)  ->  use

Safeguards:
* Files come only from the Creative Services incoming folder (no arbitrary paths, no symlinks).
* The format comes from magic bytes, never the extension. GIF, APNG, and animated WebP are
  rejected, as are polyglot files with trailing data.
* Every kind has size, dimension, and format limits.
* The SHA-256 is pinned at registration and re-checked at approval, compile, and runtime, so a
  file swapped after approval is quarantined.
* Rejected or revoked files enter a hash denylist and cannot be registered again.
* Approval needs an explicit GM flag, a known license, and for imported files a rights
  confirmation.

* Images must fully decode, and decoded dimensions must match the header.
* The denylist also stores perceptual hashes (dHash). A re-encoded, rescaled, recoloured, or
  mirrored copy of a refused image is flagged as a near match, and only an explicit GM override
  can approve it.

Limits: perceptual matching misses crops, rotations, and heavy edits, and skips images with
almost no detail. No automated check recognises protected characters or logos. Human review is the control for that. The MCP boundary cannot
authenticate callers, so the host should require human confirmation on review and revoke tools.
"""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import struct
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import image_hash
import tuning

SCHEMA_VERSION = 1
ASSET_ID = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+){1,5}$")
STATUSES = ("pending", "approved", "rejected", "revoked", "quarantined")
LICENSE_TYPES = ("original", "generated", "cc0", "cc_by", "licensed", "unknown")
ORIGINS = ("created", "generated", "imported")
ROLES = ("art", "gm", "coding")
EXTENSIONS = {"png", "jpg", "jpeg", "webp", "gif", "svg", "apng", "ogg", "wav", "mp3", "ttf", "otf", "mp4", "webm"}
KIND_LIMITS: dict[str, dict[str, Any]] = {
    "icon": {"formats": {"png", "webp"}},
    "image": {"formats": {"png", "webp", "jpg"}},
    "panel_skin": {"formats": {"png", "webp"}},
    "font": {"formats": {"ttf", "otf"}},
    "sound": {"formats": {"ogg", "wav"}},
    # Item art: its alpha channel is the item's shape in a grid inventory (docs/INVENTORY.md).
    "item_art": {"formats": {"png"}},
}


def kind_limits() -> dict[str, dict[str, Any]]:
    """Each asset kind's formats, largest side in pixels, and largest file (assets.<kind>_max_dim, _max_kb)."""
    sizes = {"icon": (tuning.current("assets.icon_max_dim"), tuning.current("assets.icon_max_kb")),
             "image": (tuning.current("assets.image_max_dim"), tuning.current("assets.image_max_kb")),
             "panel_skin": (tuning.current("assets.panel_skin_max_dim"), tuning.current("assets.panel_skin_max_kb")),
             "font": (None, tuning.current("assets.font_max_kb")),
             "sound": (None, tuning.current("assets.sound_max_kb")),
             "item_art": (tuning.current("assets.item_art_max_dim"), tuning.current("assets.item_art_max_kb"))}
    out = {}
    for kind, spec in KIND_LIMITS.items():
        dim, kb = sizes[kind]
        out[kind] = {**spec, "max_bytes": kb * 1024, **({"max_dim": dim} if dim is not None else {})}
    return out
PNG_SIG = b"\x89PNG\r\n\x1a\n"


class AssetError(ValueError):
    """Raised when an asset is missing, unapproved, tampered with, or invalid."""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _ui(root: Path) -> Path:
    return Path(root) / "content" / "ui"


def _record_path(root: Path, asset_id: str) -> Path:
    return _ui(root) / "assets" / f"{asset_id}.json"


def _file_path(root: Path, asset_id: str, fmt: str) -> Path:
    return Path(root) / "assets" / "ui" / f"{asset_id}.{fmt}"


def _denylist_path(root: Path) -> Path:
    return _ui(root) / "denylist.json"


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)


def valid_asset_id(value: Any) -> bool:
    return isinstance(value, str) and bool(ASSET_ID.fullmatch(value)) and value.rsplit(".", 1)[-1] not in EXTENSIONS


def _check_id(asset_id: str) -> str:
    if not valid_asset_id(asset_id):
        raise ValueError(f"Invalid asset ID {asset_id!r}: use dotted lowercase segments such as ui.icon.health")
    return asset_id


# ----------------------------------------------------------------- file sniffing

def sniff(data: bytes) -> dict[str, Any]:
    """Identify a file by content. Raises ValueError for anything unsupported or animated."""
    if data[:6] in (b"GIF87a", b"GIF89a"):
        raise ValueError("GIF files are not accepted, animated or not")
    if data[:8] == PNG_SIG:
        return _sniff_png(data)
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return _sniff_webp(data)
    if data[:3] == b"\xff\xd8\xff":
        return _sniff_jpeg(data)
    if data[:4] == b"OggS":
        return {"format": "ogg", "width": None, "height": None}
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return {"format": "wav", "width": None, "height": None}
    if data[:4] in (b"\x00\x01\x00\x00", b"true"):
        return {"format": "ttf", "width": None, "height": None}
    if data[:4] == b"OTTO":
        return {"format": "otf", "width": None, "height": None}
    raise ValueError("Unrecognized or unsupported file type")


def _sniff_png(data: bytes) -> dict[str, Any]:
    pos, width, height, saw_idat, end = 8, None, None, False, None
    while pos + 12 <= len(data):
        length = struct.unpack(">I", data[pos:pos + 4])[0]
        kind = data[pos + 4:pos + 8]
        if pos + 12 + length > len(data):
            raise ValueError("PNG chunk runs past the end of the file")
        if kind == b"IHDR" and length >= 8:
            width, height = struct.unpack(">II", data[pos + 8:pos + 16])
        elif kind == b"acTL":
            raise ValueError("Animated PNG (APNG) files are not accepted")
        elif kind == b"IDAT":
            saw_idat = True
        elif kind == b"IEND":
            end = pos + 12 + length
            break
        pos += 12 + length
    if width is None or not saw_idat or end is None:
        raise ValueError("PNG structure is invalid")
    if end != len(data):
        raise ValueError("PNG has trailing data after IEND")
    return {"format": "png", "width": width, "height": height}


def _sniff_webp(data: bytes) -> dict[str, Any]:
    if struct.unpack("<I", data[4:8])[0] + 8 != len(data):
        raise ValueError("WebP size field does not match the file")
    pos, width, height = 12, None, None
    while pos + 8 <= len(data):
        tag = data[pos:pos + 4]
        size = struct.unpack("<I", data[pos + 4:pos + 8])[0]
        body = pos + 8
        if tag in (b"ANIM", b"ANMF"):
            raise ValueError("Animated WebP files are not accepted")
        if tag == b"VP8X" and size >= 10:
            if data[body] & 0x02:
                raise ValueError("Animated WebP files are not accepted")
            width = 1 + int.from_bytes(data[body + 4:body + 7], "little")
            height = 1 + int.from_bytes(data[body + 7:body + 10], "little")
        elif tag == b"VP8 " and size >= 10 and width is None:
            width = struct.unpack("<H", data[body + 6:body + 8])[0] & 0x3FFF
            height = struct.unpack("<H", data[body + 8:body + 10])[0] & 0x3FFF
        elif tag == b"VP8L" and size >= 5 and width is None and data[body] == 0x2F:
            bits = struct.unpack("<I", data[body + 1:body + 5])[0]
            width, height = (bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1
        pos = body + size + (size & 1)
    if width is None:
        raise ValueError("WebP dimensions could not be read")
    return {"format": "webp", "width": width, "height": height}


def _sniff_jpeg(data: bytes) -> dict[str, Any]:
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            pos += 1
            continue
        marker = data[pos + 1]
        if marker in (0xD8, 0x01) or 0xD0 <= marker <= 0xD7 or marker == 0xFF:
            pos += 1 if marker == 0xFF else 2
            continue
        if marker in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            height, width = struct.unpack(">HH", data[pos + 5:pos + 9])
            return {"format": "jpg", "width": width, "height": height}
        pos += 2 + struct.unpack(">H", data[pos + 2:pos + 4])[0]
    raise ValueError("JPEG dimensions could not be read")


def _check_against_kind(kind: str, info: dict[str, Any], size: int) -> None:
    if kind not in KIND_LIMITS:
        raise ValueError(f"Unknown asset kind {kind!r}; valid kinds: {sorted(KIND_LIMITS)}")
    limits = kind_limits()[kind]
    if info["format"] not in limits["formats"]:
        raise ValueError(f"Format {info['format']} is not allowed for kind {kind}; allowed: {sorted(limits['formats'])}")
    if size > limits["max_bytes"]:
        raise ValueError(f"File is {size} bytes; kind {kind} allows at most {limits['max_bytes']}")
    if "max_dim" in limits:
        if not info["width"] or not info["height"]:
            raise ValueError("Image dimensions are missing")
        if info["width"] > limits["max_dim"] or info["height"] > limits["max_dim"]:
            raise ValueError(f"Image is {info['width']}x{info['height']}; kind {kind} allows at most {limits['max_dim']} on each side")


# --------------------------------------------------------------------- denylist

def _load_denylist(root: Path) -> dict[str, Any]:
    path = _denylist_path(root)
    data = _read(path) if path.exists() else {"format": 1, "sha256": {}}
    data.setdefault("dhash", {})
    return data


def _deny(root: Path, sha: str, asset_id: str, reason: str, hashes: list[str] | None = None) -> None:
    """Denylist exact bytes, plus perceptual hashes. The first hash is the original; the rest are
    rotations and crops."""
    data = _load_denylist(root)
    entry = {"asset_id": asset_id, "reason": reason, "at": _now()}
    data["sha256"][sha] = entry
    for i, h in enumerate(hashes or []):
        data["dhash"].setdefault(h, {**entry, "variant": i > 0})
    _write(_denylist_path(root), data)


def _perceptual(data: bytes, info: dict[str, Any]) -> dict | None:
    """Decode an image fully and hash it. Non-image kinds return None."""
    if info["format"] not in ("png", "webp", "jpg"):
        return None
    try:
        img = image_hash.decode(data)
    except image_hash.ImageDecodeError as error:
        raise AssetError(f"Rejected: {error}") from error
    if img.size != (info["width"], info["height"]):
        raise AssetError(f"Rejected: header says {info['width']}x{info['height']} but the image decodes as {img.size[0]}x{img.size[1]}")
    return image_hash.dhash(img)


def near_denied(root: Path, perceptual: dict | None) -> dict[str, Any] | None:
    """The closest denied image within the near-match distance, or None."""
    if not perceptual:
        return None
    denied = _load_denylist(root)["dhash"]
    hit = image_hash.nearest(perceptual, denied)
    if hit is None:
        return None
    return {**denied[hit[0]], "distance": hit[1]}


def is_denied(root: Path, sha: str) -> dict[str, Any] | None:
    return _load_denylist(root)["sha256"].get(sha)


# --------------------------------------------------------------------- incoming

def _safe_incoming(root: Path, relative_path: str) -> Path:
    if not isinstance(relative_path, str) or not relative_path or "\0" in relative_path or Path(relative_path).is_absolute():
        raise ValueError("source_path must be relative to generated_resources/creative_services/incoming")
    base_raw = Path(root) / "generated_resources" / "creative_services" / "incoming"
    base_raw.mkdir(parents=True, exist_ok=True)
    relative = Path(relative_path)
    if any(part in {"..", ""} for part in relative.parts):
        raise ValueError("source_path contains an unsafe segment")
    cursor = base_raw
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("Symbolic links are not accepted")
    base, candidate = base_raw.resolve(), cursor.resolve()
    if base not in candidate.parents:
        raise ValueError("source_path escapes the incoming directory")
    if not candidate.is_file():
        raise FileNotFoundError("source_path must be an existing regular file in the incoming directory")
    return candidate


# -------------------------------------------------------------------- lifecycle

def register_asset(root: Path, asset_id: str, kind: str, source_path: str, license: dict[str, Any],
                   provenance: dict[str, Any], style_tags: list[str] | None = None, role: str = "art") -> dict[str, Any]:
    """Stage an asset as pending. It cannot be used until a GM approves it."""
    _check_id(asset_id)
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if _record_path(root, asset_id).exists():
        raise FileExistsError(f"Asset already registered: {asset_id}")
    tags = list(style_tags or [])
    if len(tags) > tuning.current("assets.max_style_tags") or any(not isinstance(t, str) or not re.fullmatch(r"[a-z][a-z0-9_-]{0,31}", t) for t in tags):
        raise ValueError("style_tags must be up to 8 lowercase tags")
    license = _check_license(license)
    provenance = _check_provenance(provenance)
    source = _safe_incoming(root, source_path)
    data = source.read_bytes()
    try:
        info = sniff(data)
        _check_against_kind(kind, info, len(data))
    except ValueError as error:
        raise AssetError(f"Rejected: {error}") from error
    declared = source.suffix.lower().lstrip(".").replace("jpeg", "jpg")
    if declared != info["format"]:
        raise AssetError(f"Rejected: extension .{declared} does not match the detected format {info['format']}")
    sha = hashlib.sha256(data).hexdigest()
    denied = is_denied(root, sha)
    if denied:
        raise AssetError(f"Rejected: these exact bytes were previously refused as {denied['asset_id']} ({denied['reason']})")
    perceptual = _perceptual(data, info)
    near = near_denied(root, perceptual)
    dest = _file_path(root, asset_id, info["format"])
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, dest)
    record = {
        "schema_version": SCHEMA_VERSION, "asset_id": asset_id, "kind": kind, "format": info["format"],
        "file": dest.relative_to(Path(root)).as_posix(), "sha256": sha, "bytes": len(data),
        "width": info["width"], "height": info["height"], "style_tags": tags,
        "license": license, "provenance": provenance, "status": "pending",
        "registered_by": role, "registered_at": _now(), "perceptual": perceptual, "near_match": near,
        "history": [{"event": "registered", "by": role, "at": _now()}],
    }
    _write(_record_path(root, asset_id), record)
    return record


def _check_license(license: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(license, dict) or license.get("type") not in LICENSE_TYPES:
        raise ValueError(f"license.type must be one of {LICENSE_TYPES}")
    holder = license.get("holder", "")
    if not isinstance(holder, str) or not holder.strip():
        raise ValueError("license.holder is required")
    return {"type": license["type"], "holder": holder.strip()[:tuning.current("assets.name_chars")], "source": str(license.get("source", ""))[:tuning.current("characters.reason_chars")]}


def _check_provenance(provenance: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(provenance, dict) or provenance.get("origin") not in ORIGINS:
        raise ValueError(f"provenance.origin must be one of {ORIGINS}")
    creator = provenance.get("creator", "")
    if not isinstance(creator, str) or not creator.strip():
        raise ValueError("provenance.creator is required")
    clean = {"origin": provenance["origin"], "creator": creator.strip()[:tuning.current("assets.name_chars")]}
    for key in ("tool", "model", "prompt", "job_id"):
        if provenance.get(key):
            clean[key] = str(provenance[key])[:tuning.current("assets.provenance_chars")]
    return clean


def get_asset(root: Path, asset_id: str) -> dict[str, Any]:
    path = _record_path(root, _check_id(asset_id))
    if not path.exists():
        raise FileNotFoundError(f"Asset not found: {asset_id}")
    return _read(path)


def list_assets(root: Path, status: str = "", kind: str = "") -> dict[str, Any]:
    folder = _ui(root) / "assets"
    items = []
    for path in sorted(folder.glob("*.json")) if folder.exists() else []:
        record = _read(path)
        if (not status or record["status"] == status) and (not kind or record["kind"] == kind):
            items.append({k: record[k] for k in ("asset_id", "kind", "status", "format", "bytes", "style_tags")})
    return {"count": len(items), "assets": items}


def _current_hash(root: Path, record: dict[str, Any]) -> str | None:
    path = Path(root) / record["file"]
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else None


def _record_perceptual(root: Path, record: dict[str, Any]) -> list[str]:
    """Denial hashes for a record's file. Falls back to the stored hash when the file is gone."""
    path = Path(root) / record["file"]
    if path.is_file():
        data = path.read_bytes()
        try:
            info = sniff(data)
            if info["format"] in ("png", "webp", "jpg"):
                return image_hash.denial_hashes(image_hash.decode(data))
        except (AssetError, ValueError):
            pass
    stored = record.get("perceptual") or {}
    return [stored["hash"]] if stored.get("detailed") else []


def review_asset(root: Path, asset_id: str, decision: str, notes: str = "",
                 reviewed_by_gm: bool = False, rights_confirmed: bool = False,
                 allow_near_match: bool = False) -> dict[str, Any]:
    """GM decision on a pending asset. Approval pins the file hash. A near match to a denied image
    needs allow_near_match=true, given only after the GM compared both images."""
    if reviewed_by_gm is not True:
        raise PermissionError("Asset review requires explicit GM review: pass reviewed_by_gm=true after viewing the file")
    if decision not in ("approve", "reject"):
        raise ValueError("decision must be approve or reject")
    record = get_asset(root, asset_id)
    if record["status"] != "pending":
        raise ValueError(f"Only pending assets can be reviewed (current status: {record['status']})")
    sha = _current_hash(root, record)
    if decision == "reject":
        _deny(root, record["sha256"], asset_id, notes or "rejected by GM", _record_perceptual(root, record))
        path = Path(root) / record["file"]
        if path.is_file():
            path.unlink()
        record["status"] = "rejected"
    else:
        if sha != record["sha256"]:
            raise AssetError("File changed after registration; refusing to approve")
        if is_denied(root, sha):
            raise AssetError("These bytes are on the denylist")
        if record["license"]["type"] == "unknown":
            raise ValueError("An asset with an unknown license cannot be approved")
        if record["provenance"]["origin"] == "imported" and rights_confirmed is not True:
            raise PermissionError("Imported assets need rights_confirmed=true, confirming the GM holds the rights to use them")
        data = (Path(root) / record["file"]).read_bytes()
        info = sniff(data)
        _check_against_kind(record["kind"], info, len(data))
        near = near_denied(root, _perceptual(data, info))
        if near and allow_near_match is not True:
            raise AssetError(f"Looks like denied asset {near['asset_id']} ({near['reason']}), distance {near['distance']} of 64. "
                             "Compare both images, then pass allow_near_match=true to approve anyway")
        record["status"] = "approved"
        record["approval"] = {"at": _now(), "notes": notes, "rights_confirmed": bool(rights_confirmed),
                              "near_match_override": near if near else None}
    record["history"].append({"event": decision, "by": "gm", "at": _now(), "notes": notes})
    _write(_record_path(root, asset_id), record)
    return record


def revoke_asset(root: Path, asset_id: str, reason: str, reviewed_by_gm: bool = False) -> dict[str, Any]:
    """Withdraw an approved asset. Its bytes join the denylist and screens using it stop compiling."""
    if reviewed_by_gm is not True:
        raise PermissionError("Revoking an asset requires explicit GM review: pass reviewed_by_gm=true")
    record = get_asset(root, asset_id)
    if record["status"] not in ("approved", "quarantined"):
        raise ValueError(f"Only approved or quarantined assets can be revoked (current status: {record['status']})")
    _deny(root, record["sha256"], asset_id, reason or "revoked by GM", _record_perceptual(root, record))
    path = Path(root) / record["file"]
    if path.is_file():
        path.unlink()
    record["status"] = "revoked"
    record["history"].append({"event": "revoked", "by": "gm", "at": _now(), "notes": reason})
    _write(_record_path(root, asset_id), record)
    return record


def verify_asset(root: Path, asset_id: str) -> dict[str, Any]:
    """Re-hash an approved asset. A mismatch or missing file quarantines it."""
    record = get_asset(root, asset_id)
    if record["status"] != "approved":
        return {"asset_id": asset_id, "ok": False, "status": record["status"], "reason": f"status is {record['status']}"}
    sha = _current_hash(root, record)
    if sha == record["sha256"]:
        return {"asset_id": asset_id, "ok": True, "status": "approved", "reason": ""}
    reason = "file is missing" if sha is None else "file hash no longer matches the approved hash"
    record["status"] = "quarantined"
    record["history"].append({"event": "quarantined", "by": "verifier", "at": _now(), "notes": reason})
    _write(_record_path(root, asset_id), record)
    return {"asset_id": asset_id, "ok": False, "status": "quarantined", "reason": reason}


def verify_all(root: Path) -> dict[str, Any]:
    results = [verify_asset(root, item["asset_id"]) for item in list_assets(root, "approved")["assets"]]
    return {"checked": len(results), "failures": [r for r in results if not r["ok"]]}


def resolve_asset(root: Path, asset_id: str, allowed_kinds: list[str] | None = None) -> dict[str, Any]:
    """Return the record only when the asset is approved and intact. Used by compile."""
    if not valid_asset_id(asset_id):
        raise AssetError(f"Invalid asset ID: {asset_id!r}")
    path = _record_path(root, asset_id)
    if not path.exists():
        raise AssetError(f"Unknown asset: {asset_id}")
    record = _read(path)
    if record["status"] != "approved":
        raise AssetError(f"Asset {asset_id} is {record['status']}, not approved")
    check = verify_asset(root, asset_id)
    if not check["ok"]:
        raise AssetError(f"Asset {asset_id} failed verification: {check['reason']}")
    if allowed_kinds is not None and record["kind"] not in allowed_kinds:
        raise AssetError(f"Asset {asset_id} is kind {record['kind']}; this slot accepts {allowed_kinds}")
    return record
