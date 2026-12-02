import random
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from pathlib import Path
import json

@dataclass
class Character:
    char_id: str
    name: str
    race: str
    caste: str
    traits: List[str]
    attributes: Dict[str, int]
    age: int
    is_alive: bool = True
    notability_tags: List[str] = field(default_factory=list)
    skills: Dict[str, float] = field(default_factory=dict)

class CharacterGenerator:
    def __init__(self, root: Path):
        self.root = root
        self.lore_tables_path = root / "content" / "lore" / "tables.json"
        self.load_tables()

    def load_tables(self):
        try:
            with open(self.lore_tables_path, 'r') as f:
                data = json.load(f)
                self.races = data.get("races", {})
                self.traits = data.get("traits", [])
        except Exception:
            # Fallbacks if file is missing
            self.races = {"Human": {}, "Dwarf": {}, "Elf": {}, "Goblin": {}}
            self.traits = ["brave", "cruel", "wise", "ambitious"]

    def generate_character(self, race: Optional[str] = None, caste: Optional[str] = None) -> Character:
        # Pick race if not provided
        if not race:
            race = random.choice(list(self.races.keys()))
            
        # Pick caste/archetype (Simplified from swarm results)
        if not caste:
            caste = random.choice(["worker", "warrior", "noble", "scholar"])
            
        # Generate traits (min 1, max 3)
        num_traits = random.randint(1, 3)
        selected_traits = random.sample(self.traits, num_traits)
        
        # Generate attributes (simulation of DF base attributes)
        # Values are randomized; in full impl, these are modified by race/caste
        attributes = {
            "strength": random.randint(1, 20),
            "intelligence": random.randint(1, 20),
            "agility": random.randint(1, 20),
            "willpower": random.randint(1, 20)
        }
        
        char_id = f"char_{random.randint(1000, 9999)}"
        
        return Character(
            char_id=char_id,
            name=f"{race}_{char_id}", # Placeholder for name generator
            race=race,
            caste=caste,
            traits=selected_traits,
            attributes=attributes,
            age=random.randint(18, 100)
        )

# Singleton
_char_gen = None

def get_character_generator(root: Path):
    global _char_gen
    if _char_gen is None:
        _char_gen = CharacterGenerator(root)
    return _char_gen
