# NPC agents and GM control

Agents drive NPCs. The GM takes direct control only when necessary. Component AI fills every gap.

## Who drives an NPC
| Priority | Driver | When |
| --- | --- | --- |
| 1 | GM direct control | Only when necessary: `npc_take_control`, `npc_command`, `npc_release` (MCP) or `GMAgents.take_control`, `command`, `release` (Godot). |
| 2 | The assigned agent | Default for an NPC with an agent assignment in `autonomous` or `gm_directed` mode. |
| 3 | Component AI | The NPC's state machine. Runs whenever neither of the above is driving: no agent, no model route, a model error, or between agent actions. |

## Casting
Roles in `content/roles/<role_id>.json` are authored templates: persona, temperament (baseline mood, irritability), voice, reflex lines, default blueprint, and control mode. `npc_cast(role_id, entity_id)` creates the agent from the role (or reuses `agent_id`), assigns it to the avatar, and with `spawn=true, position=[x, y]` spawns the avatar from the blueprint's `metadata.runtime_scene`. `npc_uncast(entity_id, despawn)` hands the avatar back to component AI. `npc_roles` lists roles. The slice ships `camp_guard`.

## The agent loop
1. `GMAgents` routes game events about agent-driven NPCs (component events by node path, payload ids) into per-NPC observations. Node paths in payloads become save ids.
2. The player reaches NPCs three ways:
   - **Approach:** E near the guard calls `player_addresses(entity_id)`. No words are attached; the agent decides whether to greet, grunt, glare, or ignore.
   - **Chat:** T opens the `chat` screen. Plain text speaks, `/w` whispers, `/s` shouts. Code calls `GMAgents.chat(line)` or `player_speaks(text, volume)`.
   - **Voice:** hold V (push to talk). The microphone recording goes to every NPC in earshot; loudness sets the volume. The `speech.transcribe` route turns it into text, once per recording. Needs `audio/driver/enable_input`.
3. **Hearing.** Each NPC hears by distance: whisper 60 px, normal 300 px, shout 900 px. Inside 60 percent of the range speech is clear; beyond it words drop out until nothing is heard at the range. What the NPC caught (for example `"Meet ... north gate ... keys"`) is all its agent sees. A whisper from 50 ft away is lost.
4. `agent_think` (MCP) or `python mcp_server/tools/agent_loop.py --interval 1` files observations into each agent's memory and updates its **inner state**: mood (cheerful, content, neutral, irritable, angry, afraid, pained, sad), intensity, pain (from health), and recent private thoughts. Damage angers or pains it; calm turns drift it back to the role's baseline mood.
5. The agent's model route (default `agent_dialogue`) receives persona, inner state, what just happened, and relevant memories. It answers with `inner` (new mood and a private thought), `say`, `vocalize` (grunt, sigh, laugh, growl, groan, hum), `emote` (nod, wave, shrug, glare, bow, turn_away), `voice` (style, rate, pitch, volume), and up to 2 actions. Silence is a valid answer.
6. **Without a model**, a reflex answers when the player approaches or speaks clearly: a role line by mood. Cheerful moods greet warmly with a nod; bad moods often stop at a grunt and a glare; pain brings a groan and no words.
7. The agent owns its avatar's voice. With a `voice.tts` route, its words (or a stand-in for a sound, such as "Hmph.") become WAV audio in the agent's chosen style and rate. Godot plays it from the NPC with the chosen pitch and volume.
8. Every action, speech included, goes through `agent_request_action`, so control modes still decide. Results return as `agent_result.*` observations.

