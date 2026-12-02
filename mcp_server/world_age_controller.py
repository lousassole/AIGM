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

    def simulate_epoch(self, duration_years: int) -> Dict[str, Any]:
        """
        Simulates a period of world history.
        Symmetry: Ticks through years, allowing the HistoryEngine to trigger 
        events based on Figure traits and Civilization states.
        """
        start_year = self.current_year
        end_year = start_year + duration_years
        
        for year in range(start_year, end_year):
            self.current_year = year
            civs = self.civ_reg.get_all_civilizations()
            
            for civ in civs:
                # Process one year of historical simulation for each civ
                self.history_engine.simulate_year_for_civ(year, civ)
        
        return {
            "years_simulated": duration_years,
            "final_year": self.current_year
        }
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
