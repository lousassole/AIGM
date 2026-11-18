# Character advancement

Characters grow through play. Each sheet system sets its own rules in an `advancement` block; the game keeps each character's progress on its sheet component.

## Rules per system
| Key | Meaning |
| --- | --- |
| `model` | `levels`: experience crosses thresholds and each level grants points. `spend`: experience is the currency. |
| `xp_per_level` | Levels model: thresholds, starting at 0 (level 1). |
| `per_level` | Levels model: `skill_points` and `attribute_points` per level, plus `attribute_points_at` {level: points}. |
| `costs` | `attribute` and `skill` formulas over `new` (the rating after the raise) and `old`. Empty: that kind cannot be raised. Levels model: the price is in points; spend model: in experience. |
| `awards` | Experience for `quest` (one ordinary quest), `foe` (one defeated foe), `check` (one successful check). 0 turns a source off. |
| `skill_choice` | `any`, or `archetype`: new skills only from the archetype; skills above 0 may always rise. |
| `approval` | `auto`, or `gm`: an agent's raise waits for the GM. The player's raises never wait. |

The bundled systems:
- **Heroic fantasy:** levels 1 to 10 (300, 900, 2700, 6500, ... experience). One skill point per level; two attribute points at levels 4 and 8. A quest is worth 300, a foe 50.
- **Gothic nocturne:** spend. An attribute's new rating costs 5 per dot, a skill's 3 per dot. A quest is worth 3, a foe 1.
- **Neon street:** spend. Skills cost 20 per new rank; attributes never rise. A quest is worth 60, a foe 10, a successful check 2.

Ratings never pass the attribute's `max` or the system's `max_skill_rank`.

## Progress
A sheet's progress is `{xp, spent, level, points: {attribute, skill}}`. Raising a level or a rating recomputes the system's `derived` and `components` formulas. The difference from the sheet as it spawned goes to the effects component as the permanent effect `advancement`, so a level-3 fighter has more health and a stronger fighter hits harder. A sheet without an effects component still tracks progress, but its components do not change.

Experience comes from:
- **Checks:** a successful check earns the `check` award.
- **Defeats:** the blow that defeats a foe earns the attacker the `foe` award (event `defeated`).
- **Quests:** a finished quest earns the player the `quest` award, times the template's `reward.experience` (default 1).
- **The GM:** `sheet_award` (gm or director role) gives any amount.

Events: `experience_gained`, `level_up`, `advanced`, `advance_requested`, `advance_rejected`.

## Who spends
- **The player:** the character sheet screen (key **P**, action `open_sheet`). It lists every attribute and skill with the price of its next raise. Select one and press Raise. The demo player's starting sheet is `content/characters/player.json`.
- **Agents:** the `advance` action `{kind: attribute | skill, id}`. The agent's state carries `sheet.level`, `sheet.skills`, and `sheet.progress` (points, next level, waiting raises). Its brief says how much experience it has and what it may spend.
- **The GM:** approves or rejects waiting raises with `sheet_advance_decide`, and adjusts any rating with the existing sheet overrides.

## Living sheets
Godot owns progress. The agent runtime mirrors it into the agent's `body.json` (skills, level, advancement), and the effective sheet uses those values. The GM's overrides still win.

## Keeping Godot and Python in step
`mcp_server/advancement.py` and `GMAdvancement` implement the same rules. `godot_project/tests/fixtures/advancement_vectors.json` holds shared cases that both suites check. After changing the rules or a system, regenerate it:

```
python -c "import sys, json; sys.path.insert(0, 'mcp_server'); import advancement as a; open('godot_project/tests/fixtures/advancement_vectors.json', 'w').write(json.dumps(a.vectors('godot_project'), indent=1) + '\n')"
```

Godot evaluates formulas with `Expression`, so game formulas may use `+ - * /`, parentheses, `floor`, `ceil`, `min`, `max`, `abs`, and `clamp`. Validation refuses `//`, `**`, and `round` in `derived`, `components`, and costs.

## Limits
- Levels never go down, and experience is never taken away.
- Pending raises are capped at 8 per character.
- NPCs without a sheet (plain encounter blueprints) earn nothing.
