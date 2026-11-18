# Combat

A `combat` rules module decides how blows land, in the manner of d20 tabletop games: an attack roll against armor class, damage dice, criticals, advantage and disadvantage, proficiency, saving throws, and conditions. A sheet system names it in `modules.combat`; `heroic_fantasy` uses `d20_combat`. A system without one keeps plain real-time combat: every blow hits for the attack power.

## Order of a blow
1. The attacker must be able to act (no `act: false` condition).
2. The attack roll: `roll.dice` (1d20), twice with advantage or disadvantage, plus the attack formula of the weapon's style, against the target's armor class. A natural `crit_at` (20) always hits and is critical; a natural `fumble_at` (1) always misses.
3. A miss ends the blow (`attack_roll` reports it either way).
4. Damage: the weapon's `damage_dice` (the `unarmed` dice without one), doubled on a critical, plus the damage formula.
5. The hit strikes a body region (docs/ITEMS.md, Hit locations): worn pieces there reduce it, and the outermost wears.
6. The target's flat armor, then health.

Armor class decides whether a blow lands; hit locations decide how much of it gets through.

## The module
```json
{"module_id": "d20_combat", "kind": "combat", "format": 1,
 "roll": {"dice": "1d20", "crit_at": 20, "fumble_at": 1},
 "modifier": "floor((x-10)/2)", "proficiency": "2 + floor((level-1)/4)",
 "attack": {"melee": "mod_STR + prof*proficient + attack_bonus", "finesse": "max(mod_STR, mod_DEX) + prof*proficient + attack_bonus",
            "ranged": "mod_DEX + prof*proficient + attack_bonus"},
 "damage": {"melee": "mod_STR + power_bonus", "finesse": "max(mod_STR, mod_DEX) + power_bonus", "ranged": "mod_DEX + power_bonus"},
 "armor_class": "10 + min(mod_DEX, dex_cap) + armor_ac",
 "unarmed": {"dice": "1", "style": "melee"}, "critical": {"dice": "double"},
 "unsheeted": {"armor_class": 10, "attack_bonus": 3},
 "saves": {"proficient": "prof"}, "untrained_armor": "disadvantage",
 "conditions": [{"id": "prone", "name": "Prone", "attack": "disadvantage", "attacked_melee": "advantage",
                 "attacked_ranged": "disadvantage", "modifiers": {"movement.speed": {"mul": 0.5}}}]}
```

| Part | Means |
| --- | --- |
| `roll` | The die, and the naturals that always hit (critically) or always miss. |
| `modifier` | An attribute's modifier from its score `x`. |
| `proficiency` | The proficiency bonus by `level`. |
| `attack`, `damage` | Formulas per weapon style: `melee`, `finesse`, `ranged`. |
| `armor_class` | The defender's armor class. |
| `unarmed` | Dice and style without a weapon. |
| `critical.dice` | `double` (roll the dice twice) or `none`. |
| `unsheeted` | Armor class and attack bonus of creatures without a sheet; their damage is their attack power, doubled on a critical. |
| `saves.proficient` | What a proficient save adds. |
| `untrained_armor` | The edge on attacks while wearing armor outside the character's proficiencies (`advantage`, `disadvantage`, or `none`). |
| `conditions` | See below. |

### Names in formulas
Attributes (`STR`), their modifiers (`mod_STR`), `level`, `prof`, `proficient` (1 with a weapon of a trained category, else 0), `attack_bonus` (the weapon's), `power_bonus` (attack power from items and effects above the combat component's own), `armor_ac` (the sum of worn pieces' `ac`), and `dex_cap` (the lowest worn `dex_cap`, else `combat.no_dex_cap`).

## Items
| Field | On | Means |
| --- | --- | --- |
| `damage_dice` | weapons | `1d8`, `2d6`. |
| `style` | weapons | `melee`, `finesse`, or `ranged`. |
| `proficiency` | weapons and armor | A category: `simple`, `martial`; `light`, `medium`, `heavy`, `shield`. Free words. |
| `ac`, `dex_cap` | armor and shields | What it adds to armor class, and the Dexterity modifier it allows. Layered pieces add up. |
| `attack_bonus` | weapons | A bonus to hit. |

Broken items add nothing.

## Proficiency
Archetypes list `proficiencies`: `{"saves": ["STR", "CON"], "weapons": ["simple", "martial"], "armor": ["light", "medium", "heavy", "shield"]}`. Characters carry theirs on the sheet. A weapon outside them adds no proficiency bonus; armor outside them gives `untrained_armor`.

## Checks and saves
Every check can roll with an edge: `{"edge": 1}` for advantage, `-1` for disadvantage. A save (`"save": true`) adds `saves.proficient` when the attribute is among the character's proficient saves. Spell saves and concentration checks are saves.

## Conditions
Effects that name a condition: `{"id": "held", "condition": "paralyzed", "duration": 12}`, from a spell, an item, or the GM (`gm_effect`). An effect without modifiers takes the condition's.

| Field | Means |
| --- | --- |
| `attack` | The edge on the creature's own attacks. |
| `attacked`, `attacked_melee`, `attacked_ranged` | The edge of attacks against it. |
| `checks` | The edge on its checks (not saves). |
| `saves` | Per attribute: `advantage`, `disadvantage`, or `fail` (fails outright). |
| `act` | `false`: no attacks or spells. |
| `crit_melee` | Every melee hit against it is critical. |
| `modifiers` | Component modifiers while it lasts, such as speed. |

Any advantage and any disadvantage cancel. Bundled: prone, frightened, poisoned, blinded, invisible, restrained, stunned, paralyzed. The effects library's `condition` effects put them on spells: Hold Person, Cause Fear, Thunderwave (knocks prone), and Invisibility.

## Seen by
- Events: `attack_roll` {target, hit, crit, natural, total, armor_class, edge, text}, then `hit_location` on a hit.
- Agents: state `combat` {armor_class, attack_bonus, damage_bonus, damage_dice, saves, conditions}.
- Tool `combat_preview(agent_id, weapon, worn)`: the numbers for a living character, with any gear tried on paper.
- `combat.py` and `GMCombatRules` compute alike; `tests/fixtures/combat_vectors.json` keeps them in step.

## Limits
- Combat stays real-time: a roll happens at each blow, with the attack cooldown between blows. There are no turns or initiative.
- Spell bolts strike without an attack roll; saves decide spells.
- Ranged weapons strike instantly within their range.
