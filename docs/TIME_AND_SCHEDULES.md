# Game time and resident schedules

## The clock
`GMClock` keeps game time. Time runs while the game runs: `minutes_per_second` game minutes pass per real second. The default is 1, so a game day lasts 24 real minutes. Time stops while the tree is paused or `running` is false.

- `day()`, `hour()`, `minute_of_day()`, `phase()` (night, morning, afternoon, evening), and `text()` ("Day 3, 14:20").
- Every game hour publishes `clock.hour` with `day`, `hour`, and `phase`. A new day also publishes `clock.day`.
- `set_time(day, hour, minute)` jumps without announcing the skipped hours.
- Checkpoints (provider `clock`) and slot saves keep the time and the rate.
- The GM changes time with `clock_set`: `set`, `rate`, `pause`, or `run`.
- Agents see `time` (`day`, `clock`, `phase`) in their state.

## Routines
`content/schedules/routines.json` gives each resident role a routine. A routine is a list of time blocks, each with `from`, `to`, `at` (a place), and `doing` (a short phrase). Blocks may wrap past midnight. Validation requires every minute of the day to be covered. A role without its own routine follows `resident`.

Places:

| Place | Where |
| --- | --- |
| `home` | The resident's home: its house, or a house of the town for workers. Street guards live in the watch house. |
| `work` | The building the resident works in; the street for those without one. |
| `street` | A stretch of the road cross. |
| `square` | The middle of the town. |
| `patrol` | Four points around the cross, walked in turn. |
| `tavern`, `watch_house`, `shop` | A building of that kind in the town, or the street if the town lacks one. |

The bundled routines cover townsfolk, shopkeepers, innkeepers, patrons, guards, raiders, courtiers, and fixers. The `raider` routine sleeps at `home`, patrols at dawn and in the evening, and rests at `home` between; outside a town, `home` is where the entity spawned and `patrol` is its blueprint's patrol.

## Who has a schedule
Any entity an agent can control can follow a schedule. `GMSchedules.schedule_of(entity)` takes the first of:
1. **An assignment.** The GM or Director uses `schedule_assign`; casting takes a `schedule` argument, and defaults to the character template's `schedule`; a game script calls `GMSchedules.set_schedule(id, spec)`. Assignments are saved by checkpoints (provider `schedules`) and slot saves. An assignment on a settlement resident keeps the slot's `home` and `work` unless its `places` name others.
2. **A settlement resident slot.** The routine is the resident's role; `home` and `work` are its buildings.
3. **The blueprint's `metadata.schedule`.** Every entity spawned from that blueprint follows it. The bundled `guard_patrol` blueprint follows `raider`, so a raider possessed as an avatar or played by an agent keeps a day.

Character templates may carry `schedule` (`{routine, places?, blocks?}`), validated with the template. The bundled templates: `fantasy_raider` raider, `fantasy_town_guard` guard, `fantasy_townsfolk` resident, `nocturne_courtier` courtier, `street_fixer` fixer.

Autosaves keep writing while the clock runs: time changes the state, so timer checkpoints are not skipped as duplicates (docs/CHECKPOINTS.md).

A schedule spec is `{routine, blocks?, places?}`:
- `routine`: a routine id. It is also the entity's role for events, so a schedule assigned the `guard` routine joins the guards' muster.
- `blocks`: the entity's own time blocks instead of the routine's. They must cover the day, and may name the entity's own places.
- `places`: `{name: value}`. A value is a point `[x, y]`, an area `[x, y, w, h]`, up to 8 points `[[x, y], ...]` walked in turn, or a building id.

## Places
A block's place resolves in order:
1. The schedule's `places`.
2. The town, when the entity stands in a settlement region (the keywords in the table above).
3. Its home: where it stood when first scheduled. `patrol` becomes four points around home.

## How entities follow them
`GMSchedules` checks every 5 game minutes and when an entity spawns.
- An entity with component AI gets its state machine's patrol pointed at the place (`set_patrol`).
- An entity without component AI but with movement gets scheduled moves through `GMAgents`, only while nothing else drives it. Any agent action or GM control replaces the scheduled move at once.

An NPC without an agent therefore lives its day with no model involved.

## Agents change their day as needed
A routine is a suggestion. An agent changes its NPC's day by acting: a move, a routine, or a macro overrides component AI as usual. While it does, the schedule waits. `schedule {op: follow}` hands the NPC back to its routine.

The agent's state carries `schedule`: `now` and `next` (each `{doing, at, from, until, mandatory}`), `mandatory_today`, and `following` (whether nothing else drives the NPC). At each new block the agent observes `schedule.changed`, with a note saying whether the block is a suggestion or mandatory.

## Mandatory events
`events` in the same file: `{id, name, every_days, day_offset, from, to, at, roles, mandatory}`. An event replaces the routine for its roles (all roles when `roles` is empty) on days where `(day - day_offset)` divides by `every_days`.

- A mandatory event is not advice. The NPC heads there on its own, and an agent should make a best effort to attend.
- An agent that cannot attend gives an excuse: `schedule {op: excuse, reason}`.
- When the event ends, `schedule.attendance` records each NPC as `attended` (it came within 72 px of the place), `excused`, or `missed`. The GM and Director see the event.
- The bundled events: the guards' morning muster (daily, mandatory), market day (every 7 days; mandatory for shopkeepers, optional for others), and a town meeting (every 10 days, mandatory for everyone).

## MCP tools
`schedule_routines_get`, `schedule_routines_save` (gm or coding role), `schedule_assign` (gm or director role; any entity), `clock_set` (gm role). `npc_cast` and `npc_cast_from_pool` take a `schedule` too.

## Limits
- An entity without movement cannot follow a schedule; it can still hold one, and it shows in its agent's state.
- Attendance is judged only while the NPC's region is loaded, and records are not saved.
- Residents walk with component AI, so the trip home takes real time; nobody teleports.
