@tool
extends GameEntityResource
class_name GMAbilityDefinition

## The cost to use this ability (e.g., mana, stamina, action points).
@export var cost: Dictionary = {}

## Cooldown in seconds or turns.
@export var cooldown: float = 0.0

## Range of the ability.
@export var range: float = 0.0

## The effect this ability produces. 
## This usually maps to a GM effect ID or a set of parameters for the effect system.
@export var effect_data: Dictionary = {}

## Whether this ability requires a target.
@export var requires_target: bool = true

## Tags for categorization and trait interaction (e.g., "magic", "melee", "aoe").
@export var tags: Array[String] = []
