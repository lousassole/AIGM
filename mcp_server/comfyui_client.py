"""Bounded local ComfyUI adapter with workflow inspection, batch, progress and safe staging."""
from __future__ import annotations
import json, os, platform, re, shutil, subprocess, urllib.parse, urllib.request, urllib.error, uuid, hashlib, time
from pathlib import Path
from typing import Any
import tuning

DEFAULT_BASE = "http://127.0.0.1:8188"

def _base(base_url: str = DEFAULT_BASE) -> str:
    u = urllib.parse.urlparse(base_url)
    if u.scheme != "http" or u.hostname not in {"127.0.0.1", "localhost", "::1"} or u.username or u.password:
        raise ValueError("This ComfyUI adapter currently permits loopback HTTP endpoints only.")
    return base_url.rstrip("/")

def _request(base: str, path: str, payload: dict[str, Any] | None = None, timeout: int = 10) -> Any:
    url = _base(base) + path
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"} if data else {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read((tuning.current("limits.comfyui_response_mb") * 1024 * 1024) + 1)
            if len(raw) > (tuning.current("limits.comfyui_response_mb") * 1024 * 1024): raise ValueError(f"ComfyUI response exceeds {tuning.current('limits.comfyui_response_mb')} MiB.")
            return json.loads(raw.decode("utf-8")) if raw else {}
    except urllib.error.URLError as exc:
        raise ConnectionError(f"Could not reach ComfyUI at {base}: {exc}") from exc

def status(base_url: str = DEFAULT_BASE) -> dict[str, Any]:
    base = _base(base_url)
    return {"connected": True, "base_url": base, "system_stats": _request(base, "/system_stats"), "queue": _request(base, "/queue")}

def object_info(base_url: str = DEFAULT_BASE, node_type: str = "") -> dict[str, Any]:
    base = _base(base_url)
    if node_type and (len(node_type) > 128 or not all(c.isalnum() or c in "_-." for c in node_type)):
        raise ValueError("Invalid ComfyUI node type identifier.")
    return _request(base, "/object_info" + ("/" + node_type if node_type else ""), timeout=tuning.current("limits.comfyui_seconds"))

def _workflow(root: Path, workflow_path: str) -> tuple[Path, dict[str, Any]]:
    base_dir = (root / "workflows").resolve(); supplied = Path(workflow_path)
    candidate = supplied if supplied.is_absolute() else base_dir / supplied
    if candidate.is_symlink(): raise ValueError("Workflow symlinks are not allowed.")
    path = candidate.resolve()
    if base_dir not in path.parents or not path.exists() or not path.is_file():
        raise ValueError("Workflow must be an existing regular file inside godot_project/workflows/.")
    if path.stat().st_size > tuning.current("limits.comfyui_workflow_mb") * 1024 * 1024: raise ValueError(f"Workflow exceeds {tuning.current('limits.comfyui_workflow_mb')} MiB.")
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not data: raise ValueError("Workflow must be a non-empty API-format object.")
    for node_id, node in data.items():
        if not isinstance(node, dict) or not isinstance(node.get("class_type"), str) or not isinstance(node.get("inputs", {}), dict):
            raise ValueError(f"Invalid API workflow node: {node_id}; export API-format JSON.")
    return path, data

def submit_workflow(root: Path, workflow_path: str, client_id: str = "") -> dict[str, Any]:
    path, workflow = _workflow(root, workflow_path); cid = client_id or str(uuid.uuid4())
    result = _request(DEFAULT_BASE, "/prompt", {"prompt": workflow, "client_id": cid}, timeout=tuning.current("limits.comfyui_seconds"))
    return {"submitted": True, "client_id": cid, "prompt_id": result.get("prompt_id"), "number": result.get("number"), "workflow": path.name}

def history(prompt_id: str, base_url: str = DEFAULT_BASE) -> dict[str, Any]:
    if not prompt_id or not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", prompt_id): raise ValueError("Invalid prompt_id.")
    return _request(_base(base_url), "/history/" + prompt_id, timeout=tuning.current("limits.comfyui_seconds"))

