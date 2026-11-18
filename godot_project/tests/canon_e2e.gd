extends Node
## Helper for mcp_server/tests/test_retcon_e2e.py. Args after "--": <canon_dir>. Prints one RESULT line.

func _ready() -> void:
    GMCanon.canon_root = OS.get_cmdline_user_args()[0]
    GMCanon.reload(false)
    print("RESULT " + JSON.stringify({"camp_title": GMCanon.text("camp_title"), "version": GMCanon.canon_version()}))
    get_tree().quit(0)
