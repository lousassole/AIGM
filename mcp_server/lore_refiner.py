from typing import Dict, Any, Optional
from pathlib import Path
from .lore_filter import RawEvent, RefinedLore, get_lore_filter

class LoreRefiner:
    def __init__(self, root: Path):
        self.root = root
        self.filter = get_lore_filter(root)

    def construct_refinement_prompt(self, event: RawEvent, sector_context: str) -> str:
        """
        Constructs a prompt to turn a raw historical event into narrative lore.
        """
        return (
            f"SYSTEM: You are the World Historian. Transform the following raw world-event 'into actual lore' in a style that is evocative, historical, and grounded in the setting.\\n\\n"
            f"RAW EVENT: {event}\\n"
            f"CONTEXT: This occurred in {sector_context}.\\n"
            f"TASK: Rewrite this event as a brief, interesting historical record. Avoid AI-isms. Focus on the impact and the legacy of the participants."
        )

    def refine(self, event: RawEvent, narrative: str, commentary: str = None) -> RefinedLore:
        """
        Registers the refined output from the GM back into the manifest.
        """
        return self.filter.refine_event(event, narrative, commentary)

# Singleton for the server
_refiner = None

def get_lore_refiner(root: Path):
    global _refiner
    if _refiner is None:
        _refiner = LoreRefiner(root)
    return _refiner
