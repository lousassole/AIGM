from typing import List, Dict, Any, Optional, Tuple
from dataclasses import dataclass, field
from pathlib import Path
import random

@dataclass
class ChronicleAnchor:
    year: int
    site_id: str
    event_type: str
    faction_id: Optional[str]
    description: str
    importance: float  # 0.0 to 1.0
    metadata: Dict[str, Any] = field(default_factory=dict)

class WorldChronicleGenerator:
    def __init__(self, root: Path, seed: Optional[int] = None):
        self.root = root
        self.rng = random.Random(seed)
        self.anchors: List[ChronicleAnchor] = []
        self.factions: Dict[str, Dict[str, Any]] = {}
        self.sites: Dict[str, Dict[str, Any]] = {}

    def simulate_timeline(self, start_year: int, end_year: int, initial_factions: List[str]):
        """
        Simulates a historical timeline from start_year to end_year.
        Generates site creations and factional shifts.
        """
        for faction_id in initial_factions:
        Simulates a historical timeline from start_year to end_year.
        Generates site creations and factional shifts.
        \"\"\"
        for faction_id in initial_factions:
            self.factions[faction_id] = {
                \"power\": 1.0,
                \"influence\": 1.0,
                \"territories\": []
            }

        for year in range(start_year, end_year):
            self._simulate_year(year)

    def _simulate_year(self, year: int):
        # 1. Site Creation: Factions may establish new sites
        for faction_id, data in list(self.factions.items()):
            if self.rng.random() < 0.1 * data[\"power\"]:
                self._create_site(year, faction_id)

        # 2. Factional Shifts: Power dynamics, wars, alliances, or collapses
        if self.rng.random() < 0.05:
            self._simulate_shift(year)

    def _create_site(self, year: int, faction_id: str):
        site_id = f\"site_{self.rng.getrandbits(32)}\"
        site_name = f\"Settlement of {self.rng.choice(['Dawn', 'Iron', 'Mist', 'Gold'])} {self.rng.randint(1, 100)}\"
        
        self.sites[site_id] = {
            \"name\": site_name,
            \"founder\": faction_id,
            \"year\": year,
            \"status\": \"active\"
        }
        self.factions[faction_id][\"territories\"].append(site_id)
        
        anchor = ChronicleAnchor(
            year=year,
            site_id=site_id,
            event_type=\"FOUNDATION\",
            faction_id=faction_id,
            description=f\"{site_name} was founded by {faction_id}.\",
            importance=self.rng.uniform(0.1, 0.4)
        )
        self.anchors.append(anchor)

    def _simulate_shift(self, year: int):
        if len(self.factions) < 2:
            return

        f1, f2 = self.rng.sample(list(self.factions.keys()), 2)
        shift_type = self.rng.choice([\"CONQUEST\", \"ALLIANCE\", \"DECLINE\"])
        
        if shift_type == \"CONQUEST\":
            # f1 takes a site from f2
            f2_sites = self.factions[f2][\"territories\"]
            if f2_sites:
                site_id = self.rng.choice(f2_sites)
                f2_sites.remove(site_id)
                self.factions[f1][\"territories\"].append(site_id)
                self.sites[site_id][\"founder\"] = f1
                
                anchor = ChronicleAnchor(
                    year=year,
                    site_id=site_id,
                    event_type=\"CONQUEST\",
                    faction_id=f1,
                    description=f\"Faction {f1} conquered {self.sites[site_id]['name']} from {f2}.\",
                    importance=self.rng.uniform(0.4, 0.8)
                )
                self.anchors.append(anchor)
        
        elif shift_type == \"ALLIANCE\":
            anchor = ChronicleAnchor(
                year=year,
                site_id=\"WORLD\",
                event_type=\"ALLIANCE\",
                faction_id=None,
                description=f\"Factions {f1} and {f2} formed a historic alliance.\",
                importance=self.rng.uniform(0.3, 0.6)
            )
            self.anchors.append(anchor)
            
        elif shift_type == \"DECLINE\":
            target = self.rng.choice([f1, f2])
            self.factions[target][\"power\"] *= 0.8
            anchor = ChronicleAnchor(
                year=year,
                site_id=\"WORLD\",
                event_type=\"DECLINE\",
                faction_id=target,
                description=f\"Faction {target} entered a period of decline.\",
                importance=self.rng.uniform(0.2, 0.5)
            )
            self.anchors.append(anchor)

    def get_anchors(self) -> List[ChronicleAnchor]:
        return sorted(self.anchors, key=lambda x: x.year)