def hardware_check(check_pytorch: bool = False) -> dict[str, Any]:
    """Inspect the MCP host running this server; does not install or change anything."""
    system = platform.system(); machine = platform.machine(); total, used, free = shutil.disk_usage(Path.home())
    report: dict[str, Any] = {"host_platform": system, "machine": machine, "python": platform.python_version(),
        "home_disk_free_bytes": free, "gpu": {"nvidia_smi_available": shutil.which("nvidia-smi") is not None},
        "recommendation": "manual_review", "notes": []}
    if shutil.which("nvidia-smi"):
        try:
            out = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total,memory.free", "--format=csv,noheader,nounits"],
                capture_output=True, text=True, timeout=5, check=False)
            if out.returncode == 0:
                report["gpu"]["nvidia"] = [dict(zip(("name", "vram_mib", "free_vram_mib"), [v.strip() for v in line.split(",")])) for line in out.stdout.splitlines() if line.strip()]
        except (OSError, subprocess.SubprocessError): report["notes"].append("nvidia-smi probe failed.")
    if check_pytorch:
        try:
            import torch
            report["gpu"]["pytorch"] = {"available": torch.cuda.is_available(), "cuda_version": torch.version.cuda,
                "mps_available": bool(getattr(torch.backends, "mps", None) and torch.backends.mps.is_available())}
        except ImportError: report["gpu"]["pytorch"] = {"installed": False}
    if system == "Darwin" and machine == "arm64": report["recommendation"] = "apple_silicon_candidate"
    elif report["gpu"].get("nvidia"): report["recommendation"] = "nvidia_local_candidate"
    else: report["recommendation"] = "cloud_or_cpu_light_workflows"
    report["notes"].append("This reports the machine hosting the MCP server, which may differ from the user's desktop if the MCP host is remote.")
    report["notes"].append("Hardware suitability depends on the selected checkpoint, resolution, precision and custom nodes; this is not a guarantee of compatibility.")
    return report

def setup_guidance() -> dict[str, Any]:
    """Return reviewed installation options; never executes installers or shell commands."""
    system = platform.system()
    return {"installation_not_started": True, "platform": system,
        "recommended_path": "ComfyUI Desktop or official comfy-cli" if system in {"Windows", "Darwin"} else "official comfy-cli",
        "options": [{"id":"desktop","best_for":"Windows/macOS desktop users","requires_user_approval":True},
                    {"id":"comfy-cli","best_for":"Linux, headless and advanced setups","requires_user_approval":True},
                    {"id":"portable-windows","best_for":"Windows portable NVIDIA setup","requires_user_approval":True}],
        "official_docs":"https://docs.comfy.org/installation", "cli_docs":"https://docs.comfy.org/comfy-cli/getting-started",
        "next_step":"Review hardware_check results and choose local installation path. No software was installed."}

def extract_workflow_schema(root: Path, workflow_path: str) -> dict[str, Any]:
    path, wf = _workflow(root, workflow_path); nodes=[]
    for node_id, node in wf.items():
        inputs=[]
        for key, value in node.get("inputs", {}).items():
            if isinstance(value, list) and len(value)==2 and isinstance(value[0], (str, int)) and isinstance(value[1], int): kind="link"
            else: kind="literal"
            inputs.append({"name":key,"kind":kind,"current_value":value if kind=="literal" else None})
        nodes.append({"node_id":str(node_id),"class_type":node["class_type"],"inputs":inputs})
    return {"workflow":path.name,"format":"api","node_count":len(nodes),"nodes":nodes,
        "parameter_paths":[f"{n['node_id']}.{i['name']}" for n in nodes for i in n["inputs"] if i["kind"]=="literal"]}

