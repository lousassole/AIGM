# Independent Agent Framework

Implements GDD section 6. Storage lives under `godot_project/content/agents/` (`profiles/`, `assignments/`, `state/`).

## Model
- **Profile:** identity, personality, background, motivations, goals, communication style, `risk_tolerance` (low, medium, high), `reasoning.capability_route`, and `memory_policy` (`mode` none, summary, or full; `max_entries` 0 to 500). Overwriting a profile increments its version.
- **Assignment:** binds one agent to one stable entity ID. An entity hosts one agent, and an agent inhabits one entity. Profiles without assignments stay valid.
- **Capabilities:** derived from the components of the definition named by `definition_id` (default: the entity ID), searched under `content/`.

| Component | Actions exposed |
| --- | --- |
| movement | move, steer, stop, routine, run_macro, interact |
| combat | attack |
| dialogue | speak |
| interaction | interact |
| inventory | use_item, pick_up, drop_item |
| navigation | navigate_to |
| perception | observe |

An unknown definition exposes no actions (least privilege).

## Control modes
| Mode | Result of `agent_request_action` |
| --- | --- |
| autonomous | accepted |
| gm_directed | pending_gm_approval; resolve with `agent_resolve_pending_action` |
| player_controlled | rejected |
| scripted | rejected |

The module records each decision in a bounded log (200 entries). It never executes actions itself. `agent_runtime.py` and Godot's `GMAgents` carry out accepted actions on the NPC; see `docs/NPC_AGENTS.md`. Approving a pending request with `agent_resolve_pending_action` sends it to Godot.

## Memory
`agent_add_memory` honors the profile policy. Mode `none` refuses writes. When the entry limit is exceeded, the lowest-importance entries evict first, oldest first within a tier. `agent_clear_memories` is a GM action.

## Director instructions
`agent_receive_director_instruction` requires `issue_agent_instruction: true` in the named Director profile. Instructions are advisory inbox items (bounded to 50). They never change an agent's identity, goals, or memory. A gm_directed agent holds them as `pending_gm_approval`.

## MCP tools
`agent_create_profile`, `agent_get_profile`, `agent_list_profiles`, `agent_resolve_capabilities`, `agent_assign`, `agent_set_control_mode`, `agent_unassign`, `agent_request_action`, `agent_resolve_pending_action`, `agent_get_action_log`, `agent_add_memory`, `agent_get_memories`, `agent_clear_memories`, `agent_receive_director_instruction`, `agent_get_inbox`.
