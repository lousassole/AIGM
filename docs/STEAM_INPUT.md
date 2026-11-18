# Steam Input

Steam Input is the primary input backend. Godot's own Input is the fallback.

## How it fits together

`content/input/actions.json` defines every action once. Two things derive from it:

- `steam_input/game_actions_<app_id>.vdf`, the Steam Input manifest (`input_generate_steam_manifest`).
- The Godot InputMap fallback bindings, built by the `GMInput` autoload.

`GMInput` reads Steam state each frame and injects it as `InputEventAction`. Existing code that calls `Input.is_action_pressed` or `Input.get_vector` works unchanged, and Control focus navigation works because the events dispatch normally.

| Action kind | Steam section | Godot result |
| --- | --- | --- |
| stick (`move`) | StickPadGyro | four directional actions (`move_left` and so on) |
| trigger | AnalogTrigger | one action with analog strength |
| button | Button | one action, pressed or released |

Rules from Valve's format: action names are unique across all sets, and every title is a `#` token with an English localization entry. The validator enforces both.

## Action sets

`gameplay` is the default. `menu` holds the `ui_*` actions and `rotate_item_left` and `rotate_item_right` (Z and X, the shoulder buttons), which turn a held item in an inventory grid. `GMUI` calls `GMInput.push_menu()` for every modal screen and `pop_menu()` on close, so Steam switches sets and held gameplay input releases. Call the same pair from your own menus.

## Setup for the Steam Controller (2026)

1. Install a GodotSteam GDExtension build that supports Godot 4.5. It is not bundled.
2. Put the Steam client in front: launch the game through Steam, or use `steam://forceinputappid/<appid>` from the editor.
3. For a quick test, `steam_appid.txt` with `480` (Spacewar) works for init. A custom manifest needs your own AppID: in Steamworks, open Steam Input, choose Custom, and upload the generated `.vdf` path (for example `steam_input/game_actions_480.vdf`, renamed to your AppID).
4. Set `app_id` in `actions.json`, then run `input_generate_steam_manifest`.
5. Run `res://tests/input_probe.tscn` with the controller. It shows backend, controller type, action states, glyph paths, and rumble.

Without a manifest, Steam applies its gamepad template, Godot sees a virtual pad, and the fallback bindings work. That is the quickest first test on the new controller.

## API

- `GMInput.backend`: `"steam"` or `"godot"`.
- `GMInput.attach_steam()`: call after your own Steam init. Set `auto_init_steam = false` first if the game boots Steam itself.
- `set_action_set`, `current_action_set`, `push_menu`, `pop_menu`.
- `rumble(left, right, seconds)`: 0 to 1. Steam converts rumble to haptics on Steam Controller and Steam Deck.
- `glyph_path(action)`, `show_binding_panel()`, `device_type_name()`, `is_steam_controller_2026()`.

## Limits

- Not verified against real hardware or a real GodotSteam build. The tests use a fake that mirrors the documented API. The probe scene exists to close that gap. Report its output.
- GodotSteam spellings differ between builds. `GMInput` tries camelCase and snake_case and lists missing methods in `missing_methods()`. Return shapes are read as dictionaries or objects with `state`, `x`, `y`.
- Stick Y is assumed positive-up. Press `Y` in the probe to flip `steam_y_up` if movement inverts.
- One active controller (the first). Local multiplayer is not handled.
- Gyro, trackpad modes, grip sense, and per-surface haptics are configured in Steam's binding UI. The runtime reads them only through the actions above. `triggerSimpleHapticEvent` is not wrapped.
- The 2026 controller has no LED API, so LED color is not exposed.
- Glyph paths come from Steam. They may be wrong for the first seconds after a controller connects.

## Rebinding
Players rebind keyboard, mouse, and (without Steam) controller input on the controls screen (docs/MENUS.md). Bindings override actions.json per action and live with the active profile (docs/MENUS.md); the Steam manifest is unchanged. Keyboard bindings may be combinations (`key:Ctrl+S`). Under Steam Input, the controls screen opens Steam's binding panel for controllers.
