# godot_project

Godot 4.5 project. Game logic lives in the addon runtime. `scenes/vertical_slice.tscn` is the reference game.

## Autoloads (order matters)
`GMEvents`, `GMSaves`, `GMWorld`, `GMDirector`, `GMProfiles`, `GMCheckpoints`, `GMInput`, `GMUI`, `GMLore`, `GMDirectorLink`, `GMCanon`, `GMAgents`, `GMFeedback`, `GMAppearance`, `GMClock`, `GMSchedules`, `GMQuests`, `GMRegions`, `GMGear`, `GMSpellbook`, `GMRestUI`, `GMCraftingUI`, `GMWork`, `GMNeeds`, `GMBuild`, `GMMenu`, `GMTuningService`. Tuned values are static in the GMTuning class and load on first use, so every autoload reads them at start; GMTuningService, last, only polls the campaign's tuning file and serves the GM screen. GMUI precedes GMLore because GMLore registers UI providers on start. GMRegions registers the last checkpoint provider, so it restores after entities. GMGear only registers the inventory screen's providers; GMSpellbook, the spellbook and spellmaker screens'; GMRestUI, the rest screen's; GMCraftingUI, the alchemy and enchanting screens'; GMWork runs timed actions and serves the work screen; GMNeeds keeps survival needs and serves the HUD line; GMBuild serves the build screen and build mode; GMMenu runs the title screen, pause menu, saves, settings, and controls, and keeps running while the game is paused.

## Rules
- Input goes through `GMInput` actions from `content/input/actions.json`. Do not call `InputMap.add_action` in scenes.
- Screens come from compiled UI blueprints through `GMUI`. Publish values with `GMUI.publish`. Do not build HUD controls by hand.
- Persistent entities join the groups `actors` and `gm_persistent` and carry a `gm_save_id` meta.
- Keep `.gd.uid` files in version control.

## Tests
Each `tests/*_test.tscn` runs headless and exits non-zero on failure. Run `godot --headless --path godot_project --import` once, then
`godot --headless --path godot_project res://tests/<name>.tscn`. `bench_checkpoint.tscn` is a benchmark, not a test.
