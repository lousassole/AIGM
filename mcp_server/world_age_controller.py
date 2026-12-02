import random
from typing import List, Dict, Any
from pathlib import Path
from .history_engine import get_history_engine
from .civilization_registry import get_civilization_registry
from .world_state import get_world

class WorldAgeController:
    def __init__(self, root: Path):
        self.root = root
        self.history_engine = get_history_engine(root)
        self.civ_reg = get_civilization_registry(root)
        self.world = get_world(root)
        self.current_year = 0

    def simulate_epoch(self, duration_years: int):
        """
        Simulates the passage of time for the world.
        Symmetry: Ticks the history engine to generate events and 
        updates civilization statuses based on those events.
        """
        print(f"Simulating {duration_years} years of world history...")
        
        for year in range(duration_years):
            self.current_year += 1
            
            # Get all active civilizations
            active_civs = self.civ_reg.get_all_civilizations()
            
            # For each civ, simulate a 'tick' of history
            for civ in active_civs:
                # The HistoryEngine uses the EventTable and Figure attributes
                # to determine if anything notable happens to this civ this year.
                self.history_engine.simulate_year_for_civ(self.current_year, civ)

    def get_current_age(self) -> int:
        return self.current_year

# Singleton
_age_ctrl = None

def get_world_age_controller(root: Path):
    global _age_ctrl
    if _age_ctrl is None:
        _age_ctrl = WorldAgeController(root)
    return _age_ctrl
