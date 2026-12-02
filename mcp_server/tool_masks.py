from pathlib import Path
import json

class ToolMasks:
    def __init__(self, root: Path):
        self.root = root
        self.path = root / \"content\" / \"tuning\" / \"tool_masks.json\"
        self.masks = self._load()

    def _load(self) -> Dict[str, Any]:
        if not self.path.exists():
            return {}
        try:
            with open(self.path, 'r') as f:
                return json.load(f)
        except Exception:
            return {}

    def get_mask(self, tool_id: str) -> Dict[str, Any]:
        return self.masks.get(tool_id, self.masks.get(\"pickaxe\", {}))

_masks = None

def get_tool_masks(root: Path):
    global _masks
    if _masks is None:
        _masks = ToolMasks(root)
    return _masks
