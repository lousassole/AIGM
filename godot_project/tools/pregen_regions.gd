extends SceneTree
## Pregenerate and freeze regions without visiting them. Python's region_pregenerate runs this:
## godot --headless --path godot_project --script res://tools/pregen_regions.gd -- world=<id> seed=<n> from=x,y to=x,y [root=<dir>] [rules=<file>]
## Prints one JSON line: {"ok": bool, "count": n, "detail": text}.

func _init() -> void:
    var args := {}
    for arg in OS.get_cmdline_user_args():
        var parts := arg.split("=", true, 1)
        if parts.size() == 2:
            args[parts[0]] = parts[1]
    var regions: Node = load("res://addons/game_master/runtime/gm_region_manager.gd").new()
    if args.has("root"):
        regions.region_root = str(args.root)
    if args.has("rules"):
        regions.rules_path = str(args.rules)
    var result := {"ok": false, "count": 0, "detail": ""}
    var from := str(args.get("from", "0,0")).split(",")
    var to := str(args.get("to", "0,0")).split(",")
    if not regions._safe_id(str(args.get("world", ""))) or not str(args.get("seed", "")).is_valid_int() or from.size() != 2 or to.size() != 2:
        result.detail = "usage: world=<id> seed=<n> from=x,y to=x,y"
    else:
        var loaded: Dictionary = regions.load_rules()
        if not loaded.ok:
            result.detail = loaded.detail
        else:
            regions.world_id = str(args.world)
            regions.world_seed = int(args.seed)
            var a := Vector2i(int(from[0]), int(from[1]))
            var b := Vector2i(int(to[0]), int(to[1]))
            var area := (absi(b.x - a.x) + 1) * (absi(b.y - a.y) + 1)
            if area > 400:
                result.detail = "at most 400 regions per run"
            else:
                result.count = regions.pregenerate(a, b)
                result.ok = result.count == area
                result.detail = "%d of %d regions frozen" % [result.count, area]
    regions.free()
    print(JSON.stringify(result))
    quit(0 if result.ok else 1)
