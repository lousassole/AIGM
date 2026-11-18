# Characters: sheet systems, templates, the NPC pool, and living sheets

GMs, Directors, creative directors, and agents design characters. The GM decides which ones a campaign may use. Each cast character plays from a detailed living sheet that grows as it plays.

## Sheet systems
`content/characters/systems/<system_id>.json` defines one ruleset:
- `attributes`: id, name, min, max (optional `group`).
- `generation`: how attributes are made (see below).
- `skills` (each tied to an attribute), `max_skill_rank`, `archetypes` (priorities, starting skills, numbers such as `hit_die`, gifts), `trackers` (hunger, humanity, luck; `start` or `start_formula`).
- `derived`: formulas over attributes, skills, numbers, trackers, and `level`.
- `components`: formulas for runtime component fields (`health.max_health`, `movement.speed`, `combat.attack_power`, `perception.detection_range`). This is how a sheet drives the avatar.
- `checks`: the check rule (below).
- `modules` (optional): the rules modules the system uses, such as `{"effects": "fantasy_effects", "items": "fantasy_items"}` (see docs/RULES_MODULES.md).

Three original starter systems ship: `heroic_fantasy` (six attributes 3–20, d20 checks), `gothic_nocturne` (nine attributes in dots 1–5, d10 success pools, hunger and humanity), and `neon_street` (ten stats 2–8 bought with points, an exploding d10, humanity). They borrow genre conventions, not any publisher's rules text.

Formulas allow numbers, names, `+ - * / // % **` (powers up to 4), and `floor ceil round min max abs clamp`. Nothing else parses. Missing names, NaN, and division by zero all give 0.

## Generation: the GM decides how rolls work
The system sets a default; a template overrides it; a single `npc_generate` call overrides both.

| method | settings |
| --- | --- |
| `dice` | `dice`, any expression (default `4d6dl1`, four six-sided dice, drop the lowest) per attribute |
| `array` | `values`, handed out highest first along the archetype's priorities, the rest at random |
| `point_buy` | `base` and `budget`; points fall more often on priority attributes |
| `manual` | `attributes` as given |

Every method can then redistribute:
- `transfers` [[from, to, points]] move points between attributes, never below `floor` or above `cap`.
- `assign` {attribute: points} spends the `pool`.
- Pool points left over go to the **first attribute not yet assigned** (priority order), up to `cap`, spilling into the next. Points nothing can take are reported as unspent.
- Missing or NaN values count as 0; results clamp to each attribute's min and max.

The generation log keeps every roll and every point moved.

## Dice and checks
`dice.py` (Python) and `GMDice` (Godot) read the same expressions: terms joined by `+`/`-`, each a whole number or `NdM` with `dlK`, `dhK`, `klK`, `khK`, and `!` (explode on the top face, at most 10 extra dice). Every roll comes from a seeded stream.

Check rules:
- `total`: roll `dice`, add `attribute_mod(x)` and `skill_mod(s, x)`, compare with a difficulty class `dc`. Optional `critical` {success_at, failure_at} on the first die.
- `pool`: roll attribute + skill dice of `sides`; each die at or above `success_at` succeeds, at or above `double_at` counts twice; succeed when successes reach `difficulty`.
- Opposed checks: both roll; higher score wins; the defender wins ties.

Who rolls:
- **Agents**: the `attempt` action (`attribute`, `skill`, `dc` or `difficulty`, `what`). The sheet rolls in Godot; the agent hears the result and cannot set a bonus.
- **Game code**: `GMSheetComponent.check(spec)` and `opposed(...)`; results publish `check_made`.
- **GM and Director**: `dice_roll`, `character_check` (an NPC, or `agent:<id>` with its current body and overrides), `character_opposed`.

## Templates and review
`content/characters/templates/<template_id>.json`: system, archetype, priorities, generation overrides, level range, skills {pick, ranks}, detail biases (facet and belief ranges, fears, speech, age), names (a lore race or a list), blueprint, faction, goals, gear (words), outfit (worn items, docs/ITEMS.md), spells, reflex lines.

Lifecycle, for templates and characters alike:
1. **Draft**: any authoring role (`art`, `gm`, `coding`, `director`, `agent`) saves with `character_template_save`.
2. **Submit**: `character_submit`.
3. **Review**: `character_template_review` shows validation, sample characters with stats and briefs, and attribute ranges across samples.
4. **Decide** (gm only): `character_decide` with `approve` (for a campaign), `promote` (global pool), `reject`, `quarantine`, or `release`.

