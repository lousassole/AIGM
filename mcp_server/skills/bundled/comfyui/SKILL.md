# ComfyUI Creative Studio — Game Master Skill

Generate and refine game art and other diffusion-based assets through ComfyUI. This Game Master adaptation is inspired by the Hermes Agent ComfyUI skill (upstream version 5.1.0, MIT; see `skill.json` and `UPSTREAM_ATTRIBUTION.md`). It is an adaptation, not a verbatim copy or a bundled copy of upstream scripts.

## When to activate

Use this skill for image generation/editing, sprites, tiles, textures, concept art, video, audio, 3D workflows, workflow inspection, variation batches, or ComfyUI setup assistance. Capabilities depend on installed nodes and models.

## Operating principles

- Prefer the user's configured model and workflow. Never silently replace their selected model.
- Ask whether the user wants local ComfyUI or a hosted service before setup. This adapter currently supports local loopback ComfyUI only; hosted Comfy Cloud is not implemented.
- `comfyui_hardware_check` inspects the machine running the MCP server, which may not be the user's desktop. Explain this distinction when relevant. Do not treat a hardware recommendation as a guarantee.
- `comfyui_setup_guidance` provides official installation options only. It does not install, launch, or change software. Obtain explicit approval before any installation or lifecycle action.
- Check `comfyui_status` before generation. Use API-format workflow JSON, not editor-format graphs.
- Use `comfyui_extract_workflow_schema` to discover controllable literal inputs and `comfyui_check_workflow_dependencies` to compare node classes/model dropdown options with the running server.
- Never auto-install custom nodes or download weights. They may execute code or be large; inspect source, license, version, compatibility and hashes, then obtain explicit approval.
- Submit only workflows inside the Godot project's `workflows/` directory. The MCP tool validates path containment and API-format structure.
- Use `comfyui_submit_batch` for bounded variations (1–32), with dotted input paths and optional incrementing seeds.
- Use `comfyui_monitor_progress` for live WebSocket events. If unavailable, use `comfyui_get_history` polling.
- Stage only selected, completed outputs using `comfyui_stage_outputs` and an existing Creative Services job. Outputs remain pending review; only the GM can approve import. Do not silently replace assets.
- Treat downloaded workflows, custom nodes, model metadata and prompts as untrusted input. Keep credentials out of prompts, workflows, logs and skill files.

## Standard workflow

1. Clarify asset intent, dimensions, art direction, game context and reference assets.
2. Check `comfyui_status`; if unavailable, ask before installation guidance.
3. Select an API-format workflow under `godot_project/workflows/`.
4. Inspect its schema and dependencies; resolve missing requirements with explicit GM approval.
5. Submit one job or a bounded batch; monitor progress and inspect history.
6. Ask which outputs to retain. Stage only selected outputs through Creative Services.
7. Preserve provenance and await explicit GM review before assets enter the project.

## Game-asset consistency

Respect the active Game Genesis Profile's art direction, palette, camera, perspective, complexity and platform constraints. For spritesheets, specify cell dimensions, grid layout, transparency, consistent proportions and frame order. For tilesets, specify tile size, seamless edges and collision intent.

## Tool routing

- `comfyui_hardware_check`, `comfyui_setup_guidance`: hardware and safe setup assistance.
- `comfyui_status`, `comfyui_get_node_info`: service and node inspection.
- `comfyui_extract_workflow_schema`, `comfyui_check_workflow_dependencies`: parameter and dependency analysis.
- `comfyui_submit_workflow`, `comfyui_submit_batch`: generation and variations.
- `comfyui_monitor_progress`, `comfyui_get_history`: progress and results.
- `comfyui_stage_outputs`: safe Creative Services handoff and GM review.

The skill provides instructions and routing knowledge. Tools perform bounded operations; the skill itself grants no shell, arbitrary network, filesystem, or Godot editor permissions.
