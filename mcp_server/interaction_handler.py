def mine_block(self, x: int, y: int, z: int, tool_id: Optional[str] = None, character_id: Optional[str] = None) -> Dict[str, Any]:
    """
    Handles erosive mining with hardness, effectiveness, and character skill checks.
    Symmetry: Tool Mohs vs Material Mohs determines base damage; 
    Character skills (e.g., 'mining') scale effectiveness and reduce tool wear.
    """
    # 1. Determine material and its properties
    material_id = self.world.get_material_at(x, y, z)
    if material_id == "AIR":
        return {"success": False, "reason": "Block is already air"}
            
    mat_props = self.mat_reg.get_material(material_id) or {}
    mat_hardness = mat_props.get("hardness", {}).get("mohs", 0.0)
    mat_type = mat_props.get("type", "stone")

    # 2. Tool & Character Resolution
    mining_skill = 0.0
    if character_id:
        from .character_generator import get_character_registry
        char_reg = get_character_registry(self.root)
        char = char_reg.get_character(character_id)
        if char:
            mining_skill = char.skills.get("mining", 0.0)

    if not tool_id:
        if mat_hardness > 0:
            return {"success": False, "reason": "A tool is required to mine this material"}
        tool_hardness, effectiveness = 0.0, 1.0
    else:
        from .item_assembler import get_item_assembler
        assembler = get_item_assembler(self.root)
        tool_item = assembler.item_reg.get_item(tool_id)
        if not tool_item:
            return {"success": False, "reason": "Invalid tool ID"}
            
        main_mat_id = tool_item.parts.get("main").material_id if tool_item.parts.get("main") else None
        tool_mat = self.mat_reg.get_material(main_mat_id) or {}
        tool_hardness = tool_mat.get("hardness", {}).get("mohs", 0.0)
            
        effectiveness = 1.0
        if "axe" in tool_id.lower() and mat_type == "wood": effectiveness = 2.0
        elif "pickaxe" in tool_id.lower() and mat_type == "stone": effectiveness = 2.0
        elif "shovel" in tool_id.lower() and mat_type == "dirt": effectiveness = 2.0
        else: effectiveness = 0.5

    # 3. Damage & Wear Calculation (Integrated with Skills)
    # Skill bonus: mining_skill (0-100) increases damage and reduces wear
    skill_multiplier = 1.0 + (mining_skill / 50.0) 
    wear_reduction = 1.0 - (mining_skill / 200.0) 

    if tool_hardness < mat_hardness:
        effective_damage = 1.0 * (tool_hardness / (mat_hardness + 0.1)) * skill_multiplier
        tool_wear = 5.0 * wear_reduction
    else:
        effective_damage = 20.0 * effectiveness * skill_multiplier
        tool_wear = 1.0 * wear_reduction

    # 4. Erosive Carving
    from .tool_masks import get_tool_masks
    masks = get_tool_masks(self.root)
    tool_data = masks.get(tool_id, masks["pickaxe"])
        
    current_vol = self.sv_reg.get_volume(x, y, z) if (x, y, z) in self.sv_reg.chiseled_blocks else 4096
    new_vol = current_vol - effective_damage
    self.sv_reg.set_volume(x, y, z, new_vol)

    # 5. Pop Check
    if new_vol <= 409:
        fill_material = "AIR"
        for dx, dy, dz in [(1,0,0), (-1,0,0), (0,1,0), (0,0,1), (0,0,-1)]:
            neighbor = self.world.get_material_at(x+dx, y+dy, z+dz)
            if neighbor in ["WATER", "LAVA", "MAGMA"]:
                fill_material = neighbor
                break
            
        loot = self.loot_gen.generate_loot_for_block(x, y, z)
        from .world_contents_registry import get_world_contents_registry
        contents_reg = get_world_contents_registry()
        for item in loot:
            contents_reg.add_item(x, y, z, item)
                
        self.world.set_material_at(x, y, z, fill_material)
        if (x, y, z) in self.sv_reg.chiseled_blocks:
            del self.sv_reg.chiseled_blocks[(x, y, z)]
                
        return {"success": True, "action": "popped", "loot": [i.item_id for i in loot], "fill": fill_material}

    return {"success": True, "action": "carved", "remaining_vol": new_vol, "tool_wear": tool_wear}
                
            return {
                "success": True, 
                "action": "popped", 
                "loot": player_loot, 
                "fill": fill_material,
                "inventory_add": player_loot  # Trigger for Godot GMInventory
            }
76|
77|        return {"success": True, "action": "carved", "remaining_vol": new_vol, "tool_wear": tool_wear}
78|
79|