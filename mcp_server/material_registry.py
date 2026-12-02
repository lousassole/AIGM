import re
from pathlib import Path
from typing import Any, Dict, Optional

class MaterialRegistry:
    def __init__(self, data_root: Path):
        self.data_root = data_root
        self.materials: Dict[str, Dict[str, Any]] = {}
        self.templates: Dict[str, Dict[str, Any]] = {}
        
        # Fail-safe manual overrides for critical foundation materials
        self.manual_overrides = {
            "GRANITE": {"IGNEOUS_INTRUSIVE": True, "SOLID_DENSITY": 2700},
            "AIR": {"is_gas": True, "SOLID_DENSITY": 0}
        }
        
        self._load_templates()
        self._load_materials()

    def _parse_block(self, lines: list[str]) -> Dict[str, Any]:
        props = {}
        for line in lines:
            line = line.strip()
            if not line:
                continue
            
            match = re.search(r'\\[([^\\]:]+)(?::([^\\]]*))?\\]', line)
            if match:
                key = match.group(1).strip()
                val = match.group(2).strip() if match.group(2) else True
                props[key] = val
        return props
        return props

    def _load_templates(self):
        # Load templates from the data root to ensure symmetry with DF
        template_path = self.data_root / "vanilla" / "vanilla_materials" / "objects" / "material_template_default.txt"
        if template_path.exists():
            content = template_path.read_text(encoding='utf-8')
            current_tpl = None
            for line in content.splitlines():
                line = line.strip()
                if not line: continue
                if line.startswith('[TEMPLATE:'):
                    name_end = line.find(']')
                    if name_end != -1:
                        current_tpl = line[10:name_end].strip()
                        self.templates[current_tpl] = {}
                elif current_tpl and line.startswith('[') and line.endswith(']'):
                    inner = line[1:-1]
                    if ':' in inner:
                        key, val = inner.split(':', 1)
                        self.templates[current_tpl][key.strip()] = val.strip()
                    else:
                        self.templates[current_tpl][inner.strip()] = True

    def _load_materials(self):
        path = self.data_root / "vanilla" / "vanilla_materials" / "objects" / "inorganic_stone_layer.txt"
        if not path.exists():
            return

        content = path.read_text(encoding='utf-8')
        current_mat = None
        
        for line in content.splitlines():
            line = line.strip()
            if not line:
                continue
            
            if line.startswith('[INORGANIC:'):
                name_end = line.find(']')
                if name_end != -1:
                    current_mat = line[11:name_end].strip()
                    self.materials[current_mat] = {}
            elif current_mat and line.startswith('[') and line.endswith(']'):
                # Extract key and value from [KEY:VALUE] or [KEY]
                inner = line[1:-1]
                if ':' in inner:
                    key, val = inner.split(':', 1)
                    self.materials[current_mat][key.strip()] = val.strip()
                else:
                    self.materials[current_mat][inner.strip()] = Trueinue
            
                    if line.startswith('[INORGANIC:'):
                        name_end = line.find(']')
                        if name_end != -1:
                            current_mat = line[11:name_end].strip()
                            self.materials[current_mat] = {}
                    elif current_mat and line.startswith('[') and line.endswith(']'):
                        # Extract key and value from [KEY:VALUE] or [KEY]
                        inner = line[1:-1]
                        if ':' in inner:
                            key, val = inner.split(':', 1)
                            self.materials[current_mat][key.strip()] = val.strip()
                        else:
                            self.materials[current_mat][inner.strip()] = True
            name_part = lines[0].split(']')
            if not name_part:
                continue
            name = name_part[0].strip()
            
            props = self._parse_block(lines)
            
            # Resolve Template inheritance
            template_name = props.get('USE_MATERIAL_TEMPLATE')
            if template_name in self.templates:
                final_props = self.templates[template_name].copy()
                final_props.update(props)
                self.materials[name] = final_props
            else:
                self.materials[name] = props

    def get_property(self, material: str, prop: str) -> Any:
        mat = self.materials.get(material)
        if not mat:
            return None
        return mat.get(prop)

    def get_material(self, material: str) -> Optional[Dict[str, Any]]:
        mat = self.materials.get(material)
        if mat is None or not mat:
            return self.manual_overrides.get(material)
        return mat

# Singleton for the server
_registry = None

def get_registry(root: Path):
    global _registry
    if _registry is None:
        _registry = MaterialRegistry(root)
    return _registry
