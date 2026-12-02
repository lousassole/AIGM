from dataclasses import dataclass
from typing import Dict, Tuple, List, Any, Optional
from pathlib import Path
import json

@dataclass
class BlockShape:
    shape_id: str
    # bitmask of 4096 bits representing the shape (stored as hex string)
    mask_data: str 
    name: str
    is_standard: bool = True

class ShapeRegistry:
    def __init__(self, root: Path):
        self.root = root
        self.manifest_path = root / "content" / "shapes" / "shape_manifest.json"
        self.shapes: Dict[str, BlockShape] = self._load_shapes()

    def _load_shapes(self) -> Dict[str, BlockShape]:
        if not self.manifest_path.exists():
            return self._get_defaults()
        try:
            with open(self.manifest_path, 'r') as f:
                data = json.load(f)
                return {k: BlockShape(**v) for k, v in data.items()}
        except Exception:
            return self._get_defaults()

    def _get_defaults(self) -> Dict[str, BlockShape]:
        # Mock shapes for foundation.
        return {
            "slope_north": BlockShape("slope_north", "0x...", "North Slope"),
            "stair_up": BlockShape("stair_up", "0x...", "Step"),
            "semicircle": BlockShape("semicircle", "0x...", "Arch")
        }

    def add_shape(self, shape: BlockShape):
        self.shapes[shape.shape_id] = shape
        self.save_manifest()

    def save_manifest(self):
        self.manifest_path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.manifest_path, 'w') as f:
            # Convert dataclasses to dicts for JSON
            json.dump({k: vars(v) for k, v in self.shapes.items()}, f, indent=2)

# Singleton for the server
_shape_reg = None

def get_shape_registry(root: Path):
    global _shape_reg
    if _shape_reg is None:
        _shape_reg = ShapeRegistry(root)
    return _shape_reg
