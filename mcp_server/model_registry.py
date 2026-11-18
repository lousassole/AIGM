"""User-controlled model endpoints, capability routing, and local model setup plans.

No model code is executed and no weights are downloaded by this module. Download
plans are explicit, reviewable manifests for a future trusted installer.
"""
from __future__ import annotations
import json, re
from pathlib import Path
from typing import Any
from datetime import datetime, timezone

SCHEMA_VERSION = 1
ROUTES = {"reasoning", "embeddings", "world_director", "agent_dialogue", "image.generate", "image.edit", "image.texture", "image.sprite", "model.3d", "audio.music", "audio.sfx", "audio.voice", "voice.tts", "speech.transcribe"}
ENDPOINT_KINDS = {"local_openai_compatible", "hosted_openai_compatible", "custom_adapter"}


def _now(): return datetime.now(timezone.utc).isoformat()
def _safe(v, label):
    if not isinstance(v, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,199}", v.strip()):
        raise ValueError(f"Invalid {label}")
    return v.strip()
def _base(root): return Path(root) / "content" / "model_registry"
def _path(root): return _base(root) / "registry.json"
def _load(root):
    p=_path(root)
    if not p.exists(): return {"schema_version":SCHEMA_VERSION,"endpoints":[],"routes":{},"setup_plans":[]}
    d=json.loads(p.read_text(encoding="utf-8"))
    if d.get("schema_version") != SCHEMA_VERSION: raise ValueError("Unsupported model registry schema")
    return d
def _save(root,d):
    p=_path(root); p.parent.mkdir(parents=True,exist_ok=True); t=p.with_suffix('.tmp')
    t.write_text(json.dumps(d,indent=2,ensure_ascii=False)+"\n",encoding='utf-8'); t.replace(p)


def register_endpoint(root: Path, endpoint_id: str, display_name: str, endpoint_kind: str,
                      base_url: str, models: list[str], capabilities: list[str],
                      credential_env_var: str = "", notes: str = ""):
    endpoint_id=_safe(endpoint_id,"endpoint_id")
    if endpoint_kind not in ENDPOINT_KINDS: raise ValueError(f"endpoint_kind must be one of {sorted(ENDPOINT_KINDS)}")
    if not isinstance(display_name,str) or not display_name.strip(): raise ValueError("display_name required")
    if not isinstance(base_url,str) or not (base_url.startswith("http://") or base_url.startswith("https://")):
        raise ValueError("base_url must be an http(s) endpoint URL")
    if endpoint_kind == "local_openai_compatible" and not ("localhost" in base_url or "127.0.0.1" in base_url or "[::1]" in base_url):
        raise ValueError("local_openai_compatible endpoints must use loopback addresses")
    if not isinstance(models,list) or not models: raise ValueError("At least one model identifier is required")
    models=sorted({_safe(m,"model identifier") for m in models})
    if not isinstance(capabilities,list) or not capabilities or any(c not in ROUTES for c in capabilities): raise ValueError(f"capabilities must be selected from {sorted(ROUTES)}")
    if credential_env_var and not re.fullmatch(r"[A-Z][A-Z0-9_]{1,79}",credential_env_var): raise ValueError("credential_env_var must be an environment variable name")
    d=_load(root)
    if any(x['endpoint_id']==endpoint_id for x in d['endpoints']): raise FileExistsError(endpoint_id)
    item={"endpoint_id":endpoint_id,"display_name":display_name.strip(),"endpoint_kind":endpoint_kind,"base_url":base_url.rstrip('/'),"models":models,"capabilities":sorted(set(capabilities)),"credential_env_var":credential_env_var,"notes":str(notes)[:2000],"enabled":True,"created_at":_now(),"credential_value_stored":False}
    d['endpoints'].append(item); _save(root,d)
    return {"endpoint":item,"network_test_performed":False,"credential_values_stored":False}


def list_endpoints(root: Path):
    d=_load(root)
    return {"endpoints":d['endpoints'],"routes":d['routes'],"count":len(d['endpoints'])}


