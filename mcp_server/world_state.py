from typing import Dict, Tuple, Optional, Any
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor

class RegionState:
    def __init__(self):
        self.cells: Dict[Tuple[int, int, int], Dict[str, Any]] = {}

class WorldState:
    def __init__(self, root: Path):
        self.root = root
        self.regions: Dict[Tuple[int, int], RegionState] = {}
        self.surface_states: Dict[Tuple[int, int, int], int] = {} # (x, y, z) -> state (0: Rough, 1: Smoothed, 2: Polished, 3: Carved)
        self.executor = ThreadPoolExecutor(max_workers=8) 

    def get_region(self, rx: int, ry: int) -> RegionState:
        if (rx, ry) not in self.regions:
            self.regions[(rx, ry)] = RegionState()
            from .world_genesis import get_world_genesis
            genesis = get_world_genesis(self.root)
            self.executor.submit(genesis.generate_region, self.regions[(rx, ry)], rx, ry)
        return self.regions[(rx, ry)]

    def get_surface_state(self, x: int, y: int, z: int) -> int:
        return self.surface_states.get((x, y, z), 0)

    def set_surface_state(self, x: int, y: int, z: int, state: int):
        self.surface_states[(x, y, z)] = state

    def get_material_at(self, x: int, y: int, z: int) -> str:
        rx, ry = x // 16, y // 16
        lx, ly = x % 16, y % 16
        region = self.get_region(rx, ry)
        cell = region.cells.get((z, lx, ly), {})
        return cell.get("mat", "AIR") if isinstance(cell, dict) else cell

    def set_material_at(self, x: int, y: int, z: int, material_id: str, shape_id: str = None, rotation: Tuple[int, int, int] = (0, 0, 0)):
        rx, ry = x // 16, y // 16
        lx, ly = x % 16, y % 16
        region = self.get_region(rx, ry)
        region.cells[(z, lx, ly)] = {"mat": material_id, "shape": shape_id, "rot": rotation}

    def find_nearest_material_tag(self, start_x: int, start_y: int, start_z: int, tag: str) -> Optional[Tuple[int, int, int]]:
        """
        Finds the nearest cell containing a material that has the specified tag.
        Returns (x, y, z) of the nearest match, or None if not found.
        """
        from .material_registry import get_registry
        registry = get_registry(self.root)
        
        max_radius = 32  # Search limit to prevent infinite loops/perf degradation
        for radius in range(max_radius + 1):
            # Check shell of the cube at current radius
            for dx in range(-radius, radius + 1):
                for dy in range(-radius, radius + 1):
                    for dz in range(-radius, radius + 1):
                        if abs(dx) != radius and abs(dy) != radius and abs(dz) != radius:
                            continue
                        
                        x, y, z = start_x + dx, start_y + dy, start_z + dz
                        mat = self.get_material_at(x, y, z)
                        
                        mat_props = registry.get_material(mat)
                        if mat_props and mat_props.get(tag):
                            return (x, y, z)
        return None

_world = None

def get_world(root: Path):
    global _world
    if _world is None:
        _world = WorldState(root)
    return _world