def check_workflow_dependencies(root: Path, workflow_path: str, base_url: str = DEFAULT_BASE) -> dict[str, Any]:
    _, wf = _workflow(root, workflow_path); catalog=object_info(base_url); missing=[]; models=[]
    for node_id,node in wf.items():
        cls=node["class_type"]
        if cls not in catalog: missing.append({"node_id":str(node_id),"node_type":cls,"kind":"custom_node"}); continue
        meta=catalog[cls]
        required=meta.get("input",{}).get("required",{}) if isinstance(meta,dict) else {}
        for input_name, spec in required.items():
            if isinstance(spec,list) and spec and isinstance(spec[0],list):
                options=spec[0]
                value=node.get("inputs",{}).get(input_name)
                if isinstance(value,str) and value not in options:
                    models.append({"node_id":str(node_id),"node_type":cls,"input":input_name,"requested":value,"available":options[:100]})
    return {"workflow":Path(workflow_path).name,"missing_custom_nodes":missing,"model_or_option_mismatches":models,
        "ready":not missing and not models,"auto_install_performed":False,
        "note":"Model detection uses exposed node input choices; custom-node packages and model files may need manual inspection."}

def _set_path(obj: dict[str, Any], dotted: str, value: Any) -> None:
    parts=dotted.split(".")
    if len(parts)<2 or any(not p or p in {".."} for p in parts): raise ValueError(f"Invalid workflow input path: {dotted}")
    if len(parts) < 2 or parts[0] not in obj or not isinstance(obj[parts[0]], dict):
        raise ValueError(f"Unknown workflow input path: {dotted}")
    cur = obj[parts[0]].get("inputs")
    if not isinstance(cur, dict): raise ValueError(f"Unknown workflow input path: {dotted}")
    for part in parts[1:-1]:
        if not isinstance(cur,dict) or part not in cur: raise ValueError(f"Unknown workflow input path: {dotted}")
        cur=cur[part]
    if not isinstance(cur,dict) or parts[-1] not in cur: raise ValueError(f"Unknown workflow input path: {dotted}")
    cur[parts[-1]]=value

def submit_batch(root: Path, workflow_path: str, count: int, overrides: dict[str,Any] | None = None,
                 seed_path: str = "", seed_start: int = 1, client_id: str = "") -> dict[str,Any]:
    if not isinstance(count,int) or count<1 or count>tuning.current("limits.comfyui_batch"): raise ValueError(f"Batch count must be between 1 and {tuning.current('limits.comfyui_batch')}.")
    path, basewf=_workflow(root,workflow_path); overrides=overrides or {}
    if not isinstance(overrides,dict): raise ValueError("overrides must be an object of dotted node.input paths.")
    jobs=[]; cid=client_id or str(uuid.uuid4())
    for i in range(count):
        wf=json.loads(json.dumps(basewf))
        for key,value in overrides.items(): _set_path(wf,key,value)
        if seed_path: _set_path(wf,seed_path,seed_start+i)
        result=_request(DEFAULT_BASE,"/prompt",{"prompt":wf,"client_id":cid},timeout=tuning.current("limits.comfyui_seconds"))
        jobs.append({"index":i,"prompt_id":result.get("prompt_id"),"queue_number":result.get("number")})
    return {"submitted":len(jobs),"client_id":cid,"workflow":path.name,"jobs":jobs}

def monitor_progress(prompt_id: str, client_id: str = "", base_url: str = DEFAULT_BASE, timeout_seconds: int = 15) -> dict[str,Any]:
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}",prompt_id or ""): raise ValueError("Invalid prompt_id.")
    if timeout_seconds<1 or timeout_seconds>60: raise ValueError("timeout_seconds must be 1-60.")
    try: import websocket
    except ImportError: return {"connected":False,"error":"Optional websocket-client package is not installed.","install_hint":"pip install websocket-client"}
    base=_base(base_url); cid=client_id or str(uuid.uuid4()); wsurl="ws://"+urllib.parse.urlparse(base).netloc+"/ws?clientId="+urllib.parse.quote(cid)
    events=[]; ws=None
    try:
        ws=websocket.create_connection(wsurl,timeout=timeout_seconds,enable_multithread=False)
        deadline=time.monotonic()+timeout_seconds
        while time.monotonic()<deadline and len(events)<100:
            try: raw=ws.recv()
            except websocket.WebSocketTimeoutException: break
            if isinstance(raw,bytes): continue
            try: event=json.loads(raw)
            except (ValueError,TypeError): continue
            data=event.get("data",{}) if isinstance(event,dict) else {}
            if data.get("prompt_id") and data.get("prompt_id")!=prompt_id: continue
            events.append(event)
            if event.get("type")=="executing" and data.get("node") is None: break
        return {"connected":True,"prompt_id":prompt_id,"events":events,"timed_out":bool(events and not (events[-1].get("type")=="executing" and events[-1].get("data",{}).get("node") is None))}
    except Exception as exc: return {"connected":False,"prompt_id":prompt_id,"error":str(exc),"events":events}
    finally:
        if ws:
            try: ws.close()
            except Exception: pass

