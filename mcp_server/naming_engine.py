import random
from pathlib import Path
from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass

@dataclass
class CultureNamingData:
    prefixes: List[str]
    suffixes: List[str]
    common_names: List[str]
    adjectives: List[str]

class ProceduralNamingEngine:
    def __init__(self, root: Path):
        self.root = root
        # Culture data could be moved to a JSON file in content/lore/ later.
        # For now, we embed base data to ensure the engine is functional.
        self.cultures: Dict[str, CultureNamingData] = {
            "Human": CultureNamingData(
                prefixes=["Al", "Be", "Ce", "Der", "El", "Fa", "Ga", "Ha"],
                suffixes=["ric", "mond", "win", "don", "ton", "lyn", "den"],
                common_names=["John", "Mary", "James", "Emma", "Robert", "Olivia"],
                adjectives=["Bold", "Fair", "Grim", "Swift", "Wise", "Stern"]
            ),
            "Dwarf": CultureNamingData(
                prefixes=["Thor", "Bari", "Dwal", "Gim", "Hald", "Kora", "Thra"],
                suffixes=["in", "li", "mur", "nor", "rim", "dur", "bor"],
                common_names=["Gloin", "Balin", "Dwalin", "Kili", "Fili"],
                adjectives=["Stout", "Iron", "Deep", "Stone", "Hardy", "Ancient"]
            ),
            "Elf": CultureNamingData(
                prefixes=["Aer", "Ela", "Syl", "Val", "Thal", "Lyr", "Olo"],
                suffixes=["ion", "iel", "andir", "wyn", "ath", "ia", "oris"],
                common_names=["Legolas", "Galadriel", "Elrond", "Arwen", "Celeborn"],
                adjectives=["Ethereal", "Ageless", "Silver", "Bright", "Lithe", "Ancient"]
            ),
            "Goblin": CultureNamingData(
                prefixes=["Grib", "Zog", "Kruk", "Sneek", "Mog", "Plip", "Vix"],
                suffixes=["it", "og", "ux", "ick", "ash", "ip", "ot"],
                common_names=["Snot", "Grum", "Zippy", "Krog", "Bazz"],
                adjectives=["Sneaky", "Greedy", "Ragged", "Vile", "Quick", "Mean"]
            ),
        }
        self.default_culture = "Human"

    def _get_culture(self, culture: Optional[str]) -> str:
        return culture if culture in self.cultures else self.default_culture

    def generate_name(self, culture: Optional[str] = None) -> str:
        """Generates a procedural name based on the provided culture."""
        cult_id = self._get_culture(culture)
        data = self.cultures[cult_id]
        
        # 70% chance of a generated name, 30% chance of a common name
        if random.random() < 0.7:
            prefix = random.choice(data.prefixes)
            suffix = random.choice(data.suffixes)
            return f"{prefix}{suffix}"
        else:
            return random.choice(data.common_names)

    def generate_entity_name(self, entity_type: str, culture: Optional[str] = None, material: Optional[str] = None) -> str:
        """
        Generates a name for an entity (city, clan, item).
        Supports material-based descriptors.
        """
        cult_id = self._get_culture(culture)
        data = self.cultures[cult_id]
        
        name = self.generate_name(culture)
        
        if entity_type == "city":
            # Cities often have suffixes like -burg, -town, -hold
            city_suffixes = {
                "Human": ["burg", "town", "field", "port"],
                "Dwarf": ["hold", "deep", "peak", "forge"],
                "Elf": ["vale", "wood", "spire", "glade"],
                "Goblin": ["pit", "slum", "hole", "camp"],
            }
            suffix = random.choice(city_suffixes.get(cult_id, ["town"]))
            name = f"{name}{suffix}"
        
        elif entity_type == "clan":
            adj = random.choice(data.adjectives)
            name = f"The {adj} {name}"
        
        elif entity_type == "item":
            if material:
                # Material descriptors are prioritized
                name = f"{material} {name}"
            else:
                adj = random.choice(data.adjectives)
                name = f"{adj} {name}"
                
        return name

# Singleton
_engine = None

def get_naming_engine(root: Path):
    global _engine
    if _engine is None:
        _engine = ProceduralNamingEngine(root)
    return _engine
