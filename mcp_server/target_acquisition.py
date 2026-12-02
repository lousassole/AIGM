from pathlib import Path
from typing import Dict, List, Optional, Any, Protocol
from dataclasses import dataclass
import logging

logger = logging.getLogger("target_acquisition")

class PerceivedTarget(Protocol):
    """Interface for a target perceived by an agent."""
    id: str
    position: Any # Vector2 or Vector3 equivalent
    metadata: Dict[str, Any]

@dataclass
class TargetAcquisitionResult:
    drive_id: str
    target_id: str
    score: float
    metadata: Dict[str, Any]

class TargetAcquisitionLayer:
    """
    Maps a SymmetricDrive to the best available perceived target.
    """
    def __init__(self):
        # Mapping of drive_id to a scoring function (target -> score)
        # In a real system, these would be defined in a manifest or as separate classes.
        self._scorers = {}

    def register_scorer(self, drive_id: str, scorer_fn):
        """Registers a scoring function for a specific drive."""
        self._scorers[drive_id] = scorer_fn

    def acquire_target(self, drive_id: str, targets: List[PerceivedTarget]) -> Optional[TargetAcquisitionResult]:
        """
        Finds the best target for the given drive based on registered scorers.
        """
        if not targets:
            return None

        scorer = self._scorers.get(drive_id)
        if not scorer:
            logger.warning(f"No scorer registered for drive: {drive_id}")
            return None

        best_target = None
        best_score = -float('inf')

        for target in targets:
            try:
                score = scorer(target)
                if score > best_score:
                    best_score = score
                    best_target = target
            except Exception as e:
                logger.error(f"Error scoring target {target.id} for drive {drive_id}: {e}")

        if best_target:
            return TargetAcquisitionResult(
                drive_id=drive_id,
                target_id=best_target.id,
                score=best_score,
                metadata=best_target.metadata
            )

        return None

# Basic scorer implementations as examples/defaults
def distance_scorer(target: PerceivedTarget) -> float:
    # This is a placeholder. Real implementation would calculate distance from agent.
    # Higher score = better target. 
    # Assuming metadata contains 'distance' for simplicity in this layer.
    return -target.metadata.get('distance', float('inf'))

def quality_scorer(target: PerceivedTarget) -> float:
    # Higher quality = better target.
    return target.metadata.get('quality', 0.0)

# Singleton for the server
_acquisition_layer = None
def get_target_acquisition_layer():
    global _acquisition_layer
    if _acquisition_layer is None:
        _acquisition_layer = TargetAcquisitionLayer()
        # Register default scorers for existing drives from cognitive_driver.py
        _acquisition_layer.register_scorer("DRIVE_FIND_FOOD", quality_scorer)
        _acquisition_layer.register_scorer("DRIVE_FIND_WATER", quality_scorer)
        _acquisition_layer.register_scorer("DRIVE_REST", distance_scorer)
    return _acquisition_layer
