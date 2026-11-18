Resource registry records are stored under resources/<resource_type>/<resource_id>.json.
The registry is populated through the MCP register_resource tool.

The v14 vertical slice includes a registered `loot_table` resource at `resources/loot_table/raider_guard_loot.json`, backed by `content/loot_tables/raider_guard_loot.json`. The guard and loot-cache prefab blueprints use typed references to this resource.
