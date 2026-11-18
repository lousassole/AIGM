extends Node
class_name GMClockManager
## Game time (autoload GMClock). Time runs while the game runs: `minutes_per_second` game minutes pass
## per real second (default 1, so a game day lasts 24 real minutes). Time stops while the tree is paused
## or `running` is false. The GM sets the time or the rate through the agent bridge (gm_clock).
##
## Every game hour publishes `clock.hour` {day, hour, phase}; a new day also publishes `clock.day`.
## Phases: night (22:00-05:00), morning (05:00-12:00), afternoon (12:00-17:00), evening (17:00-22:00).
## The clock is saved by checkpoints (provider "clock") and slot saves.

signal hour_changed(day: int, hour: int)
signal day_changed(day: int)

const MINUTES_PER_DAY := 1440

## Game minutes since 00:00 of day 1.
var minutes := 0.0             # set from clock.start_hour at start
var minutes_per_second := 0.0  # set from clock.default_rate at start
var running := true
var _last_hour := -1

func _ready() -> void:
    process_mode = Node.PROCESS_MODE_PAUSABLE
    minutes = GMTuning.number("clock.start_hour") * 60.0
    minutes_per_second = GMTuning.number("clock.default_rate")
    _last_hour = int(minutes / 60.0)
    var checkpoints := get_node_or_null("/root/GMCheckpoints")
    if checkpoints != null:
        checkpoints.register_provider("clock", capture, restore, validate)
    var saves := get_node_or_null("/root/GMSaves")
    if saves != null:
        saves.register_extra("clock", capture, restore)
    var ui := get_node_or_null("/root/GMUI")
    if ui != null:
        ui.register_getter("clock.text", func() -> Variant: return text())

func _process(delta: float) -> void:
    if running:
        advance(delta * minutes_per_second)

## Move time forward by game minutes, announcing every hour passed.
func advance(game_minutes: float) -> void:
    if game_minutes <= 0.0:
        return
    minutes += game_minutes
    var hour_index := int(minutes / 60.0)
    while _last_hour < hour_index:
        _last_hour += 1
        _announce(_last_hour)

func _announce(hour_index: int) -> void:
    var d := hour_index / 24 + 1
    var h := hour_index % 24
    hour_changed.emit(d, h)
    var events := get_node_or_null("/root/GMEvents")
    if events != null:
        events.publish(&"clock.hour", {"day": d, "hour": h, "phase": phase_at(h)})
    if h == 0:
        day_changed.emit(d)
        if events != null:
            events.publish(&"clock.day", {"day": d})

## Set the time without announcing the hours skipped. Day counts from 1.
func set_time(day_number: int, hour_value: int, minute_value := 0) -> void:
    minutes = float((maxi(1, day_number) - 1) * MINUTES_PER_DAY + clampi(hour_value, 0, 23) * 60 + clampi(minute_value, 0, 59))
    _last_hour = int(minutes / 60.0)

func day() -> int:
    return int(minutes / MINUTES_PER_DAY) + 1

## Minutes since midnight of the current day.
func minute_of_day() -> int:
    return int(minutes) % MINUTES_PER_DAY

func hour() -> int:
    return minute_of_day() / 60

func phase() -> String:
    return phase_at(hour())

## The part of the day an hour falls in: clock.<phase>_hour set where each begins.
static func phase_at(h: int) -> String:
    var out := "night"
    var best := -1
    for name in ["morning", "afternoon", "evening", "night"]:
        var start := GMTuning.integer("clock.%s_hour" % name)
        if h >= start and start > best:
            best = start
            out = name
    return out

## "08:30" -> 510. Returns -1 for anything else.
static func parse(clock_text: String) -> int:
    var parts := clock_text.split(":")
    if parts.size() != 2 or not parts[0].is_valid_int() or not parts[1].is_valid_int():
        return -1
    var h := int(parts[0])
    var m := int(parts[1])
    if h < 0 or h > 24 or m < 0 or m > 59 or (h == 24 and m != 0):
        return -1
    return h * 60 + m

static func format(minute_value: int) -> String:
    var m := posmod(minute_value, MINUTES_PER_DAY)
    return "%02d:%02d" % [m / 60, m % 60]

## Whether minute-of-day m lies in [from, to); spans that wrap past midnight work ("22:00" to "06:00").
static func within(m: int, from: int, to: int) -> bool:
    if from == to:
        return true
    return (m >= from and m < to) if from < to else (m >= from or m < to)

func text() -> String:
    return "Day %d, %s" % [day(), format(minute_of_day())]

func capture() -> Dictionary:
    return {"minutes": snappedf(minutes, 0.01), "rate": minutes_per_second, "running": running}

func validate(data: Dictionary) -> bool:
    return (data.get("minutes") is float or data.get("minutes") is int) and float(data.minutes) >= 0.0

func restore(data: Dictionary) -> bool:
    if not validate(data):
        return false
    minutes = float(data.minutes)
    minutes_per_second = clampf(float(data.get("rate", minutes_per_second)), 0.0, GMTuning.number("clock.max_rate"))
    running = bool(data.get("running", true))
    _last_hour = int(minutes / 60.0)
    return true
