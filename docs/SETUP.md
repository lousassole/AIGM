# Setup

One script checks the machine and, with consent, sets it up. It needs only Python 3.10 or newer.

```bash
./setup.sh check          # report what is present and what is missing; changes nothing
./setup.sh                # run the check, show a plan, and ask before each step
./setup.sh --yes          # accept every step
```

Options: `--no-llm` (skip model server steps), `--model TAG` (use this model, not the suggested one), `--dev` (also install the test requirements), `--project PATH`, and `check --json` (the report as JSON).

## What the check reports
Platform, Python, the virtual environment and its packages, Godot 4.5, the Godot project, the GPU and its memory, model servers answering on loopback (Ollama 11434, vLLM 8000, llama.cpp 8080, LM Studio 1234), the model routes the game uses, the three opt-in bridges (NPC agents, Director, player look offers), and ComfyUI.

## What setup may do
Each step shows the exact commands and waits for a yes. A step already satisfied is not proposed, so the script is safe to run again.

1. Create `.venv` and install `mcp_server/requirements.txt`.
2. Install a model server when none answers on loopback. The default is Ollama: the distribution package where one exists (pacman on Arch-based systems), otherwise Ollama's official install script, downloaded to a temporary file and shown before it runs.
3. Start the server now and at boot (`systemctl enable --now ollama`).
4. Download a model sized to the GPU memory found.
5. Point the `agent_dialogue`, `world_director`, and `reasoning` routes at that server and model. Routes already set are left alone.
6. Create the bridge folders. The game writes for NPC agents, the Director, and player look offers only while these folders exist; delete a folder to switch that bridge off.

A server that already runs (vLLM at work, for example) is detected and used; nothing new is installed.

## Model suggestions
| GPU memory | model | size |
| --- | --- | --- |
| 16 GB or more | `gpt-oss:20b` | 13 GB download, about 12.7 GB of GPU memory |
| 12 GB | `gemma4:12b` | 8 GB download |
| less, or no GPU | `llama3.1:8b` | 4.9 GB download, about 5.3 GB of GPU memory |

Source: the Ollama models cheat sheet at computingforgeeks.com (updated 2026-11-11, measured on Ollama 0.40.6). Model tags go stale; `--model` overrides the suggestion.

## Limits
- Linux first. On Windows Subsystem for Linux (WSL) and macOS the check works, and the model server step prints manual instructions instead of installing.
- Voice output, voice input, memory search, and ComfyUI are reported but not installed.
- The script never installs Godot. It reads `GODOT`, then looks for `godot` and `godot4` on the PATH.
