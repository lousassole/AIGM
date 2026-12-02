
from pathlib import Path
import json
import logging
from .civ_world_bridge import get_civ_world_bridge
from .world_state import get_world

logger = logging.getLogger("world_bootstrap")

def bootstrap_world(root: Path, world_id: str = "default"):
    """
    Synchronizes the lore world map into the WorldState spatial hash.
    This ensures that cities and landmarks exist physically in the world.
    """
    try:
        # 1. Load the world map data
        worldmap_path = root / "content" / "lore" / "worlds" / world_id / "worldmap.json"
        if not worldmap_path.exists():
            logger.warning(f"Worldmap not found for {world_id}, skipping site registration.")
            return False

        with worldmap_path.open("r", encoding="utf-8") as f:
            lore_data = json.load(f)

        # 2. Use the bridge to register sites
        bridge = get_civ_world_bridge(root)
        bridge.synchronize_lore_sites(lore_data)
        
        logger.info(f"Successfully bootstrapped sites for world: {world_id}")
        return True
    except Exception as e:
        logger.error(f"World bootstrap failed: {e}")
        return False
