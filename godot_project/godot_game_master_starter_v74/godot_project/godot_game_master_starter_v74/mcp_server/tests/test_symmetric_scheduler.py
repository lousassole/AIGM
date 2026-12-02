import pytest
from pathlib import Path
import sys
import os

# Add the project root to sys.path to allow importing from mcp_server
# This is a workaround for the nested structure discovered
sys.path.append(os.path.join(os.path.dirname(__file__), \"..\"))

try:
    from symmetric_scheduler import SymmetricScheduler
except ImportError:
    try:
        from mcp_server.symmetric_scheduler import SymmetricScheduler
    except ImportError:
        # Last resort: try to find it in the parent
        sys.path.append(os.path.join(os.path.dirname(__file__), \"..\\", \"..\"))
        from symmetric_scheduler import SymmetricScheduler

def test_scheduler_tick_execution():
    root = Path(\".\")
    scheduler = SymmetricScheduler(root)
    
    executed_ticks = []
    def callback(tick):
        executed_ticks.append(tick)

    scheduler.register(\"task1\", 1, callback)
    scheduler.register(\"task2\", 3, callback)

    # Tick 1: task1 should run
    run1 = scheduler.tick()
    assert \"task1\" in run1
    assert \"task2\" not in run1
    assert executed_ticks == [1]

    # Tick 2: task1 should run
    run2 = scheduler.tick()
    assert \"task1\" in run2
    assert \"task2\" not in run2
    assert executed_ticks == [1, 2]

    # Tick 3: task1 and task2 should run
    run3 = scheduler.tick()
    assert \"task1\" in run3
    assert \"task2\" in run3
    assert executed_ticks == [1, 2, 3]

def test_scheduler_set_tick():
    root = Path(\".\")
    scheduler = SymmetricScheduler(root)
    
    executed = []
    def callback(tick):
        executed.append(tick)

    scheduler.register(\"task\", 5, callback)
    scheduler.set_tick(10)
    assert scheduler.get_tick() == 10
    
    # Should not run immediately after set_tick unless interval is 0 (not allowed)
    # It should run at tick 15
    for _ in range(4):
        scheduler.tick()
    assert len(executed) == 0
    
    scheduler.tick()
    assert len(executed) == 1
    assert executed[0] == 15

def test_scheduler_unregister():
    root = Path(\".\")
    scheduler = SymmetricScheduler(root)
    
    executed = []
    def callback(tick):
        executed.append(tick)

    scheduler.register(\"task\", 1, callback)
    scheduler.tick()
    assert len(executed) == 1
    
    scheduler.unregister(\"task\")
    scheduler.tick()
    assert len(executed) == 1