def set_route(root: Path, capability: str, endpoint_id: str, model_id: str):
    if capability not in ROUTES: raise ValueError(f"Unknown capability: {capability}")
    d=_load(root); ep=next((x for x in d['endpoints'] if x['endpoint_id']==endpoint_id),None)
    if not ep: raise FileNotFoundError(endpoint_id)
    if not ep.get('enabled'): raise ValueError("Endpoint is disabled")
    if capability not in ep['capabilities']: raise ValueError("Endpoint does not advertise this capability")
    if model_id not in ep['models']: raise ValueError("Model is not listed on this endpoint")
    d['routes'][capability]={"endpoint_id":endpoint_id,"model_id":model_id,"updated_at":_now()}; _save(root,d)
    return {"capability":capability,"route":d['routes'][capability]}


def resolve_route(root: Path, capability: str):
    if capability not in ROUTES: raise ValueError(f"Unknown capability: {capability}")
    d=_load(root); route=d['routes'].get(capability)
    if not route: return {"configured":False,"capability":capability,"message":"No model route configured; GM must select a model endpoint."}
    ep=next((x for x in d['endpoints'] if x['endpoint_id']==route['endpoint_id']),None)
    if not ep or not ep.get('enabled'): return {"configured":False,"capability":capability,"message":"Configured endpoint is missing or disabled."}
    return {"configured":True,"capability":capability,"endpoint_id":ep['endpoint_id'],"display_name":ep['display_name'],"base_url":ep['base_url'],"model_id":route['model_id'],"credential_env_var":ep.get('credential_env_var') or None,"credential_value_stored":False}


def create_local_setup_plan(root: Path, plan_id: str, display_name: str, model_repository: str,
                            revision: str, license_name: str, license_url: str,
                            download_url: str, sha256: str, size_bytes: int,
                            runtime: str = "ollama", capabilities: list[str] | None = None):
    plan_id=_safe(plan_id,"plan_id"); model_repository=_safe(model_repository,"model_repository")
    revision=_safe(revision,"revision")
    if not isinstance(download_url,str) or not download_url.startswith("https://"): raise ValueError("download_url must use HTTPS")
    if not isinstance(license_url,str) or not license_url.startswith("https://"): raise ValueError("license_url must use HTTPS")
    if not isinstance(sha256,str) or not re.fullmatch(r"[a-fA-F0-9]{64}",sha256): raise ValueError("A pinned SHA-256 checksum is required")
    if not isinstance(size_bytes,int) or size_bytes<=0 or size_bytes>200_000_000_000: raise ValueError("size_bytes must be between 1 byte and 200 GB")
    if not isinstance(license_name,str) or not license_name.strip(): raise ValueError("license_name required")
    if runtime not in {"ollama","llama.cpp","vllm","localai","custom"}: raise ValueError("Unsupported local runtime")
    caps=capabilities or ["reasoning"]
    if not caps or any(c not in ROUTES for c in caps): raise ValueError("Invalid capabilities")
    plan={"plan_id":plan_id,"display_name":display_name,"model_repository":model_repository,"revision":revision,"license":{"name":license_name,"url":license_url,"review_required":True,"accepted":False},"download":{"url":download_url,"sha256":sha256.lower(),"size_bytes":size_bytes},"runtime":runtime,"capabilities":sorted(set(caps)),"status":"awaiting_gm_review","created_at":_now(),"downloaded":False,"installed":False}
    d=_load(root)
    if any(p['plan_id']==plan_id for p in d['setup_plans']): raise FileExistsError(plan_id)
    d['setup_plans'].append(plan); _save(root,d)
    return {"plan":plan,"download_started":False,"requires_explicit_license_acceptance_and_install_confirmation":True}


def review_local_setup_plan(root: Path, plan_id: str, accept_license: bool, confirm_install: bool):
    d=_load(root); p=next((x for x in d['setup_plans'] if x['plan_id']==plan_id),None)
    if not p: raise FileNotFoundError(plan_id)
    if not accept_license or not confirm_install: raise ValueError("Both license acceptance and explicit install confirmation are required")
    p['license']['accepted']=True; p['status']='approved_for_installer'; p['approved_at']=_now(); p['installer_handoff_ready']=True
    _save(root,d)
    return {"plan":p,"download_started":False,"installer_implemented":False,"next_step":"A trusted runtime installer must verify the pinned checksum, available disk/RAM/VRAM, and model license before downloading."}
