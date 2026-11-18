"""Rules modules: pieces of game rules the GM writes and sheet systems pick (see docs/RULES_MODULES.md).

A module is one JSON file at content/rules/<kind>/<module_id>.json with {module_id, kind, format, name,
description, ...}. A sheet system names the modules it uses: "modules": {"effects": "...", "items": "..."}.
Kinds:
- effects: the library of magic effects that items, spells, potions, and enchantments draw on.
- items: item tiers, base items and their art, affixes, uniques, identification, and durability.
- inventory: the grid items sit on, how they turn, carry weight, bags, and container sizes.
- magic: what casting spends, schools, spell parameters, delivery, cost and chance, spellmaking, and spells.
- combat: d20-style attack rolls, armor class, damage, criticals, advantage, proficiency, saves, and conditions.
- progression: skills that rise with use.
- rest: resting, and what it restores.
- crafting: alchemy and enchanting.
- actions: world objects and timed actions with tools.
- needs: hunger, thirst, fatigue, and food.
- construction: pieces built on the region grid.
Each feature a module offers has its own `enabled` switch, so a campaign turns it off without deleting it.
Only the gm and coding roles save modules.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

KINDS = ("effects", "items", "inventory", "magic", "combat", "progression", "rest", "crafting", "actions", "needs", "construction")
_ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")


class RulesError(ValueError):
    pass


def _dir(root: Path, kind: str) -> Path:
    if kind not in KINDS:
        raise RulesError(f"kind must be one of {KINDS}")
    return Path(root) / "content" / "rules" / kind


def path(root: Path, kind: str, module_id: str) -> Path:
    if not _ID.match(str(module_id)):
        raise RulesError("module_id must be lowercase letters, digits, underscores")
    return _dir(root, kind) / f"{module_id}.json"


def get(root: Path, kind: str, module_id: str) -> dict:
    p = path(root, kind, module_id)
    if not p.exists():
        raise RulesError(f"no {kind} module {module_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def list_modules(root: Path, kind: str = "") -> list[dict]:
    out = []
    for k in ([kind] if kind else KINDS):
        d = _dir(root, k)
        for p in sorted(d.glob("*.json")) if d.exists() else []:
            m = json.loads(p.read_text(encoding="utf-8"))
            out.append({"kind": k, "module_id": m.get("module_id", p.stem), "name": m.get("name", ""), "description": m.get("description", "")})
    return out


def used_by(root: Path, kind: str, module_id: str) -> list[dict]:
    """The sheet systems that name this module."""
    systems = Path(root) / "content" / "characters" / "systems"
    out = []
    for p in sorted(systems.glob("*.json")) if systems.exists() else []:
        s = json.loads(p.read_text(encoding="utf-8"))
        if (s.get("modules") or {}).get(kind) == module_id:
            out.append(s)
    return out


def validate(root: Path, kind: str, module: Any) -> list[str]:
    import items  # late import: items -> rules_modules
    if kind not in KINDS:
        return [f"kind must be one of {KINDS}"]
    if not isinstance(module, dict):
        return ["a rules module is a JSON object"]
    errors = []
    if not _ID.match(str(module.get("module_id", ""))):
        errors.append("module_id must be lowercase letters, digits, underscores")
    if module.get("kind") != kind:
        errors.append(f"kind must be {kind!r}")
    if module.get("format") != 1:
        errors.append("format must be 1")
    if not isinstance(module.get("name", ""), str) or not 1 <= len(module.get("name", "")) <= 60:
        errors.append("name must be 1 to 60 characters")
    if errors:
        return errors
    import inventory
    systems = used_by(root, kind, module["module_id"])
    if kind == "effects":
        return items.validate_effects(module, systems)
    if kind == "inventory":
        return inventory.validate_inventory(module, systems)
    if kind == "combat":
        import combat
        return combat.validate_module(module, systems)
    if kind == "progression":
        import progression
        return progression.validate_progression(module, systems)
    if kind == "construction":
        import construction
        try:
            items_modules = [get(root, "items", str((s.get("modules") or {}).get("items"))) for s in systems if (s.get("modules") or {}).get("items")]
        except RulesError as exc:
            return [f"items: {exc}"]
        return construction.validate_module(module, systems, items_modules) + _input_errors(root, systems, construction_override=module)
    if kind == "needs":
        import needs
        try:
            items_modules = [get(root, "items", str((s.get("modules") or {}).get("items"))) for s in systems if (s.get("modules") or {}).get("items")]
        except RulesError as exc:
            return [f"items: {exc}"]
        return needs.validate_module(module, systems, items_modules, _conditions_of(root, systems))
    if kind == "actions":
        import actions
        try:
            items_modules = [get(root, "items", str((s.get("modules") or {}).get("items"))) for s in systems if (s.get("modules") or {}).get("items")]
        except RulesError as exc:
            return [f"items: {exc}"]
        return actions.validate_module(module, systems, items_modules, _construction_of(root, systems)) + _input_errors(root, systems, actions_override=module)
    if kind == "rest":
        import progression
        extra = set()
        for s in systems:
            mid = (s.get("modules") or {}).get("magic")
            if mid:
                rid = str((get(root, "magic", mid).get("resource") or {}).get("id", ""))
                extra |= {rid, f"{rid}_max"} if rid else set()
        extra |= {"near_fire", "near_bed"}
        for sy in systems:
            mid = (sy.get("modules") or {}).get("items")
            if mid:
                try:
                    extra |= items.tool_names(get(root, "items", mid))
                except RulesError:
                    pass
        return progression.validate_rest(module, systems, extra)
    try:
        effects = get(root, "effects", str(module.get("effects", "")))
    except RulesError as exc:
        return [f"effects: {exc}"]
    if kind == "magic":
        import magic
        return magic.validate_module(module, effects, systems)
    if kind == "crafting":
        import crafting
        try:
            items_modules = [get(root, "items", str((s.get("modules") or {}).get("items"))) for s in systems if (s.get("modules") or {}).get("items")]
        except RulesError as exc:
            return [f"items: {exc}"]
        return crafting.validate_module(module, effects, systems, items_modules, _actions_of(root, systems))
    try:
        effects = get(root, "effects", str(module.get("effects", "")))
    except RulesError as exc:
        return [f"effects: {exc}"]
    errors = items.validate_items(module, effects, systems) + inventory.check_art(root, module, _inventories_of(root, systems))
    tools = module.get("tools") or {}
    if tools and systems:  # uses depend on the modules of the systems that use it
        need = tools.get("min_uses", 1)
        if not (isinstance(need, int) and need >= 0):
            errors.append("tools.min_uses must be a whole number, 0 or more")
        else:
            text = formulas_text(root, systems, module)
            import actions
            used = set().union(*[actions.tool_functions_used(a) for a in _actions_of(root, systems)]) if systems else set()
            for bid, u in items.tool_uses(module, text, used).items():
                if len(u) < need:
                    errors.append(f"tool {bid} has {len(u)} use{'' if len(u) == 1 else 's'} ({', '.join(u) or 'none'}); every tool needs {need} (tools.min_uses)")
    import crafting  # no dead-end crafting inputs (docs/CRAFTING.md)
    for s in systems:
        cid = (s.get("modules") or {}).get("crafting")
        if cid:
            try:
                cm = get(root, "crafting", cid)
                errors += crafting.stub_errors(cm, [module], _actions_of(root, [s])) + crafting.recipe_errors(cm, [module])
            except RulesError:
                pass
    return errors


def _conditions_of(root: Path, systems: list[dict]) -> set | None:
    """Condition ids every system's combat module defines; None when none has one."""
    found = None
    for sy in systems:
        mid = (sy.get("modules") or {}).get("combat")
        if mid:
            try:
                ids = {c.get("id") for c in get(root, "combat", str(mid)).get("conditions", [])}
            except RulesError:
                continue
            found = ids if found is None else found & ids
    return found


