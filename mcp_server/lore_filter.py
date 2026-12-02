import json
from pathlib import Path
from typing import Dict, List, Any, Optional
from dataclasses import dataclass, asdict

@dataclass
class RawEvent:
    year: int
    event_type: str
    participants: List[str]
    result: str
    details: Dict[str, Any]

@dataclass
class RefinedLore:
    event_id: str
    narrative: str
    source_event: RawEvent
    gm_commentary: Optional[str] = None

class LoreFilter:
    def __init__(self, manifest_path: Path):
        self.manifest_path = manifest_path
        self.cache: Dict[str, RefinedLore] = self._load_manifest()

    def _load_manifest(self) -> Dict[str, RefinedLore]:
        if not self.manifest_path.exists():
            return {}
        try:
            with open(self.manifest_path, 'r') as f:
                data = json.load(f)
                # Convert back to dataclasses
                return {k: RefinedLore(**v) for k, v in data.items()}
        except Exception:
            return {}

    def filter_events(self, events: List[RawEvent], theme: str) -> List[RawEvent]:
        """Filters raw events based on a theme or sector."""
        return [e for e in events if theme.lower() in str(e.participants).lower() or theme.lower() in e.event_type.lower()]

    def refine_event(self, event: RawEvent, narrative: str, commentary: str = None) -> RefinedLore:
        """Registers a refined piece of lore after GM processing."""
        event_id = f"{event.year}_{event.event_type}_{hash(str(event.participants))}"
        refined = RefinedLore(event_id=event_id, narrative=narrative, source_event=event, gm_commentary=commentary)
        self.cache[event_id] = refined
        self.save_manifest()
        return refined

    def save_manifest(self):
        with open(self.manifest_path, 'w') as f:
            # Convert dataclasses to dicts for JSON serialization
            json.dump({k: asdict(v) for k, v in self.cache.items()}, f, indent=2)

# Singleton for the server
_filter = None

def get_lore_filter(root: Path):
    global _filter
    if _filter is None:
        _filter = LoreFilter(root / "content" / "lore" / "refined_manifest.json")
    return _filter
