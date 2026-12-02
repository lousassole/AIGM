from __future__ import annotations
from pathlib import Path
from typing import Any, Callable, Dict, List
import tuning

class SymmetricScheduler:
    def __init__(self, root: Path):
        self.root = root
        self.current_tick = 0
        self._tasks: Dict[str, tuple[int, Callable[[int], Any]]] = {}
        self._last_run: Dict[str, int] = {}

    def register(self, task_id: str, interval: int, callback: Callable[[int], Any]) -> None:
        if interval < 1:
            raise ValueError("Interval must be at least 1 tick.")
        self._tasks[task_id] = (interval, callback)
        self._last_run[task_id] = -1

    def unregister(self, task_id: str) -> None:
        self._tasks.pop(task_id, None)
        self._last_run.pop(task_id, None)

    def tick(self) -> List[str]:
        self.current_tick += 1
        executed = []
        for task_id, (interval, callback) in self._tasks.items():
            if (self.current_tick - self._last_run[task_id]) >= interval:
                try:
                    callback(self.current_tick)
                    executed.append(task_id)
                    self._last_run[task_id] = self.current_tick
                except Exception as e:
                    raise RuntimeError(f"Scheduler task {task_id} failed at tick {self.current_tick}: {e}") from e
        return executed

    def get_tick(self) -> int:
        return self.current_tick

    def set_tick(self, tick: int) -> None:
        if tick < 0:
            raise ValueError("Tick cannot be negative.")
        self.current_tick = tick
        for task_id in self._last_run:
            self._last_run[task_id] = tick
