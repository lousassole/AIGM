@tool
extends GameEntityResource
class_name GMEnemyDefinition

## The enemy's base combat stats.
@export var stats: Dictionary = {
	"hp": 10,
	"attack": 1,
	"defense": 0,
	"speed": 1,
}

## Loot tables associated with this enemy.
@export var loot_tables: Array[String] = []

## AI behavior profiles for this enemy.
@export var behavior_profiles: Array[String] = []

## Faction ID this enemy belongs to by default.
@export var default_faction_id: String = ""
