# Quests

Residents offer quests built from what the world holds near them. `GMQuests` runs them in Godot; `content/quests/templates.json` defines the kinds.

## Offers
- The player talks to a resident (E in the open world demo). `GMQuests.talk_to(entity)` first completes a delivery or report owed to that person. Otherwise it shows the resident's offer, preparing one if the resident has none.
- A resident offers one quest per game day, and has at most one quest offered or active at a time.
- The kinds a role may give come from each kind's `givers`. The kinds are tried in a seeded order; the first with a target within `search_radius` regions wins.
- Looking ahead uses frozen manifests or ones generated in memory (`GMRegions.peek_manifest`). The chosen target region is then frozen, so the ids a quest names always exist.
- The offer screen (`quest_offer`) shows the pitch, objectives, reward, and time limit, with Accept and Decline.

## Kinds and targets
| Kind | Target | Objectives |
| --- | --- | --- |
| `clear_camp` | A camp landmark and the raiders around it | Defeat them all, then report back |
| `delve` | A dungeon or cave with levels below | Reach the lowest level, then report back |
| `deliver` | Another town and one of its people | Hand over the letter (given on accepting, taken on delivery) |
| `recover` | The loot by a shrine or stone ring | Collect it, then report back |
| `hunt` | A lore beast in its lair | Slay it, then report back |

Template text may use `$target`, `$direction`, `$distance`, `$person`, `$beast`, and `$giver`.

## Objectives
Objectives run in order. Types:
- `destroy` and `collect`: named entity ids leave the world. Ids already gone before acceptance count at once.
- `reach_bottom`: the player stands on the lowest level under the target region.
- `talk`: the player talks to the named entity.

A quest with `return` ends with talking to the giver again. Rewards go to the player's inventory, the player's sheet earns its system's quest experience (times `reward.experience`), and the journal records the result. A quest with `hours` fails when the time passes.

States: `offered`, `active`, `done`, `failed`, `declined`, `abandoned`. Events: `quest.offered`, `quest.accepted`, `quest.objective`, `quest.completed`, `quest.failed`, `quest.declined`, `quest.abandoned`. Each carries the giver as `entity_id`, so the giver's agent observes its quests.

## Screens
- `quests` (key J, action `open_quests`): active quests first, the selected quest's objectives and time left, and Abandon.
- The world map rings the region each active quest points at, visited or not.

## Agents, Director, GM
- An agent-driven resident may prepare an offer itself (`offer_quest`) and speak the pitch in its own words. It sees `quests_given` in its state. A resident the player must talk to sees `player_quests_about_you`.
- The Director's `propose_quest` (`{kind?, giver?}`) prepares an offer through the giver, or the resident nearest the player. `request_encounter` (`{blueprint, count 1-4, faction?, name?}`) spawns an encounter 380 to 520 px from the player. The director profile still decides whether these actions are allowed; `request_encounter` is off by default.
- MCP tools: `quest_templates_get`, `quest_templates_save` (gm or coding role), `quest_list` (the live list Godot writes while an agent runtime runs), `quest_offer` (gm or director role).

## Persistence
Checkpoints (provider `quests`) and slot saves keep every quest, its progress, and the per-giver offer days.

## Limits
- Kinds are templates over five target types. A new target type needs code in `GMQuests._target_in`.
- Rewards are inventory items, text, and experience. There is no currency.
- If the rules change before a target region is frozen, a quest's ids could miss. Targets freeze as soon as a quest names them.
- Encounters from `request_encounter` do not belong to a region; they stay until destroyed.
