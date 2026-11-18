extends Node2D
## The title screen (docs/MENUS.md): a backdrop, and GMMenu's main_menu screen on top.

func _ready() -> void:
    var back := ColorRect.new()
    back.color = Color(0.09, 0.1, 0.12)
    back.size = Vector2(4096, 4096)
    back.position = Vector2(-2048, -2048)
    add_child(back)
    var camera := Camera2D.new()
    add_child(camera)
    get_tree().paused = false
    GMUI.open_screen("main_menu")

func _exit_tree() -> void:
    GMUI.close_screen("main_menu")
