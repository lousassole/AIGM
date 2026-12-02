
"""Loot resolution connecting enemy death to item generation."""
from __future__ import annotations

import json
import random
from pathlib import Path
from typing import Any

import tuning
import items

def resolve_loot(root: Path, table_id: str, seed: str, item_level: int, tuned: dict | None = None) -> list[dict]:
    table_path = root / "godot_project" / "content" / "loot_tables" / f"{table_id}.json"
    if not table_path.exists():
        return []
    
    table = json.loads(table_path.read_text(encoding="utf-8"))
    rng = random.Random(seed)
    rolls = table.get("rolls", 1)
    results = []
    
    for _ in range(rolls):
        entries = table.get("entries", [])
        if not entries:
            continue
            
        selection_mode = table.get("selection_mode", "weighted")
        if selection_mode == "weighted":
            total_weight = sum(e.get("weight", 1.0) for e in entries)
            roll = rng.uniform(0, total_weight)
            current = 0
            chosen_entry = None
            for e in entries:
                current += e.get("weight", 1.0)
                if roll <= current:
                    chosen_entry = e
                    break
            if not chosen_entry:
                chosen_entry = entries[-1]
        else:
            chosen_entry = rng.choice(entries)
            
        if "item" in chosen_entry:
            count = rng.randint(chosen_entry.get("min_count", 1), chosen_entry.get("max_count", 1))
            for _ in range(count):
                results.append(chosen_entry["item"])
        elif "generate" in chosen_entry:
            gen_params = chosen_entry["generate"]
            module = _find_items_module(root, gen_params)
            if module:
                base = gen_params.get("base", "")
                kinds = gen_params.get("kinds", None)
                tier = gen_params.get("tier", "")
                item_seed = f"{seed}_{random.randint(0, tuning.current("loot.seed_range"))}"
                item = items.generate(module, item_level, item_seed, base=base, kinds=kinds, tier=tier, tuned=tuned)
                if item:
                    count = rng.randint(chosen_entry.get("min_count", 1), chosen_entry.get("max_count", 1))
                    for _ in range(count):
                        results.append(item)
                        
    return results

def _find_items_module(root: Path, gen_params: dict) -> dict | None:
    items_dir = root / "godot_project" / "content" / "items"
    if not items_dir.exists():
        return None
    for item_file in items_dir.glob("*.json"):
        with open(item_file, "r", encoding="utf-8") as f:
            module = json.load(f)
            if "base" in gen_params and any(b.get("id") == gen_params["base"] for b in module.get("bases", [])):
                return module
            if "kinds" in gen_params:
                kinds = gen_params["kinds"]
                if any(b.get("kind") in kinds for b in module.get("bases", [])):
                    return module
    return None
