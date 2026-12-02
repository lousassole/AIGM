
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
import logging

logger = logging.getLogger("cognitive_driver")

@dataclass
class SymmetricDrive:
    drive_id: str
    priority: int  # Higher = more urgent
    goal: str
    source_need: str
    threshold: float
    is_critical: bool = False

class CognitiveDriver:
    """
    Symmetry: Bridges the gap between passive 'needs' (hunger, fatigue) 
    and active agent 'goals'. 
    
    In DF, needs aren't just stats; they are drivers of behavior.
    """
    def __init__(self, root: Path):
        self.root = root
        # Map need_id -> Drive definition
        # In a full implementation, this would be loaded from a JSON manifest.
        self.drive_mappings = {
            "hunger": SymmetricDrive(
                drive_id="DRIVE_FIND_FOOD", 
                priority=10, 
                goal="find_edible_item", 
                source_need="hunger", 
                threshold=50.0,
                is_critical=False
            ),
            "thirst": SymmetricDrive(
                drive_id="DRIVE_FIND_WATER", 
                priority=12, 
                goal="find_water_source", 
                source_need="thirst", 
                threshold=40.0,
                is_critical=False
            ),
            "fatigue": SymmetricDrive(
                drive_id="DRIVE_REST", 
                priority=8, 
                goal="find_bed", 
                source_need="fatigue", 
                threshold=70.0,
                is_critical=False
            ),
            "boredom": SymmetricDrive(
                drive_id="DRIVE_ENTERTAIN", 
                priority=3, 
                goal="seek_novelty", 
                source_need="boredom", 
                threshold=80.0,
                is_critical=False
            )
        }
        
        # Critical thresholds where needs become survival priorities
        self.critical_thresholds = {
            "hunger": 90.0,
            "thirst": 80.0,
            "fatigue": 95.0
        }

    def evaluate_drives(self, agent_id: str, current_needs: Dict[str, float]) -> List[SymmetricDrive]:
        """
        Evaluates current need levels and returns a priority-sorted list of active drives.
        """
        active_drives = []
        
        for need_id, value in current_needs.items():
            drive = self.drive_mappings.get(need_id)
            if not drive:
                continue
                
            # Check if the need has crossed the activation threshold
            if value >= drive.threshold:
                # Check if the need is now critical
                crit_val = self.critical_thresholds.get(need_id, 100.0)
                is_critical = value >= crit_val
                
                # Create a drive instance with dynamic priority based on urgency
                # Priority increases as the need value increases
                urgency_bonus = int((value / 100.0) * 10)
                
                active_drives.append(SymmetricDrive(
                    drive_id=drive.drive_id,
                    priority=drive.priority + urgency_bonus,
                    goal=drive.goal,
                    source_need=need_id,
                    threshold=drive.threshold,
                    is_critical=is_critical
                ))
        
        # Sort by priority (highest first)
        return sorted(active_drives, key=lambda d: d.priority, reverse=True)

# Singleton for the server
_driver = None
def get_cognitive_driver(root: Path):
    global _driver
    if _driver is None:
        _driver = CognitiveDriver(root)
    return _driver