Approval pins the content hash, like UI asset approval: any edit returns the item to draft, and old approvals stop counting. A campaign is a lore world id (the active one by default) or any id the GM names.

## The pool
- `npc_generate` makes characters from a template approved for the campaign, saved as drafts. `preview=true` (gm) shows full characters without saving.
- Each character carries attributes, skills, trackers, derived values, component values, and Dwarf Fortress-style detail: 34 personality facets (0–100), 26 beliefs (−50 to 50), likes and dislikes by category, fears, quirks, habits, needs with strengths, appearance, speech, voice, age, and a history (upbringing, formative event, secret, regret, ambition). Persona text for the agent profile comes from these.
- The GM approves characters into a campaign's pool (their template must be approved there) or promotes them globally. `npc_pool` lists what a campaign may cast, with filters.
- `npc_cast_from_pool` creates the agent, its living sheet, and its assignment (capabilities include `attempt`); with `spawn=true` the avatar spawns with stats, `sheet`, and `effects` components from the sheet.

## Living sheets
Each cast character has a folder, `content/agents/sheets/<agent_id>/`. Checkpoints snapshot it with other agent state, so a restore rolls the whole character back with the world. The files are split by who may write them:

| file | holds | agent | GM and Director |
| --- | --- | --- | --- |
| `sheet.json` | the approved sheet, overrides, imposed facts, significant memories | read only | read and write |
| `body.json` | what the game reports each turn: health, effects with time left, current attributes, trackers | read only | read (the game writes it) |
| `journal.json` | the agent's own notes: memories, events, opinions, changes of heart, goals | append only | amend or remove |
| `monologue.json` | inner thoughts, one entry a turn | append only | amend or remove |
| `activity.json` | what it said and did, results, checks rolled for it | append only | amend or remove |

- **Append only** means the agent side can add an entry and nothing else. Nothing an agent sends changes or deletes an entry already written. Entries carry a sequence number.
- **Journal limits:** 2 notes a turn, 6 per 20 turns, 240 characters each. An opinion note moves a score by at most 20; scores fold to −100…100.
- **Curation** (`gm` or `director` role):
  - `character_sheet_override` sets `attributes.X`, `skills.X`, `trackers.X`, `detail.facets.X`, `detail.values.X`, or `name`, or imposes a fact.
  - `character_memory` adds a significant memory, promotes one of the agent's journal entries into the sheet, or removes one.
  - `character_log_edit` amends or removes a log entry. The edit is itself appended to that log, so no change goes unrecorded.
- **Rotation:** a log past 2,000 entries moves its older half to `<name>.archive.json`. History is kept, never edited.
- Access is enforced by the Python API: an agent is a model whose reply passes through `agent_runtime`, which only calls the append and body functions. The file split also lets a deployment add operating-system permissions per file.

`brief()` renders every layer as the character description the agent plays from: identity and looks, body right now, abilities, personality and beliefs, likes, fears, quirks, needs, history and secret, significant memories, GM facts, changes of heart, opinions, goals, its own notes, recent thoughts, and recent activity.

## Effects
`GMEffectsComponent` holds buffs, debuffs, and statuses: `{id, name, kind, duration, modifiers {"movement.speed": {"mul": 0.5}, "attr.STR": {"add": -2}}, tick {"health": -1 per second}}`. Component modifiers rewrite the field from its pre-effect value; attribute modifiers go to the sheet. Expiry restores everything. Events: `effect_added`, `effect_removed`, `effect_expired`. The GM applies effects with `npc_effect`. Effects, their saved base values, sheet trackers, and the roll counter survive checkpoints and saves, so the roll after a restore is the same roll.

## Appearance
Each generated character also gets a look from the appearance pool that matches its described traits, and the look's description is part of its brief. See APPEARANCE.md.

## Limits
- Advancement follows the system's `advancement` block (docs/ADVANCEMENT.md). Skills also improve by use (docs/PROGRESSION.md).
- Opposed checks need both characters in one system.
- Generated persona text comes from tables, not a model. A creative-services pass can rewrite it, but agent-written prose stays unverified.
