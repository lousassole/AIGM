import random
from pathlib import Path
from typing import List
from .world_state import get_world
from .world_genesis import get_world_genesis
from .civilization_registry import get_civilization_registry
from .character_generator import get_character_generator
from .history_engine import get_history_engine

class WorldInitializer:
    def __init__(self, root: Path):
        self.root = root
        self.world = get_world(root)
        self.genesis = get_world_genesis(root)
        self.civ_reg = get_civilization_registry(root)
        self.char_gen = get_character_generator(root)
        self.history = get_history_engine(root)

    def initialize_world(self, seed: int, num_civs: int = 3):
        """Coordinates the full genesis of the world state."""
        # 1. Terrain is handled lazily by WorldState
        
        # 2. Spawn Civilizations
        for i in range(num_civs):
            race = random.choice(["Human", "Dwarf", "Elf", "Goblin"])
            # We assume Civilization class exists in civilization_registry
            from .civilization_registry import Civilization
            civ = Civilization(
                civ_id=f"civ_{i}",
                name=f"{race} Kingdom {i}",
                founder_id="none",
                status="ACTIVE",
                population=100
            )
            self.civ_reg.add_civilization(civ)
        
        # 3. Populate Initial Characters
        for civ_id, civ in self.civ_reg.civilizations.items():
            for _ in range(5):
                char = self.char_gen.generate_character(race=civ.race)
                self.history.active_entities.append(char)
        
        # 4. Trigger Initial History Ticks
        self.history.generate_history_chunk(0, 100, "world_start")

# Singleton
_initializer = None

def get_world_initializer(root: Path):
    global _initializer
    if _initializer is None:
        _initializer = WorldInitializer(root)
    return _initializer