def stage_outputs(root: Path, prompt_id: str, creative_job_id: str, capability: str = "image.generate", base_url: str = DEFAULT_BASE) -> dict[str,Any]:
    """Download outputs from a completed local ComfyUI job into Creative Services incoming, then queue GM review."""
    data=history(prompt_id,base_url); entry=data.get(prompt_id)
    if not isinstance(entry,dict): raise ValueError("ComfyUI history has no matching prompt; it may still be running.")
    outputs=entry.get("outputs",{}); files=[]
    allowed={"image.generate":{"png","jpg","jpeg","webp"},"image.edit":{"png","jpg","jpeg","webp"},
             "image.texture":{"png","jpg","jpeg","webp"},"image.sprite":{"png","jpg","jpeg","webp"},"image.concept":{"png","jpg","jpeg","webp"},
             "audio.music":{"wav","mp3","flac","ogg"},"audio.sfx":{"wav","mp3","flac","ogg"},"audio.voice":{"wav","mp3","flac","ogg"},
             "voice.tts":{"wav","mp3","flac","ogg"},"model.3d":{"glb","gltf","obj"}}
    if capability not in allowed: raise ValueError("Unsupported creative capability for ComfyUI staging.")
    incoming=Path(root)/"generated_resources"/"creative_services"/"incoming"; incoming.mkdir(parents=True,exist_ok=True)
    for node in outputs.values():
        if not isinstance(node,dict): continue
        for group in ("images","audio","gifs","3d"): 
            for item in node.get(group,[]) if isinstance(node.get(group,[]),list) else []:
                if not isinstance(item,dict): continue
                filename=str(item.get("filename","")); ext=Path(filename).suffix.lower().lstrip(".")
                if ext not in allowed[capability]: continue
                query=urllib.parse.urlencode({"filename":filename,"subfolder":item.get("subfolder",""),"type":item.get("type","output")})
                req=urllib.request.Request(_base(base_url)+"/view?"+query)
                with urllib.request.urlopen(req,timeout=tuning.current("limits.comfyui_seconds")) as resp:
                    blob=resp.read((tuning.current("limits.comfyui_download_mb") * 1024 * 1024)+1)
                if len(blob)>(tuning.current("limits.comfyui_download_mb") * 1024 * 1024): raise ValueError(f"ComfyUI output exceeds {tuning.current('limits.comfyui_download_mb')} MiB.")
                safe_name=re.sub(r"[^A-Za-z0-9_.-]","_",Path(filename).name)[:120]
                rel=f"comfyui_{prompt_id}_{len(files)+1}_{safe_name}"
                dest=incoming/rel
                if dest.exists(): raise FileExistsError(f"Staging file already exists: {rel}")
                dest.write_bytes(blob); files.append(rel)
    if not files: raise ValueError("No output files matching the requested capability were found in ComfyUI history.")
    import creative_services
    completed=creative_services.complete_job(Path(root),creative_job_id,files,provider_job_id=prompt_id,
        provider_metadata={"source":"ComfyUI","prompt_id":prompt_id,"base_url":_base(base_url),"sha256":{p:hashlib.sha256((incoming/p).read_bytes()).hexdigest() for p in files}})
    return {"prompt_id":prompt_id,"staged_files":files,"creative_job":completed["job"],"gm_approval_required":True,"assets_imported":False}
