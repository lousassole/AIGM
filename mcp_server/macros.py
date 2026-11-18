"""Macros: reusable autopilot step lists for NPC avatars, authored like blueprints.

A macro (content/macros/<macro_id>.json) has parameters and ordered steps. An agent starts one with
the run_macro action and parameters; Godot's GMAgents runs it frame by frame. The agent's own move
or steer pauses the macro, which then resumes. Specials available in steps: $self, $origin_x,
$origin_y (where the avatar stood when the macro started).

Macros nest: a run_macro step runs another macro and continues when it finishes. A step's for_seconds,
until_event, or timeout bounds the nested macro, so a looping macro can run nested. Nesting must not be
circular (a macro may loop, but may not run itself directly or through others), and it goes tuning.current("agents.max_macro_depth") deep.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
import tuning

STEP_ACTIONS = ("move", "navigate_to", "speak", "attack", "observe", "wait", "steer", "routine", "interact", "run_macro")
ROUTINE_KINDS = ("follow", "patrol", "guard_area", "wander", "flee", "none")
TIMED = ("move", "navigate_to", "wait", "steer")
PARAM_TYPES = ("number", "string", "entity", "boolean")
SPECIALS = ("self", "origin_x", "origin_y")
_ID = re.compile(r"^[a-z][a-z0-9_]{1,40}$")
_REF = re.compile(r"\$([a-z_][a-z0-9_]*)")


class MacroError(ValueError):
    pass


def macro_dir(root: Path) -> Path:
    return Path(root) / "content" / "macros"


def _refs(value: Any) -> set[str]:
    if isinstance(value, str):
        return set(_REF.findall(value))
    if isinstance(value, list):
        return set().union(*(_refs(v) for v in value)) if value else set()
    if isinstance(value, dict):
        return set().union(*(_refs(v) for v in value.values())) if value else set()
    return set()


def nested_ids(macro: dict) -> list[str]:
    """Macro ids a definition runs through its run_macro steps."""
    return [str(step["args"].get("macro_id", "")) for step in macro.get("steps", [])
            if isinstance(step, dict) and step.get("do") == "run_macro" and isinstance(step.get("args"), dict)]


def nesting_problems(root: Path, macro: dict) -> list[str]:
    """Unknown nested macros, circular nesting, or nesting deeper than tuning.current("agents.max_macro_depth"), with `macro` as it would be saved."""
    stored = {m["macro_id"]: m for m in (_load(p) for p in sorted(macro_dir(root).glob("*.json")) if macro_dir(root).is_dir())}
    stored[macro["macro_id"]] = macro
    errors: list[str] = []

    def walk(mid: str, path: list[str]) -> int:
        if mid in path:
            errors.append("circular macros: " + " > ".join(path[path.index(mid):] + [mid]))
            return 0
        if mid not in stored:
            errors.append(f"{path[-1]} runs unknown macro {mid!r}")
            return 0
        return 1 + max((walk(child, path + [mid]) for child in nested_ids(stored[mid])), default=0)

    if walk(macro["macro_id"], []) > tuning.current("agents.max_macro_depth"):
        errors.append(f"macros nest deeper than {tuning.current("agents.max_macro_depth")}")
    return list(dict.fromkeys(errors))


def _load(p: Path) -> dict:
    data = json.loads(p.read_text(encoding="utf-8"))
    return {**data, "macro_id": data.get("macro_id", p.stem)}


def validate(macro: Any, root: Path | None = None) -> list[str]:
    """Problems with a macro definition. An empty list means it can run. With `root`, also checks nesting against
    the stored macros."""
    if not isinstance(macro, dict):
        return ["a macro is a JSON object"]
    errors: list[str] = []
    if not _ID.match(str(macro.get("macro_id", ""))):
        errors.append("macro_id must be 2-41 lowercase letters, digits, or underscores, starting with a letter")
    params = macro.get("params", {})
    if not isinstance(params, dict):
        errors.append("params must be an object")
        params = {}
    for name, spec in params.items():
        if not re.fullmatch(r"[a-z_][a-z0-9_]*", name) or name in SPECIALS:
            errors.append(f"param {name!r}: invalid or reserved name")
        if not isinstance(spec, dict) or spec.get("type") not in PARAM_TYPES:
            errors.append(f"param {name!r}: type must be one of {PARAM_TYPES}")
    steps = macro.get("steps")
    if not isinstance(steps, list) or not 1 <= len(steps) <= tuning.current("agents.max_macro_steps"):
        return errors + [f"steps must be a list of 1 to {tuning.current("agents.max_macro_steps")} steps"]
    known = set(params) | set(SPECIALS)
    takes_time = False
    for i, step in enumerate(steps, 1):
        where = f"step {i}"
        if not isinstance(step, dict) or not isinstance(step.get("do"), str):
            errors.append(f"{where}: needs \"do\"")
            continue
        do, args = step["do"], step.get("args", {})
        if do == "stop":
            errors.append(f"{where}: stop is not allowed inside a macro")
        elif do not in STEP_ACTIONS:
            errors.append(f"{where}: unknown action {do!r}; games may add executors, but the starter knows {STEP_ACTIONS}")
        if not isinstance(args, dict):
            errors.append(f"{where}: args must be an object")
            continue
        if do == "routine":
            if args.get("kind") not in ROUTINE_KINDS:
                errors.append(f"{where}: routine kind must be one of {ROUTINE_KINDS}")
            if "for_seconds" in step or "until_event" in step:
                takes_time = True
        if do in TIMED or do == "run_macro":
            takes_time = True
        if do == "run_macro":
            if not _ID.match(str(args.get("macro_id", ""))):
                errors.append(f"{where}: run_macro needs a literal macro_id")
            if not isinstance(args.get("params", {}), dict):
                errors.append(f"{where}: run_macro params must be an object")
        if do == "wait" and not isinstance(args.get("seconds", 1), (int, float, str)):
            errors.append(f"{where}: wait needs seconds")
        if "until_event" in step and not isinstance(step["until_event"], str):
            errors.append(f"{where}: until_event must be an event name")
        missing = _refs(step) - known
        if missing:
            errors.append(f"{where}: undefined parameter(s) {sorted(missing)}")
    for name, spec in params.items():
        if isinstance(spec, dict) and _refs(spec.get("default")) - set(SPECIALS):
            errors.append(f"param {name!r}: a default may reference only {SPECIALS}")
    if macro.get("loop") and not takes_time:
        errors.append("a looping macro needs a step that takes time (move, wait, steer, run_macro, or a held routine)")
    if root is not None and not errors:
        errors += nesting_problems(root, macro)
    return errors


def list_macros(root: Path) -> list[dict]:
    d = macro_dir(root)
    out = []
    for p in sorted(d.glob("*.json")) if d.is_dir() else []:
        m = _load(p)
        out.append({"macro_id": m.get("macro_id", p.stem), "description": m.get("description", ""),
                    "params": {k: {"type": v.get("type"), "required": "default" not in v}
                               for k, v in (m.get("params") or {}).items() if isinstance(v, dict)},
                    "loop": bool(m.get("loop", False))})
    return out


def get(root: Path, macro_id: str) -> dict:
    if not _ID.match(str(macro_id)):
        raise MacroError(f"Invalid macro id: {macro_id}")
    p = macro_dir(root) / f"{macro_id}.json"
    if not p.exists():
        raise MacroError(f"Unknown macro: {macro_id}")
    return json.loads(p.read_text(encoding="utf-8"))


def save(root: Path, macro: dict, role: str, overwrite: bool = False) -> dict:
    """Store a macro. Authoring belongs to the gm and coding roles; agents run macros, they do not write them."""
    if role not in ("gm", "coding"):
        raise PermissionError("Only the gm or coding role saves macros")
    errors = validate(macro, root)
    if errors:
        raise MacroError("; ".join(errors))
    p = macro_dir(root) / f"{macro['macro_id']}.json"
    if p.exists() and not overwrite:
        raise MacroError(f"Macro {macro['macro_id']} exists; pass overwrite=true to replace it")
    data = {**macro, "version": int(json.loads(p.read_text())["version"]) + 1 if p.exists() else 1}
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)
    return data
