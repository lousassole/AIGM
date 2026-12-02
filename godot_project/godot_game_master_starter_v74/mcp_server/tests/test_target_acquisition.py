import pytest
from mcp_server.target_acquisition import (
    get_target_acquisition_layer, 
    PerceivedTarget
)
from dataclasses import dataclass
from typing import Dict, Any

@dataclass
class MockTarget:
    id: str
    position: Any
    metadata: Dict[str, Any]

def test_target_acquisition_best_target():
    layer = get_target_acquisition_layer()
    targets = [
        MockTarget(id="t1", position=None, metadata={"quality": 10, "distance": 100}),
        MockTarget(id="t2", position=None, metadata={"quality": 20, "distance": 200}),
        MockTarget(id="t3", position=None, metadata={"quality": 5, "distance": 50}),
    ]
    
    # DRIVE_FIND_FOOD uses quality_scorer
    result = layer.acquire_target("DRIVE_FIND_FOOD", targets)
    assert result is not None
    assert result.target_id == "t2"
    assert result.score == 20

def test_target_acquisition_distance_target():
    layer = get_target_acquisition_layer()
    targets = [
        MockTarget(id="t1", position=None, metadata={"quality": 10, "distance": 100}),
        MockTarget(id="t2", position=None, metadata={"quality": 20, "distance": 200}),
        MockTarget(id="t3", position=None, metadata={"quality": 5, "distance": 50}),
    ]
    
    # DRIVE_REST uses distance_scorer (-distance)
    result = layer.acquire_target("DRIVE_REST", targets)
    assert result is not None
    assert result.target_id == "t3"
    assert result.score == -50

def test_target_acquisition_no_targets():
    layer = get_target_acquisition_layer()
    result = layer.acquire_target("DRIVE_FIND_FOOD", [])
    assert result is None

def test_target_acquisition_unknown_drive():
    layer = get_target_acquisition_layer()
    targets = [MockTarget(id="t1", position=None, metadata={})]
    result = layer.acquire_target("UNKNOWN_DRIVE", targets)
    assert result is None