def _construction_of(root: Path, systems: list[dict]) -> list[dict]:
    out = []
    for sy in systems:
        mid = (sy.get("modules") or {}).get("construction")
        if mid:
            try:
                out.append(get(root, "construction", str(mid)))
            except RulesError:
                pass
    return out


def _actions_of(root: Path, systems: list[dict], actions_override: dict | None = None, construction_override: dict | None = None) -> list[dict]:
    """Actions modules of the systems, plus their construction pieces as build actions (construction.as_actions)."""
    import construction
    out = []
    for sy in systems:
        mods = sy.get("modules") or {}
        if actions_override is not None and mods.get("actions"):
            out.append(actions_override)
        elif mods.get("actions"):
            try:
                out.append(get(root, "actions", str(mods["actions"])))
            except RulesError:
                pass
        if construction_override is not None and mods.get("construction"):
            out.append(construction.as_actions(construction_override))
        elif mods.get("construction"):
            try:
                out.append(construction.as_actions(get(root, "construction", str(mods["construction"]))))
            except RulesError:
                pass
    return out


def _input_errors(root: Path, systems: list[dict], actions_override: dict | None = None, construction_override: dict | None = None) -> list[str]:
    """Dead-end crafting inputs, with an actions module about to replace the saved one."""
    import crafting
    errors = []
    for sy in systems:
        mods = sy.get("modules") or {}
        if not (mods.get("crafting") and mods.get("items")):
            continue
        acts = _actions_of(root, [sy], actions_override, construction_override)
        try:
            errors += crafting.stub_errors(get(root, "crafting", mods["crafting"]), [get(root, "items", mods["items"])], acts)
        except RulesError:
            pass
    return errors


def formulas_text(root: Path, systems: list[dict], items_module: dict | None = None) -> str:
    """Every module the systems use, as JSON text: where tool_<function> names would appear."""
    parts = [json.dumps(items_module)] if items_module else []
    for sy in systems:
        for kind, mid in (sy.get("modules") or {}).items():
            if kind == "items" and items_module:
                continue
            try:
                parts.append(json.dumps(get(root, kind, str(mid))))
            except RulesError:
                pass
    return "\n".join(parts)


