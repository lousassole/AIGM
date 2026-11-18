# Magic

Spells draw on the effects library (docs/RULES_MODULES.md), as items do. A `magic` rules module sets how casting works: what it costs, how likely it succeeds, how spells reach their targets, and how characters make new spells. Every number is a formula or a value the GM sets. The model follows classic open-world RPG spellmaking; delivery, areas, saving throws, concentration, and material components follow tabletop RPG magic.

## The module
`content/rules/magic/<module_id>.json`, named by a sheet system's `modules.magic`:

```json
{"module_id": "fantasy_magic", "kind": "magic", "format": 1, "name": "Fantasy magic", "effects": "fantasy_effects",
 "resource": {"enabled": true, "id": "mana", "name": "Mana", "max": "INT*2 + WIS + level*2", "regen": "WIS/20", "start": "max"},
 "schools": [{"id": "destruction", "name": "Destruction", "skill": "destruction", "color": "#e8643c"}],
 "params": {"magnitude": {"name": "Magnitude", "min": 0, "max": 100, "role": "value"},
            "duration": {"name": "Duration", "min": 0, "max": 600, "unit": "s", "role": "duration"},
            "area": {"name": "Area", "min": 0, "max": 400, "unit": "px", "role": "area"}},
 "deliveries": {"self": {"name": "Self", "cost": "1"}, "touch": {"name": "Touch", "cost": "1", "reach": 56},
                "target": {"name": "Target", "cost": "1.5", "range": 640, "speed": 420}},
 "shapes": {"sphere": {"name": "Sphere"}, "cone": {"name": "Cone", "angle": 60}, "line": {"name": "Line", "width": 24}},
 "cost": {"effect": "base_cost * (1 + magnitude/4) * (1 + duration/30) * (1 + area/60)", "spell": "effects * delivery"},
 "casting": {"chance": "clamp(30 + skill*10 + INT - cost, 0, 100)", "fail_cost": "cost/2", "cooldown": "1", "min_duration": 1,
             "concentration": {"enabled": true, "attribute": "CON", "skill": "", "dc": "max(10, damage/2)"}},
 "spellmaking": {"enabled": true, "known_effects": true, "max_effects": 4, "price": "cost*5", "pay_with": ""},
 "spells": [ ... ]}
```

| Part | Holds |
| --- | --- |
| `effects` | The effects library spells draw on. |
| `resource` | What casting spends. Any id and name: `mana` and "Mana" in the fantasy module, anything else elsewhere. `max` and `regen` (per second) are formulas of the caster. `start`: `max` or `zero`. With `enabled` false, spells cost nothing. The current value is a tracker on the sheet. |
| `schools` | Groups of effects. Each names the skill that casts it (any skill of the system, or none). |
| `params` | The numbers a spell effect carries. The GM names them and may add any number of them. `role` ties a parameter to the engine: `value` (how much), `duration` (seconds), `area` (radius or length, px). A parameter without a role means only what formulas and the GM make of it. |
| `deliveries` | `self`, `touch` (within `reach`), and `target` (a bolt with `range` and `speed`). Each has a `cost` multiplier formula. |
| `shapes` | How an area spreads: `sphere` around the impact, `cone` (with `angle`) or `line` (with `width`) from the caster toward the aim. |
| `cost` | `effect`: the cost of one effect; `spell`: the spell's cost from `effects` (their sum), `delivery`, `count`, and `level`. |
| `casting` | `chance` (percent), `fail_cost` (what a failed cast still spends), `cooldown` (seconds), `min_duration` (seconds a lasting effect with duration 0 holds), and `concentration`. |
| `spellmaking` | Whether characters make spells, whether only from effects they know, how many effects, the `price` formula, and `pay_with`: a tracker id the price comes from, or empty for free. |
| `spells` | Spells the GM wrote. |

### Names in formulas
| Formula | Names |
| --- | --- |
| `resource.max`, `resource.regen` | the caster's attributes, skills, `level` |
| `cost.effect` | `base_cost` (the effect's), each parameter (a range counts as its middle; `<param>_min` and `<param>_max` are its ends), `level` |
| `cost.spell` | `effects`, `delivery`, `count`, `level` |
| delivery `cost` | `level`, `count` |
| `casting.chance`, `casting.fail_cost`, `casting.cooldown` | the caster's attributes, skills, `level`, `skill` (the school's skill), `cost`, the resource (`mana`) and its maximum (`mana_max`) |
| a save's `dc` | the caster's names, `cost`, and the effect's parameters |
| `concentration.dc` | `damage` |
| `spellmaking.price` | the caster's names and `cost` |

