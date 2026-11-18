# Lore generator

Simulate first, narrate second. A seeded simulation produces the facts. Text only restates them.

## Pipeline
1. `lore_generate(seed, years, civ_count, violence, hardship, mythic, races, world_id)` runs the simulation, validates it, and saves `content/lore/worlds/<world_id>/history.json`.
2. `lore_advance(years)` continues a saved world. Each year draws from its own random stream, so a seed always yields the same world and a 100-year run extended by 60 years equals a 160-year run.
3. Consumers read the saved history. None of them invents facts.

## What the simulation records
Civilizations (race, government, values, stability, relations), settlements (type, owner history, ruin cause), figures (lineage, spouse, traits, deeds, legend, death cause), wars (casus, battles, outcome), beasts, and events. Events carry a type, importance from 1 to 4, and references to civs, figures, sites, and wars. Ids are `civ_01`, `site_001`, `fig_0001`, `ev_00001`, `war_01`.

Tuning lives in `content/lore/tables.json` (races, name syllables, affinities, titles, traits, epithets, casus belli, deeds, disasters, beasts). The simulation hashes the tables into the history.

## Consumers
| Need | Tool |
| --- | --- |
| Query facts | `lore_query`, `lore_summary` |
| Quests (ruins, feuds, lost heirs, unpunished murders, living beasts) | `lore_quest_hooks` |
| Procedural placement (coordinates 0-1000) | `lore_sites` |
| Agent memory (witnessed or heard, within the figure's lifetime, policy-aware) | `lore_seed_agent_memory` |
| Director context | `lore_director_brief` (writes `content/lore/director_brief.json`) |
| In-game books | `lore_write_books(year_written)`, then the `library` screen |
| Game Genesis interview | `lore_params_from_genesis(answer)` returns parameters and reasons |

## Narration
Template text works with no model. For richer prose, call `lore_narration_request`, rewrite each event from its facts, and submit with `lore_narration_set`. The grounding check rejects capitalized words that name no known entity, any entity that the event's facts do not involve, numbers absent from the facts, and any year other than the event's year. Stored prose replaces the template in books and queries.

## Books
Chronicles (per civilization), war histories, biographies of legendary figures, and a gazetteer. A book written in year N mentions nothing later. Printed books are permanent: book ids end in `_y<year written>`, an existing book file is never rewritten, and printing in a later year adds new books. Pages are JSON at `worlds/<id>/books/<book>.json`. `GMLore` loads the index, and `book_reader` plus `library` screens display it through `GMUI`.

## Limits
- The grounding check holds a rewrite to the event's own entities, numbers, and year. For battles, peace, conquest, beasts, and murders, it also rejects a rewrite that gives the result to the wrong side. That check reads verbs and word order, so unusual phrasing can slip past it or trip it.
- The simulation is coarse: no geography, trade, religion, or technology beyond discovery events.
- Agent memory seeding follows the agent memory policy. Mode `none` stores nothing and reports why.
- The Director reads the brief file during reasoning (`docs/DIRECTOR_BRAIN.md`) and can seed its memory with `director_memory_seed_from_lore`.
- `lore_params_from_genesis` matches keywords, not meaning.
