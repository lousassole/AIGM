# Survival needs

A `needs` rules module, named in a sheet system's `modules.needs`, gives characters hunger, thirst, and fatigue. Each need rises with game time and falls with food, drink, and rest. `heroic_fantasy` uses `survival_needs`. The GM edits it with `rules_module_save`; `enabled` switches it off.

## The module
```json
{"id": "hunger", "name": "Hunger", "max": 100, "start": 10, "rate": "3 + working*2", "rest_rate": "1.5",
 "levels": [{"at": 35, "name": "Peckish"},
            {"at": 60, "name": "Hungry", "modifiers": {"attr.STR": {"add": -1}}},
            {"at": 85, "name": "Starving", "modifiers": {"attr.STR": {"add": -2}, "attr.CON": {"add": -2}}, "damage": "2"}]}
```
| Part | Means |
| --- | --- |
| `applies_to` | `player` (default) or `all`: whether NPCs with the system have needs too. |
| `rate`, `rest_rate` | Change per game hour awake and resting (negative falls). Names: attributes, skills, `level`, `tool_<function>`, `working` (1 during a timed action), `near_fire`. |
| `start`, `max` | The first value and the ceiling. |
| `levels` | Each `at` a need passes. The highest reached sets an effect `need:<id>` with its `modifiers` and `condition` (a combat condition: `exhausted` gives disadvantage and slows), and `damage` per game hour. |

The bundled needs:
- **Hunger:** Peckish, then Hungry (STR -1), then Starving (STR and CON -2, 2 damage an hour).
- **Thirst:** Thirsty, then Parched (DEX and WIS -1), then Dehydrated (DEX and WIS -2, 3 damage an hour). Thirst rises fastest.
- **Fatigue:** Tired, then Exhausted (the condition), then Collapsing (1 damage an hour). Rest lowers fatigue 12 an hour, 18 with a bedroll, and more by a fire.

**Timing.** Needs follow the game clock (`needs.tick_seconds`), so time skipped by resting or by the GM counts. Resting uses `rest_rate` for each hour it passes. Each level change publishes `need_changed` {need, level, value}.

## Food
Items with a `food` block feed. Numbers lower the named needs (negative raises them):

| Part | Means |
| --- | --- |
| `hunger`, `thirst`, `fatigue`... | Need ids and amounts. |
| `spoils_hours` | Game hours until it spoils. Food is stamped when it enters an inventory; fresh and older food stack apart. |
| `sick` | {condition, chance, hours}: the risk every time (raw meat, dirty water). |
| `rotten` | The same risk once spoiled, replacing `sick`. |

**Foods:**
- **Meat and fish:** raw meat and fish (from butchering and fishing), cooked meat and fish, and jerky that keeps for 30 days.
- **Berries:** from berry bushes. They are also an alchemy ingredient, so eating them teaches their first effect.
- **Drinks:** dirty water (from rivers and coasts with a waterskin), boiled clean water, and herbal tea, which also eases fatigue.

**Actions** in `survival_actions`:
- pick berries, fill a waterskin, and fish (a check; the rod wears);
- by a fire: cook meat and fish, smoke jerky, boil water, and brew tea.

Raw meat, raw fish, and dirty water each have two uses, as the dead-end rule requires.

## Playing
- **HUD:** shows each need with its level ("Hunger 42 (Peckish)").
- **Eating:** use food from the inventory.
- **Resting:** Z rests; resting lowers fatigue.
- **Starting kit:** the player starts with `kit` from `content/characters/player.json`: a waterskin, two clean waters, three jerky, a tinderbox, and a skinning knife.

**Agents.** An agent with needs sees `needs` in its state (value, max, level), eats and drinks with `use_item`, and sleeps with `rest`.

## Limits
- Needs do not yet drive NPC behavior: with `applies_to: all`, an agent must choose to eat.
- There is no temperature, illness beyond conditions, or weight change.
- Shelter does not change needs; building is in docs/BUILDING.md.
