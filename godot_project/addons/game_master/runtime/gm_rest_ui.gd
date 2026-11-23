extends Node
## The rest screen (Z, docs/PROGRESSION.md): the player's health and magic resource, how long a full recovery
## takes, and buttons that rest 1, 4, or 8 hours, or until recovered. The rules live in GMRest.

var message := ""

func _ready() -> void:
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("rest.status", func() -> Variant: return status_text())
    ui.register_getter("rest.message", func() -> Variant: return message)
    ui.register_action("rest_hour", func(_args: Dictionary, _sel: String) -> bool: return rest(1))
    ui.register_action("rest_short", func(_args: Dictionary, _sel: String) -> bool: return rest(4))
    ui.register_action("rest_long", func(_args: Dictionary, _sel: String) -> bool: return rest(int(GMRest.module_for(player()).get("long_rest", {}).get("hours", 8))))
    ui.register_action("rest_full", func(_args: Dictionary, _sel: String) -> bool: return rest(GMRest.hours_to_recover(player())))

func player() -> Node2D:
    var agents := get_node_or_null("/root/GMAgents")
    return agents.player as Node2D if agents != null and agents.player is Node2D else null

func status_text() -> String:
    var who := player()
    if who == null or GMRest.module_for(who).is_empty():
        return "Resting is off."
    var health := GMItemDatabase._comp(who, "health") as GMHealthComponent
    var lines: Array = []
    if health != null:
        lines.append("Health %s / %s" % [GMMagic._num(health.current_health), GMMagic._num(health.max_health)])
    var res := GMMagic.resource(who)
    if not res.is_empty():
        lines.append("%s %s / %s" % [str(res.name), GMMagic._num(float(res.current)), GMMagic._num(float(res.max))])
    lines.append("%s   Full recovery: %d hours" % [GMClock.text(), GMRest.hours_to_recover(who)])
    return "\n".join(lines)

func rest(hours: int) -> bool:
    var who := player()
    if who == null:
        return false
    var result := GMRest.rest(who, hours)
    message = str(result.detail)
    return bool(result.ok)