Formulas follow the advancement rules: no `//`, `**`, or `round`. A name a formula uses but the caster lacks counts as 0.

## Spells
```json
{"id": "firebolt", "name": "Firebolt", "school": "destruction", "delivery": "target", "shape": "sphere", "level": 1,
 "tags": ["verbal", "somatic"], "concentration": false, "requires": [{"item": "ember_salt", "consume": true}],
 "effects": [{"effect": "fire_damage", "params": {"magnitude": [8, 14], "area": 40},
              "save": {"attribute": "DEX", "dc": "8 + floor((INT-10)/2) + level", "on_save": "half"}}],
 "description": "A mote of fire that bursts on impact."}
```

| Field | Means |
| --- | --- |
| `school` | Sets the casting skill. Without one, the school of the costliest effect. |
| `delivery`, `shape` | One of the module's. |
| `level` | A number for formulas: tabletop spell levels, tiers, anything. |
| `tags` | Free words (components, keywords). The engine keeps them; the GM and the Director read them. |
| `requires` | Material components: items the caster must carry, each consumed or not. |
| `concentration` | The caster holds one concentration spell at a time; a new one ends the old. Taking damage calls a check (`casting.concentration`); a failure ends it. |
| `effects` | Each names an effect of the library and its parameters: a number, or `[low, high]` rolled at each cast. |
| `save` | The target's check (`attribute`, `skill`) against the caster's `dc`. `on_save`: `half` (half the value) or `negate`. Targets without a sheet do not save. |

Any other field stays with the spell and goes out with its events, so the GM and the Director can give it meaning.

### What effects do
| Effect `apply` | On a spell |
| --- | --- |
| `damage` | Deals the value at once, or the value each second for the duration. |
| `heal` | Restores the value at once, or each second for the duration. |
| `tick` | The value each second for the duration (`sign: -1` harms). |
| `modifier` | Changes its target by the value for the duration. |
| `change` | Adds the value at once to `target`: `<component>.<field>` or `tracker.<id>` (`sign: -1` takes it away). |
| `event` | Nothing built in. The game publishes `magic.effect` with everything about it, for the GM, the Director, or a game script to act on. |
| `special` | Not castable; items use these. |

## Casting
1. The caster knows the spell, is not cooling down, and carries what it `requires`.
2. The resource covers the cost.
3. The chance roll (0 to 100 against `casting.chance`). A failure spends `fail_cost` and publishes `spell_failed`.
4. The cost is spent, consumed components go, and the spell travels: at once for `self`, `touch`, `cone`, and `line`; as a bolt for `target`.
5. Each target in reach of the spell (the touched, the struck, or everyone in the area) saves if it can, then takes each effect. `spell_cast` and `spell_hit` go out; `magic.effect` for `event` effects.

## Spellmaking
At a spellmaker, a character combines effects into a new spell: from the effects of spells it knows when `known_effects` is on, up to `max_effects`, within each parameter's limits. It pays the `price`, and the spell joins its own spellbook. A spellmaker is any entity whose blueprint context lists `"services": ["spellmaking"]`: an NPC who sells the service, or an altar. The GM writes spells into the module directly (`spell_save`) and grants them (`spell_grant`).

## Characters
The sheet keeps `spells` (ids it knows), `spellbook` (spells it made), and the resource tracker. Archetypes may list starting `spells`; so may `content/characters/player.json`.

## Playing
| Default key | Does |
| --- | --- |
| B | The spellbook: known spells with cost and chance; Ready picks the spell to cast. |
| Q, right mouse | Cast the ready spell toward the mouse (the nearest foe in front, with a pad). |
| E near a spellmaker | The spellmaker screen. |

Agents: actions `cast` (`spell`, and `target` or `x`, `y`) and `make_spell` (`name`, `effects`, `delivery`, `shape`, `school`); their state shows the resource, spells with cost and chance, and spellmakers in reach.

## Tools
| Tool | Does |
| --- | --- |
| `spell_validate` | Checks a spell against a module. |
| `spell_save` | Writes a spell into a module (gm or coding role). |
| `spell_preview` | Cost, and for a living character, chance and whether it can pay. |
| `spell_grant` | Teaches a live character a spell, or takes it away (GM). |

`magic.py` and `GMMagic` compute costs and chances alike; `tests/fixtures/magic_vectors.json` keeps them in step.

## Limits
- A save is a check against a number; tabletop advantage and disadvantage are not modeled.
- Summoning, teleporting, and shaping terrain have no built-in effect. Use `event` effects and let the GM or a script act.
- No spell slots: the resource is one pool. A GM can approximate slots with `level` in the cost formula.
