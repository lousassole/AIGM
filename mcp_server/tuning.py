"""Every gameplay value in one place (see docs/TUNING.md).

content/tuning/defaults.json is the registry: each key has its value, type, limits, unit, and meaning.
The GM overrides any key per campaign in content/tuning/campaigns/<campaign>.json. Component defaults
come from component_schemas/<type>.json and override as "components.<type>.<field>".
GMTuning (Godot) reads the same files and reloads the campaign file while the game runs.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

TYPES = ("int", "float", "bool", "string", "color", "int_pair", "float_pair", "int_list", "string_list")
_SCHEMA_TYPES = {"integer": "int", "number": "float", "boolean": "bool", "string": "string"}
_KEY = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)+$")
_COLOR = re.compile(r"^#([0-9a-fA-F]{6}|[0-9a-fA-F]{8})$")
BUNDLED = Path(__file__).resolve().parents[1] / "godot_project"


class TuningError(ValueError):
    pass


def defaults_path(root: Path) -> Path:
    return Path(root) / "content" / "tuning" / "defaults.json"


def campaign_path(root: Path, campaign: str) -> Path:
    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$", campaign):
        raise TuningError(f"Invalid campaign id: {campaign}")
    return Path(root) / "content" / "tuning" / "campaigns" / f"{campaign}.json"


def _campaign(root: Path, campaign: str | None) -> str:
    import characters
    return characters.campaign_id(root, campaign)


_REGISTRY: dict = {}


def registry(root: Path) -> dict:
    """key -> definition, the defaults file plus every component schema field with a default. Cached until a
    file changes."""
    p = defaults_path(root)
    schemas = Path(root) / "component_schemas"
    stamp = (p.stat().st_mtime_ns if p.exists() else 0,
             tuple(f.stat().st_mtime_ns for f in sorted(schemas.glob("*.json"))) if schemas.exists() else ())
    hit = _REGISTRY.get(str(root))
    if hit and hit[0] == stamp:
        return dict(hit[1])
    out = _read_registry(root)
    _REGISTRY[str(root)] = (stamp, out)
    return dict(out)


def _read_registry(root: Path) -> dict:
    p = defaults_path(root)
    out = dict(json.loads(p.read_text(encoding="utf-8")).get("values", {})) if p.exists() else {}
    schemas = Path(root) / "component_schemas"
    for f in sorted(schemas.glob("*.json")) if schemas.exists() else []:
        data = json.loads(f.read_text(encoding="utf-8"))
        for field, spec in (data.get("fields") or data.get("properties") or {}).items():  # two schema styles
            t = _SCHEMA_TYPES.get(str(spec.get("type", "")))
            if t and "default" in spec:
                d = {"value": spec["default"], "type": t, "description": spec.get("description", "")}
                for ours, theirs in (("min", "minimum"), ("max", "maximum")):
                    if ours in spec or theirs in spec:
                        d[ours] = spec.get(ours, spec.get(theirs))
                out[f"components.{f.stem}.{field}"] = d
    return out


def overrides(root: Path, campaign: str | None = None) -> dict:
    p = campaign_path(root, _campaign(root, campaign))
    return dict(json.loads(p.read_text(encoding="utf-8")).get("values", {})) if p.exists() else {}


def check(definition: dict, value: Any) -> str | None:
    """Why a value does not fit its definition, or None."""
    t = definition.get("type", "float")
    num = isinstance(value, (int, float)) and not isinstance(value, bool)
    ok = {"int": num and float(value) == int(value), "float": num, "bool": isinstance(value, bool), "string": isinstance(value, str),
          "color": isinstance(value, str) and bool(_COLOR.match(value)),
          "int_pair": isinstance(value, list) and len(value) == 2 and all(isinstance(v, int) and not isinstance(v, bool) for v in value),
          "float_pair": isinstance(value, list) and len(value) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in value),
          "int_list": isinstance(value, list) and 0 < len(value) <= 64 and all(isinstance(v, int) and not isinstance(v, bool) for v in value),
          "string_list": isinstance(value, list) and len(value) <= 256 and all(isinstance(v, str) for v in value)}.get(t, False)
    if not ok:
        return f"must be {t}"
    for v in (value if isinstance(value, list) else [value] if num else []):
        if "min" in definition and v < definition["min"]:
            return f"must be at least {definition['min']}"
        if "max" in definition and v > definition["max"]:
            return f"must be at most {definition['max']}"
    return None


def value(root: Path, key: str, campaign: str | None = None) -> Any:
    reg = registry(root)
    if key not in reg:
        raise TuningError(f"Unknown key: {key}")
    over = overrides(root, campaign)
    return over[key] if key in over and check(reg[key], over[key]) is None else reg[key]["value"]


def values(root: Path | None = None, prefix: str = "", campaign: str | None = "default") -> dict:
    """key -> value for every key under prefix: the campaign's values, or the bundled defaults alone when root is None."""
    given = root is not None
    root = Path(root) if given else BUNDLED
    reg = registry(root)
    over = overrides(root, campaign) if given else {}
    return {k: (over[k] if k in over and check(d, over[k]) is None else d["value"]) for k, d in reg.items() if k.startswith(prefix)}


