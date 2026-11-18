"""Versioned, package-reference community collections and dependency planning.

Collections never copy package payloads and resolution never downloads, activates,
or executes content. It produces a reviewable plan for the Game Master.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any

COLLECTION_FORMAT_VERSION = 1
_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{1,79}$")
_SEMVER = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?(?:\+[0-9A-Za-z.-]+)?$")


def _id(value: str) -> str:
    value = str(value).strip()
    if not _ID.fullmatch(value) or value in {".", ".."}:
        raise ValueError(f"Invalid collection/package ID: {value!r}")
    return value


def _version(value: str) -> tuple[int, int, int]:
    m = _SEMVER.fullmatch(str(value))
    if not m:
        raise ValueError(f"Version must use semantic X.Y.Z form: {value!r}")
    return tuple(int(m.group(i)) for i in range(1, 4))


def satisfies(version: str, constraint: str = "*") -> bool:
    """Supported constraints: *, exact X.Y.Z, ^X.Y.Z, ~X.Y.Z, comma-separated comparisons."""
    v = _version(version)
    c = str(constraint or "*").strip()
    if c in ("", "*"):
        return True
    if c.startswith("^"):
        base = _version(c[1:])
        upper = (base[0] + 1, 0, 0) if base[0] else ((0, base[1] + 1, 0) if base[1] else (0, 0, base[2] + 1))
        return base <= v < upper
    if c.startswith("~"):
        base = _version(c[1:])
        return base <= v < (base[0], base[1] + 1, 0)
    if _SEMVER.fullmatch(c):
        return v == _version(c)
    for term in c.split(","):
        term = term.strip()
        m = re.fullmatch(r"(>=|<=|>|<|==|=)\s*(.+)", term)
        if not m:
            raise ValueError(f"Unsupported version constraint: {constraint!r}")
        op, raw = m.groups(); target = _version(raw)
        if not {">=": v >= target, "<=": v <= target, ">": v > target, "<": v < target, "==": v == target, "=": v == target}[op]:
            return False
    return True


def _root(project_root: Path) -> Path:
    return Path(project_root) / "content" / "community_collections"


def validate_definition(definition: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if not isinstance(definition, dict): return ["Collection definition must be an object"]
    if definition.get("collection_format_version") != COLLECTION_FORMAT_VERSION:
        errors.append(f"Unsupported collection_format_version: {definition.get('collection_format_version')!r}")
    try: _id(definition.get("collection_id", ""))
    except ValueError as e: errors.append(str(e))
    for key in ("version", "title", "author"):
        if not isinstance(definition.get(key), str) or not definition[key].strip(): errors.append(f"'{key}' must be a non-empty string")
    try: _version(definition.get("version", ""))
    except ValueError as e: errors.append(str(e))
    entries = definition.get("packages")
    if not isinstance(entries, list) or not entries: errors.append("'packages' must be a non-empty array")
    else:
        seen = set()
        for i, entry in enumerate(entries):
            if not isinstance(entry, dict): errors.append(f"packages[{i}] must be an object"); continue
            try: pid = _id(entry.get("package_id", ""))
            except ValueError as e: errors.append(f"packages[{i}]: {e}"); continue
            if pid in seen: errors.append(f"Duplicate package reference: {pid}")
            seen.add(pid)
            if not isinstance(entry.get("version", "*"), str): errors.append(f"packages[{i}].version must be a string")
            else:
                constraint = entry.get("version", "*")
                try:
                    if constraint not in ("", "*"):
                        if not (constraint.startswith(("^", "~")) or _SEMVER.fullmatch(constraint)):
                            terms = [x.strip() for x in constraint.split(",")]
                            if not terms or any(not re.fullmatch(r"(>=|<=|>|<|==|=)\s*" + _SEMVER.pattern[1:-1], term) for term in terms):
                                raise ValueError(f"Unsupported version constraint: {constraint!r}")
                            for term in terms:
                                _version(re.sub(r"^(>=|<=|>|<|==|=)\s*", "", term))
                        elif constraint.startswith(("^", "~")):
                            _version(constraint[1:])
                except ValueError as e: errors.append(f"packages[{i}].version: {e}")
            if "required" in entry and not isinstance(entry["required"], bool): errors.append(f"packages[{i}].required must be boolean")
    return errors


def create_collection(project_root: Path, collection_id: str, definition: dict[str, Any], overwrite: bool = False) -> dict[str, Any]:
    cid = _id(collection_id); data = dict(definition); data.update({"collection_format_version": COLLECTION_FORMAT_VERSION, "collection_id": cid})
    data.setdefault("version", "1.0.0"); data.setdefault("author", "Unknown"); data.setdefault("title", cid.replace("_", " ").title())
    errors = validate_definition(data)
    if errors: return {"created": False, "validation_errors": errors}
    path = _root(project_root) / f"{cid}.json"
    if path.exists() and not overwrite: raise FileExistsError(f"Collection already exists: {cid}")
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(".json.tmp"); temp.write_text(json.dumps(data, indent=2, ensure_ascii=False)+"\n", encoding="utf-8"); temp.replace(path)
    return {"created": True, "collection_id": cid, "path": str(path.relative_to(project_root)), "collection": data}


def list_collections(project_root: Path) -> list[dict[str, Any]]:
    root = _root(project_root); out = []
    if root.exists():
        for p in sorted(root.glob("*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8")); out.append({"collection_id": d.get("collection_id"), "version": d.get("version"), "title": d.get("title"), "package_count": len(d.get("packages", [])), "path": str(p.relative_to(project_root))})
            except Exception as e: out.append({"path": str(p), "error": str(e)})
    return out


def get_collection(project_root: Path, collection_id: str) -> dict[str, Any]:
    p = _root(project_root) / f"{_id(collection_id)}.json"
    if not p.is_file(): raise FileNotFoundError(f"Collection not found: {collection_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def _installed(project_root: Path) -> list[dict[str, Any]]:
    root = Path(project_root) / "content" / "community_packages"; out = []
    if root.exists():
        for p in sorted(root.glob("*/*/gm_package.json")):
            try:
                manifest = json.loads(p.read_text(encoding="utf-8")); info_p = p.parent / "INSTALL_INFO.json"
                info = json.loads(info_p.read_text(encoding="utf-8")) if info_p.exists() else {}
                out.append({"manifest": manifest, "path": p.parent, "trust_status": info.get("trust_status", "untrusted"), "active": bool(info.get("activated", False))})
            except Exception: continue
    return out


def resolve_collection(project_root: Path, collection_id: str) -> dict[str, Any]:
    collection = get_collection(project_root, collection_id); errors = validate_definition(collection)
    if errors: return {"resolved": False, "errors": errors, "collection_id": collection_id}
    installed = _installed(project_root); by_id: dict[str, list[dict[str, Any]]] = {}
    for p in installed: by_id.setdefault(p["manifest"].get("package_id", ""), []).append(p)
    constraints: dict[str, list[str]] = {}; required: dict[str, bool] = {}; reasons: dict[str, list[str]] = {}
    for e in collection["packages"]:
        pid=e["package_id"]; constraints.setdefault(pid, []).append(e.get("version", "*")); required[pid]=e.get("required", True); reasons.setdefault(pid, []).append("collection entry")
    selected: dict[str, dict[str, Any]] = {}; missing=[]; conflicts=[]; cycles=[]; visiting=[]
    def walk(pid: str):
        if pid in visiting:
            cycles.append(" -> ".join(visiting + [pid])); return
        candidates = by_id.get(pid, [])
        accepted=[]
        for candidate in candidates:
            ver = candidate["manifest"].get("version", "")
            try: ok = all(satisfies(ver, c) for c in constraints.get(pid, ["*"]))
            except ValueError: ok = False
            if ok: accepted.append(candidate)
        if not accepted:
            if candidates: conflicts.append({"package_id": pid, "constraints": constraints.get(pid, []), "installed_versions": [x["manifest"].get("version") for x in candidates]})
            elif required.get(pid, True): missing.append({"package_id": pid, "constraints": constraints.get(pid, ["*"]), "required_by": reasons.get(pid, [])})
            return
        accepted.sort(key=lambda x: _version(x["manifest"].get("version", "0.0.0")), reverse=True)
        chosen=accepted[0]; ver=chosen["manifest"]["version"]
        if pid in selected:
            if selected[pid]["manifest"]["version"] != ver: conflicts.append({"package_id": pid, "reason": "Multiple versions required"})
            return
        selected[pid]=chosen; visiting.append(pid)
        for dep in chosen["manifest"].get("dependencies", []):
            depid=dep.get("package_id", ""); constraint=dep.get("version", "*")
            constraints.setdefault(depid, []).append(constraint); required[depid]=True; reasons.setdefault(depid, []).append(f"{pid}@{ver}")
            walk(depid)
        visiting.pop()
    for entry in collection["packages"]:
        if entry.get("required", True): walk(entry["package_id"])
        elif entry["package_id"] in by_id: walk(entry["package_id"])
    packages=[]
    for pid, item in sorted(selected.items()):
        manifest=item["manifest"]
        packages.append({"package_id": pid, "version": manifest.get("version"), "title": manifest.get("title"), "trust_status": item["trust_status"], "active": item["active"], "eligible": item["trust_status"] == "approved" and item["active"], "path": str(item["path"].relative_to(project_root))})
    unapproved=[{"package_id":p["package_id"],"version":p["version"],"trust_status":p["trust_status"],"active":p["active"]} for p in packages if not p["eligible"]]
    return {"resolved": not (missing or conflicts or cycles), "ready_for_gm_review": not (missing or conflicts or cycles or unapproved), "collection_id": collection["collection_id"], "collection_version": collection["version"], "packages": packages, "missing": missing, "conflicts": conflicts, "cycles": cycles, "unapproved_or_inactive": unapproved, "plan_only": True, "downloads_performed": False, "activation_performed": False}


def compare_collections(project_root: Path, collection_id: str, proposed: dict[str, Any]) -> dict[str, Any]:
    current=get_collection(project_root, collection_id); candidate=dict(proposed); candidate.setdefault("collection_id", collection_id); candidate.setdefault("collection_format_version", COLLECTION_FORMAT_VERSION)
    if candidate.get("collection_id") != collection_id:
        return {"valid": False, "errors": ["Proposed collection_id must match the collection being revised"]}
    errors=validate_definition(candidate)
    if errors: return {"valid":False,"errors":errors}
    old={x["package_id"]:x for x in current["packages"]}; new={x["package_id"]:x for x in candidate["packages"]}
    added=[new[k] for k in sorted(new.keys()-old.keys())]; removed=[old[k] for k in sorted(old.keys()-new.keys())]
    changed=[{"package_id":k,"from":old[k].get("version","*"),"to":new[k].get("version","*")} for k in sorted(old.keys()&new.keys()) if old[k].get("version","*") != new[k].get("version","*") or old[k].get("required",True) != new[k].get("required",True)]
    return {"valid":True,"collection_id":collection_id,"from_version":current["version"],"to_version":candidate["version"],"added":added,"removed":removed,"changed":changed,"approval_required":True,"applied":False}