## Built-in actions
| Action | Args | Effect |
| --- | --- | --- |
| `speak` | `text`, `vocalize`, `emote`, `voice`, `audio` | `npc_said(entity, text, expression)` signal and `npc.said` event; plays synthesized audio. The slice shows words, sounds, and gestures. |
| `move`, `navigate_to` | `x`, `y` or `toward` (entity id); `direct`, `stop_distance` | Pathfinds there; `direct: true` walks straight. `toward` stops 40 px short. Component AI pauses until arrival. |
| `steer` | `dx`, `dy` (-1 to 1), `seconds` (0.1 to 2) | Direct control for a moment. Pauses any move or macro, which then resumes. |
| `stop` | none | Ends moves; for agents also the routine and macro. Component AI resumes. |
| `routine` | `kind` plus its args | Agents only. Runs until replaced (see Autopilot). |
| `run_macro` | `macro_id`, `params` | Agents only. Runs a stored macro (see Autopilot). |
| `attack` | `target` (entity id) | One strike through the combat component. |
| `observe` | none | Reports the region, nearby doors, and nearby entities (id, kind, name, faction, health, distance). |
| `attempt` | `attribute`, `skill`, `dc` or `difficulty`, `what` | Rolls a check from the character's sheet (sheet component). The agent hears the result; it cannot set the odds. |
| `schedule` | `op`: `follow`, or `excuse` with `reason` | Residents. `follow` hands the NPC back to its suggested routine. `excuse` explains why it cannot attend the mandatory event due now (see docs/TIME_AND_SCHEDULES.md). |
| `advance` | `kind` (`attribute` or `skill`), `id` | Spends the character's points or experience to raise one rating by one (see docs/ADVANCEMENT.md). With approval `gm`, the raise waits for the GM. |
| `offer_quest` | `kind` (optional) | Residents. Prepares a quest offer from this NPC; the player hears it on talking to it. The agent may speak the pitch itself (see docs/QUESTS.md). |
| `equip` | `item` (uid) | Wears a carried item in its slot, taking off what was there (see docs/ITEMS.md). |
| `unequip` | `slot` | Takes off what is worn in that slot. |
| `identify` | `item` (uid) | Studies an unidentified item: recognized if the character knows every property, otherwise a skill check, one try per rank of the skill. |
| `repair` | `item` (uid) | Uses a repair kit, when the rules ask for one, and rolls a skill check to restore durability. |
| `use_item` | `item` (uid), `target` (uid, for scrolls) | Drinks, reads, or applies an item with a use effect; one of a stack is used up. |
| `move_item` | `item`, `x`, `y`, `angle`, `in` (`pack` or a worn bag's uid) | Rearranges the grid; the inventory module decides which angles exist. |
| `take` | `from` (container id), `item` (uid, or `all`) | Takes from a chest or corpse within 64 px; a chest fills on first opening. |
| `put` | `into` (container id), `item` | Puts a carried item into a container within 64 px. |
| `interact` | `target` (door id or entity id), `verb` | Opens, closes, locks, or unlocks a door within 56 px, or uses an entity with an interaction component within 64 px. Agents only need it for closing and locks: moving NPCs open unlocked doors on their own. |
| `wait` | `seconds` | GM queues only: holds the queue. |

`GMAgents.register_executor(action, callable)` adds game-specific actions, for example `interact`.

## Movement and autopilot
An agent drives its avatar at three levels, and picks the level per decision:
1. **Manual:** `steer` for up to 2 seconds at a time, or a `move` to a point.
2. **Routine:** a standing behavior that runs every frame without the agent: `follow {target, distance}`, `patrol {points, loop}`, `guard_area {x, y, radius}`, `wander {x, y, radius}`, `flee {from, distance}`, `none`.
3. **Macro:** a reusable, parameterized list of steps stored in `content/macros/<id>.json`, the movement counterpart of blueprints.

Priority inside the agent layer: steer, then a direct agent move, then the macro, then the routine, then component AI. GM control sits above all of it. A manual action pauses the macro; the macro continues from the same step afterward.

**Pathfinding.** `GMAgents.find_path` uses Godot's `NavigationServer2D` when the scene has navigation regions; otherwise it uses a grid (`GMPathfinder`, `AStarGrid2D`) built from obstacle rectangles. Register obstacles with `GMAgents.pathfinder.add_obstacle(Rect2)`, or add nodes to group `gm_obstacle` with meta `gm_obstacle_rect`. Blocked moves re-path twice, then fail with `blocked` or `stuck`; a move also fails when it overruns 1.5 times its expected time plus 2 seconds. Every failure reaches the agent as an `agent_result`.

**Macros.** A macro has `macro_id`, `description`, `params` (`{name: {type, default}}`; types `number`, `string`, `entity`, `boolean`), `steps` (1 to 32), and optional `loop`. A step is `{"do": action, "args": {...}, "timeout": seconds}`. Special steps: `wait {seconds}`, and `routine` with `for_seconds` or `until_event` (a held routine; without either it starts and moves on). `"$name"` inserts a parameter; a whole-string reference keeps the value's type. `$self`, `$origin_x`, and `$origin_y` (where the avatar stood at start) are built in. Defaults may reference only those three. `stop` is not allowed inside a macro. The agent hears `"<id> finished"` or `"<id> > <nested id>: step N (...)"`.

**Nesting.** A `run_macro {macro_id, params}` step runs another macro and continues when it finishes. `for_seconds`, `until_event`, or `timeout` on that step bounds the nested macro and ends it early; that is how a looping macro runs nested. Nesting goes 8 macros deep. Circular nesting (a macro that runs itself, directly or through others) is refused: `macro_save` and `macro_validate` check the stored graph, and Godot checks again before a macro starts. A macro may still loop. Ending a nested macro early also ends the routine or move it left running. Only the macro the agent started reports completion.

Bundled macros: `investigate {x, y, line}`, `greet_and_return {target, line}`, `sentry {x, y, radius, hold_seconds}` (loops).

MCP tools: `macro_list`, `macro_get`, `macro_validate`, `macro_save` (gm or coding role; versioned). Agents run macros; they never write them. The agent prompt lists the available macros when the role has the `movement` component.

**Characters.** An agent cast from the pool plays from its living sheet: the system prompt carries the full brief (see CHARACTERS.md), and the reply may add up to 2 journal notes a turn. The agent only appends to its own logs; the sheet itself belongs to the GM and Director.

**Gear.** An agent with an inventory sees `gear`: worn items by slot; each carried item's uid, name, tier, place (`at`: grid, x, y, angle), whether it is worn and identified, its count, and the lines a player reads about it; with a grid, its grids, how full they are, its load, and its speed; and containers within reach with their contents. Unidentified items show their base only.

**Awareness.** Each agent's state carries `nearby`: its region (key, biome, kind, place), doors within reach of sight, and up to 8 entities within `sight_range` (260 px), nearest first.

**Component AI.** The state machine's patrol, pursue, and return walk along paths from `GMAgents.ai_direction`, open doors on the way, and stand still when nothing reaches the target. Without GMAgents it walks straight, as before.

**Persistence.** Checkpoints and slot saves keep each agent's routine, running macro chain (each macro's step, parameters, and origin), and agent move. Steering is not saved.

