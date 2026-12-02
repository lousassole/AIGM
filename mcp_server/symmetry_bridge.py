
from pathlib import Path
from typing import Any, Dict, List, Optional
import logging

logger = logging.getLogger("SymmetryBridge")

class SymmetryBridge:
    """
    SymmetryBridge: The final orchestration layer for the DF Symmetry Demo.
    It bridges the gap between the a-priori world state, the temporal ticking system,
    the cognitive driver, and the physical interaction handler.
    """
    def __init__(self, root: Path):
        self.root = root

    def handle_tick(self, agent_id: str):
        """
        Symmetry Tick: 
        1. Check if agent's needs have crossed thresholds via CognitiveDriver.
        2. If so, update the GoalStack to reflect new behavioral drives.
        """
        from .cognitive_driver import get_cognitive_driver
        from .agent_framework import update_agent_drives
        from .needs import get_current_needs # Assumption: helper exists to read current state
        
        try:
            # In the actual runtime, needs are pulled from the Godot state.
            # Here we simulate the check.
            needs = get_current_needs(self.root, agent_id)
            result = update_agent_drives(self.root, agent_id, needs)
            
            if result.get("updated"):
                logger.info(f"Agent {agent_id} cognitive shift: {result.get('reason')}")
                return result
        except Exception as e:
            logger.error(f"Tick evaluation failed for {agent_id}: {e}")
        
        return {"updated": False}

    def handle_consumption(self, agent_id: str, item_id: str) -> dict[str, Any]:
        """
        Symmetry Resolution:
        Consumes an item and reduces the corresponding needs in the world state.
        """
        from .item_assembler import get_item_assembler
        from .needs import resolve_needs
        
        assembler = get_item_assembler(self.root)
        item = assembler.item_reg.get_item(item_id)
        
        if not item:
            return {"success": False, "reason": "Invalid item ID"}
            
        # resolve_needs extracts the reduction values from the item's 'food' block
        item_data = getattr(item, "data", {})
        reductions = resolve_needs(item_data)
        
        if not reductions:
            return {"success": False, "reason": "Item is not consumable"}
        
        # Return the reductions to the bridge caller (Godot) to apply to the runtime needs
        return {
            "success": True,
            "reductions": reductions,
            "item_id": item_id,
            "agent_id": agent_id,
            "ui_notification": f"Consumed {item_id}."
        }

# Singleton access
_bridge = None
def get_bridge(root: Path):
    global _bridge
    if _bridge is None:
        _bridge = SymmetryBridge(root)
    return _bridge
