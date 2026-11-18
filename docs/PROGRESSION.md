# Learning by doing and resting

Two rules modules, each with an `enabled` switch. A sheet system names them in `modules.progression` and `modules.rest`; `heroic_fantasy` uses `learn_by_doing` and `fantasy_rest`. A system without them, or with `enabled` false, has neither: skills rise only through advancement points, and nobody rests. The GM changes either with `rules_module_save`.

## Learning by doing
```json
{"module_id": "learn_by_doing", "kind": "progression", "format": 1, "enabled": true,
 "gain": {"check": "1 + success", "attack": "0.5 + hit*0.5", "cast": "1 + cost/10"},
 "need": "10*(rank+1)*(rank+1)",
 "attack_skills": {"melee": "athletics", "finesse": "acrobatics", "ranged": "perception"},
 "raise_award": "25*(rank)"}
```

| Part | Means |
| --- | --- |
| `gain.check` | Practice from a check with a skill. Names: `success` (1 or 0), `dc`, `margin`, `rank`, `level`. |
| `gain.attack` | Practice from a blow, for the skill of the weapon's style. Names: `hit`, `crit`, `rank`, `level`. |
| `gain.cast` | Practice from a cast spell, for its school's skill. Names: `cost`, `rank`, `level`. Failed casts teach nothing. |
| `need` | Practice that raises a skill from `rank` to the next. |
| `attack_skills` | The skill each weapon style trains. |
| `raise_award` | Experience granted when a skill rises to `rank`. |

Practice gathers on the sheet (`exercise`, saved with it); leftover practice carries over. Ranks stop at the system's `max_skill_rank`. A raise publishes `skill_improved` {skill, rank, by: "use"}. Checks include the ones items, spells, and the GM call for; repairs, identification, and saves train their skills too. Advancement points still raise skills as before.

## Resting
```json
{"module_id": "fantasy_rest", "kind": "rest", "format": 1, "enabled": true, "max_hours": 24, "hostile_radius": 400,
 "per_hour": {"health.current_health": "max(1, health_max/8 + level)", "tracker.mana": "mana_max/4"},
 "interrupt": "0",
 "long_rest": {"hours": 8, "clears": ["frightened", "poisoned", "prone", "blinded"], "full": ["health.current_health", "tracker.mana"]}}
```

| Part | Means |
| --- | --- |
| `max_hours` | The longest rest. |
| `hostile_radius` | No rest begins with a hostile this close (px). |
| `per_hour` | What each hour restores: `<component>.<field>` or `tracker.<id>` (a sheet tracker or the magic resource). Health stops at its maximum; trackers stop at theirs. |
| `interrupt` | The chance, in percent each hour, that something cuts the rest short. The rest ends; `rest_ended` reports `interrupted`, for the Director or a script to supply the cause. |
| `long_rest` | A rest of at least `hours` restores the `full` targets completely and removes the `clears` conditions. |

Names in formulas: attributes, skills, trackers, `level`, `health`, `health_max`, and the magic resource with its maximum (`mana`, `mana_max`).

Each rested hour advances the game clock by one hour, so schedules, regions, and quests move on. Events: `rest_started` {hours}, `rest_ended` {hours, interrupted, cleared}.

## Playing
| Default key | Does |
| --- | --- |
| Z | The rest screen: health, the magic resource, the time, and hours to a full recovery. Rest 1, 4, or 8 hours, or until recovered. |

Agents: action `rest` (`hours`, else until recovered); their state shows `practice` (each skill's practice and need) and `rest` (hours to recover, and whether a threat is near).

## Limits
- Resting is instant: the clock jumps an hour at a time; the world does not play out in between.
- Interruptions end the rest but bring no attacker by themselves.
