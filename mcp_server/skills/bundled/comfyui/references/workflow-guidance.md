# ComfyUI workflow guidance

- Execute only API-format workflow JSON (node dictionary; each node has `class_type` and `inputs`). Editor-format exports containing top-level `nodes` and `links` are not executable API workflows.
- Use `comfyui_extract_workflow_schema` to inspect node classes, literal inputs and dotted `node_id.input_name` paths. Link inputs are reported separately and are not editable scalar parameters.
- Use `comfyui_check_workflow_dependencies` against the active local server before submission. It checks node classes and exposed dropdown choices; it cannot prove that every model file, custom node dependency, Python package or runtime binary is healthy.
- Custom nodes are executable third-party code. Never install them automatically. Review source, origin, license and compatibility; request explicit approval before any installation.
- Model downloads must be pinned to an explicit source/revision, checked for license and integrity, and approved. Do not silently download multi-gigabyte weights.
- Use `comfyui_submit_batch` for bounded variation runs (maximum 32 jobs). Overrides use exact dotted paths discovered from the schema. Increment seeds by specifying `seed_path` and `seed_start`.
- Use `comfyui_monitor_progress` for short WebSocket observation windows. It requires the optional `websocket-client` package; poll `comfyui_get_history` if it is unavailable or the connection is interrupted.
- `comfyui_stage_outputs` downloads selected capability-compatible files from completed local history into Creative Services incoming. It requires an existing Creative Services job in a submitted/running/awaiting_external_provider state. Staging never approves or imports assets; call the normal Creative Services review tool and wait for GM approval.
- Only loopback HTTP endpoints are supported by this adapter. Do not broaden this restriction to arbitrary URLs without a separately reviewed authenticated provider adapter.
