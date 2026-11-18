# Director reasoning backend

The World Director observes play, remembers, and proposes. The game decides.

## Loop
1. `GMDirectorLink` (Godot autoload) buffers game events. Every 5 seconds it writes one observation batch to `content/director/inbox/` with the Director's live permissions. Events named `director.*` are skipped so the Director never reacts to itself.
2. `director_think` (MCP tool) or `python mcp_server/tools/director_loop.py --interval 5` reads the batches.
3. Each observation goes into Director memory, wing `play`, one room per event family. Importance comes from `reasoning.event_importance` in the director profile (default 2; set an event to 0 or 1 to skip it).
4. The brain recalls memories related to the batch, reads `content/lore/director_brief.json`, and lists its last 5 decisions.
5. With a `world_director` model route, it asks for one JSON object: thoughts, announcements, actions, memories. Without a route it observes only.
6. The reply is validated (below). The decision goes to `content/director/outbox/`, its summary into memory (wing `director`, room `decisions`), and the batches are deleted.
7. `GMDirectorLink` polls the outbox twice a second. Announcements go through `GMDirector.create_announcement`, and actions through `GMDirector.request_action`, which applies permissions and GM override again.
8. A game handler registered with `GMDirector.register_action_handler(type, callable)` carries out the action and returns `{ok, detail}`. Every accepted action ends in one event, `director_result.applied`, `.failed`, or `.unhandled`, with the decision id. These events flow back as observations (importance 3), so the Director learns what its proposals did.

## Action handlers in the vertical slice
| Action | Payload | Effect |
| --- | --- | --- |
| `request_encounter` | `count` 1-2 | Spawns raiders 240 px from the player. At most 3 roam. They persist in saves and checkpoints. |
| `propose_quest` | `title`, `count` 1-3, `objective: defeat_raiders` | Posts one saved bounty, shown on the HUD. Needs living raiders. |
| `modify_world` | `time_of_day`: dawn, day, dusk, night | Tints the scene. Any other key is refused. Not saved. |
| `issue_agent_instruction` | `agent_id`, `text` | No handler in the slice: reports unhandled. |

The default profile stays least-privilege: `request_encounter` and `modify_world` are off. To let the Director stage fights in the slice, set `"request_encounter": true` in `content/director_profiles/default_director.json`. Bounties need living raiders, so with encounters off a bounty only succeeds while raiders roam. The profile's `reasoning.action_guide` describes each payload, and the prompt includes the guide for permitted actions only.

## Opt-in
Godot writes batches only while the inbox folder exists. The brain creates it on its first pass. A project with no brain running writes nothing. The inbox keeps at most 50 batches.

## Validation
- Action types must be permitted by the profile and by Godot's live state. A disabled Director proposes nothing.
- At most 2 announcements (280 characters, control characters removed), 3 actions (payload object up to 2 KB and depth 4), and 5 memories.
- Every dropped item is listed in the decision's `dropped` field.
- Godot checks the format again and skips unknown action types, empty messages, and malformed files. Each decision file is read once and deleted.
- The prompt marks all game, memory, and lore text as data. Validation does not rely on the model obeying that.

## Model routes
- `world_director`: the reasoning model, OpenAI-compatible chat completions. Loopback by default. A hosted endpoint needs `"reasoning": {"allow_hosted": true}` in the director profile, because observations and memories are sent to it.
- `embeddings` (optional): semantic recall.

## Failure handling
- A model error yields a `model_error` decision with no proposals. Observations are still remembered.
- A checkpoint restore lock defers the pass. The decision is never made twice: the journal maps batches to their decision until memory writes finish.
- Invalid batch files move to `inbox/rejected/`.

## Exported builds
The bridge root defaults to `user://content/director` outside the editor, matching a server root set to the user data directory.

## Limits
- One reasoning pass handles at most 10 batches and 64 observations.
- Ticks are seconds of play since launch. They restart with the game.
- The model sees templates' event names and payloads, not the scene. A payload that omits context limits what the Director can reason about.
- An action without a registered handler only reports `unhandled`. Each game defines what its actions mean.
- The time of day is cosmetic and is not saved.
