\"\"\"
Agent Sensing Logic.
Filters world results by visibility and distance to return a list of 'perceived entities'.
\"\"\"

from __future__ import annotations
from typing import Any, Dict, List, Tuple, Optional
from pathlib import Path
import math

import tuning
from .world_state import get_world

def calculate_distance(p1: Tuple[int, int, int], p2: Tuple[int, int, int]) -> float:
    \"\"\"Euclidean distance between two 3D points.\"\"\"
    return math.sqrt(sum((a - b) ** 2 for a, b in zip(p1, p2)))

def get_perceived_entities(
    root: Path, 
    observer_pos: Tuple[int, int, int], 
    entities: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    \"\"\"
    Filters a list of entities based on distance and visibility.
    
    Args:
        root: Project root path for tuning access.
        observer_pos: (x, y, z) of the observer.
        entities: List of entity records with 'id', 'pos' (x, y, z), and 'visibility' (0-1).
        
    Returns:
        List of perceived entities including their distance to the observer.
    \"\"\"
    # Perception parameters from tuning
    try:
        vision_range = tuning.current(\"agents.vision_range\")
    except Exception:
        vision_range = 100.0 # Fallback default

    perceived = []
    
    for entity in entities:
        if not entity.get(\"pos\"):
            continue
            
        entity_pos = entity[\"pos\"]
        dist = calculate_distance(observer_pos, entity_pos)
        
        if dist > vision_range:
            continue
            
        visibility = entity.get(\"visibility\", 1.0)
        if visibility <= 0:
            continue
            
        perceived.append({
            **entity,
            \"distance\": round(dist, 2)
        })
        
    return perceived
