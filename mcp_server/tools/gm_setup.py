#!/usr/bin/env python3
"""Check and set up everything the Godot Game Master starter needs. Standard library only.

  ./setup.sh              check, then show each proposed step and ask before running it
  ./setup.sh check        report only; changes nothing
  ./setup.sh --yes        run every proposed step without asking
  options: --model TAG    the Ollama model to pull (default: picked from your GPU memory)
           --no-llm       skip installing a local model server and model
           --dev          also install the test requirements
           --project DIR  the Godot project (default: ./godot_project)

What it looks at: Python, the virtual environment and its packages, Godot 4.5 or newer, the GPU, local
OpenAI-compatible model servers on loopback (Ollama, vLLM, llama.cpp, LM Studio), the model routes the game
uses, the bridge folders (NPC agents, Director, player look offers), and ComfyUI.

What it can do, each step only after you agree:
  1. Create .venv and install the Python requirements.
  2. Install Ollama when no local model server answers (Linux only for now; WSL and macOS later).
  3. Pull a chat model sized for your GPU.
  4. Register the server and point the NPC-agent and Director routes at it.
  5. Create the bridge folders that switch on NPC agents, the Director, and player look offers.
It never installs Godot, never touches a server you already run, and never changes a route you already set.
Without a terminal to ask on, and without --yes, it prints the plan and changes nothing.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.request
from pathlib import Path
from typing import Any, Callable

REPO = Path(__file__).resolve().parents[2]
MIN_PYTHON = (3, 10)
MIN_GODOT = (4, 5)
# Loopback servers that speak the OpenAI API. The game only needs the base URL and a model id.
SERVERS = (("ollama", 11434), ("vllm", 8000), ("llama.cpp", 8080), ("lm-studio", 1234))
LLM_ROUTES = ("agent_dialogue", "world_director", "reasoning")
# Ollama tags by GPU memory in GB. Source: computingforgeeks.com/ollama-models-cheat-sheet (updated
# 2026-11-11, measured on Ollama 0.40.6). Tags go stale; pass --model to choose another.
MODEL_TIERS = ((16, "gpt-oss:20b", "13 GB download, about 12.7 GB of GPU memory"),
               (12, "gemma4:12b", "8 GB download"),
               (0, "llama3.1:8b", "4.9 GB download, about 5.3 GB of GPU memory"))
OLLAMA_SCRIPT = "https://ollama.com/install.sh"
# Opt-in file bridges: the game writes to one only while its inbox folder exists.
BRIDGES = {"npc_agents": ("NPC agent bridge", "content/agent_bridge/inbox", "the game writes nothing for agents"),
           "director": ("Director bridge", "content/director/inbox", "the Director sees nothing"),
           "looks": ("Player look offers", "content/appearance/inbox", "players cannot offer looks to the pool")}


def sh(cmd: list[str], timeout: float = 20, **kw: Any) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, **kw)


def fetch_models(port: int, timeout: float = 1.5) -> list[str] | None:
    """Model ids a loopback OpenAI-compatible server lists, or None when nothing answers."""
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/models", timeout=timeout) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        return [str(m.get("id")) for m in data.get("data", []) if isinstance(m, dict) and m.get("id")]
    except Exception:  # noqa: BLE001 closed port, timeout, or not an OpenAI-compatible server
        return None


def pick_model(vram_gb: float) -> tuple[str, str]:
    for floor, tag, note in MODEL_TIERS:
        if vram_gb >= floor - 0.5:  # a "16 GB" card reports a little under 16
            return tag, note
    return MODEL_TIERS[-1][1], MODEL_TIERS[-1][2]


def godot_version(binary: str, run: Callable = sh) -> tuple[int, int] | None:
    try:
        out = run([binary, "--version"], timeout=15).stdout
    except (OSError, subprocess.SubprocessError):
        return None
    m = re.search(r"(\d+)\.(\d+)", out or "")
    return (int(m.group(1)), int(m.group(2))) if m else None


def probe(project: Path, env: dict[str, str] | None = None, which: Callable = shutil.which, run: Callable = sh,
          models: Callable = fetch_models, repo: Path = REPO) -> dict[str, Any]:
    """Look at the machine and the project. Reads only."""
    env = os.environ if env is None else env
    system = platform.system()
    release = platform.release().lower()
    os_release = {}
    try:
        for line in Path("/etc/os-release").read_text(encoding="utf-8").splitlines():
            k, _, v = line.partition("=")
            os_release[k] = v.strip('"')
    except OSError:
        pass
    wsl = "microsoft" in release or "wsl" in release
    report: dict[str, Any] = {
        "platform": {"system": system, "distro": os_release.get("PRETTY_NAME", ""), "wsl": wsl,
                     "family": (os_release.get("ID_LIKE", "") + " " + os_release.get("ID", "")).strip(),
                     "automated": system == "Linux" and not wsl},
        "python": {"version": list(sys.version_info[:3]), "ok": sys.version_info[:2] >= MIN_PYTHON},
    }
    venv_python = repo / ".venv" / "bin" / "python"
    missing = None
    if venv_python.exists():
        try:
            res = run([str(venv_python), "-c", "import mcp, PIL, websocket"], timeout=60)
            missing = "" if res.returncode == 0 else (res.stderr.strip().splitlines() or ["import failed"])[-1]
        except (OSError, subprocess.SubprocessError) as exc:
            missing = str(exc)
    report["venv"] = {"path": str(repo / ".venv"), "exists": venv_python.exists(), "packages_ok": missing == "", "problem": missing or ""}
    godot = {"path": "", "version": None, "ok": False}
    for name in [env.get("GODOT", ""), "godot", "godot4", "godot-mono"]:
        path = name if name and Path(name).exists() else (which(name) if name else None)
        if path:
            ver = godot_version(path, run)
            if ver:
                godot = {"path": path, "version": list(ver), "ok": ver >= MIN_GODOT}
                if godot["ok"]:
                    break
    report["godot"] = godot
    gpu = {"name": "", "vram_gb": 0.0}
    if which("nvidia-smi"):
        try:
            line = run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"], timeout=15).stdout.strip().splitlines()[0]
            name, _, mem = line.rpartition(",")
            gpu = {"name": name.strip(), "vram_gb": round(float(mem) / 1024, 1)}
        except (OSError, subprocess.SubprocessError, IndexError, ValueError):
            pass
    report["gpu"] = gpu
    report["servers"] = [{"name": name, "port": port, "base_url": f"http://127.0.0.1:{port}/v1", "models": found}
                         for name, port in SERVERS for found in [models(port)] if found is not None]
    report["ollama_installed"] = bool(which("ollama"))
    registry = project / "content" / "model_registry" / "registry.json"
    routes = {}
    if registry.exists():
        try:
            routes = json.loads(registry.read_text(encoding="utf-8")).get("routes", {})
        except (OSError, json.JSONDecodeError):
            routes = {}
    report["routes"] = {r: routes.get(r, {}).get("model_id", "") for r in LLM_ROUTES + ("voice.tts", "speech.transcribe", "embeddings")}
    report["bridges"] = {name: (project / rel).is_dir() for name, (_, rel, _) in BRIDGES.items()}
    report["comfyui"] = _port_open(8188)
    report["project_ok"] = (project / "project.godot").exists()
    return report


def _port_open(port: int) -> bool:
    import socket
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex(("127.0.0.1", port)) == 0


def describe(report: dict[str, Any]) -> list[tuple[str, str, str]]:
    """(status, item, detail) lines. status: ok, MISSING (needed), or -- (optional and absent)."""
    p, g, v = report["platform"], report["godot"], report["venv"]
    lines = [("ok" if p["automated"] else "--", "Platform",
              f"{p['system']} {p['distro']}".strip() + ("" if p["automated"] else " (checks work; installs are automated on native Linux only for now)")),
             ("ok" if report["python"]["ok"] else "MISSING", "Python", ".".join(map(str, report["python"]["version"])) + ("" if report["python"]["ok"] else f" (need {MIN_PYTHON[0]}.{MIN_PYTHON[1]} or newer)")),
             ("ok" if v["packages_ok"] else "MISSING", "Python packages", v["path"] if v["packages_ok"] else ("no .venv yet" if not v["exists"] else f".venv is incomplete: {v['problem']}")),
             ("ok" if g["ok"] else "MISSING", "Godot", f"{g['path']} ({'.'.join(map(str, g['version']))})" if g["version"] else f"not found; install Godot {MIN_GODOT[0]}.{MIN_GODOT[1]}+ and put it on PATH or set GODOT"),
             ("ok" if report["project_ok"] else "MISSING", "Godot project", "found" if report["project_ok"] else "project.godot not found; pass --project"),
             ("ok" if report["gpu"]["name"] else "--", "GPU", f"{report['gpu']['name']}, {report['gpu']['vram_gb']} GB" if report["gpu"]["name"] else "no NVIDIA GPU seen (models run on CPU, slowly)")]
    if report["servers"]:
        for s in report["servers"]:
            lines.append(("ok", "Model server", f"{s['name']} at {s['base_url']} with {len(s['models'])} model(s): {', '.join(s['models'][:4]) or 'none pulled yet'}"))
    else:
        lines.append(("--", "Model server", "none answering on loopback; NPCs use their built-in AI and reflex lines until one is set up"))
    for route, label in (("agent_dialogue", "NPC agent model"), ("world_director", "Director model")):
        lines.append(("ok" if report["routes"][route] else "--", label, report["routes"][route] or "no route set"))
    for route, label in (("voice.tts", "Voice output"), ("speech.transcribe", "Voice input"), ("embeddings", "Memory search")):
        lines.append(("ok" if report["routes"][route] else "--", label, report["routes"][route] or "optional; not set"))
    for name, (label, _, off_means) in BRIDGES.items():
        on = report["bridges"].get(name, False)
        lines.append(("ok" if on else "--", label, "on" if on else f"off ({off_means})"))
    lines.append(("ok" if report["comfyui"] else "--", "ComfyUI", "answering on 8188" if report["comfyui"] else "optional; not running"))
    return lines


def essentials_ok(report: dict[str, Any]) -> bool:
    return bool(report["python"]["ok"] and report["venv"]["packages_ok"] and report["godot"]["ok"] and report["project_ok"])


def register_routes(project: Path, endpoint_id: str, name: str, base_url: str, model: str, routes: list[str]) -> dict:
    """Register a loopback endpoint (if new) and point the given routes at one of its models."""
    sys.path.insert(0, str(REPO / "mcp_server"))
    import model_registry as registry
    existing = {e["endpoint_id"]: e for e in registry.list_endpoints(project)["endpoints"]}
    if endpoint_id not in existing:
        registry.register_endpoint(project, endpoint_id, name, "local_openai_compatible", base_url, [model], list(LLM_ROUTES),
                                   notes="Registered by setup.")
    elif model not in existing[endpoint_id]["models"]:
        raise ValueError(f"{endpoint_id} is already registered without the model {model}; register another endpoint id for it")
    return {r: registry.set_route(project, r, endpoint_id, model)["route"] for r in routes}


def plan(report: dict[str, Any], args: argparse.Namespace, project: Path, repo: Path = REPO, which: Callable = shutil.which,
         run: Callable = sh) -> list[dict[str, Any]]:
    """Steps that would help, in order. Each has: id, title, why, shows (commands to display), run (callable)."""
    steps: list[dict[str, Any]] = []
    py = sys.executable

    def call(cmd: list[str]) -> None:
        print("    $ " + " ".join(cmd), flush=True)
        subprocess.run(cmd, check=True)

    def pull(tag: str) -> None:
        import time
        for _ in range(40):  # the service needs a moment after it starts
            if _port_open(11434):
                break
            time.sleep(0.5)
        call(["ollama", "pull", tag])

    if not report["venv"]["packages_ok"] and report["python"]["ok"]:
        reqs = ["-r", str(repo / "mcp_server" / "requirements.txt")] + (["-r", str(repo / "mcp_server" / "requirements-dev.txt")] if args.dev else [])
        pip = str(repo / ".venv" / "bin" / "pip")
        cmds = [[py, "-m", "venv", str(repo / ".venv")], [pip, "install", *reqs]]
        steps.append({"id": "venv", "title": "Create .venv and install the Python requirements", "why": "the MCP server and the agent loops need them",
                      "shows": [" ".join(c) for c in cmds], "run": lambda: [call(c) for c in cmds]})
    unset = [r for r in ("agent_dialogue", "world_director") if not report["routes"][r]]
    server = next((s for s in report["servers"] if s["models"]), report["servers"][0] if report["servers"] else None)
    model = args.model or (server["models"][0] if server and server["models"] else pick_model(report["gpu"]["vram_gb"])[0])
    if unset and not args.no_llm:
        if server is None:
            if not report["platform"]["automated"]:
                steps.append({"id": "llm-manual", "title": "Start a local model server yourself", "manual": True,
                              "why": "installing one is automated on native Linux only for now",
                              "shows": ["Install Ollama (https://ollama.com) or run vLLM, then run this script again"], "run": lambda: None})
            else:
                if not report["ollama_installed"]:
                    pkg = ""
                    if which("pacman"):
                        for candidate in (["ollama-cuda"] if report["gpu"]["name"] else []) + ["ollama"]:
                            if run(["pacman", "-Si", candidate]).returncode == 0:
                                pkg = candidate
                                break
                    if pkg:
                        cmd = ["sudo", "pacman", "-S", "--needed", pkg]
                        steps.append({"id": "ollama", "title": f"Install Ollama from your distribution's package ({pkg})",
                                      "why": "no local model server answers; Ollama is the simplest one to run", "shows": [" ".join(cmd)], "run": lambda cmd=cmd: call(cmd)})
                    else:
                        def install_script() -> None:
                            target = Path(tempfile.mkdtemp(prefix="gm-setup-")) / "ollama-install.sh"
                            print(f"    downloading {OLLAMA_SCRIPT} to {target}", flush=True)
                            urllib.request.urlretrieve(OLLAMA_SCRIPT, target)  # noqa: S310 fixed https URL
                            call(["sh", str(target)])
                        steps.append({"id": "ollama", "title": "Install Ollama with its official installer", "why": "no local model server answers; Ollama is the simplest one to run",
                                      "shows": [f"download {OLLAMA_SCRIPT} to a temporary file, then run it with sh (it asks for sudo)"], "run": install_script})
                if which("systemctl"):
                    cmd = ["sudo", "systemctl", "enable", "--now", "ollama"]
                    steps.append({"id": "ollama-service", "title": "Start the Ollama service now and at boot", "why": "the game talks to it on 127.0.0.1:11434",
                                  "shows": [" ".join(cmd)], "run": lambda cmd=cmd: call(cmd)})
                tag, note = (args.model, "your choice") if args.model else pick_model(report["gpu"]["vram_gb"])
                model = tag
                steps.append({"id": "model", "title": f"Download the model {tag} ({note})", "why": f"sized for {report['gpu']['vram_gb'] or 'no'} GB of GPU memory; pass --model to pick another",
                              "shows": [f"ollama pull {tag}"], "run": lambda tag=tag: pull(tag)})
                server = {"name": "ollama", "port": 11434, "base_url": "http://127.0.0.1:11434/v1", "models": [tag]}
        elif not server["models"] and server["name"] == "ollama":
            tag, note = (args.model, "your choice") if args.model else pick_model(report["gpu"]["vram_gb"])
            model = tag
            steps.append({"id": "model", "title": f"Download the model {tag} ({note})", "why": "Ollama is running but has no model yet",
                          "shows": [f"ollama pull {tag}"], "run": lambda tag=tag: pull(tag)})
        if server is not None:
            endpoint = f"{server['name'].replace('.', '_').replace('-', '_')}_local"
            base = server["base_url"]
            steps.append({"id": "routes", "title": f"Use {model} on {server['name']} for: {', '.join(unset)}", "why": "NPC agents and the Director need a model route; routes you already set stay as they are",
                          "shows": [f"register {base} in the model registry and set the route(s)"],
                          "run": lambda: print("    " + json.dumps(register_routes(project, endpoint, f"{server['name']} (local)", base, model, unset)))})
    off = [name for name in BRIDGES if not report["bridges"].get(name, False)]
    if off and report["project_ok"]:
        dirs = [project / BRIDGES[n][1] for n in off]
        steps.append({"id": "bridges", "title": "Switch on: " + ", ".join(BRIDGES[n][0] for n in off),
                      "why": "the game writes what NPCs and the Director observe, and the looks players offer, only while these folders exist; delete a folder to switch it off again",
                      "shows": [f"mkdir -p {d}" for d in dirs], "run": lambda: [d.mkdir(parents=True, exist_ok=True) for d in dirs]})
    return steps


def next_steps(report: dict[str, Any], repo: Path, project: Path) -> list[str]:
    py = repo / ".venv" / "bin" / "python"
    out = ["Next:",
           f"  Play:          open {project} in Godot and press Play (quick save K, quick load L)",
           f"  MCP server:    {py} {repo / 'mcp_server' / 'server.py'}    (add this command to your MCP client)",
           f"  NPC agents:    {py} {repo / 'mcp_server' / 'tools' / 'agent_loop.py'}",
           f"  Director:      {py} {repo / 'mcp_server' / 'tools' / 'director_loop.py'}",
           f"  Tests:         GODOT={report['godot']['path'] or '/path/to/godot'} ./run_tests.sh    (needs ./setup.sh --dev)"]
    if not report["godot"]["ok"]:
        out.insert(1, f"  Godot {MIN_GODOT[0]}.{MIN_GODOT[1]}+ is not installed by this script: get it from your package manager or https://godotengine.org/download")
    return out


def main(argv: list[str] | None = None, ask: Callable[[str], str] = input) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", default="setup", choices=["setup", "check"])
    parser.add_argument("--yes", action="store_true")
    parser.add_argument("--model", default="")
    parser.add_argument("--no-llm", action="store_true")
    parser.add_argument("--dev", action="store_true")
    parser.add_argument("--project", default=str(REPO / "godot_project"))
    parser.add_argument("--json", action="store_true", help="with check: print the report as JSON")
    args = parser.parse_args(argv)
    if args.model and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/@-]{0,199}", args.model):
        parser.error("--model must be a model tag such as gpt-oss:20b")
    project = Path(args.project).resolve()

    def show(report: dict[str, Any]) -> None:
        for status, item, detail in describe(report):
            print(f"  [{status:^7}] {item:<18} {detail}")

    report = probe(project)
    if args.mode == "check":
        if args.json:
            print(json.dumps(report, indent=2))
        else:
            print("Check (nothing is changed):")
            show(report)
            steps = plan(report, args, project)
            if steps:
                print("\n./setup.sh would propose:")
                for step in steps:
                    print(f"  - {step['title']}")
        return 0 if essentials_ok(report) else 1

    print("Step 1 of 2: check")
    show(report)
    steps = plan(report, args, project)
    if not steps:
        print("\nNothing to set up.")
        print("\n".join(next_steps(report, REPO, project)))
        return 0 if essentials_ok(report) else 1
    print("\nStep 2 of 2: setup. Proposed steps:")
    for i, step in enumerate(steps, 1):
        print(f"  {i}. {step['title']}\n     why: {step['why']}")
        for line in step["shows"]:
            print(f"     runs: {line}")
    if not args.yes and not sys.stdin.isatty():
        print("\nNo terminal to ask on. Nothing was changed. Run ./setup.sh in a terminal, or pass --yes.")
        return 2
    failed = False
    for i, step in enumerate(steps, 1):
        if step.get("manual"):
            continue
        if not args.yes and ask(f"\n{i}. {step['title']}? [y/N] ").strip().lower() not in ("y", "yes"):
            print("   skipped")
            if step["id"] in ("ollama", "model"):
                print("   later steps that depend on it may fail; run ./setup.sh again any time")
            continue
        try:
            step["run"]()
            print("   done")
        except (subprocess.CalledProcessError, OSError, ValueError, FileExistsError, FileNotFoundError) as exc:
            failed = True
            print(f"   FAILED: {exc}")
            print("   stopping here; fix the problem and run ./setup.sh again (finished steps are not repeated)")
            break
    print("\nCheck after setup:")
    report = probe(project)
    show(report)
    print("\n".join(next_steps(report, REPO, project)))
    return 1 if failed or not essentials_ok(report) else 0


if __name__ == "__main__":
    raise SystemExit(main())
