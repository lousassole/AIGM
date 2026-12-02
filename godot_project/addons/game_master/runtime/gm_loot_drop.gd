extends Node3D
class_name GMLootDrop

## Visual representation of a loot item dropped into the world.
## This node handles the "pop" animation and physics of a dropped item.

@export var item_id: String = ""
@export var item_name: String = ""

func _ready():
    # Set the visual mesh based on the item_id
    # In a full implementation, this would query the ItemDatabase for the correct model
    _setup_visuals()
    
    # "Pop" animation: jump up and fall down
    var tween = create_tween()
    tween.tween_property(self, "position", position + Vector3(0, 0.5, 0), 0.2).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
    tween.tween_property(self, "position", position, 0.2).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)

func _setup_visuals():
    # Placeholder: create a small colored cube based on the item
    var mesh_instance = MeshInstance3D.new()
    var box = BoxMesh.new()
    box.size = Vector3(0.1, 0.1, 0.1)
    mesh_instance.mesh = box
    add_child(mesh_instance)
    
    # Color the item based on some internal logic or the material it came from
    # (In a real system, this would map the item_id to a color)
    mesh_instance.set_surface_override_material(0, StandardMaterial3D.new())

func collect():
    # Logic to add the item back to the player's inventory
    # This is called by the InteractionHandler when the player 'picks up' the item
    print("Collected item: ", item_name)
    queue_free()
