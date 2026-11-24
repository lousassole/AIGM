extends "gm_runtime_component.gd"
class_name GMCombatComponent

signal attack_performed(target: Node, damage: float)

var attack_power := 0.0
var attack_range := 0.0
var attack_cooldown := 0.0
var faction := "neutral"
var targeting := "hostile"
var _cooldown_remaining := 0.0

func initialize(owner_entity: Node, values: Dictionary) -> void:
    super.initialize(owner_entity, values)
    attack_power = maxf(0.0, float(setting("attack_power")))
    attack_range = maxf(0.0, float(setting("attack_range")))
    attack_cooldown = maxf(0.0, float(setting("attack_cooldown")))
    faction = str(config.get("faction", "neutral"))
    targeting = str(config.get("targeting", "hostile"))
    set_process(true)

func _process(delta: float) -> void:
    _cooldown_remaining = maxf(0.0, _cooldown_remaining - delta)

func attack(target: Node) -> void:
	var runtime = get_parent()
	if runtime is GMEntityRuntime and runtime.current_mode == GMEntityRuntime.ControlMode.CONTROLLED:
		return
    if not initialized or not is_instance_valid(target) or _cooldown_remaining > 0.0:
        return false
    if entity is Node3D and target is Node3D and (entity as Node3D).global_position.distance_to((target as Node3D).global_position) > attack_range:
        return false
    if entity is Node2D and target is Node2D and (entity as Node2D).global_position.distance_to((target as Node2D).global_position) > attack_range:
        return false
    var runtime := target.get_node_or_null("RuntimeComponents") as GMEntityRuntime
    if runtime == null:
        for child in target.get_children():
            if child is GMEntityRuntime:
                runtime = child
                break
    if runtime == null:
        return false
    var own_runtime := _get_runtime(entity)
    var own_faction := own_runtime.get_component_by_type("faction") as GMFactionComponent if own_runtime != null else null
    if own_faction != null and targeting != "any":
        var relation := own_faction.relation_to(target)
        if relation != targeting:
            return false
    var target_health := runtime.get_component_by_type("health") as GMHealthComponent
    var was_alive := target_health != null and target_health.current_health > target_health.death_threshold
    var damage := attack_power
    var rules := GMCombatRules.rules_between(entity, target)
    if not rules.is_empty():
        # d20 rules (docs/COMBAT.md): an attack roll against armor class decides the hit, dice the damage.
        if not GMCombatRules.can_act(entity):
            return false
        var blow := GMCombatRules.attack(entity, target, rules, GMItemDatabase.rng)
        _cooldown_remaining = attack_cooldown
        emit_event(&"attack_roll", {"target": str(target.get_meta("gm_save_id", target.name)), "hit": blow.hit, "crit": blow.crit,
            "natural": blow.natural, "total": blow.total, "armor_class": blow.armor_class, "edge": blow.edge, "text": blow.text})
        var asheet := GMItemDatabase._comp(entity, "sheet") as GMSheetComponent
        if asheet != null:
            GMProgression.used(asheet, "attack", GMProgression.attack_skill(asheet, GMCombatRules.style_of(rules, GMCombatRules.weapon_of(entity))),
                {"hit": 1.0 if bool(blow.hit) else 0.0, "crit": 1.0 if bool(blow.crit) else 0.0})
        if not bool(blow.hit):
            return true
        damage = float(blow.damage)
    var hurtbox := runtime.get_component_by_type("hurtbox") as GMHurtboxComponent
    if hurtbox != null:
        # Use utility for damage calculation
        var mitigation := 0.0 # Mitigation logic would go here if extracted from GMItemDatabase.absorb
        var final_damage := GMCombatUtils.calculate_damage(damage, mitigation)
        if hurtbox.receive_damage(final_damage, entity, &"physical") <= 0.0:
            return false
    else:
        var health := runtime.get_component_by_type("health") as GMHealthComponent
        if health == null or health.apply_damage(damage, &"physical") <= 0.0:
            return false
    _cooldown_remaining = attack_cooldown
    GMItemDatabase.on_attack(entity, target)  # on-hit affixes of the weapon, and wear (docs/ITEMS.md)
    attack_performed.emit(target, damage)
    emit_event(&"attack", {"target": str(target.get_path()), "damage": damage})
    if was_alive and target_health.current_health <= target_health.death_threshold:
        # This blow defeated it: the attacker's sheet earns the system's foe award.
        var target_id := str(target.get_meta("gm_save_id", target.name))
        emit_event(&"defeated", {"target_id": target_id})
        var sheet := own_runtime.get_component_by_type("sheet") if own_runtime != null else null
        if sheet != null:
            sheet.award("foe", 1.0, "defeated %s" % target_id)
    return true

func _get_runtime(node: Node) -> GMEntityRuntime:
    for child in node.get_children():
        if child is GMEntityRuntime:
            return child
    return null
