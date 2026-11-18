# mcp_server

Python MCP server (FastMCP, `mcp>=1.9,<2`). `server.py` holds thin tool wrappers. Logic lives in modules.

## Rules
- Add logic to a module and a test to `tests/`. Keep `server.py` wrappers to a few lines.
- Resolve the project from `GODOT_GAME_MASTER_PROJECT`, defaulting to `../godot_project`. Never write outside it.
- Validate every id or path segment before joining it to a path. Reuse `_safe_segment` or the module's id pattern.
- Write JSON atomically: temporary file, then rename.
- Any writer under `content/agents/` or `content/director_memory/` must call `world_lock.check_path` first. Godot holds a lock during checkpoint restores.
- Living sheets (`content/agents/sheets/<agent_id>/`): code acting for an agent calls only `characters.append_notes`, `append_log`, and `write_body`. Only gm and director functions write `sheet.json` or edit a log. Keep logs as `.json` documents: checkpoints snapshot `.json` files only.
- Seeded simulation code (`lore_sim.py`) uses `Rng` only. Same seed and parameters must give the same world.
- Docstrings of tools are the schema agents read. State units, ranges, and side effects.

## Modules
| Module | Owns |
| --- | --- |
| `agent_framework.py` | Agent profiles, assignments, memories, action requests (`AGENT_FRAMEWORK.md`) |
| `director_memory.py` | Director palace: wings, rooms, entries, recall, access, lore seeding |
| `embeddings.py` | Loopback embedding client for semantic recall |
| `memory_eval.py` | Recall quality scores for choosing an embeddings model |
| `director_brain.py` | Reasoning loop: inbox, memory, model, validation, outbox |
| `image_hash.py` | Perceptual hashes for the asset denylist |
| `role_tokens.py` | Hashed role tokens; issued only by `tools/role_tokens.py` |
| `integrity.py` | HMAC signing of token and memory files under `GM_INTEGRITY_KEY` |
| `retcon.py` | Canon ledger: proposals, GM review, witness divergence, residue |
| `agent_runtime.py` | NPC agent loop: hearing, inner state, reflexes, model turn, voice, control-mode gate, GM control |
| `casting.py` | Roles to agents to avatars: cast, spawn, uncast |
| `feedback.py` | Player feedback: filing, status, GM replies |
| `advancement.py` | Character advancement rules: levels and spend models, awards, raises, derived values; shared test cases with Godot |
| `quests.py` | Quest templates and daily routines (validation, saving), the live quest list, quest offers and clock changes sent to Godot |
| `worldgen.py` | World generation rules, frozen region manifests, previews, pregeneration through headless Godot |
| `dice.py` | Dice expressions, safe formulas, checks (total and pool), opposed checks |
| `appearance.py` | Appearance pool (parts, tags and tag filters, palettes, morphs), look validation and description, part review, player look offers |
| `tools/gm_setup.py` | Machine check and consent-based setup behind `setup.sh` (standard library only) |
| `characters.py` | Sheet systems, generation, templates and review, the NPC pool, living sheets, briefs |
| `macros.py` | Autopilot macros for NPC avatars: list, validate, save (gm or coding role) |
| `world_lock.py` | Restore lock that writers of checkpointed state must honor |
| `lore_sim.py`, `lore_text.py`, `lore_api.py` | History simulation, narration and books, storage and consumers |
| `ui_blueprints.py`, `ui_assets.py` | UI documents, compile, asset governance |
| `input_actions.py` | Input action file, Steam manifest |
| `community_content.py` | `.gmpackage` format, install, trust |
| `game_genesis.py` | Interview that produces a game plan |

## Tests
`python -m pytest -q mcp_server/tests` from the repository root. `tests/ui_fixtures.py` builds temporary projects.
