import asyncio
import logging
from pathlib import Path
from typing import Dict, List, Optional, Any
from dataclasses import dataclass, field
from datetime import datetime, timedelta

import cognitive_driver as cd
import agent_framework as af

logger = logging.getLogger("ticking_system")

@dataclass
class TickingSystem:
    \"\"\"
    Manages the temporal progression of NPC needs and triggers cognitive evaluation.
    
    In a game world, needs like hunger and fatigue increase over time. 
    The TickingSystem tracks the passage of game time and ensures that agents 
    re-evaluate their priorities when their needs cross activation thresholds.
    \"\"\"
    root: Path
    tick_rate_seconds: float = 3600.0  # Default: 1 game hour per tick
    
    # Maps entity_id -> last_tick_timestamp
    last_ticks: Dict[str, float] = field(default_factory=dict)
    _loop_task: Optional[asyncio.Task] = None

    async def run_background_loop(self):
        \"\"\"
        Asynchronous loop that periodically triggers ticks for active agents.
        Designed to run as a background task in the MCP server.
        \"\"\"
        logger.info("TickingSystem background loop started.")
        try:
            while True:
                # Identify agents to tick. 
                # In this implementation, we only tick agents we've seen before 
                # to avoid scanning the entire world state every hour.
                active_agents = list(self.last_ticks.keys())
                
                if active_agents:
                    self.tick(active_agents, self.tick_rate_seconds / 3600.0)
                
                await asyncio.sleep(self.tick_rate_seconds)
        except asyncio.CancelledError:
            logger.info("TickingSystem background loop cancelled.")
        except Exception as e:
            logger.exception(f"Unexpected error in TickingSystem loop: {e}")

    def start(self):
        \"\"\"Starts the background loop if not already running.\"\"\"
        if self._loop_task is None or self._loop_task.done():
            self._loop_task = asyncio.create_task(self.run_background_loop())
            logger.info("TickingSystem loop task created.")

    def stop(self):
        \"\"\"Stops the background loop.\"\"\"
        if self._loop_task:
            self._loop_task.cancel()
            self._loop_task = None

    def tick(self, agent_ids: List[str], game_time_delta_hours: float):
        \"\"\"
        Advances time for the specified agents and triggers CognitiveDriver 
        if any need has crossed a threshold since the last tick.
        \"\"\"
        driver = cd.get_cognitive_driver(self.root)
        
        for agent_id in agent_ids:
            current_needs = self._get_current_needs(agent_id)
            if not current_needs:
                continue

            active_drives = driver.evaluate_drives(agent_id, current_needs)
            
            if active_drives:
                self._trigger_agent_cognition(agent_id, active_drives)
            
            self.last_ticks[agent_id] = datetime.now().timestamp()

    def _get_current_needs(self, agent_id: str) -> Optional[Dict[str, float]]:
        \"\"\"Retrieves current need levels from the agent's state.\"\"\"
        state = af._load_state(self.root, agent_id)
        return state.get(\"needs\") if state else None

    def _trigger_agent_cognition(self, agent_id: str, active_drives: List[cd.SymmetricDrive]):
        \"\"\"
        Signals the agent runtime that they have active needs that require attention.
        \"\"\"
        top_drive = active_drives[0]
        logger.info(f"Agent {agent_id} triggered by drive {top_drive.drive_id} (Priority: {top_drive.priority})")
        
        if top_drive.drive_id == "DRIVE_ENTERTAIN":
            # Social interaction trigger
            # In a real system, we'd find a nearby NPC.
            # Here we simulate the intent to interact.
            from .interaction_handler import InteractionHandler
            handler = InteractionHandler(self.root)
            # we don't have a target yet, so we just log the desire
            logger.info(f"Agent {agent_id} is bored and seeking social interaction.")
            # if we had target_acquisition, we would use it here to find a target and call handler.trigger_npc_dialogue

# Singleton for the server
_ticking_system = None
def get_ticking_system(root: Path) -> TickingSystem:
    global _ticking_system
    if _ticking_system is None:
        _ticking_system = TickingSystem(root)
    return _ticking_system
