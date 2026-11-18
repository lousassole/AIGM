"""Provider-agnostic orchestration hooks for external creative AI services.

This module stores provider metadata and generation jobs, but never stores API
secrets, executes downloaded provider code, or silently approves generated files.
Trusted provider adapters can be registered by locally installed integrations.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol
import tuning

SCHEMA_VERSION = 1
CAPABILITIES = {
    "image.generate": {"label": "Image generation", "outputs": ["png", "jpg", "webp"]},
    "image.edit": {"label": "Image editing", "outputs": ["png", "jpg", "webp"]},
    "image.texture": {"label": "Texture generation", "outputs": ["png", "jpg", "webp"]},
    "image.sprite": {"label": "Sprite and sprite-sheet generation", "outputs": ["png", "webp"]},
    "image.concept": {"label": "Concept art and mood boards", "outputs": ["png", "jpg", "webp"]},
    "model.3d": {"label": "3D model generation", "outputs": ["glb", "gltf", "obj", "fbx"]},
    "audio.music": {"label": "Music generation", "outputs": ["wav", "ogg", "mp3", "flac"]},
    "audio.sfx": {"label": "Sound effect generation", "outputs": ["wav", "ogg", "mp3", "flac"]},
    "audio.voice": {"label": "Voice/audio performance generation", "outputs": ["wav", "ogg", "mp3", "flac"]},
    "voice.tts": {"label": "Text-to-speech", "outputs": ["wav", "ogg", "mp3", "flac"]},
    "speech.transcribe": {"label": "Speech-to-text transcription", "outputs": ["json", "txt", "srt", "vtt"]},
}


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _id(value: str, label: str = "ID") -> str:
    value = str(value or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,79}", value):
        raise ValueError(f"{label} must be 1-80 safe characters (letters, numbers, _, -, .)")
    return value


def _base(root: Path) -> Path:
    return Path(root) / "content" / "creative_services"


def _read(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _write(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def _assert_no_secret_fields(value: Any, location: str = "value") -> None:
    forbidden = re.compile(r"(api.?key|secret|password|token|authorization|credential|private.?key)", re.I)
    if isinstance(value, dict):
        for key, child in value.items():
            if forbidden.search(str(key)):
                raise ValueError(f"Sensitive field names are not accepted in persisted {location}: {key}")
            _assert_no_secret_fields(child, location)
    elif isinstance(value, list):
        for child in value:
            _assert_no_secret_fields(child, location)


class ProviderAdapter(Protocol):
    """Trusted local adapter contract. Implementations may call external APIs."""
    adapter_id: str

    def submit(self, provider: dict[str, Any], request: dict[str, Any], job_id: str) -> dict[str, Any]: ...


class ManualHandoffAdapter:
    adapter_id = "manual_handoff"

    def submit(self, provider: dict[str, Any], request: dict[str, Any], job_id: str) -> dict[str, Any]:
        # Produces a provider-neutral handoff envelope; no network request occurs.
        return {"status": "awaiting_external_provider", "handoff": {
            "job_id": job_id, "provider_id": provider["provider_id"],
            "provider_name": provider["display_name"], "model_id": request.get("model_id"),
            "capability": request["capability"], "prompt": request["prompt"],
            "negative_prompt": request.get("negative_prompt", ""),
            "parameters": request.get("parameters", {}), "input_assets": request.get("input_assets", []),
            "output_formats": request.get("output_formats", []),
            "delivery_instruction": "Generate externally, then place the result in generated_resources/creative_services/incoming and complete this job with its relative path."
        }}


_ADAPTERS: dict[str, ProviderAdapter] = {"manual_handoff": ManualHandoffAdapter()}


def register_adapter(adapter: ProviderAdapter) -> None:
    """Register a trusted adapter from local integration code, never from a content package."""
    adapter_id = _id(getattr(adapter, "adapter_id", ""), "adapter_id")
    if not callable(getattr(adapter, "submit", None)):
        raise ValueError("Adapter must implement submit(provider, request, job_id)")
    _ADAPTERS[adapter_id] = adapter


def list_capabilities() -> dict[str, Any]:
    return {"capabilities": CAPABILITIES, "adapter_ids": sorted(_ADAPTERS),
            "provider_specific_adapters_are_trusted_local_integrations": True}


def _providers_path(root: Path) -> Path:
    return _base(root) / "providers.json"


def _load_providers(root: Path) -> dict[str, Any]:
    path = _providers_path(root)
    if not path.exists():
        return {"schema_version": SCHEMA_VERSION, "providers": []}
    data = _read(path)
    if data.get("schema_version") != SCHEMA_VERSION or not isinstance(data.get("providers"), list):
        raise ValueError("Provider registry has an unsupported or malformed schema")
    return data


def register_provider(root: Path, provider_id: str, display_name: str,
                      capabilities: list[str], adapter_id: str = "manual_handoff",
                      models: list[str] | None = None, secret_env_vars: list[str] | None = None,
                      settings: dict[str, Any] | None = None, enabled: bool = True) -> dict[str, Any]:
    provider_id = _id(provider_id, "provider_id")
    adapter_id = _id(adapter_id, "adapter_id")
    if adapter_id not in _ADAPTERS:
        raise ValueError(f"Adapter '{adapter_id}' is not registered. Install a trusted local provider integration first.")
    if not isinstance(display_name, str) or not display_name.strip():
        raise ValueError("display_name cannot be empty")
    if not isinstance(capabilities, list) or not capabilities or any(c not in CAPABILITIES for c in capabilities):
        raise ValueError(f"capabilities must be a non-empty list from {sorted(CAPABILITIES)}")
    if not isinstance(settings or {}, dict):
        raise ValueError("settings must be an object")
    _assert_no_secret_fields(settings or {}, "provider settings")
    secrets = secret_env_vars or []
    if any(not isinstance(x, str) or not re.fullmatch(r"[A-Z][A-Z0-9_]{1,79}", x) for x in secrets):
        raise ValueError("secret_env_vars must contain environment variable names, not secret values")
    data = _load_providers(root)
    if any(p.get("provider_id") == provider_id for p in data["providers"]):
        raise FileExistsError(f"Provider already registered: {provider_id}")
    provider = {"provider_id": provider_id, "display_name": display_name.strip(),
        "adapter_id": adapter_id, "capabilities": sorted(set(capabilities)),
        "models": sorted(set(models or [])), "secret_env_vars": sorted(set(secrets)),
        "settings": settings or {}, "enabled": bool(enabled), "created_at": _now(),
        "credential_values_stored": False}
    data["providers"].append(provider)
    _write(_providers_path(root), data)
    return {"provider": provider, "secrets_stored": False,
            "adapter_ready": adapter_id in _ADAPTERS, "provider_api_calls_performed": False}


def list_providers(root: Path, capability: str = "") -> dict[str, Any]:
    if capability and capability not in CAPABILITIES:
        raise ValueError(f"Unknown capability: {capability}")
    providers = _load_providers(root)["providers"]
    if capability:
        providers = [p for p in providers if capability in p.get("capabilities", [])]
    return {"providers": [{**p, "adapter_available": p.get("adapter_id") in _ADAPTERS,
             "credentials_configured": bool(p.get("secret_env_vars")) and all(bool(os.environ.get(k)) for k in p.get("secret_env_vars", []))}
            for p in providers], "count": len(providers), "capability_filter": capability}


def _provider(root: Path, provider_id: str) -> dict[str, Any]:
    found = next((p for p in _load_providers(root)["providers"] if p.get("provider_id") == provider_id), None)
    if found is None:
        raise FileNotFoundError(f"Provider not found: {provider_id}")
    return found


def _job_path(root: Path, job_id: str) -> Path:
    return _base(root) / "jobs" / f"{_id(job_id, 'job_id')}.json"


def create_job(root: Path, provider_id: str, capability: str, prompt: str,
               model_id: str = "", negative_prompt: str = "", parameters: dict[str, Any] | None = None,
               input_assets: list[str] | None = None, output_formats: list[str] | None = None,
               context: dict[str, Any] | None = None) -> dict[str, Any]:
    provider = _provider(root, provider_id)
    if not provider.get("enabled"):
        raise ValueError("Provider is disabled")
    if capability not in CAPABILITIES:
        raise ValueError(f"Unsupported capability: {capability}")
    if capability not in provider.get("capabilities", []):
        raise ValueError(f"Provider '{provider_id}' does not advertise '{capability}'")
    if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > tuning.current("limits.creative_prompt_chars"):
        raise ValueError("prompt must contain 1-20000 characters")
    if model_id and provider.get("models") and model_id not in provider["models"]:
        raise ValueError(f"Model '{model_id}' is not listed for this provider")
    if not isinstance(parameters or {}, dict) or not isinstance(context or {}, dict):
        raise ValueError("parameters and context must be objects")
    _assert_no_secret_fields(parameters or {}, "job parameters")
    _assert_no_secret_fields(context or {}, "job context")
    formats = output_formats or CAPABILITIES[capability]["outputs"][:]
    allowed = set(CAPABILITIES[capability]["outputs"])
    if not formats or any(str(f).lower().lstrip(".") not in allowed for f in formats):
        raise ValueError(f"output_formats must be selected from {sorted(allowed)}")
    assets = input_assets or []
    if not isinstance(assets, list) or any(not isinstance(x, str) or len(x) > tuning.current("limits.creative_asset_path_chars") for x in assets):
        raise ValueError("input_assets must be a list of project-relative asset references")
    job_id = f"creative_{uuid.uuid4().hex[:14]}"
    request = {"capability": capability, "prompt": prompt.strip(), "negative_prompt": negative_prompt,
        "model_id": model_id or None, "parameters": parameters or {}, "input_assets": assets,
        "output_formats": [str(f).lower().lstrip(".") for f in formats], "context": context or {}}
    job = {"job_id": job_id, "schema_version": SCHEMA_VERSION, "provider_id": provider_id,
        "adapter_id": provider["adapter_id"], "request": request, "status": "queued",
        "created_at": _now(), "updated_at": _now(), "history": [{"status": "queued", "at": _now()}],
        "artifacts": [], "approval": None}
    _write(_job_path(root, job_id), job)
    return {"job": job, "provider_api_calls_performed": False,
            "next_action": "creative_submit_job"}


def submit_job(root: Path, job_id: str) -> dict[str, Any]:
    path = _job_path(root, job_id)
    if not path.exists():
        raise FileNotFoundError(f"Creative job not found: {job_id}")
    job = _read(path)
    if job["status"] != "queued":
        raise ValueError(f"Only queued jobs can be submitted (current status: {job['status']})")
    provider = _provider(root, job["provider_id"])
    adapter = _ADAPTERS.get(job["adapter_id"])
    if adapter is None:
        raise RuntimeError(f"Provider adapter unavailable: {job['adapter_id']}")
    result = adapter.submit(provider, job["request"], job_id)
    status = result.get("status")
    if status not in {"submitted", "running", "awaiting_external_provider", "failed"}:
        raise ValueError("Adapter returned an invalid job status")
    job["status"] = status
    job["provider_job_id"] = result.get("provider_job_id")
    job["handoff"] = result.get("handoff")
    job["adapter_message"] = result.get("message", "")
    job["updated_at"] = _now(); job["history"].append({"status": status, "at": _now()})
    _write(path, job)
    return {"job": job, "provider_api_call_made": job["adapter_id"] != "manual_handoff"}


def _safe_incoming(root: Path, relative_path: str, capability: str) -> Path:
    if not isinstance(relative_path, str) or not relative_path or "\0" in relative_path or Path(relative_path).is_absolute():
        raise ValueError("artifact_path must be relative to generated_resources/creative_services/incoming")
    base_raw = Path(root) / "generated_resources" / "creative_services" / "incoming"
    base_raw.mkdir(parents=True, exist_ok=True)
    relative = Path(relative_path)
    if any(part in {"..", ""} for part in relative.parts):
        raise ValueError("Artifact path contains an unsafe segment")
    cursor = base_raw
    for part in relative.parts:
        cursor = cursor / part
        if cursor.is_symlink():
            raise ValueError("Symbolic links are not accepted in incoming artifact paths")
    base = base_raw.resolve()
    candidate = cursor.resolve()
    if base not in candidate.parents or candidate == base:
        raise ValueError("Artifact path escapes the incoming directory")
    if not candidate.is_file():
        raise FileNotFoundError("Artifact must be an existing regular file in the incoming directory")
    ext = candidate.suffix.lower().lstrip(".")
    if ext not in CAPABILITIES[capability]["outputs"]:
        raise ValueError(f"File extension .{ext} is not valid for {capability}")
    if candidate.stat().st_size > tuning.current("limits.comfyui_download_mb") * 1024 * 1024:
        raise ValueError("Artifact exceeds 250 MiB safety limit")
    return candidate


def complete_job(root: Path, job_id: str, artifact_paths: list[str], provider_job_id: str = "",
                 provider_metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    path = _job_path(root, job_id)
    if not path.exists():
        raise FileNotFoundError(f"Creative job not found: {job_id}")
    job = _read(path)
    if job["status"] not in {"awaiting_external_provider", "submitted", "running"}:
        raise ValueError(f"Job cannot be completed from status {job['status']}")
    if not isinstance(artifact_paths, list) or not artifact_paths:
        raise ValueError("At least one artifact path is required")
    artifacts = []
    incoming = Path(root) / "generated_resources" / "creative_services" / "incoming"
    for rel in artifact_paths:
        file_path = _safe_incoming(root, rel, job["request"]["capability"])
        artifacts.append({"incoming_path": file_path.relative_to(incoming.resolve()).as_posix(),
            "filename": file_path.name, "extension": file_path.suffix.lower().lstrip("."),
            "size_bytes": file_path.stat().st_size, "review_status": "pending"})
    job["artifacts"] = artifacts; job["status"] = "awaiting_review"
    job["provider_job_id"] = provider_job_id or job.get("provider_job_id")
    _assert_no_secret_fields(provider_metadata or {}, "provider metadata")
    job["provider_metadata"] = provider_metadata or {}
    job["updated_at"] = _now(); job["history"].append({"status": "awaiting_review", "at": _now()})
    _write(path, job)
    return {"job": job, "gm_approval_required": True, "assets_imported": False}


def review_job(root: Path, job_id: str, decision: str, reason: str = "") -> dict[str, Any]:
    path = _job_path(root, job_id)
    if not path.exists():
        raise FileNotFoundError(f"Creative job not found: {job_id}")
    job = _read(path)
    if job["status"] != "awaiting_review":
        raise ValueError("Only jobs awaiting review can be approved or rejected")
    if decision not in {"approve", "reject"}:
        raise ValueError("decision must be approve or reject")
    if decision == "reject":
        job["status"] = "rejected"
        for artifact in job["artifacts"]: artifact["review_status"] = "rejected"
    else:
        root_path = Path(root).resolve()
        incoming = (root_path / "generated_resources" / "creative_services" / "incoming").resolve()
        capability = job["request"]["capability"]
        category = "audio" if capability.startswith(("audio.", "voice.")) else ("models" if capability == "model.3d" else "images")
        target_root = (root_path / "assets" / category).resolve()
        prepared = []
        for index, artifact in enumerate(job["artifacts"], start=1):
            source = _safe_incoming(root, artifact["incoming_path"], capability)
            dest_name = f"{job_id}_{index}{source.suffix.lower()}"
            dest = target_root / dest_name
            provenance_path = dest.with_suffix(dest.suffix + ".provenance.json")
            if dest.exists() or provenance_path.exists():
                raise FileExistsError(f"Approved asset already exists: {dest}")
            prepared.append((artifact, source, dest, provenance_path))
        target_root.mkdir(parents=True, exist_ok=True)
        for artifact, source, dest, provenance_path in prepared:
            shutil.copy2(source, dest)
            artifact["approved_path"] = dest.relative_to(root_path).as_posix()
            artifact["review_status"] = "approved"
            artifact["provenance_path"] = provenance_path.relative_to(root_path).as_posix()
            provenance = {"schema_version": SCHEMA_VERSION, "job_id": job_id,
                "provider_id": job["provider_id"], "adapter_id": job["adapter_id"],
                "capability": capability, "model_id": job["request"].get("model_id"),
                "prompt": job["request"]["prompt"], "negative_prompt": job["request"].get("negative_prompt", ""),
                "parameters": job["request"].get("parameters", {}),
                "provider_metadata": job.get("provider_metadata", {}),
                "approved_at": _now(), "license_status": "not_verified",
                "license_note": "GM must verify provider terms and usage rights before redistribution."}
            _write(provenance_path, provenance)
        job["status"] = "approved"
    job["approval"] = {"decision": decision, "reason": reason, "at": _now()}
    job["updated_at"] = _now(); job["history"].append({"status": job["status"], "at": _now()})
    _write(path, job)
    return {"job": job, "assets_imported": decision == "approve", "runtime_activation_performed": False}


def cancel_job(root: Path, job_id: str, reason: str = "") -> dict[str, Any]:
    path = _job_path(root, job_id)
    if not path.exists(): raise FileNotFoundError(f"Creative job not found: {job_id}")
    job = _read(path)
    if job["status"] in {"approved", "rejected", "cancelled"}:
        raise ValueError(f"Terminal job cannot be cancelled: {job['status']}")
    job["status"] = "cancelled"; job["cancel_reason"] = reason
    job["updated_at"] = _now(); job["history"].append({"status": "cancelled", "at": _now()})
    _write(path, job)
    return {"job": job, "provider_cancellation_requested": False}


def get_job(root: Path, job_id: str) -> dict[str, Any]:
    path = _job_path(root, job_id)
    if not path.exists(): raise FileNotFoundError(f"Creative job not found: {job_id}")
    return _read(path)


def list_jobs(root: Path, status: str = "", limit: int = 50) -> dict[str, Any]:
    limit = max(1, min(int(limit), tuning.current("tools.creative_jobs_max")))
    folder = _base(root) / "jobs"
    jobs = []
    if folder.exists():
        for path in sorted(folder.glob("creative_*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            try:
                job = _read(path)
                if not status or job.get("status") == status: jobs.append(job)
            except (OSError, ValueError): continue
    return {"jobs": jobs[:limit], "count": len(jobs), "limit": limit, "status_filter": status}
