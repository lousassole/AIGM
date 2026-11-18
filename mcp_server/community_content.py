"""Portable, platform-independent community content packages.

Archives are treated as untrusted input. Installing never executes scripts.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path, PurePosixPath
from typing import Any

from curated_collections import satisfies as _version_satisfies
import tuning

MANIFEST_NAME = "gm_package.json"
PACKAGE_FORMAT_VERSION = 1
PACKAGE_ID_RE = re.compile(r"^[a-zA-Z0-9][a-zA-Z0-9_.-]{1,79}$")


def _safe_id(value: str) -> str:
    value = str(value).strip()
    if not PACKAGE_ID_RE.fullmatch(value) or value in {".", ".."}:
        raise ValueError(f"Invalid package ID: {value!r}")
    return value


def _safe_relpath(value: str) -> str:
    value = str(value).replace("\\", "/")
    p = PurePosixPath(value)
    if not value or p.is_absolute() or any(part in {"", ".", ".."} for part in p.parts):
        raise ValueError(f"Unsafe package path: {value!r}")
    if "\x00" in value or (p.parts and ":" in p.parts[0]):
        raise ValueError(f"Unsafe package path: {value!r}")
    return p.as_posix()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _read_manifest_from_zip(zf: zipfile.ZipFile) -> dict[str, Any]:
    try:
        raw = zf.read(MANIFEST_NAME)
        manifest = json.loads(raw.decode("utf-8"))
    except KeyError as exc:
        raise ValueError(f"Package is missing {MANIFEST_NAME}") from exc
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError("Package manifest is not valid UTF-8 JSON") from exc
    if not isinstance(manifest, dict):
        raise ValueError("Package manifest must be a JSON object")
    return manifest


def _validate_manifest(manifest: dict[str, Any], names: set[str]) -> list[str]:
    errors: list[str] = []
    if manifest.get("package_format_version") != PACKAGE_FORMAT_VERSION:
        errors.append(f"Unsupported package_format_version: {manifest.get('package_format_version')!r}")
    try:
        _safe_id(manifest.get("package_id", ""))
    except ValueError as exc:
        errors.append(str(exc))
    for key in ("title", "version", "author"):
        if not isinstance(manifest.get(key), str) or not manifest[key].strip():
            errors.append(f"Manifest field '{key}' must be a non-empty string")
    files = manifest.get("files")
    if not isinstance(files, list):
        errors.append("Manifest 'files' must be an array")
        files = []
    declared: set[str] = set()
    for i, item in enumerate(files):
        if not isinstance(item, dict):
            errors.append(f"files[{i}] must be an object")
            continue
        try:
            path = _safe_relpath(item.get("path", ""))
        except ValueError as exc:
            errors.append(f"files[{i}]: {exc}")
            continue
        if path == MANIFEST_NAME:
            errors.append(f"{MANIFEST_NAME} must not be listed as a content file")
        if path in declared:
            errors.append(f"Duplicate manifest file entry: {path}")
        declared.add(path)
        if path not in names:
            errors.append(f"Manifest references missing file: {path}")
        if not re.fullmatch(r"[a-f0-9]{64}", str(item.get("sha256", ""))):
            errors.append(f"files[{i}] has invalid sha256")
    actual = names - {MANIFEST_NAME}
    for path in sorted(actual - declared):
        errors.append(f"Archive contains undeclared file: {path}")
    for path in sorted(declared - actual):
        if path in names:
            continue
    deps = manifest.get("dependencies", [])
    if not isinstance(deps, list):
        errors.append("Manifest 'dependencies' must be an array")
    else:
        for i, dep in enumerate(deps):
            if not isinstance(dep, dict) or not isinstance(dep.get("package_id"), str) or not isinstance(dep.get("version", "*"), str):
                errors.append(f"dependencies[{i}] must contain package_id and string version")
            else:
                try:
                    dep_id = _safe_id(dep["package_id"])
                    if dep_id == manifest.get("package_id"):
                        errors.append("A package cannot depend on itself")
                except ValueError as exc:
                    errors.append(f"dependencies[{i}]: {exc}")
    for key in ("tags", "categories"):
        if key in manifest and (not isinstance(manifest[key], list) or not all(isinstance(x, str) for x in manifest[key])):
            errors.append(f"Manifest '{key}' must be an array of strings")
    license_info = manifest.get("license", {})
    if not isinstance(license_info, (dict, str)):
        errors.append("Manifest 'license' must be an object or string")
    return errors


def validate_archive(archive: Path) -> dict[str, Any]:
    archive = Path(archive)
    if not archive.is_file():
        raise FileNotFoundError(str(archive))
    if archive.stat().st_size > (tuning.current("limits.community_archive_mb") * 1024 * 1024):
        raise ValueError("Package archive exceeds maximum compressed size")
    with zipfile.ZipFile(archive, "r") as zf:
        infos = zf.infolist()
        if len(infos) > tuning.current("limits.community_files") + 1:
            raise ValueError(f"Package contains more than {tuning.current("limits.community_files")} files")
        names: set[str] = set()
        total = 0
        for info in infos:
            if info.is_dir():
                continue
            name = _safe_relpath(info.filename)
            if name in names:
                raise ValueError(f"Duplicate archive entry: {name}")
            names.add(name)
            mode = (info.external_attr >> 16) & 0xFFFF
            if stat.S_ISLNK(mode):
                raise ValueError(f"Symbolic links are not permitted: {name}")
            if info.file_size > (tuning.current("limits.community_file_mb") * 1024 * 1024):
                raise ValueError(f"File exceeds size limit: {name}")
            total += info.file_size
            if total > (tuning.current("limits.community_total_mb") * 1024 * 1024):
                raise ValueError("Package exceeds maximum uncompressed size")
        manifest = _read_manifest_from_zip(zf)
        errors = _validate_manifest(manifest, names)
        checked = []
        for entry in manifest.get("files", []) if isinstance(manifest.get("files"), list) else []:
            if not isinstance(entry, dict) or not isinstance(entry.get("path"), str):
                continue
            try:
                path = _safe_relpath(entry["path"])
                payload = zf.read(path)
            except (ValueError, KeyError, zipfile.BadZipFile) as exc:
                errors.append(f"Could not read {entry.get('path')!r}: {exc}")
                continue
            digest = _sha(payload)
            if digest != entry.get("sha256"):
                errors.append(f"SHA-256 mismatch: {path}")
            if "size" in entry and (not isinstance(entry["size"], int) or entry["size"] != len(payload)):
                errors.append(f"Declared size mismatch: {path}")
            if path.lower().endswith(".json"):
                try:
                    json.loads(payload.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    errors.append(f"Invalid JSON content in {path}: {exc}")
            checked.append(path)
        return {"valid": not errors, "errors": errors, "manifest": manifest,
                "file_count": len(names) - (1 if MANIFEST_NAME in names else 0),
                "uncompressed_bytes": total, "checked_files": checked,
                "scripts_present": any(Path(x).suffix.lower() in {".gd", ".py", ".sh", ".bat", ".ps1", ".dll", ".so", ".dylib"} for x in checked),
                "scripts_execute_on_install": False}


def create_archive(project_root: Path, export_root: Path, package_id: str,
                   metadata: dict[str, Any], file_paths: list[str]) -> dict[str, Any]:
    pid = _safe_id(package_id)
    if not isinstance(metadata, dict):
        raise ValueError("metadata must be an object")
    if not isinstance(file_paths, list) or not file_paths:
        raise ValueError("Select at least one project-relative file")
    root = Path(project_root).resolve()
    payloads: list[tuple[str, bytes]] = []
    seen: set[str] = set()
    total = 0
    for raw in file_paths:
        rel = _safe_relpath(raw)
        if rel == MANIFEST_NAME or rel in seen:
            raise ValueError(f"Invalid or duplicate source path: {rel}")
        seen.add(rel)
        src = (root / rel).resolve()
        if root not in src.parents or not src.is_file():
            raise ValueError(f"Source file must exist inside the Godot project: {rel}")
        size = src.stat().st_size
        if size > (tuning.current("limits.community_file_mb") * 1024 * 1024):
            raise ValueError(f"File exceeds size limit: {rel}")
        total += size
        if total > (tuning.current("limits.community_total_mb") * 1024 * 1024) or len(payloads) >= tuning.current("limits.community_files"):
            raise ValueError("Package exceeds file or total-size limits")
        data = src.read_bytes()
        if src.suffix.lower() == ".json":
            json.loads(data.decode("utf-8"))
        payloads.append((rel, data))
    version = str(metadata.get("version", "1.0.0"))
    manifest = {
        "package_format_version": PACKAGE_FORMAT_VERSION,
        "package_id": pid,
        "version": version,
        "title": str(metadata.get("title", pid.replace("_", " ").title())),
        "description": str(metadata.get("description", "")),
        "author": str(metadata.get("author", "Unknown")),
        "categories": metadata.get("categories", ["general"]),
        "tags": metadata.get("tags", []),
        "godot_compatibility": metadata.get("godot_compatibility", ">=4.5"),
        "framework_compatibility": metadata.get("framework_compatibility", ">=1.0"),
        "dependencies": metadata.get("dependencies", []),
        "required_components": metadata.get("required_components", []),
        "required_resources": metadata.get("required_resources", []),
        "license": metadata.get("license", {"name": "Unspecified", "attribution_required": True}),
        "preview": metadata.get("preview", []),
        "changelog": metadata.get("changelog", "Initial release"),
        "files": [{"path": rel, "size": len(data), "sha256": _sha(data)} for rel, data in payloads],
        "trust": {"status": "untrusted", "scripts_execute_on_install": False}
    }
    export_root = Path(export_root)
    export_root.mkdir(parents=True, exist_ok=True)
    out = export_root / f"{pid}-{version}.gmpackage"
    if out.exists():
        raise FileExistsError(str(out))
    temp = out.with_suffix(out.suffix + ".tmp")
    try:
        with zipfile.ZipFile(temp, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            zf.writestr(MANIFEST_NAME, json.dumps(manifest, indent=2, ensure_ascii=False) + "\n")
            for rel, data in payloads:
                zf.writestr(rel, data)
        temp.replace(out)
    finally:
        if temp.exists():
            temp.unlink()
    return {"created": True, "package_path": str(out.relative_to(Path(project_root).resolve())),
            "manifest": manifest, "size_bytes": out.stat().st_size}


def _installed_root(project_root: Path) -> Path:
    return Path(project_root) / "content" / "community_packages"


def list_installed(project_root: Path) -> list[dict[str, Any]]:
    root = _installed_root(project_root)
    results = []
    if not root.exists():
        return results
    for manifest_path in sorted(root.glob("*/*/gm_package.json")):
        try:
            data = json.loads(manifest_path.read_text(encoding="utf-8"))
            info_path = manifest_path.parent / "INSTALL_INFO.json"
            info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
            results.append({"package_id": data.get("package_id"), "version": data.get("version"),
                            "title": data.get("title"), "path": str(manifest_path.parent.relative_to(project_root)),
                            "trust_status": info.get("trust_status", "untrusted"),
                            "active": bool(info.get("activated", False))})
        except Exception as exc:
            results.append({"path": str(manifest_path.parent), "error": str(exc)})
    return results


def install_archive(project_root: Path, archive: Path) -> dict[str, Any]:
    root = Path(project_root).resolve()
    archive = Path(archive).resolve()
    if root not in archive.parents or not archive.is_file():
        raise ValueError("Package archive must be an existing file inside the project")
    report = validate_archive(archive)
    if not report["valid"]:
        raise ValueError("Package validation failed: " + "; ".join(report["errors"]))
    manifest = report["manifest"]
    pid, version = _safe_id(manifest["package_id"]), str(manifest["version"])
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.+-]{0,39}", version):
        raise ValueError("Invalid package version")
    target = _installed_root(root) / pid / version
    if target.exists():
        raise FileExistsError(f"Package already installed: {pid}@{version}")
    target.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".install-", dir=str(target.parent)))
    try:
        with zipfile.ZipFile(archive, "r") as zf:
            for info in zf.infolist():
                if info.is_dir():
                    continue
                rel = _safe_relpath(info.filename)
                dest = (staging / rel).resolve()
                if staging.resolve() not in dest.parents:
                    raise ValueError(f"Archive path escapes installation root: {rel}")
                dest.parent.mkdir(parents=True, exist_ok=True)
                with zf.open(info, "r") as src, dest.open("wb") as dst:
                    shutil.copyfileobj(src, dst)
        # Validate extracted copy before making it visible.
        extracted_manifest = json.loads((staging / MANIFEST_NAME).read_text(encoding="utf-8"))
        (staging / "INSTALL_INFO.json").write_text(json.dumps({
            "installed": True, "activated": False, "trust_status": "untrusted",
            "scripts_executed": False
        }, indent=2) + "\n", encoding="utf-8")
        staging.replace(target)
    except Exception:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return {"installed": True, "activated": False, "trust_status": "untrusted",
            "package_id": pid, "version": version, "title": extracted_manifest.get("title"),
            "path": str(target.relative_to(root)), "scripts_executed": False}


def uninstall_package(project_root: Path, package_id: str, version: str = "") -> dict[str, Any]:
    pid = _safe_id(package_id)
    root = _installed_root(project_root)
    candidates = [root / pid / version] if version else sorted((root / pid).glob("*")) if (root / pid).exists() else []
    candidates = [p for p in candidates if p.is_dir()]
    if not candidates:
        raise FileNotFoundError(f"Installed package not found: {pid}")
    removed = []
    installed = list_installed(project_root)
    for target in candidates:
        manifest_path = target / MANIFEST_NAME
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        ver = str(manifest.get("version", target.name))
        dependents = []
        for item in installed:
            if item.get("package_id") == pid and item.get("version") == ver:
                continue
            mp = Path(project_root) / item.get("path", "") / MANIFEST_NAME
            try:
                other = json.loads(mp.read_text(encoding="utf-8"))
            except Exception:
                continue
            for dep in other.get("dependencies", []):
                if dep.get("package_id") == pid:
                    try:
                        if _version_satisfies(ver, dep.get("version", "*")):
                            dependents.append(other.get("package_id"))
                    except ValueError:
                        dependents.append(other.get("package_id"))
        if dependents:
            raise ValueError(f"Cannot uninstall {pid}@{ver}; required by: {sorted(set(dependents))}")
        shutil.rmtree(target)
        removed.append(ver)
        try:
            target.parent.rmdir()
        except OSError:
            pass
    return {"uninstalled": True, "package_id": pid, "versions_removed": removed}


def search_installed(project_root: Path, query: str = "", category: str = "", tags: list[str] | None = None) -> list[dict[str, Any]]:
    q = query.casefold().strip()
    required_tags = set(tags or [])
    results = []
    for item in list_installed(project_root):
        if "error" in item:
            continue
        manifest = json.loads((Path(project_root) / item["path"] / MANIFEST_NAME).read_text(encoding="utf-8"))
        haystack = " ".join(str(manifest.get(k, "")) for k in ("title", "description", "package_id", "author")).casefold()
        if q and q not in haystack:
            continue
        if category and category not in manifest.get("categories", []):
            continue
        if not required_tags.issubset(set(manifest.get("tags", []))):
            continue
        results.append({**item, "description": manifest.get("description", ""),
                        "categories": manifest.get("categories", []), "tags": manifest.get("tags", [])})
    return results


def get_dependencies(project_root: Path, package_id: str, version: str = "") -> dict[str, Any]:
    pid = _safe_id(package_id)
    matches = [x for x in list_installed(project_root) if x.get("package_id") == pid and (not version or x.get("version") == version)]
    if not matches:
        raise FileNotFoundError(f"Installed package not found: {pid}")
    manifest = json.loads((Path(project_root) / matches[0]["path"] / MANIFEST_NAME).read_text(encoding="utf-8"))
    installed = list_installed(project_root)
    status = []
    for dep in manifest.get("dependencies", []):
        found = []
        for item in installed:
            if item.get("package_id") != dep["package_id"]:
                continue
            try:
                if _version_satisfies(str(item.get("version", "")), dep.get("version", "*")):
                    found.append(item)
            except ValueError:
                pass
        status.append({**dep, "satisfied": bool(found), "installed_versions": [x.get("version") for x in found]})
    return {"package_id": pid, "version": manifest.get("version"), "dependencies": status,
            "all_satisfied": all(x["satisfied"] for x in status)}


TRUST_ACTIONS = {"approve_activate", "disable", "quarantine"}
SCRIPT_SUFFIXES = {".gd", ".py", ".sh", ".bat", ".ps1", ".dll", ".so", ".dylib", ".exe"}


def _installed_package_dir(project_root: Path, package_id: str, version: str = "") -> Path:
    pid = _safe_id(package_id)
    base = _installed_root(project_root).resolve()
    candidates = [base / pid / version] if version else sorted((base / pid).glob("*")) if (base / pid).exists() else []
    candidates = [p.resolve() for p in candidates if p.is_dir()]
    candidates = [p for p in candidates if base in p.parents and (p / MANIFEST_NAME).is_file()]
    if not candidates:
        raise FileNotFoundError(f"Installed package not found: {pid}" + (f"@{version}" if version else ""))
    if len(candidates) > 1:
        raise ValueError(f"Multiple versions installed for {pid}; specify version")
    return candidates[0]


def _verify_installed_payload(package_dir: Path, manifest: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    entries = manifest.get("files", [])
    if not isinstance(entries, list):
        return ["Installed manifest files field is not an array"]
    for item in entries:
        if not isinstance(item, dict):
            errors.append("Malformed installed file entry")
            continue
        try:
            rel = _safe_relpath(item.get("path", ""))
            target = (package_dir / rel).resolve()
            if package_dir.resolve() not in target.parents or not target.is_file():
                errors.append(f"Missing or unsafe installed file: {rel}")
                continue
            data = target.read_bytes()
            if _sha(data) != item.get("sha256"):
                errors.append(f"SHA-256 mismatch: {rel}")
            if "size" in item and item["size"] != len(data):
                errors.append(f"Declared size mismatch: {rel}")
            if target.suffix.lower() == ".json":
                json.loads(data.decode("utf-8"))
        except (ValueError, OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            errors.append(f"Invalid installed file entry {item.get('path')!r}: {exc}")
    return errors


def inspect_installed_package(project_root: Path, package_id: str, version: str = "") -> dict[str, Any]:
    package_dir = _installed_package_dir(project_root, package_id, version)
    manifest = json.loads((package_dir / MANIFEST_NAME).read_text(encoding="utf-8"))
    info_path = package_dir / "INSTALL_INFO.json"
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
    integrity_errors = _verify_installed_payload(package_dir, manifest)
    files = []
    for entry in manifest.get("files", []):
        if isinstance(entry, dict) and isinstance(entry.get("path"), str):
            suffix = Path(entry["path"]).suffix.lower()
            files.append({"path": entry["path"], "size": entry.get("size"),
                          "script_or_binary": suffix in SCRIPT_SUFFIXES})
    dependency_report = get_dependencies(project_root, str(manifest.get("package_id")), str(manifest.get("version")))
    return {
        "package_id": manifest.get("package_id"), "version": manifest.get("version"),
        "title": manifest.get("title"), "description": manifest.get("description", ""),
        "author": manifest.get("author"), "license": manifest.get("license"),
        "categories": manifest.get("categories", []), "tags": manifest.get("tags", []),
        "godot_compatibility": manifest.get("godot_compatibility"),
        "framework_compatibility": manifest.get("framework_compatibility"),
        "required_components": manifest.get("required_components", []),
        "required_resources": manifest.get("required_resources", []),
        "dependencies": dependency_report["dependencies"],
        "dependencies_satisfied": dependency_report["all_satisfied"],
        "files": files, "scripts_or_binaries_present": any(x["script_or_binary"] for x in files),
        "trust_status": info.get("trust_status", "untrusted"),
        "active": bool(info.get("activated", False)),
        "trust_history": info.get("trust_history", []),
        "integrity_valid": not integrity_errors, "integrity_errors": integrity_errors,
        "scripts_executed": False, "scripts_execute_on_activation": False,
        "package_path": str(package_dir.relative_to(Path(project_root).resolve()))
    }


def set_package_trust_state(project_root: Path, package_id: str, action: str,
                            version: str = "", reason: str = "") -> dict[str, Any]:
    if action not in TRUST_ACTIONS:
        raise ValueError(f"Unsupported trust action: {action}. Choose from {sorted(TRUST_ACTIONS)}")
    package_dir = _installed_package_dir(project_root, package_id, version)
    manifest_path = package_dir / MANIFEST_NAME
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    info_path = package_dir / "INSTALL_INFO.json"
    info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
    if action == "approve_activate":
        integrity_errors = _verify_installed_payload(package_dir, manifest)
        if integrity_errors:
            raise ValueError("Package integrity check failed: " + "; ".join(integrity_errors))
        deps = get_dependencies(project_root, str(manifest.get("package_id")), str(manifest.get("version")))
        if not deps["all_satisfied"]:
            missing = [x["package_id"] for x in deps["dependencies"] if not x["satisfied"]]
            raise ValueError("Cannot activate package; missing or incompatible dependencies: " + ", ".join(missing))
        info.update({"trust_status": "approved", "activated": True})
    elif action == "disable":
        info.update({"activated": False})
        if info.get("trust_status") == "approved":
            info["trust_status"] = "approved"
    elif action == "quarantine":
        info.update({"activated": False, "trust_status": "quarantined"})
    history = info.setdefault("trust_history", [])
    if not isinstance(history, list):
        history = info["trust_history"] = []
    history.append({"action": action, "reason": str(reason)[:500], "scripts_executed": False})
    info["scripts_executed"] = False
    temp = info_path.with_suffix(".json.tmp")
    temp.write_text(json.dumps(info, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(info_path)
    return {"updated": True, "package_id": manifest.get("package_id"),
            "version": manifest.get("version"), "trust_status": info.get("trust_status", "untrusted"),
            "active": bool(info.get("activated", False)), "action": action,
            "scripts_executed": False, "reason": str(reason)[:500]}
