"""Input action definitions and Steam Input manifest generation.

content/input/actions.json is the single source. It drives the Godot InputMap fallback and the
Steam Input "In Game Actions" (IGA) manifest, so both sides always name the same actions.
Steam requires action names to be unique across every set, and the names double as Godot action names.
"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
import tuning

NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
BINDING = re.compile(r"^(key:(?:(?:Ctrl|Shift|Alt|Meta)\+){0,4}[A-Za-z0-9_ ]{1,24}|mouse:[1-9]|button:\d{1,2}|axis:\d:-?1)$")
DIRECTIONS = ("left", "right", "up", "down")
STICK_MODES = ("joystick_move", "absolute_mouse")
SECTIONS = ("sticks", "triggers", "buttons")


class InputError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors[:8]) + (f" (+{len(errors) - 8} more)" if len(errors) > 8 else ""))


def _path(root: Path) -> Path:
    return root / "content" / "input" / "actions.json"


def load(root: Path) -> dict[str, Any]:
    return json.loads(_path(root).read_text(encoding="utf-8"))


def _bindings(value: Any, where: str, errors: list[str]) -> None:
    if not isinstance(value, list):
        errors.append(f"{where}: must be a list")
        return
    for item in value:
        if not isinstance(item, str) or not BINDING.fullmatch(item):
            errors.append(f"{where}: invalid binding {item!r} (use key:W, key:Ctrl+S, mouse:1, button:0, axis:0:-1)")


def validate(doc: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    if doc.get("format") != 1:
        errors.append("format must be 1")
    app_id = doc.get("app_id")
    if isinstance(app_id, bool) or not isinstance(app_id, int) or app_id <= 0:
        errors.append("app_id must be a positive integer")
    sets = doc.get("action_sets")
    if not isinstance(sets, dict) or not sets:
        return errors + ["action_sets must be a non-empty object"]
    for key in ("default_set", "menu_set"):
        if doc.get(key) not in sets:
            errors.append(f"{key} must name an action set")
    seen: dict[str, str] = {}
    godot_names: dict[str, str] = {}
    for set_id, aset in sets.items():
        where = f"action_sets.{set_id}"
        if not NAME.fullmatch(set_id):
            errors.append(f"{where}: set id must match {NAME.pattern}")
            continue
        if not isinstance(aset, dict) or not isinstance(aset.get("title"), str) or not aset["title"].strip():
            errors.append(f"{where}: needs a title")
            continue
        for extra in set(aset) - set(SECTIONS) - {"title"}:
            errors.append(f"{where}: unknown key {extra!r}")
        for section in SECTIONS:
            for name, action in (aset.get(section) or {}).items():
                loc = f"{where}.{section}.{name}"
                if not NAME.fullmatch(name):
                    errors.append(f"{loc}: name must match {NAME.pattern}")
                if name in seen:
                    errors.append(f"{loc}: action names must be unique across sets (also in {seen[name]})")
                seen[name] = set_id
                if not isinstance(action, dict) or not isinstance(action.get("title"), str) or not action["title"].strip():
                    errors.append(f"{loc}: needs a title")
                    continue
                if section == "sticks":
                    _check_stick(action, loc, errors, godot_names)
                else:
                    _bindings(action.get("keys", []), f"{loc}.keys", errors)
                    _bindings(action.get("pad", []), f"{loc}.pad", errors)
                    if section == "triggers":
                        godot = action.get("godot", name)
                        _claim(godot, loc, errors, godot_names)
                    else:
                        _claim(name, loc, errors, godot_names)
    for lid, layer in (doc.get("layers") or {}).items():
        if not isinstance(layer, dict) or layer.get("parent") not in sets:
            errors.append(f"layers.{lid}: parent must name an action set")
    return errors


def _claim(godot: Any, loc: str, errors: list[str], taken: dict[str, str]) -> None:
    if not isinstance(godot, str) or not NAME.fullmatch(godot):
        errors.append(f"{loc}: invalid Godot action name {godot!r}")
    elif godot in taken:
        errors.append(f"{loc}: Godot action {godot!r} already used by {taken[godot]}")
    else:
        taken[godot] = loc


def _check_stick(action: dict[str, Any], loc: str, errors: list[str], taken: dict[str, str]) -> None:
    if action.get("mode") not in STICK_MODES:
        errors.append(f"{loc}.mode: must be one of {STICK_MODES}")
    godot = action.get("godot")
    if not isinstance(godot, dict) or set(godot) != set(DIRECTIONS):
        errors.append(f"{loc}.godot: needs exactly {list(DIRECTIONS)}")
        return
    for direction in DIRECTIONS:
        _claim(godot[direction], f"{loc}.godot.{direction}", errors, taken)
    for section in ("keys", "pad"):
        for direction, items in (action.get(section) or {}).items():
            if direction not in DIRECTIONS:
                errors.append(f"{loc}.{section}: unknown direction {direction!r}")
            else:
                _bindings(items, f"{loc}.{section}.{direction}", errors)


def _q(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def generate_vdf(doc: dict[str, Any]) -> str:
    """Render the Steam Input In Game Actions manifest (game_actions_<appid>.vdf)."""
    errors = validate(doc)
    if errors:
        raise InputError(errors)
    tab = "\t"
    out = ['"In Game Actions"', "{", f'{tab}"actions"', f"{tab}{{"]
    strings: dict[str, str] = {}
    for set_id, aset in doc["action_sets"].items():
        out += [f"{tab * 2}{_q(set_id)}", f"{tab * 2}{{", f'{tab * 3}"title" "#Set_{set_id}"']
        strings[f"Set_{set_id}"] = aset["title"]
        if aset.get("sticks"):
            out += [f'{tab * 3}"StickPadGyro"', f"{tab * 3}{{"]
            for name, a in aset["sticks"].items():
                out.append(f'{tab * 4}{_q(name)} {{ "title" "#Action_{name}" "input_mode" {_q(a["mode"])} }}')
                strings[f"Action_{name}"] = a["title"]
            out.append(f"{tab * 3}}}")
        for section, label in (("triggers", "AnalogTrigger"), ("buttons", "Button")):
            if aset.get(section):
                out += [f"{tab * 3}{_q(label)}", f"{tab * 3}{{"]
                for name, a in aset[section].items():
                    out.append(f'{tab * 4}{_q(name)} "#Action_{name}"')
                    strings[f"Action_{name}"] = a["title"]
                out.append(f"{tab * 3}}}")
        out.append(f"{tab * 2}}}")
    out.append(f"{tab}}}")
    if doc.get("layers"):
        out += [f'{tab}"action_layers"', f"{tab}{{"]
        for lid, layer in doc["layers"].items():
            out += [f"{tab * 2}{_q(lid)}", f"{tab * 2}{{", f'{tab * 3}"title" "#Layer_{lid}"', f'{tab * 3}"legacy_set" "0"',
                    f'{tab * 3}"set_layer" "1"', f'{tab * 3}"parent_set_name" {_q(layer["parent"])}']
            strings[f"Layer_{lid}"] = layer.get("title", lid)
            for section, label in (("sticks", "StickPadGyro"), ("triggers", "AnalogTrigger"), ("buttons", "Button")):
                if layer.get(section):
                    out += [f"{tab * 3}{_q(label)}", f"{tab * 3}{{"]
                    for name, a in layer[section].items():
                        strings[f"Action_{name}"] = a["title"]
                        extra = f' "input_mode" {_q(a["mode"])}' if section == "sticks" else ""
                        body = f'{{ "title" "#Action_{name}"{extra} }}' if section == "sticks" else f'"#Action_{name}"'
                        out.append(f"{tab * 4}{_q(name)} {body}")
                    out.append(f"{tab * 3}}}")
            out.append(f"{tab * 2}}}")
        out.append(f"{tab}}}")
    out += [f'{tab}"localization"', f"{tab}{{", f'{tab * 2}"english"', f"{tab * 2}{{"]
    out += [f"{tab * 3}{_q(k)} {_q(v)}" for k, v in strings.items()]
    out += [f"{tab * 2}}}", f"{tab}}}", "}"]
    return "\n".join(out) + "\n"


def write_vdf(root: Path) -> dict[str, Any]:
    doc = load(root)
    text = generate_vdf(doc)
    target = root / "steam_input" / f"game_actions_{doc['app_id']}.vdf"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")
    return {"file": str(target.relative_to(root)), "app_id": doc["app_id"], "actions": sum(
        len(s.get(k) or {}) for s in doc["action_sets"].values() for k in SECTIONS)}


PAD_NAMES = ("A", "B", "X", "Y", "Back", "Guide", "Start", "Left stick", "Right stick", "Left shoulder", "Right shoulder",
             "D-pad up", "D-pad down", "D-pad left", "D-pad right")
AXIS_NAMES = ("Left stick X", "Left stick Y", "Right stick X", "Right stick Y", "Left trigger", "Right trigger")


def spec_text(spec: str) -> str:
    """People's words for a binding, as GMInput.spec_text says them."""
    kind, _, rest = spec.partition(":")
    if kind == "key":
        return rest
    if kind == "mouse":
        return f"Mouse {rest}"
    if kind == "button":
        i = int(rest)
        return f"Pad {PAD_NAMES[i] if i < len(PAD_NAMES) else rest}"
    if kind == "axis":
        a, _, sign = rest.partition(":")
        return f"{AXIS_NAMES[int(a)] if int(a) < len(AXIS_NAMES) else 'Axis ' + a}{'+' if sign.startswith('1') else '-'}"
    return spec


