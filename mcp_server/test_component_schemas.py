
import sys, types, tempfile, json
from pathlib import Path
fake=types.ModuleType("mcp"); server=types.ModuleType("mcp.server"); fast=types.ModuleType("mcp.server.fastmcp")
class M:
    def __init__(self,*a,**k): pass
    def tool(self): return lambda f:f
    def run(self): pass
fast.FastMCP=M
sys.modules["mcp"]=fake; sys.modules["mcp.server"]=server; sys.modules["mcp.server.fastmcp"]=fast
import importlib.util
spec=importlib.util.spec_from_file_location("gmserver", sys.argv[1]); mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
assert mod._validate_component("health", {"max_health":100,"current_health":50}) == []
assert mod._validate_component("health", {"max_health":-1}) 
assert mod._validate_component("movement", {"mode":"teleport"}) 
assert mod._validate_component("inventory", {"slot_capacity":10,"items":[]}) == []
assert mod._validate_component("faction", {"faction_id":"guards", "relationships":{"bandits":"hostile"}}) == []
assert mod._validate_component("hitbox", {"area_path":"HitboxArea", "damage":5, "damage_type":"physical", "faction_filter":True}) == []
assert mod._validate_component("hurtbox", {"area_path":"HurtboxArea", "invulnerable":False}) == []
assert mod._validate_component("quest", {"objectives":[{"id":"test", "event":"died", "target":2}]}) == []
assert mod._validate_component("state_machine", {"initial_state":"idle", "states":{"idle":{}}, "transitions":[]}) == []
print("component schema tests passed")
