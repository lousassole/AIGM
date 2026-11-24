extends RefCounted
class_name GMCombatUtils

## Static utility layer for combat calculations and spawning logic.

# ------------------------------------------------------------------ Damage Calculation

## Calculates final damage based on raw damage and target mitigation.
## Follows the project rule: armor reduces damage, then the rest wounds.
static func calculate_damage(raw_damage: float, mitigation: float) -> float:
	return maxf(0.0, raw_damage - mitigation)

## Calculates damage for a critical hit.
## Typically doubles the dice, but allows for rule-based overrides.
static func calculate_critical_damage(raw_damage: float, multiplier: float := 2.0) -> float:
	return raw_damage * multiplier

# ------------------------------------------------------------------ Spawn Logic

## Calculates a random spawn position on a circle around a center point.
## Used by spawners to place entities at the edge of a sector.
static func get_random_circle_position(center: Vector2, radius: float) -> Vector2:
	var angle = randf() * TAU
	return center + Vector2(cos(angle), sin(angle)) * radius

## Finds the nearest spawn point from a list of candidates relative to a target.
static func get_nearest_spawn_point(target_pos: Vector2, candidates: Array[Vector2]) -> Vector2:
	if candidates.is_empty():
		return Vector2.ZERO
	
	var nearest := candidates[0]
	var min_dist := target_pos.distance_to(nearest)
	
	for i in 1..candidates.size():
		var dist := target_pos.distance_to(candidates[i])
		if dist < min_dist:
			min_dist = dist
			nearest = candidates[i]
			
	return nearest
