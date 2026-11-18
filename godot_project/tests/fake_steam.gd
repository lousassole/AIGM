extends RefCounted
## Stand-in for the GodotSteam singleton. Mirrors the camelCase API used by GMInput.
signal input_device_connected(handle: int)
signal input_device_disconnected(handle: int)

var init_ok := true
var controllers: Array = []
var digital: Dictionary = {}      # action name -> bool
var analog: Dictionary = {}       # action name -> Vector2
var type_id := 7
var active_set_handle := -1
var vibration_calls: Array = []
var frames := 0
var _next := 100
var _names: Dictionary = {}

func _h(name: String) -> int:
    if not _names.has(name):
        _next += 1
        _names[name] = _next
    return _names[name]

func _name_of(handle: int) -> String:
    for k in _names:
        if _names[k] == handle:
            return k
    return ""

func inputInit() -> bool: return init_ok
func enableDeviceCallbacks() -> void: pass
func runFrame() -> void: frames += 1
func getConnectedControllers() -> Array: return controllers.duplicate()
func getInputTypeForHandle(_handle: int) -> int: return type_id
func getActionSetHandle(name: String) -> int: return _h("set:" + name)
func getDigitalActionHandle(name: String) -> int: return _h("d:" + name)
func getAnalogActionHandle(name: String) -> int: return _h("a:" + name)
func activateActionSet(_handle: int, set_handle: int) -> void: active_set_handle = set_handle
func getDigitalActionData(_handle: int, action: int) -> Dictionary:
    return {"state": bool(digital.get(_name_of(action).trim_prefix("d:"), false)), "active": true}
func getAnalogActionData(_handle: int, action: int) -> Dictionary:
    var v: Vector2 = analog.get(_name_of(action).trim_prefix("a:"), Vector2.ZERO)
    return {"mode": 1, "x": v.x, "y": v.y, "active": true}
func triggerVibration(handle: int, left: int, right: int) -> void: vibration_calls.append([handle, left, right])
func showBindingPanel(_handle: int) -> bool: return true
func getDigitalActionOrigins(_h1: int, _set: int, _a: int) -> Array: return [42]
func getAnalogActionOrigins(_h1: int, _set: int, _a: int) -> Array: return [43]
func getGlyphPNGForActionOrigin(origin: int, _size: int, _flags: int) -> String: return "glyph_%d.png" % origin

func connect_controller(handle: int) -> void:
    controllers.append(handle)
    input_device_connected.emit(handle)

func disconnect_controller(handle: int) -> void:
    controllers.erase(handle)
    input_device_disconnected.emit(handle)
