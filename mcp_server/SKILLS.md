# Game Master Skill System

The Skill System separates reusable task expertise from models, tools, and agents. A skill is an installable package of instructions, references, workflow templates, and optional helper files. Skills are loaded on demand; they do not become a permanent system prompt and do not execute merely because they are installed.

## Package layout

```text
skills/
  bundled/<skill_id>/
    skill.json
    SKILL.md
    references/       # optional Markdown references
    workflows/        # optional portable workflow templates
    scripts/          # optional; inert unless separately reviewed/approved
  installed/<skill_id>/
  skill_state.json
```

`skill.json` declares a stable ID, name/version, description, entrypoint, category, capabilities, tool dependencies, external dependencies, and optional upstream provenance/license metadata. `SKILL.md` is the on-demand instruction entrypoint. References are loaded only when requested.

## Lifecycle

- List bundled and installed skills.
- Read a skill's instructions and optionally its references.
- Enable/disable a skill without deleting it.
- Install a local `.gmskill`/ZIP package after explicit untrusted-package approval.
- Uninstall user-installed skills; bundled skills cannot be removed.

External packages are checked for path traversal, symlinks, file-count and size limits, required manifest/entrypoint, and safe IDs. New packages install inactive. Scripts are never executed by installation or enabling. Enabling exposes instructions to the orchestrating agent; actual operations still require bounded MCP tools and their own permission checks.

## Composability

Skills may declare capabilities and tool dependencies, and may recommend another skill. A higher-level workflow can compose skills (for example, character creation → concept art → sprite production → asset review) without embedding provider-specific implementation details. The orchestrator remains responsible for checking that dependencies are enabled and that each requested tool is available.

## First bundled skill: ComfyUI Creative Studio

The bundled `comfyui` skill adapts the workflow structure and operational guidance of the Hermes Agent ComfyUI skill (upstream version 5.1.0, MIT; attribution in the package). The Game Master version has its own manifest, instructions, safety boundaries, and MCP tool routing; it does not bundle upstream executable scripts.

The initial ComfyUI adapter supports loopback HTTP only and exposes health/status, node metadata, API-format workflow submission from `godot_project/workflows/`, and history retrieval. It does not install ComfyUI, custom nodes, or model weights. Those operations require a separately approved setup workflow. Hosted Comfy Cloud support is a future adapter.

## MCP tools

- `skills_list`
- `skills_get`
- `skills_set_enabled`
- `skills_install_archive`
- `skills_uninstall`
- `comfyui_status`
- `comfyui_get_node_info`
- `comfyui_submit_workflow`
- `comfyui_get_history`

## Future work

- Skill dependency/version resolver and update channels.
- Community Content Manager `.gmpackage` integration for skill discovery and distribution.
- Explicit capability grants for scripts, subprocesses, filesystem access, and network access.
- Sandboxed helper execution and signature/hash verification.
- ComfyUI hardware diagnostics, guided installation, workflow schema extraction, dependency inspection, batch jobs, WebSocket progress, and safe output staging.
- Additional bundled skills for TTS, music/SFX, 3D content, and game-content generation.


## ComfyUI production workflow tools (v25)

The bundled ComfyUI skill now exposes hardware assessment and non-executing setup guidance; API workflow schema extraction; live node/model-choice dependency checks; bounded batch submission with dotted input overrides and seed sweeps; short WebSocket progress monitoring; and safe output staging into the Creative Services incoming/review pipeline. See `skills/bundled/comfyui/SKILL.md` and `skills/bundled/comfyui/references/workflow-guidance.md`.

The hardware probe describes the machine hosting the MCP server, not necessarily the user's desktop. Setup guidance does not install software. Custom nodes and model weights require separate review/approval. WebSocket progress uses the optional `websocket-client` dependency. Staged outputs remain pending GM review and are not auto-imported.

## Hermes skill ecosystem bridge (v26)

The project exposes a curated catalog of 52 Hermes Agent skills for game creation, creative production, local AI, MCP, research, and software engineering. Skills can be previewed and imported individually or through four recommended bundles. Imports are pinned to an upstream commit, preserve source files under `upstream/`, install disabled, and require per-skill license and instruction-content review before enabling. Scripts remain inert. See `HERMES_SKILLS.md`.
