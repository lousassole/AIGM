import random
from pathlib import Path
from typing import Dict, Tuple
from .world_state import WorldState
from .material_registry import get_registry

class WorldGenerator:
    def __init__(self, root: Path):
        self.root = root
        self.registry = get_registry(root)
        
        # STRATA DEFINITION: (min_z, max_z, weights)
        # Based on reverse engineered DF layering: 
        # Top layers: Soil/Silt, Mid: Sedimentary, Deep: Igneous/Metamorphic
        self.strata = [
            (0, 10, {"Silt": 0.7, "Clay": 0.3}),
            (-10, 0, {"Sandstone": 0.6, "Silt": 0.4}),
            (-100, -10, {"Limestone": 0.5, "Shale": 0.3, "Granite": 0.2}),
            (-1000, -100, {"Basalt": 0.4, "Granite": 0.4, "Quartzite": 0.2}),
        ]

    def populate_region(self, world: WorldState, rx: int, ry: int):
        """Populates a region with materials based on Z-level strata."""
        import hashlib
        region_seed = int(hashlib.md5(f"{rx},{ry}".encode()).hexdigest(), 16)
        rng = random.Random(region_seed)

        for z in range(-1000, 101): # Standard DF world depth range
            # Find which stratum this Z-level belongs to
            current_weights = None
            for min_z, max_z, weights in self.strata:
                if min_z <= z < max_z:
                    current_weights = weights
                    break
            
            if not current_weights:
                continue
            
            # Sample material from weighted list
            materials = list(current_weights.keys())
            weights = list(current_weights.values())
            mat_id = rng.choices(materials, weights=weights, k=1)[0]
            
            # Fill the 16x16 chunk for this Z-level
            for lx in range(16):
                for ly in range(16):
                    world.set_material_at(rx * 16 + lx, ry * 16 + ly, z, mat_id)

# Singleton for the server
_generator = None

def get_generator(root: Path):
    global _generator
    if _generator is None:
        _generator = WorldGenerator(root)
    return _generator
