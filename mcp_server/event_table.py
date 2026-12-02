import json
from pathlib import Path
from typing import Dict, Any, Optional

class EventTable:
    def __init__(self, table_path: Path):
        self.table_path = table_path
        self.events: Dict[str, Dict[str, Any]] = self._load_table()

    def _load_table(self) -> Dict[str, Dict[str, Any]]:
        if not self.table_path.exists():
            return {}
        try:
            with open(self.table_path, 'r') as f:
                return json.load(f)
        except Exception:
            return {}

    def get_importance(self, event_type: str) -> int:
        event = self.events.get(event_type)
        return event.get('importance', 1) if event else 1

    def is_notable(self, event_type: str) -> bool:
        # Only events with importance >= 2 are considered notable for the GM
        return self.get_importance(event_type) >= 2

    def get_trigger_chance(self, event_type: str, figure: Any) -> float:
        \"\"\"
        Calculates the probability of an event firing based on the figure's attributes.
        Symmetry: Maps figure traits (e.g., ASSERTIVENESS) to event modifiers.
        \"\"\"
        event = self.events.get(event_type)
        if not event:
            return 0.0
        
        base_chance = event.get('base_chance', 0.05)
        
        # Check if this event is modified by specific attributes
        modifiers = event.get('attribute_modifiers', {})
        total_mod = 1.0
        
        for attr, mod_value in modifiers.items():
            attrs = getattr(figure, 'attributes', {})
            val = attrs.get(attr, 0.5)
            total_mod += (val - 0.5) * mod_value
            
        return base_chance * max(0, total_mod)

# Singleton for the server
_table = None

def get_event_table(root: Path):
    global _table
    if _table is None:
        _table = EventTable(root / "content" / "history" / "event_table.json")
    return _table
