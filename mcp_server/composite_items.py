from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple
from pathlib import Path

@dataclass
class ItemPart:
    part_id: str
    material_id: str
    quality: str  # "Poor", "Standard", "Fine", "Masterwork"
    weight_modifier: float = 1.0
    value_modifier: float = 1.0

@dataclass
class CompositeItem:
    item_id: str
    base_type: str  # e.g., "Longsword", "Shield"
    parts: Dict[str, ItemPart]  # slot -> part (e.g., "blade": ItemPart)
    total_value: int = 0
    total_weight: float = 0.0

class CompositeItemRegistry:
    def __init__(self, root: Path):
        self.root = root
        self.items: Dict[str, CompositeItem] = {}

    def add_item(self, item: CompositeItem):
        self.items[item.item_id] = item

    def get_item(self, item_id: str) -> Optional[CompositeItem]:
        return self.items.get(item_id)

# Singleton for the server
_item_registry = None

def get_item_registry(root: Path):
    global _item_registry
    if _item_registry is None:
        _item_registry = CompositeItemRegistry(root)
    return _item_registry
