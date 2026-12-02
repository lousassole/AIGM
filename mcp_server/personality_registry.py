import json
from pathlib import Path

class PersonalityRegistry:
    def __init__(self, root: Path):
        self.root = root
        self.path = root / \"godot_project\" / \"godot_game_master_starter_v74\" / \"godot_project\" / \"content\" / \"characters\" / \"tables.json\"
        self.traits = self._load()

    def _load(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            with open(self.path, 'r') as f:
                return json.load(f)
        except Exception:
            return {}

    def get_trait_info(self, trait_name: str) -> Dict[str, Any]:
        return self.traits.get(trait_name, {})

_personality_reg = None

def get_personality_registry(root: Path):
    global _personality_reg
    if _personality_reg is None:
        _personality_reg = PersonalityRegistry(root)
    return _personality_reg
