# Menus and controls

GMMenu (an autoload) runs the title screen, the pause menu, loading, settings, and controls. GMInput holds the bindings. Every screen is a UI blueprint (content/ui/screens), so the mouse, the keyboard, and a controller all work.

## The title screen
The main scene is `res://scenes/main_menu.tscn`. It offers:
- **Continue:** the newest save of the active profile.
- **New game:** the games listed in content/ui/menu.json.
- **Load, Profiles, Settings, Controls, Quit.**

`content/ui/menu.json` (GM-editable):

| Part | Means |
| --- | --- |
| `title`, `subtitle` | Shown on the title screen. |
| `title_scene` | The scene "Quit to title" returns to. |
| `games` | {id, name, scene}: what the title screen can start (the open world and the Raider Camp scenario). |
| `settings` | The settings players see (below). |

## Pausing
Escape (`open_menu`) works in three ways:
- In a game (a scene other than the title screen, with a player), it pauses (`SceneTree.paused`) and opens the pause menu: Resume, Save, Load, Settings, Controls, Quit to title, and Quit.
- In a menu, it goes back one screen; from the pause menu, it resumes.
- In build mode, it leaves build mode first.

GMUI, GMInput, and GMMenu keep running while the game is paused; the clock, work, needs, and AI stop.

## Saving and loading
- **Save** in the pause menu takes a checkpoint (the same as the quick checkpoint key).
- **Load** lists the active profile's checkpoints, newest first. Loading opens the scene a checkpoint was taken in, then restores it. GMMenu remembers each checkpoint's scene in `user://menu_checkpoints.json`.

## Settings
Values that differ from the defaults are stored per scope (see Profiles). Each setting in menu.json is {id, name, kind, default, scope}:

| Kind | Does |
| --- | --- |
| `percent` with `bus` | The volume of that audio bus (0 mutes it). Buses that do not exist are skipped. |
| `toggle` | On or off: `apply` `fullscreen`, `vsync`, or `flag` (read by code: `show_needs` hides the needs line). |
| `choice` with `options` | Steps through the options: `apply` `ui_scale` scales the window's content. |

Lower and Raise step the selected setting; Defaults resets them all.

## Controls
The controls screen lists every action in content/input/actions.json, including Godot's own menu actions (`ui_accept`, `ui_cancel`...). Each row shows its keys and controller bindings; changed actions are marked.

**Rebinding.**
1. Select an action.
2. Choose **Set key 1**, **Set key 2**, or **Set controller**.
3. Press the key, mouse button, controller button, or stick direction. Escape cancels, and the screen gives up after `input.rebind_timeout` seconds.

**Conflicts.** A binding taken from another action of the same action set (gameplay or menus) leaves that action, and the screen names it. The two sets may share keys: X turns an item in the inventory and a piece in build mode.

**Clearing and resetting.** Clear unbinds the action. Reset action and Reset all return to the file's bindings, or to the project's for Godot's actions.

**Storage.** Bindings are stored per action with the profile, in the specs actions.json uses: `key:<name>` (with modifiers: `key:Ctrl+S`), `mouse:<n>`, `button:<n>`, `axis:<n>:<+1|-1>`. They apply at once, and again at every start. `input.max_bindings` caps the keys per action.

**Under Steam Input,** Steam owns controller bindings: the screen shows "Steam" for the controller column, and **Steam bindings** opens Steam's binding panel. Keyboard and mouse rebinding still works.


## Profiles
Bindings and settings belong to the active profile:
- **Files:** `user://profiles/<id>/input_bindings.json` and `user://profiles/<id>/settings.json`.
- **Switching** profiles loads that profile's own.
- **Machine settings:** settings with `"scope": "machine"` in menu.json (fullscreen, vertical sync) apply to the computer, in `user://settings.json`.
- **Without a profile,** bindings and settings use the machine files.

## Key combinations
A key binding may carry modifiers: `key:Ctrl+S`, `key:Shift+Alt+F5`.
- **Capture:** on the controls screen, hold the modifiers and press the key. A modifier pressed and released alone binds the modifier itself (Shift to sprint).
- **Precedence:** a combination wins over the same key alone. While Ctrl+S is bound, pressing Ctrl+S does not also fire the action bound to S.

## Help text
- **On screen:** in-game hints come from the current bindings (`GMInput.key_text`, `GMInput.hints`): the scenario's controls line, the open world's status line, loot and spellbook prompts, and build mode.
- **Docs:** the docs name the default keys ("Default key" columns). `docs/CONTROLS.md` lists every default and is generated from actions.json (`input_actions.write_controls_doc`, also run by the input action tool); a test keeps it current.

## Limits
- Settings that the GM adds with `"apply": "flag"` need code to read them (`GMMenu.value(id)`).
- Steam Input owns controller bindings; combinations apply to keyboard keys only.
