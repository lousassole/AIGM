"""Advisory metadata-based discovery for local community content.

This is a deterministic retrieval/ranking layer, not an LLM. It only inspects
locally installed package manifests and never installs, activates, or executes.
"""
from __future__ import annotations
import json
import re
from pathlib import Path
from typing import Any, Iterable
import tuning

_STOP = {"the", "and", "for", "with", "from", "into", "that", "this", "game", "content", "pack", "package"}


def _tokens(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set().union(*(_tokens(v) for v in value.values())) if value else set()
    if isinstance(value, (list, tuple, set)):
        return set().union(*(_tokens(v) for v in value)) if value else set()
    if not isinstance(value, str):
        return set()
    words = {w.lower() for w in re.findall(r"[a-zA-Z0-9][a-zA-Z0-9_+-]*", value)}
    return {w for w in words if len(w) > 2 and w not in _STOP}


def _strings(value: Any) -> list[str]:
    if isinstance(value, dict):
        return [s for v in value.values() for s in _strings(v)]
    if isinstance(value, (list, tuple)):
        return [s for v in value for s in _strings(v)]
    return [value] if isinstance(value, str) else []


def _version_tuple(value: str) -> tuple[int, int, int] | None:
    match = re.match(r"^\s*(\d+)\.(\d+)(?:\.(\d+))?", str(value))
    return tuple(int(match.group(i) or 0) for i in (1, 2, 3)) if match else None


def _compatible(version: str | None, constraint: str | None) -> bool | None:
    if not version or not constraint:
        return None
    current = _version_tuple(version)
    if current is None:
        return None
    # Compatibility metadata is advisory; support the common comparison forms.
    terms = re.findall(r"(>=|<=|>|<|==|=)?\s*(\d+\.\d+(?:\.\d+)?)", str(constraint))
    if not terms:
        return None
    for op, raw in terms:
        target = _version_tuple(raw)
        if target is None:
            continue
        op = op or "="
        ok = {">=": current >= target, "<=": current <= target, ">": current > target,
              "<": current < target, "=": current == target, "==": current == target}[op]
        if not ok:
            return False
    return True


def _load_installed(project_root: Path) -> list[dict[str, Any]]:
    root = Path(project_root) / "content" / "community_packages"
    results = []
    if not root.exists():
        return results
    for path in sorted(root.glob("*/*/gm_package.json")):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            info_path = path.parent / "INSTALL_INFO.json"
            info = json.loads(info_path.read_text(encoding="utf-8")) if info_path.exists() else {}
            results.append({"manifest": manifest, "path": str(path.parent.relative_to(project_root)),
                            "trust_status": info.get("trust_status", "untrusted"),
                            "active": bool(info.get("activated", False))})
        except (OSError, ValueError, TypeError):
            continue
    return results


def _compatibility(manifest: dict[str, Any], profile: dict[str, Any]) -> dict[str, Any]:
    requirements = manifest.get("required_components", [])
    supported = profile.get("supported_components") or profile.get("available_components")
    missing = sorted(set(requirements) - set(supported)) if isinstance(supported, list) else []
    godot = _compatible(str(profile.get("godot_version", "")), manifest.get("godot_compatibility"))
    framework = _compatible(str(profile.get("framework_version", "")), manifest.get("framework_compatibility"))
    issues = []
    if missing:
        issues.append("Missing supported components: " + ", ".join(missing))
    if godot is False:
        issues.append(f"Godot {profile.get('godot_version')} does not satisfy {manifest.get('godot_compatibility')}")
    if framework is False:
        issues.append(f"Framework {profile.get('framework_version')} does not satisfy {manifest.get('framework_compatibility')}")
    unknown = []
    if godot is None: unknown.append("Godot compatibility not assessed")
    if framework is None: unknown.append("Framework compatibility not assessed")
    if not isinstance(supported, list) and requirements:
        unknown.append("Required components not checked against the project profile")
    return {"compatible": not issues, "issues": issues, "unknowns": unknown,
            "missing_components": missing}


def _rank(manifest: dict[str, Any], profile: dict[str, Any], query: str) -> dict[str, Any]:
    desired = _tokens(profile) | _tokens(query)
    tags = _tokens(manifest.get("tags", []))
    categories = _tokens(manifest.get("categories", []))
    searchable = _tokens({k: manifest.get(k) for k in ("title", "description", "tags", "categories", "package_id")})
    tag_hits = sorted(desired & tags)
    category_hits = sorted(desired & categories)
    text_hits = sorted(desired & searchable)
    # Explicit tags/categories carry more signal than broad description matches.
    base_score = min(100, len(tag_hits) * tuning.current("assets.match_tag") + len(category_hits) * tuning.current("assets.match_category") + len(text_hits) * tuning.current("assets.match_text"))
    comp = _compatibility(manifest, profile)
    score = max(1, base_score - tuning.current("assets.match_issue_penalty") * len(comp["issues"])) if base_score else 0
    return {"score": score, "matched_tags": tag_hits, "matched_categories": category_hits,
            "matched_terms": text_hits, "compatibility": comp}


def recommend_content(project_root: Path, profile: dict[str, Any] | None = None,
                      query: str = "", limit: int = 10, include_untrusted: bool = True) -> dict[str, Any]:
    """Rank installed package metadata against a Game Genesis Profile and free-text intent."""
    if profile is None:
        profile = {}
    if not isinstance(profile, dict):
        raise ValueError("profile must be an object")
    if not isinstance(query, str):
        raise ValueError("query must be a string")
    limit = max(1, min(int(limit), tuning.current("tools.recommend_max")))
    candidates = []
    for item in _load_installed(Path(project_root)):
        manifest = item["manifest"]
        if not include_untrusted and item["trust_status"] != "approved":
            continue
        ranked = _rank(manifest, profile, query)
        if ranked["score"] <= 0:
            continue
        candidates.append({"package_id": manifest.get("package_id"), "version": manifest.get("version"),
            "title": manifest.get("title"), "description": manifest.get("description", ""),
            "categories": manifest.get("categories", []), "tags": manifest.get("tags", []),
            "dependencies": manifest.get("dependencies", []), "required_components": manifest.get("required_components", []),
            "trust_status": item["trust_status"], "active": item["active"], "installed_path": item["path"],
            "recommendation_score": ranked["score"], "matched_tags": ranked["matched_tags"],
            "matched_categories": ranked["matched_categories"], "matched_terms": ranked["matched_terms"],
            "compatibility": ranked["compatibility"],
            "gm_approval_required": item["trust_status"] != "approved" or not item["active"]})
    candidates.sort(key=lambda x: (-x["recommendation_score"], x["package_id"] or "", x["version"] or ""))

    # Collections are also ranked as cohesive bundles. Their own metadata is
    # combined with metadata from any referenced packages already installed.
    installed_by_id: dict[str, list[dict[str, Any]]] = {}
    for item in _load_installed(Path(project_root)):
        installed_by_id.setdefault(item["manifest"].get("package_id", ""), []).append(item)
    collection_root = Path(project_root) / "content" / "community_collections"
    collection_candidates = []
    if collection_root.exists():
        for path in sorted(collection_root.glob("*.json")):
            try:
                collection = json.loads(path.read_text(encoding="utf-8"))
                refs = collection.get("packages", [])
                member_manifests = [x["manifest"] for ref in refs for x in installed_by_id.get(ref.get("package_id", ""), [])]
                synthetic = {"package_id": collection.get("collection_id"), "title": collection.get("title", ""),
                    "description": collection.get("description", ""),
                    "tags": list(collection.get("tags", [])) + [tag for m in member_manifests for tag in m.get("tags", [])],
                    "categories": [ref.get("role", "") for ref in refs] + [cat for m in member_manifests for cat in m.get("categories", [])],
                    "required_components": []}
                ranked = _rank(synthetic, profile, query)
                if ranked["score"] > 0:
                    collection_candidates.append({"collection_id": collection.get("collection_id"),
                        "version": collection.get("version"), "title": collection.get("title"),
                        "description": collection.get("description", ""), "package_count": len(refs),
                        "package_references": refs, "recommendation_score": ranked["score"],
                        "matched_tags": ranked["matched_tags"], "matched_categories": ranked["matched_categories"],
                        "matched_terms": ranked["matched_terms"], "installed_member_count": len(member_manifests),
                        "advisory_only": True})
            except (OSError, ValueError, TypeError):
                continue
    collection_candidates.sort(key=lambda x: (-x["recommendation_score"], x["collection_id"] or ""))
    return {"source": "local_installed_catalog_and_curated_collections", "profile_used": bool(profile), "query": query,
            "candidate_count": len(candidates), "recommendations": candidates[:limit],
            "collection_candidate_count": len(collection_candidates), "collection_recommendations": collection_candidates[:limit],
            "advisory_only": True, "installs_performed": False, "activations_performed": False,
            "scripts_executed": False,
            "limitations": ["Only locally installed packages and locally defined collections are searched; remote providers are not connected.",
                "Ranking is deterministic metadata matching, not model-generated semantic reasoning.",
                "A recommendation is not an approval or a guarantee of runtime compatibility."]}


def explain_package_match(project_root: Path, package_id: str, profile: dict[str, Any] | None = None,
                          version: str = "") -> dict[str, Any]:
    profile = profile or {}
    matches = [x for x in _load_installed(Path(project_root))
               if x["manifest"].get("package_id") == package_id and (not version or x["manifest"].get("version") == version)]
    if not matches:
        raise FileNotFoundError(f"Installed package not found: {package_id}{'@'+version if version else ''}")
    matches.sort(key=lambda x: x["manifest"].get("version", ""), reverse=True)
    item = matches[0]; manifest = item["manifest"]
    ranked = _rank(manifest, profile, "")
    return {"package_id": package_id, "version": manifest.get("version"), "title": manifest.get("title"),
            "recommendation_score": ranked["score"], "matched_tags": ranked["matched_tags"],
            "matched_categories": ranked["matched_categories"], "matched_terms": ranked["matched_terms"],
            "compatibility": ranked["compatibility"], "dependencies": manifest.get("dependencies", []),
            "trust_status": item["trust_status"], "active": item["active"],
            "gm_approval_required": item["trust_status"] != "approved" or not item["active"],
            "advisory_only": True, "no_changes_performed": True}