## GM direct control
- Taking control needs a reason. It pauses the NPC's component AI and refuses agent commands meanwhile.
- Each controlled NPC has an **action queue**. The in-progress action sits on top; the rest wait in order. `npc_command(..., mode="queue")` appends; `mode="now"` interrupts the in-progress action (logged as interrupted) and goes first. `npc_queue(entity_id, "skip" | "clear")` drops the current action or empties the queue.
- Control and its queue are saved by checkpoints (provider `npc_control`) and slot saves (`GMSaves` extras). After a restore the in-progress action restarts from where the NPC stands.
- `npc_status` shows each controlled NPC's queue, recent log, and idle time left, as Godot last reported it.
- Control expires only after the queue has sat empty for the timeout (MCP: 5 to 1800 seconds, default 120).
- `release` hands the NPC back. Its agent receives a `gm.released` observation, importance 4, listing what its body did, what was left unfinished, and why.
- The MCP tools need a gm role token once role tokens exist.

## Setup in the slice
1. `npc_cast(role_id="camp_guard", entity_id="slice_guard", agent_id="brakka")`.
2. Configure the `agent_dialogue` route on a loopback endpoint. Optional: `voice.tts` and `speech.transcribe` routes. Hosted endpoints need `reasoning.allow_hosted` in the agent profile.
3. Run `tools/agent_loop.py`. Without step 2 the guard keeps its component AI, remembers what happens, and answers by reflex.

## Limits
- The grid pathfinder knows only rectangles. Use navigation regions for other shapes.
- Routines and macros belong to agents. GM queues refuse them; the GM queues moves instead.
- One macro chain runs per avatar. Starting a macro replaces the routine and any running chain; a new routine ends the chain.
- A nested macro's `macro_id` must be literal, so the nesting graph is checkable before anything runs.
- Hearing uses distance only. Walls and noise do not block sound yet.
- Hearing ranges are in pixels. Adjust `GMAgents.HEARING` to the game's scale.
- Voice input needs a microphone and `audio/driver/enable_input`; headless tests cover the audio path with generated WAV data.
- Batches flush once a second, plus at once when the player speaks or approaches. Fast combat runs on component AI between agent turns.
- 267 MCP tools.

## Character sheets
Every NPC an agent plays has a character sheet; it is how the agent knows who it plays. Casting gives one:
- `npc_cast_from_pool` uses the approved character's sheet.
- `npc_cast` generates a sheet from the role's `template_id` the first time an agent takes the role, seeded by the agent and entity, and keeps it after. A role without a `template_id` is refused.
- An avatar already in the world (a resident, an encounter) takes on the character through the `gm_sheet` command: its sheet, effects, and look are attached, its name changes, and its stored definition carries them into saves.
- `agent_assign` refuses an agent without a living sheet.

NPCs nobody casts are background NPCs: they run on component AI and need no sheet. Godot's bridge status lists any agent-played NPC still missing a sheet (`missing_sheets`). Round-trip test: the player speaks in Godot, the agent answers through Python, and the guard speaks in Godot.