def controls_doc(doc: dict[str, Any]) -> str:
    """docs/CONTROLS.md: every action with its default keys and controller bindings."""
    lines = ["# Controls", "",
             "Generated from content/input/actions.json by mcp_server/input_actions.py (write_controls_doc); do not edit by hand.",
             "These are the defaults. Players rebind any of them on the controls screen (docs/MENUS.md), and on-screen hints",
             "show their own keys. Godot's menu actions (ui_*) keep the engine's defaults unless rebound.", ""]
    for set_id, aset in doc.get("action_sets", {}).items():
        lines += [f"## {aset.get('title', set_id)}", "", "| Action | Keyboard and mouse | Controller |", "| --- | --- | --- |"]
        for stick in (aset.get("sticks") or {}).values():
            for d in DIRECTIONS:
                keys = (stick.get("keys") or {}).get(d, [])
                pad = (stick.get("pad") or {}).get(d, [])
                lines.append(f"| {stick.get('title', '')} {d} | {', '.join(spec_text(k) for k in keys) or '-'} | {', '.join(spec_text(k) for k in pad) or '-'} |")
        for section in ("triggers", "buttons"):
            for name, a in (aset.get(section) or {}).items():
                keys, pad = a.get("keys", []), a.get("pad", [])
                default = "engine default" if not keys and not pad else ""
                lines.append(f"| {a.get('title', name)} | {', '.join(spec_text(k) for k in keys) or default or '-'} | {', '.join(spec_text(k) for k in pad) or default or '-'} |")
        lines.append("")
    return "\n".join(lines)


def write_controls_doc(root: Path) -> str:
    target = Path(root).parent / "docs" / "CONTROLS.md"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(controls_doc(load(root)), encoding="utf-8")
    return str(target.name)


def merge_patch(base: Any, patch: Any) -> Any:
    if not isinstance(patch, dict):
        return patch
    out = dict(base) if isinstance(base, dict) else {}
    for key, value in patch.items():
        if value is None:
            out.pop(key, None)
        else:
            out[key] = merge_patch(out.get(key), value)
    return out


def update(root: Path, patch: dict[str, Any]) -> dict[str, Any]:
    """Merge-patch the action file. Invalid results are refused and nothing is written."""
    merged = merge_patch(load(root), patch)
    errors = validate(merged)
    if errors:
        raise InputError(errors)
    path = _path(root)
    temp = path.with_suffix(".tmp")
    temp.write_text(json.dumps(merged, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    temp.replace(path)
    return {"ok": True, "vdf": write_vdf(root), "doc": write_controls_doc(root)}
