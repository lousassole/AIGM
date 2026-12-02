
from pathlib import Path
from typing import List, Any
import json
import random
from .item_assembler import get_item_assembler
from .material_registry import get_registry
from .world_state import get_world

class LootGenerator:
    def __init__(self, root: Path):
        self.root = root
        self.assembler = get_item_assembler(root)
        self.mat_reg = get_registry(root)
        self.world = get_world(root)
        self.loot_pools_path = root / "content" / "loot_pools.json"

    def _get_loot_pool(self) -> dict:
        """Loads the loot pool manifest from disk."""
        if not self.loot_pools_path.exists():
            return {}
        try:
            with self.loot_pools_path.open("r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            return {}

    def generate_loot_for_block(self, x: int, y: int, z: int) -> List[Any]:
        """
        Symmetry: Determines loot based on MaterialRegistry tags ([ITEMS_...]).
        Maps DF tags to item pools defined in loot_pools.json.
        """
        material_id = self.world.get_material_at(x, y, z)
        if not material_id or material_id == "AIR":
            return []

        mat_props = self.mat_reg.get_material(material_id) or {}
        pools = self._get_loot_pool()
        
        # Check all possible loot tags defined in the manifest
        possible_loot_ids = []
        for tag, items in pools.items():
            if mat_props.get(tag) is True:
                # Pick a random item from the pool
                possible_loot_ids.append(random.choice(items))

        # Resolve IDs to actual Item objects via Assembler
        final_loot = []
        for item_id in possible_loot_ids:
            item = self.assembler.item_reg.get_item(item_id)
            if item:
                final_loot.append(item)
        
        return final_loot
