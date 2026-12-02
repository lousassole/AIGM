from typing import Dict, Any
from pathlib import Path
from world_state import get_world
from material_registry import get_registry

class CivWorldBridge:
    def __init__(self, root: Path):
        self.root = root
        self.world = get_world(root)
        self.mat_reg = get_registry(root)

    def synchronize_lore_sites(self, lore_data: Dict[str, Any]):
        """
        Symmetry: Takes raw lore map data and registers sites into the WorldState.
        Maps absolute coordinates to the symmetric grid.
        """
        sites = lore_data.get("sites", [])
        map_size = float(lore_data.get("map_size", 1000))
        anchor_x = map_size * 0.5
        anchor_y = map_size * 0.5
        units = float(lore_data.get("map_units_per_region", 40.0))

        for site in sites:
            abs_x = float(site.get("x", 0))
            abs_y = float(site.get("y", 0))
            
            # Translate absolute lore coords to world coords
            rx = round((abs_x - anchor_x) / units)
            ry = round((abs_y - anchor_y) / units)
            
            # Calculate exact world offset
            offset_x = ((abs_x - anchor_x) % units) / units * 16
            offset_y = ((abs_y - anchor_y) % units) / units * 16
            
            world_x = int(rx * 16 + offset_x)
            world_y = int(ry * 16 + offset_y)
            
            # Register the site in the WorldState
            mat = site.get("material", "LANDMARK_STONE")
            self.world.register_lore_site(world_x, world_y, 0, mat, site.get("id", "unknown"))

# Singleton
_bridge = None
def get_civ_world_bridge(root: Path):
    global _bridge
    if _bridge is None:
        _bridge = CivWorldBridge(root)
    return _bridge
