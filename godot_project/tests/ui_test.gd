extends Node
## Headless test for the UI blueprint runtime (GMUI).
## Run: godot --headless --path godot_project res://tests/ui_test.tscn
## Exit code 0 on pass, 1 on any failure.

var failures: Array[String] = []

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _host(size: Vector2) -> Control:
    var host := Control.new()
    host.custom_minimum_size = size
    host.size = size
    add_child(host)
    return host

func _ready() -> void:
    await _run()
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    var screens: Array[String] = []
    for file in DirAccess.get_files_at("res://content/ui/compiled"):
        if file.ends_with(".json"):
            screens.append(file.get_basename())
    screens.sort()
    _check(screens.size() >= 4, "starter ships compiled screens (%d)" % screens.size())

    # Build every screen at two sizes and keep everything inside the host.
    for size in [Vector2(1280, 720), Vector2(800, 450)]:
        for id in screens:
            var host := _host(size)
            _check(GMUI.open_screen(id, host), "%s opens at %dx%d" % [id, size.x, size.y])
            await get_tree().process_frame
            await get_tree().process_frame
            var bounds := Rect2(Vector2.ZERO, size).grow(1.0)
            var inside := true
            var visible_count := 0
            for item in GMUI.dump_layout(id):
                if item.visible:
                    visible_count += 1
                    inside = inside and bounds.encloses(item.rect)
            _check(visible_count > 0, "%s shows controls" % id)
            _check(inside, "%s stays inside %dx%d" % [id, size.x, size.y])
            GMUI.close_screen(id)
            host.queue_free()

    # Bindings
    var host := _host(Vector2(1280, 720))
    GMUI.publish("player.health.current", 30)
    GMUI.publish("player.health.max", 120.0)
    GMUI.publish("quest.title", "Find the Key")
    GMUI.publish("quest.progress", "2/3")
    GMUI.open_screen("hud", host)
    var bar := GMUI.get_control("hud", "hud/stack/health/meter") as ProgressBar
    var quest := GMUI.get_control("hud", "hud/stack/quest") as Label
    _check(bar != null and is_equal_approx(bar.value, 30.0) and is_equal_approx(bar.max_value, 120.0), "progress binds value and max")
    _check(quest != null and quest.text == "Find the Key: 2/3", "label formats bound values")
    GMUI.publish("player.health.current", 45.0)
    GMUI.publish("quest.progress", "3/3")
    GMUI.refresh()
    _check(is_equal_approx(bar.value, 45.0), "progress updates on refresh")
    _check(quest.text == "Find the Key: 3/3", "label updates on refresh")
    GMUI.publish("quest.progress", 3.0)
    GMUI.refresh()
    _check(quest.text == "Find the Key: 3", "whole floats print without decimals")
    GMUI.close_screen("hud")

    # visible_when
    GMUI.open_screen("toast_overlay", host)
    var panel := GMUI.get_control("toast_overlay", "toast_overlay/announcement")
    _check(panel != null and not panel.visible, "toast hides without an announcement")
    GMUI.register_getter("director.announcement.visible", func() -> Variant: return true)
    GMUI.refresh()
    _check(panel != null and panel.visible, "toast shows when the condition is true")
    GMUI.close_screen("toast_overlay")

    # Actions and permissions
    var denied: Array[String] = []
    GMUI.action_denied.connect(func(a: String, _r: String) -> void: denied.append(a))
    GMUI.revoke("checkpoint")
    _check(not GMUI.dispatch({"action": "request_checkpoint", "args": {"label": "t"}}), "ungranted permission is denied")
    _check(denied.has("request_checkpoint"), "denial is reported")
    _check(not GMUI.dispatch({"action": "format_disk"}), "unknown action is denied")
    _check(GMUI.dispatch({"action": "open_screen", "args": {"screen": "hud"}}), "ui permission allows open_screen")
    _check(GMUI.is_open("hud") and GMUI.top_screen() == "hud", "open_screen pushes onto the stack")
    _check(GMUI.dispatch({"action": "close_screen"}) and not GMUI.is_open("hud"), "close_screen pops the stack")
    var events: Array[String] = []
    GMEvents.event_published.connect(func(n: StringName, _p: Dictionary) -> void: events.append(String(n)))
    GMUI.dispatch({"action": "emit_event", "args": {"event": "door.opened"}})
    _check(events.has("ui.door.opened"), "emit_event is namespaced under ui.")

    # Button wiring through a real screen
    GMUI.grant("checkpoint")
    var pid := "ui_t_%d" % (Time.get_ticks_usec() % 1000000)
    GMProfiles.create_profile(pid, "UI Test")
    GMProfiles.set_active(pid)
    GMUI.open_screen("checkpoint_menu", host)
    var executed: Array[String] = []
    GMUI.action_executed.connect(func(a: String, _g: Dictionary) -> void: executed.append(a))
    var save := GMUI.get_control("checkpoint_menu", "checkpoint_menu/column/actions/save") as Button
    _check(save != null and save.icon != null, "approved icon loads onto the button")
    save.pressed.emit()
    _check(executed.has("request_checkpoint"), "button press dispatches its action")
    _check(GMUI.get_control("checkpoint_menu", "checkpoint_menu/column/list") is ItemList, "item_list builds")
    GMUI.close_all()
    GMProfiles.delete_profile(pid, true)

    # Asset governance at load time
    var refused: Array[String] = []
    GMUI.asset_refused.connect(func(id: String, why: String) -> void: refused.append("%s:%s" % [id, why]))
    var record_path := "res://content/ui/assets/ui.icon.save.json"
    var original := FileAccess.get_file_as_string(record_path)
    var tampered: Dictionary = JSON.parse_string(original)
    tampered["status"] = "revoked"
    _write(record_path, JSON.stringify(tampered))
    GMUI.open_screen("checkpoint_menu", host)
    var save2 := GMUI.get_control("checkpoint_menu", "checkpoint_menu/column/actions/save") as Button
    _check(refused.size() == 1 and refused[0].begins_with("ui.icon.save:status is revoked"), "revoked asset is refused")
    _check(save2 != null and save2.icon == null, "refused asset leaves no texture")
    GMUI.close_all()
    refused.clear()
    tampered["status"] = "approved"
    tampered["sha256"] = "0".repeat(64)
    _write(record_path, JSON.stringify(tampered))
    GMUI.open_screen("checkpoint_menu", host)
    _check(refused.size() == 1 and refused[0].contains("hash"), "hash mismatch is refused")
    GMUI.close_all()
    _write(record_path, original)
    refused.clear()
    GMUI.open_screen("checkpoint_menu", host)
    _check(refused.is_empty(), "restored record loads cleanly")
    GMUI.close_all()

    _check(not GMUI.open_screen("no_such_screen", host), "missing screen fails safely")

func _write(path: String, text: String) -> void:
    var f := FileAccess.open(path, FileAccess.WRITE)
    f.store_string(text)
    f.close()
