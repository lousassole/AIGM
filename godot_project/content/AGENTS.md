# content

Data the game loads. Authored files and generated files live side by side.

## Authored (edit with the matching MCP tool or by hand, then run tests)
- `blueprints/`, `director_profiles/`, `loot_tables/`: entity and Director definitions.
- `ui/screens/`, `ui/widgets/`, `ui/themes/`, `ui/strings/`, `ui/catalog.json`, `ui/primitives.json`: UI blueprints. Recompile with `python mcp_server/tools/build_ui_starter.py` or `ui_compile`.
- `input/actions.json`: single source for Godot bindings and the Steam manifest. Regenerate `steam_input/*.vdf` after a change.
- `lore/tables.json`: simulation tuning. A change alters every new world.
- `canon/texts.json`: game texts that retcons may change, with their original values.
- `worldgen/rules.json`: biomes, scatter, encounter and loot tables, dungeon settings (locks, key blueprint), lore placement. Write through `worldgen_rules_save` so it validates.
- `appearance/catalog.json`: the pool of parts, palettes, morphs, presets. Propose parts through `appearance_part_save`; only approved parts are drawn or offered.
- `characters/`: `systems/` (rules; gm or coding), `templates/` (any authoring role drafts; gm approves), `tables.json`. Write through the character tools so items validate and approvals stay hash-pinned.
- `macros/`: autopilot step lists for NPC avatars. Write them through `macro_save` so they validate; `$self`, `$origin_x`, `$origin_y` are reserved. Nested `run_macro` ids are literal and never circular.
- `roles/`: casting templates (persona, temperament, voice, reflex lines, blueprint).

## Generated (never hand-edit)
- `ui/compiled/`, `ui/assets/*.json` (approval records, hash-pinned).
- `lore/worlds/<id>/` (history, books, and `worldmap.json` for region generation), `lore/active.json`, `lore/director_brief.json`.
- `agents/`, `director_memory/` (runtime state, snapshotted by checkpoints).
- `director/` (inbox, outbox, journal of the reasoning bridge; not snapshotted).
- `agent_bridge/` (inbox, outbox, audio, status of the NPC agent bridge; not snapshotted).
- `feedback/` (player messages and GM replies; never snapshotted).
- `characters/npcs/` and `characters/looks/` (generated characters and saved looks with review state).
- `appearance/inbox/` (looks players offer; filed by `appearance_collect`).
- `agents/sheets/<agent_id>/` (living sheets: `sheet.json`, `body.json`, and append-only logs; snapshotted with agent state).
- `regions/<world_id>/` (frozen region manifests; never snapshotted, never regenerated once visited).
- `canon/ledger.json`, `canon/state.json` (retcon ledger and folded canon; never snapshotted, so restores keep retcons).
- `ui/role_tokens.json` (hashed tokens; change only with `tools/role_tokens.py`).

## Rules
- UI assets pass register, review, hash-pinned approval. Animated formats and polyglot files are refused.
- Strings use `{name}` placeholders that match `bind` keys.