def _inventories_of(root: Path, systems: list[dict]) -> list[dict]:
    out = []
    for s in systems:
        mid = (s.get("modules") or {}).get("inventory")
        if mid:
            try:
                out.append(get(root, "inventory", str(mid)))
            except RulesError:
                pass
    return out


def save(root: Path, kind: str, module: dict, role: str, overwrite: bool = False) -> dict:
    """Rules modules are rules: only the gm and coding roles change them."""
    if role not in ("gm", "coding"):
        raise PermissionError("Only the gm or coding role saves rules modules")
    errors = validate(root, kind, module)
    if errors:
        raise RulesError("; ".join(errors))
    p = path(root, kind, module["module_id"])
    if p.exists() and not overwrite:
        raise RulesError(f"{module['module_id']} exists; pass overwrite=true")
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(module, indent=1) + "\n", encoding="utf-8")
    return {"saved": module["module_id"], "kind": kind, "used_by": [s.get("system_id") for s in used_by(root, kind, module["module_id"])]}


def validate_system_modules(root: Path, system: dict) -> list[str]:
    """Problems with a sheet system's `modules` block: every named module must exist and fit the system."""
    mods = system.get("modules")
    if mods is None:
        return []
    if not isinstance(mods, dict) or set(mods) - set(KINDS):
        return [f"modules maps {KINDS} to module ids"]
    import items
    errors = []
    loaded = {}
    for kind, mid in mods.items():
        try:
            loaded[kind] = get(root, kind, str(mid))
        except RulesError as exc:
            errors.append(f"modules.{kind}: {exc}")
    if "effects" in loaded:
        errors += [f"modules.effects: {e}" for e in items.validate_effects(loaded["effects"], [system])]
    if "items" in loaded:
        if "effects" in loaded and loaded["items"].get("effects") != loaded["effects"].get("module_id"):
            errors.append("modules.items draws on a different effects module than modules.effects")
        try:
            fx = get(root, "effects", str(loaded["items"].get("effects", "")))
            errors += [f"modules.items: {e}" for e in items.validate_items(loaded["items"], fx, [system])]
        except RulesError as exc:
            errors.append(f"modules.items: {exc}")
    if "inventory" in loaded:
        import inventory
        errors += [f"modules.inventory: {e}" for e in inventory.validate_inventory(loaded["inventory"], [system])]
        if "items" in loaded:
            errors += [f"modules.items: {e}" for e in inventory.check_art(root, loaded["items"], [loaded["inventory"]])]
    if "combat" in loaded:
        import combat
        errors += [f"modules.combat: {e}" for e in combat.validate_module(loaded["combat"], [system])]
        errors += combat.validate_proficiencies(system, loaded["combat"])
    if "magic" in loaded:
        import magic
        if "effects" in loaded and loaded["magic"].get("effects") != loaded["effects"].get("module_id"):
            errors.append("modules.magic draws on a different effects module than modules.effects")
        try:
            fx = get(root, "effects", str(loaded["magic"].get("effects", "")))
            errors += [f"modules.magic: {e}" for e in magic.validate_module(loaded["magic"], fx, [system])]
            known = {sp.get("id") for sp in loaded["magic"].get("spells", [])}
            for a in system.get("archetypes", []):
                for sp in a.get("spells", []):
                    if sp not in known:
                        errors.append(f"archetype {a.get('id')}: spell {sp} is not in {loaded['magic'].get('module_id')}")
        except RulesError as exc:
            errors.append(f"modules.magic: {exc}")
    if "needs" in loaded:
        import needs
        cond = {c.get("id") for c in loaded["combat"].get("conditions", [])} if "combat" in loaded else None
        errors += [f"modules.needs: {e}" for e in needs.validate_module(loaded["needs"], [system], [loaded["items"]] if "items" in loaded else [], cond)]
    if "construction" in loaded:
        import construction
        errors += [f"modules.construction: {e}" for e in construction.validate_module(loaded["construction"], [system], [loaded["items"]] if "items" in loaded else [])]
    if "actions" in loaded:
        import actions
        errors += [f"modules.actions: {e}" for e in actions.validate_module(loaded["actions"], [system], [loaded["items"]] if "items" in loaded else [],
                                                                              [loaded["construction"]] if "construction" in loaded else [])]
    if "crafting" in loaded:
        import crafting
        try:
            fx = get(root, "effects", str(loaded["crafting"].get("effects", "")))
            errors += [f"modules.crafting: {e}" for e in crafting.validate_module(loaded["crafting"], fx, [system], [loaded["items"]] if "items" in loaded else [],
                                                                                  _actions_of(root, [system]))]
        except RulesError as exc:
            errors.append(f"modules.crafting: {exc}")
    return errors
