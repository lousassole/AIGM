from dataclasses import dataclass, asdict
from typing import Dict, Optional, Tuple
from pathlib import Path
import json

@dataclass
class Civilization:
    civ_id: str
    name: str
    race: str
    founder_id: str
    status: str
    population: int
    capital_region: Tuple[int, int] = (0, 0)

class CivilizationRegistry:
    def __init__(self, root: Path):
        self.root = root
        self.manifest_path = root / "content" / "civilizations" / "civ_manifest.json"
        self.civilizations: Dict[str, Civilization] = self._load_manifest()

    def _load_manifest(self) -> Dict[str, Civilization]:
        if not self.manifest_path.exists():
            return {}
        try:
            with open(self.manifest_path, 'r') as f:
                data = json.load(f)
                return {k: Civilization(**v) for k, v in data.items()}
        except Exception:
            return {}

    def save_manifest(self):
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.manifest_path, 'w') as f:
            json.dump({k: asdict(v) for k, v in self.civilizations.items()}, f, indent=2)

    def add_civilization(self, civ: Civilization):
        self.civilizations[civ.civ_id] = civ
        self.save_manifest()

    def get_civilization(self, civ_id: str) -> Optional[Civilization]:
        return self.civilizations.get(civ_id)

    def get_all_civilizations(self) -> List[Civilization]:
        \"\"\"Returns all civilizations currently tracked in the registry.\"\"\"
        return list(self.civilizations.values())

    def update_population(self, civ_id: str, delta: int):
        if civ_id in self.civilizations:
            self.civilizations[civ_id].population += delta
            self.save_manifest()

# Singleton for the server
_registry = None

def get_civilization_registry(root: Path):
    global _registry
    if _registry is None:
        _registry = CivilizationRegistry(root)
    return _registry
