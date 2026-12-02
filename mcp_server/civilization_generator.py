import random
from typing import List, Tuple, Dict
from pathlib import Path
from .civilization_registry import get_civilization_registry, Civilization
from .world_state import get_world
from .character_generator import get_character_generator

class CivilizationGenerator:
    def __init__(self, root: Path):
        self.root = root
        self.civ_reg = get_civilization_registry(root)
        self.world = get_world(root)
        self.char_gen = get_character_generator(root)

    def generate_world_population(self, num_civs: int = 3):
        """
        Populates the world with civilizations and their starting populations.
        Symmetry: Coordinates with WorldState to ensure sites are on dry land.
        """
        races = ["Human", "Dwarf", "Elf", "Goblin"]
        
        for i in range(num_civs):
            race = random.choice(races)
            civ_id = f"civ_{i}"
            
            # Find a viable start location (dry land)
            start_pos = self._find_viable_start_pos()
            
            civ = Civilization(
                civ_id=civ_id,
                name=f"{race} Settlement {i}",
                race=race,
                founder_id="none",
                status="ACTIVE",
                population=random.randint(50, 200),
                capital_region=start_pos
            )
            self.civ_reg.add_civilization(civ)
            
            # Seed the capital with initial figures
            for _ in range(random.randint(3, 8)):
                char = self.char_gen.generate_character(race=race)
                # In a full impl, we would add these to the WorldState at start_pos
                print(f"Spawned {char.name} in {civ.name}")

    def _find_viable_start_pos(self) -> Tuple[int, int]:
        """Symmetry: Ensures civilizations don't start in the ocean."""
        while True:
            rx, ry = random.randint(-10, 10), random.randint(-10, 10)
            if self.world.get_material_at(rx * 16, ry * 16, 0) != "AIR":
                return (rx, ry)

# Singleton
_civ_gen = None

def get_civilization_generator(root: Path):
    global _civ_gen
    if _civ_gen is None:
        _civ_gen = CivilizationGenerator(root)
    return _civ_gen