def list_values(root: Path, prefix: str = "", campaign: str | None = None) -> list[dict]:
    reg = registry(root)
    over = overrides(root, campaign)
    out = []
    for k in sorted(reg):
        if k.startswith(prefix):
            d = reg[k]
            out.append({"key": k, "value": over.get(k, d["value"]), "default": d["value"], "overridden": k in over,
                        **{f: d[f] for f in ("type", "min", "max", "unit", "description") if f in d}})
    return out


def set_value(root: Path, key: str, new: Any, role: str, campaign: str | None = None) -> dict:
    """The GM's override for one key in one campaign. A change applies in the running game within a second."""
    if role not in ("gm", "coding"):
        raise PermissionError("Only the gm or coding role changes tuning")
    reg = registry(root)
    if key not in reg:
        raise TuningError(f"Unknown key: {key}")
    problem = check(reg[key], new)
    if problem:
        raise TuningError(f"{key} {problem}")
    camp = _campaign(root, campaign)
    p = campaign_path(root, camp)
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"format": 1, "campaign": camp, "values": {}}
    data.setdefault("values", {})[key] = new
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return {"key": key, "value": new, "default": reg[key]["value"], "campaign": camp}


def reset(root: Path, key: str, role: str, campaign: str | None = None) -> dict:
    if role not in ("gm", "coding"):
        raise PermissionError("Only the gm or coding role changes tuning")
    camp = _campaign(root, campaign)
    p = campaign_path(root, camp)
    data = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"values": {}}
    removed = key in data.get("values", {})
    data.get("values", {}).pop(key, None)
    if p.exists():
        p.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    return {"key": key, "reset": removed, "campaign": camp}


def validate_defaults(root: Path) -> list[str]:
    """Problems with the registry itself: key names, types, limits, and each value within its limits."""
    errors = []
    data = json.loads(defaults_path(root).read_text(encoding="utf-8"))
    for k, d in (data.get("values") or {}).items():
        if not _KEY.match(k):
            errors.append(f"{k}: keys are dotted lowercase names")
        if d.get("type") not in TYPES:
            errors.append(f"{k}: type must be one of {TYPES}")
            continue
        if not str(d.get("description", "")).strip():
            errors.append(f"{k}: needs a description")
        problem = check(d, d.get("value"))
        if problem:
            errors.append(f"{k}: its value {problem}")
    return errors


# ------------------------------------------------------------------ the server's own values

_ROOT: Path | None = None
_CACHE: dict = {"stamp": None, "values": {}}


def set_root(root: Path) -> None:
    """The project the server runs on; tuning.current reads its campaign's values."""
    global _ROOT
    _ROOT = Path(root)
    _CACHE["stamp"] = None


def current(key: str) -> Any:
    """A value for the project the server runs on (its active campaign), else the bundled defaults.
    Cached until the registry or the campaign file changes."""
    import time
    now = time.monotonic()
    if _CACHE["stamp"] is not None and now - _CACHE.get("checked", 0.0) < 0.5 and key in _CACHE["values"]:
        return _CACHE["values"][key]  # files are checked at most twice a second
    _CACHE["checked"] = now
    root = _ROOT if _ROOT is not None and defaults_path(_ROOT).exists() else BUNDLED
    files = [defaults_path(root)]
    try:
        files.append(campaign_path(root, _campaign(root, None)))
    except Exception:
        pass
    stamp = (str(root),) + tuple(f.stat().st_mtime_ns if f.exists() else 0 for f in files)
    if _CACHE["stamp"] != stamp:
        _CACHE["values"] = values(root, "", None) if root != BUNDLED else values(None)
        _CACHE["stamp"] = stamp
    if key not in _CACHE["values"]:
        raise TuningError(f"Unknown key: {key}")
    return _CACHE["values"][key]
