from typing import Dict, Any, Tuple
from pathlib import Path
from .world_state import get_world
from .material_registry import get_registry

class WorldInterface:
    def __init__(self, root: Path):
        self.root = root
        self.world = get_world(root)
        self.registry = get_registry(root)

    def get_world_slice(self, z: int, rx: int, ry: int) -> Dict[str, str]:
        """Returns material IDs for a specific chunk at a given Z-level."""
        region = self.world.get_region(rx, ry)
        # Extract only cells for this Z-level
        slice_data = {
            f"{lx},{ly}": mat_id 
            for (cz, lx, ly), mat_id in region.cells.items() 
            if cz == z
        }
        return slice_data

    def set_world_block(self, x: int, y: int, z: int, material_id: str) -> bool:
        """Updates a specific block in the world."""
        try:
            self.world.set_material_at(x, y, z, material_id)
            return True
        except Exception:
            return False

    def get_material_info(self, material_id: str) -> Dict[str, Any]:
        """Gets properties for a specific material from the registry."""
        return self.registry.get_material(material_id) or {}

    def get_material_color(self, material_id: str) -> str:
        """Returns the state color for a material."""
        props = self.get_material_info(material_id)
        return props.get('STATE_COLOR', 'GRAY')

    def chisel_voxel(self, x: int, y: int, z: int, sx: int, sy: int, sz: int, exists: bool) -> bool:
        """
        Modifies a sub-voxel within a block.
        (sx, sy, sz) must be between 0-15.
        """
        from .sub_voxel_state import get_sub_voxel_registry
        
        sv_registry = get_sub_voxel_registry()
        state = sv_registry.get_block_state(x, y, z)
        
        if state is None:
            from .sub_voxel_state import SubVoxelState
            state = SubVoxelState() 
            sv_registry.set_block_state(x, y, z, state)
            
        state.set_voxel(sx, sy, sz, exists)
        return True
