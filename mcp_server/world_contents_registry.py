from typing import Dict, List, Tuple, Any
from pathlib import Path

class WorldContentsRegistry:
    def __init__(self):
        # (x, y, z) -> List of item instances
        self.contents: Dict[Tuple[int, int, int], List[Any]] = {}

    def add_item(self, x: int, y: int, z: int, item):
        if (x, y, z) not in self.contents:
            self.contents[(x, y, z)] = []
        self.contents[(x, y, z)].append(item)

    def get_items(self, x: int, y: int, z: int) -> List[Any]:
        return self.contents.get((x, y, z), [])

    def clear_block(self, x: int, y: int, z: int):
        if (x, y, z) in self.contents:
            del self.contents[(x, y, z)]

# Singleton
_contents_reg = None

def get_world_contents_registry():
    global _contents_reg
    if _contents_reg is None:
        _contents_reg = WorldContentsRegistry()
    return _contents_reg
