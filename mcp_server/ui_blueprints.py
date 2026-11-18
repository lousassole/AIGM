"""UI blueprint system: themes, widgets, and screens as validated, inert JSON.

Blueprints contain no scripts and no file paths. Widgets build from a closed set of primitives
(content/ui/primitives.json), read data through a provider catalog, and call actions from an
action catalog (content/ui/catalog.json). Screens compile to a manifest with every theme token
resolved, so contrast, font size, and asset checks run on exactly what the runtime draws.

Roles limit who may change what. Every field belongs to a class:
    style    colours, sizes, fonts, variants          (art, coding)
    media    asset references and font assets         (art, coding)
    layout   structure, sizing, anchors               (gm, coding)
    content  text keys, widget parameters, slots      (gm, coding)
    logic    bindings, visibility, actions            (gm, coding)
    policy   media policy, unclassified fields        (coding only)
"""
from __future__ import annotations

import copy
import hashlib
import json
import re
from pathlib import Path
from typing import Any

import ui_assets as assets
import tuning

SCHEMA_VERSION = 1
KINDS = ("theme", "widget", "screen")
FOLDERS = {"theme": "themes", "widget": "widgets", "screen": "screens"}
ROLE_CLASSES: dict[str, set[str]] = {
    "art": {"style", "media"},
    "gm": {"layout", "content", "logic"},
    "coding": {"style", "media", "layout", "content", "logic", "policy", "unclassified"},
}
META_KEYS = {"kind", "id", "version", "description"}

ID = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
TOKEN = re.compile(r"^[a-z][a-z0-9_.]{0,47}$")
PARAM_REF = re.compile(r"^\$([a-z][a-z0-9_]*)$")
COLOR = re.compile(r"^#[0-9a-fA-F]{6}([0-9a-fA-F]{2})?$")
PLACEHOLDER = re.compile(r"\{([a-z][a-z0-9_]*)\}")
PATHLIKE = re.compile(
    r"(^[a-zA-Z][a-zA-Z0-9+.-]*://)|(^data:)|\\|(\.\./)|(^/)"
    r"|(\.(gif|png|jpe?g|webp|svg|apng|bmp|tga|mp4|webm|ogv|ogg|wav|mp3|ttf|otf|tscn|gd|tres)$)", re.I)

NODE_KEYS = {"id", "type", "widget", "props", "style", "layout", "bind", "visible_when", "on", "children", "params", "slots"}
INSTANCE_KEYS = {"id", "widget", "params", "slots", "layout", "visible_when"}
STYLE_KEYS = {"variant", "color", "background", "border_color", "font", "font_size", "radius", "border_width"}
COLOR_STYLE = {"color", "background", "border_color"}
NUMBER_STYLE = {"font_size", "radius", "border_width"}
LAYOUT_KEYS = {"min_size", "expand_h", "expand_v", "anchors"}
ANCHORS = {"full", "top_left", "top_center", "top_right", "center", "bottom_left", "bottom_center", "bottom_right"}
OPS = {"eq", "ne", "gt", "lt", "ge", "le", "truthy"}
NUMERIC_OPS = {"gt", "lt", "ge", "le"}
PARAM_TYPES = ("string", "number", "integer", "boolean", "enum", "binding", "action", "screen", "text_key")
SCALARS = ("number", "string", "bool")
INTERACTIVE = {"button", "item_list", "text_input", "item_grid"}


class UIValidationError(ValueError):
    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__("; ".join(errors[:8]) + (f" (+{len(errors) - 8} more)" if len(errors) > 8 else ""))


# --------------------------------------------------------------------- storage

def _ui(root: Path) -> Path:
    return Path(root) / "content" / "ui"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _canon(data: Any) -> str:
    return json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(_canon(data), encoding="utf-8")
    temp.replace(path)


def _safe_id(value: str) -> str:
    if not isinstance(value, str) or not ID.fullmatch(value):
        raise ValueError(f"Invalid ID {value!r}: use lowercase letters, digits and underscores")
    return value


def _doc_path(root: Path, kind: str, doc_id: str) -> Path:
    if kind not in KINDS:
        raise ValueError(f"kind must be one of {KINDS}")
    return _ui(root) / FOLDERS[kind] / f"{_safe_id(doc_id)}.json"


def list_ids(root: Path, kind: str) -> list[str]:
    folder = _ui(root) / FOLDERS[kind]
    return sorted(p.stem for p in folder.glob("*.json")) if folder.exists() else []


def load_doc(root: Path, kind: str, doc_id: str) -> dict[str, Any]:
    path = _doc_path(root, kind, doc_id)
    if not path.exists():
        raise FileNotFoundError(f"{kind} not found: {doc_id}")
    return _read(path)


def load_primitives(root: Path) -> dict[str, Any]:
    return _read(_ui(root) / "primitives.json")["primitives"]


def load_catalog(root: Path) -> dict[str, Any]:
    return _read(_ui(root) / "catalog.json")


def load_strings(root: Path, locale: str = "en") -> dict[str, str]:
    path = _ui(root) / "strings" / f"{locale}.json"
    return _read(path) if path.exists() else {}


def get_catalog(root: Path) -> dict[str, Any]:
    """Everything an agent may reference: primitives, providers, actions, strings, tokens, roles."""
    themes = {tid: {"colors": sorted(t["colors"]), "numbers": sorted(t["numbers"]), "variants": sorted(t["variants"])}
              for tid, t in ((i, load_doc(root, "theme", i)) for i in list_ids(root, "theme"))}
    catalog = load_catalog(root)
    return {"primitives": load_primitives(root), "providers": catalog["providers"], "actions": catalog["actions"],
            "permissions": catalog["permissions"], "text_keys": sorted(load_strings(root)), "themes": themes,
            "widgets": list_ids(root, "widget"), "screens": list_ids(root, "screen"),
            "asset_kinds": {k: {"formats": sorted(v["formats"]), **{x: v[x] for x in ("max_dim", "max_bytes") if x in v}} for k, v in assets.kind_limits().items()},
            "role_classes": {r: sorted(c) for r, c in ROLE_CLASSES.items()}}


class _Ctx:
    def __init__(self, root: Path):
        self.root = Path(root)
        self.prims = load_primitives(root)
        catalog = load_catalog(root)
        self.providers: dict[str, Any] = catalog["providers"]
        self.actions: dict[str, Any] = catalog["actions"]
        self.strings = load_strings(root)
        self.screens = set(list_ids(root, "screen"))
        self.widgets = set(list_ids(root, "widget"))
        self._widget_cache: dict[str, dict[str, Any]] = {}

    def widget(self, widget_id: str) -> dict[str, Any] | None:
        if widget_id not in self.widgets:
            return None
        if widget_id not in self._widget_cache:
            self._widget_cache[widget_id] = load_doc(self.root, "widget", widget_id)
        return self._widget_cache[widget_id]


# ----------------------------------------------------------------- role classes

def _props_classes(old: dict, new: dict, prims: dict, node_type: Any) -> set[str]:
    out: set[str] = set()
    specs = prims.get(node_type, {}).get("props", {}) if isinstance(node_type, str) else {}
    for key in set(old) | set(new):
        if old.get(key) != new.get(key):
            out.add(specs.get(key, {}).get("class", "unclassified"))
    return out


def _list_classes(old: list, new: list, prims: dict) -> set[str]:
    out: set[str] = set()
    old = [n for n in old if isinstance(n, dict)]
    new = [n for n in new if isinstance(n, dict)]
    if [n.get("id") for n in old] != [n.get("id") for n in new]:
        out.add("layout")
    old_by_id = {n.get("id"): n for n in old}
    for node in new:
        out |= node_classes(old_by_id.get(node.get("id"), {}), node, prims)
    return out


def node_classes(old: dict, new: dict, prims: dict) -> set[str]:
    """Classes of every field that differs between two versions of a node."""
    old, new = old or {}, new or {}
    out: set[str] = set()
    if any(old.get(k) != new.get(k) for k in ("id", "type", "widget")):
        out.add("layout")
    for key in set(old) | set(new):
        if key in ("id", "type", "widget"):
            continue
        a, b = old.get(key), new.get(key)
        if a == b:
            continue
        if key == "style":
            out.add("style")
        elif key == "layout":
            out.add("layout")
        elif key in ("bind", "visible_when", "on"):
            out.add("logic")
        elif key == "params":
            out.add("content")
        elif key == "props":
            out |= _props_classes(a if isinstance(a, dict) else {}, b if isinstance(b, dict) else {}, prims, new.get("type", old.get("type")))
        elif key == "children":
            out |= _list_classes(a if isinstance(a, list) else [], b if isinstance(b, list) else [], prims)
        elif key == "slots":
            a, b = a if isinstance(a, dict) else {}, b if isinstance(b, dict) else {}
            for name in set(a) | set(b):
                out |= _list_classes(a.get(name, []) if isinstance(a.get(name), list) else [], b.get(name, []) if isinstance(b.get(name), list) else [], prims)
            out.add("content")
        else:
            out.add("unclassified")
    return out


def doc_classes(kind: str, old: dict, new: dict, prims: dict) -> set[str]:
    out: set[str] = set()
    for key in set(old) | set(new):
        a, b = old.get(key), new.get(key)
        if a == b or key in META_KEYS:
            continue
        if kind == "theme":
            out.add("style" if key in ("colors", "numbers", "variants", "accessibility") else "media" if key == "fonts" else "policy" if key == "media_policy" else "unclassified")
        elif kind == "widget":
            if key == "parameters":
                out.add("logic")
            elif key == "root":
                out |= node_classes(a if isinstance(a, dict) else {}, b if isinstance(b, dict) else {}, prims)
            else:
                out.add("unclassified")
        else:
            if key == "theme":
                out.add("content")
            elif key in ("layer", "modal", "initial_focus"):
                out.add("layout")
            elif key == "root":
                out |= node_classes(a if isinstance(a, dict) else {}, b if isinstance(b, dict) else {}, prims)
            else:
                out.add("unclassified")
    return out


def _check_role(kind: str, old: dict, new: dict, role: str, prims: dict) -> set[str]:
    if role not in ROLE_CLASSES:
        raise ValueError(f"role must be one of {sorted(ROLE_CLASSES)}")
    classes = doc_classes(kind, old, new, prims)
    denied = classes - ROLE_CLASSES[role]
    if denied:
        raise PermissionError(f"Role '{role}' may not change {sorted(denied)} fields; it may change {sorted(ROLE_CLASSES[role])}")
    return classes


# ------------------------------------------------------------------ validation

class _Report:
    def __init__(self) -> None:
        self.errors: list[str] = []
        self.warnings: list[str] = []

    def err(self, where: str, message: str) -> None:
        self.errors.append(f"{where}: {message}")

    def warn(self, where: str, message: str) -> None:
        self.warnings.append(f"{where}: {message}")


def _is_ref(value: Any) -> bool:
    return isinstance(value, str) and bool(PARAM_REF.fullmatch(value))


def _scan_strings(value: Any, where: str, rep: _Report) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            if key != "description":
                _scan_strings(item, f"{where}.{key}", rep)
    elif isinstance(value, list):
        for index, item in enumerate(value):
            _scan_strings(item, f"{where}[{index}]", rep)
    elif isinstance(value, str):
        if len(value) > tuning.current("ui.blueprint_max_string"):
            rep.err(where, f"string exceeds {tuning.current("ui.blueprint_max_string")} characters")
        if PATHLIKE.search(value):
            rep.err(where, f"{value!r} looks like a file path or URL; reference approved assets by ID only")


def _vec2_ok(value: Any) -> bool:
    return isinstance(value, list) and len(value) == 2 and all(isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v <= tuning.current("ui.blueprint_max_size") for v in value)


def _check_prop(spec: dict, value: Any, where: str, rep: _Report, ctx: _Ctx, params: dict | None) -> None:
    if _is_ref(value):
        if params is None:
            rep.err(where, "unresolved parameter reference")
        elif PARAM_REF.fullmatch(value).group(1) not in params:
            rep.err(where, f"unknown parameter {value}")
        return
    kind = spec["type"]
    if kind == "int":
        if isinstance(value, bool) or not isinstance(value, int) or not spec["min"] <= value <= spec["max"]:
            rep.err(where, f"must be an integer from {spec['min']} to {spec['max']}")
    elif kind == "bool":
        if not isinstance(value, bool):
            rep.err(where, "must be true or false")
    elif kind == "enum":
        if value not in spec["options"]:
            rep.err(where, f"must be one of {spec['options']}")
    elif kind == "text_key":
        if not isinstance(value, str) or value not in ctx.strings:
            rep.err(where, f"unknown text key {value!r}")
    elif kind == "asset":
        if not assets.valid_asset_id(value):
            rep.err(where, f"{value!r} is not a valid asset ID")
    else:
        rep.err(where, f"primitive spec uses unsupported prop type {kind}")


def _provider_ok(expected: str, actual: str) -> bool:
    return actual in SCALARS if expected == "scalar" else actual == expected


def _check_provider(path: Any, expected: str, where: str, rep: _Report, ctx: _Ctx, params: dict | None) -> None:
    if _is_ref(path):
        if params is None:
            rep.err(where, "unresolved parameter reference")
        elif PARAM_REF.fullmatch(path).group(1) not in params:
            rep.err(where, f"unknown parameter {path}")
        return
    provider = ctx.providers.get(path) if isinstance(path, str) else None
    if provider is None:
        rep.err(where, f"unknown data provider {path!r}")
    elif not _provider_ok(expected, provider["type"]):
        rep.err(where, f"provider {path} has type {provider['type']}; {expected} is required here")


def _check_action(binding: Any, event: str, where: str, rep: _Report, ctx: _Ctx, params: dict | None) -> None:
    if not isinstance(binding, dict) or set(binding) - {"action", "args"} or "action" not in binding:
        rep.err(where, "must be {action, args}")
        return
    name, args = binding["action"], binding.get("args", {})
    if _is_ref(name):
        if params is None or PARAM_REF.fullmatch(name).group(1) not in params:
            rep.err(where, f"unknown parameter {name}")
        return
    spec = ctx.actions.get(name)
    if spec is None:
        rep.err(where, f"unknown action {name!r}")
        return
    if spec.get("takes_selection") and event not in ("selected", "submitted", "changed", "moved"):
        rep.err(where, f"action {name} takes the selected item, submitted text, changed value, or moved item and must be bound to a 'selected', 'submitted', 'changed', or 'moved' event")
    if not isinstance(args, dict) or set(args) - set(spec["args"]):
        rep.err(where, f"action {name} accepts only these args: {sorted(spec['args'])}")
        return
    for arg, arg_type in spec["args"].items():
        if arg not in args:
            rep.err(where, f"action {name} requires arg {arg!r}")
            continue
        value = args[arg]
        if _is_ref(value):
            if params is None or PARAM_REF.fullmatch(value).group(1) not in params:
                rep.err(where, f"unknown parameter {value}")
        elif arg_type == "screen" and value not in ctx.screens:
            rep.err(where, f"unknown screen {value!r}")
        elif arg_type == "string" and (not isinstance(value, str) or not value or len(value) > tuning.current("ui.blueprint_arg_chars")):
            rep.err(where, f"arg {arg} must be a short string")


def _validate_node(node: Any, where: str, ctx: _Ctx, rep: _Report, *, params: dict | None, in_widget: bool,
                   is_root: bool, allow_anchors: bool, depth: int = 0) -> None:
    if not isinstance(node, dict):
        rep.err(where, "node must be an object")
        return
    if depth > tuning.current("ui.blueprint_max_depth") * 4:
        rep.err(where, "nesting is too deep")
        return
    unknown = set(node) - NODE_KEYS
    if unknown:
        rep.err(where, f"unknown node keys {sorted(unknown)}")
    node_id = node.get("id")
    if not isinstance(node_id, str) or not ID.fullmatch(node_id):
        rep.err(where, "id must be lowercase letters, digits and underscores")
    ntype, wid = node.get("type"), node.get("widget")
    if (ntype is None) == (wid is None):
        rep.err(where, "node needs exactly one of 'type' or 'widget'")
        return
    if ntype == "slot":
        if not in_widget:
            rep.err(where, "slot nodes are only valid inside widgets")
        if set(node) - {"id", "type"}:
            rep.err(where, "slot nodes accept only id and type")
        if is_root:
            rep.err(where, "a widget root cannot be a slot")
        return
    layout = node.get("layout", {})
    if not isinstance(layout, dict) or set(layout) - LAYOUT_KEYS:
        rep.err(where, f"layout accepts only {sorted(LAYOUT_KEYS)}")
    else:
        if "min_size" in layout and not _vec2_ok(layout["min_size"]):
            rep.err(f"{where}.layout.min_size", "must be [width, height] from 0 to 4096")
        for flag in ("expand_h", "expand_v"):
            if flag in layout and not isinstance(layout[flag], bool):
                rep.err(f"{where}.layout.{flag}", "must be true or false")
        if "anchors" in layout and (not allow_anchors or layout["anchors"] not in ANCHORS):
            rep.err(f"{where}.layout.anchors", f"only a screen root may set anchors, one of {sorted(ANCHORS)}")
    vis = node.get("visible_when")
    if vis is not None:
        _validate_visible(vis, f"{where}.visible_when", ctx, rep, params)
    if wid is not None:
        _validate_instance(node, wid, where, ctx, rep, params=params, in_widget=in_widget, depth=depth)
        return
    prim = ctx.prims.get(ntype)
    if prim is None:
        rep.err(where, f"unknown primitive {ntype!r}; known: {sorted(ctx.prims)}")
        return
    _validate_props(node, prim, where, ctx, rep, params)
    _validate_style(node.get("style", {}), f"{where}.style", rep, params)
    _validate_bind(node.get("bind", {}), prim, where, ctx, rep, params)
    _validate_events(node.get("on", {}), prim, where, ctx, rep, params)
    children = node.get("children", [])
    if children and not prim["container"]:
        rep.err(where, f"{ntype} cannot have children")
    if not isinstance(children, list):
        rep.err(where, "children must be a list")
        return
    seen: set[str] = set()
    for index, child in enumerate(children):
        child_id = child.get("id") if isinstance(child, dict) else None
        if child_id in seen:
            rep.err(f"{where}.children[{index}]", f"duplicate sibling id {child_id!r}")
        seen.add(child_id)
        _validate_node(child, f"{where}/{child_id}", ctx, rep, params=params, in_widget=in_widget, is_root=False,
                       allow_anchors=False, depth=depth + 1)


def _validate_props(node: dict, prim: dict, where: str, ctx: _Ctx, rep: _Report, params: dict | None) -> None:
    props = node.get("props", {})
    if not isinstance(props, dict):
        rep.err(where, "props must be an object")
        return
    for key, value in props.items():
        spec = prim["props"].get(key)
        if spec is None:
            rep.err(f"{where}.props.{key}", f"not a property of {node['type']}; allowed: {sorted(prim['props'])}")
        else:
            _check_prop(spec, value, f"{where}.props.{key}", rep, ctx, params)
    for key, spec in prim["props"].items():
        if spec.get("required") and key not in props:
            rep.err(where, f"{node['type']} requires prop {key!r}")


def _validate_style(style: Any, where: str, rep: _Report, params: dict | None) -> None:
    if not isinstance(style, dict) or set(style) - STYLE_KEYS:
        rep.err(where, f"style accepts only {sorted(STYLE_KEYS)}")
        return
    for key, value in style.items():
        if _is_ref(value):
            if params is None or PARAM_REF.fullmatch(value).group(1) not in params:
                rep.err(f"{where}.{key}", f"unknown parameter {value}")
        elif not isinstance(value, str) or not TOKEN.fullmatch(value):
            rep.err(f"{where}.{key}", "must be a theme token name, not a raw value")


def _validate_bind(bind: Any, prim: dict, where: str, ctx: _Ctx, rep: _Report, params: dict | None) -> None:
    if not isinstance(bind, dict):
        rep.err(where, "bind must be an object")
        return
    allowed = prim["binds"]
    for name, path in bind.items():
        if "*" in allowed:
            if not re.fullmatch(r"[a-z][a-z0-9_]*", name):
                rep.err(f"{where}.bind.{name}", "bind names are lowercase identifiers")
            _check_provider(path, allowed["*"], f"{where}.bind.{name}", rep, ctx, params)
        elif name in allowed:
            _check_provider(path, allowed[name], f"{where}.bind.{name}", rep, ctx, params)
        else:
            rep.err(f"{where}.bind.{name}", f"binds accepted here: {sorted(allowed)}")
    for required in prim.get("required_binds", []):
        if required not in bind:
            rep.err(where, f"requires bind {required!r}")


def _validate_events(events: Any, prim: dict, where: str, ctx: _Ctx, rep: _Report, params: dict | None) -> None:
    if not isinstance(events, dict):
        rep.err(where, "on must be an object")
        return
    for event, binding in events.items():
        if event not in prim["events"]:
            rep.err(f"{where}.on.{event}", f"event not supported; supported: {prim['events']}")
        else:
            _check_action(binding, event, f"{where}.on.{event}", rep, ctx, params)


def _validate_visible(vis: Any, where: str, ctx: _Ctx, rep: _Report, params: dict | None) -> None:
    if not isinstance(vis, dict) or set(vis) - {"path", "op", "value"} or "path" not in vis or vis.get("op") not in OPS:
        rep.err(where, f"must be {{path, op, value}} with op in {sorted(OPS)}")
        return
    _check_provider(vis["path"], "scalar", where, rep, ctx, params)
    if vis["op"] != "truthy" and "value" not in vis:
        rep.err(where, "value is required unless op is truthy")
    if vis["op"] in NUMERIC_OPS and not _is_ref(vis["path"]):
        provider = ctx.providers.get(vis["path"])
        if provider and provider["type"] != "number":
            rep.err(where, f"op {vis['op']} needs a number provider")
        if not isinstance(vis.get("value"), (int, float)) or isinstance(vis.get("value"), bool):
            rep.err(where, f"op {vis['op']} needs a numeric value")


def _validate_instance(node: dict, wid: Any, where: str, ctx: _Ctx, rep: _Report, *, params: dict | None,
                       in_widget: bool, depth: int) -> None:
    extra = set(node) - INSTANCE_KEYS
    if extra:
        rep.err(where, f"widget instances accept only {sorted(INSTANCE_KEYS)}; found {sorted(extra)}")
    target = ctx.widget(wid) if isinstance(wid, str) else None
    if target is None:
        rep.err(where, f"unknown widget {wid!r}")
        return
    specs = target.get("parameters", {})
    given = node.get("params", {})
    if not isinstance(given, dict):
        rep.err(where, "params must be an object")
        return
    for name, value in given.items():
        if name not in specs:
            rep.err(f"{where}.params.{name}", f"widget {wid} has no parameter {name!r}")
        elif _is_ref(value):
            if params is None or PARAM_REF.fullmatch(value).group(1) not in params:
                rep.err(f"{where}.params.{name}", f"unknown parameter {value}")
        else:
            _check_param_value(specs[name], value, f"{where}.params.{name}", rep, ctx)
    for name, spec in specs.items():
        if "default" not in spec and name not in given:
            rep.err(where, f"widget {wid} requires parameter {name!r}")
    slot_names = {n["id"] for n in _walk_nodes(target.get("root", {})) if n.get("type") == "slot"}
    slots = node.get("slots", {})
    if not isinstance(slots, dict):
        rep.err(where, "slots must be an object")
        return
    for name, content in slots.items():
        if name not in slot_names:
            rep.err(f"{where}.slots.{name}", f"widget {wid} has no slot {name!r}; slots: {sorted(slot_names)}")
        if not isinstance(content, list):
            rep.err(f"{where}.slots.{name}", "slot content must be a list of nodes")
            continue
        seen: set[str] = set()
        for index, child in enumerate(content):
            child_id = child.get("id") if isinstance(child, dict) else None
            if child_id in seen:
                rep.err(f"{where}.slots.{name}[{index}]", f"duplicate id {child_id!r}")
            seen.add(child_id)
            _validate_node(child, f"{where}.slots.{name}/{child_id}", ctx, rep, params=params, in_widget=in_widget,
                           is_root=False, allow_anchors=False, depth=depth + 1)


def _walk_nodes(node: Any):
    if isinstance(node, dict):
        yield node
        for child in node.get("children", []) or []:
            yield from _walk_nodes(child)
        for content in (node.get("slots") or {}).values():
            for child in content if isinstance(content, list) else []:
                yield from _walk_nodes(child)


def _check_param_value(spec: dict, value: Any, where: str, rep: _Report, ctx: _Ctx) -> None:
    kind = spec["type"]
    if kind == "string":
        if not isinstance(value, str) or len(value) > tuning.current("ui.blueprint_text_chars") or value.startswith("$"):
            rep.err(where, "must be a string up to 120 characters that does not start with $")
    elif kind in ("number", "integer"):
        ok = isinstance(value, (int, float)) and not isinstance(value, bool) and (kind == "number" or isinstance(value, int))
        if not ok or ("min" in spec and value < spec["min"]) or ("max" in spec and value > spec["max"]):
            rep.err(where, f"must be a {kind} within the declared range")
    elif kind == "boolean":
        if not isinstance(value, bool):
            rep.err(where, "must be true or false")
    elif kind == "enum":
        if value not in spec.get("options", []):
            rep.err(where, f"must be one of {spec.get('options')}")
    elif kind == "binding":
        if value not in ctx.providers:
            rep.err(where, f"unknown data provider {value!r}")
    elif kind == "action":
        if value not in ctx.actions:
            rep.err(where, f"unknown action {value!r}")
    elif kind == "screen":
        if value not in ctx.screens:
            rep.err(where, f"unknown screen {value!r}")
    elif kind == "text_key":
        if value not in ctx.strings:
            rep.err(where, f"unknown text key {value!r}")


def _validate_param_specs(specs: Any, rep: _Report, ctx: _Ctx) -> None:
    if not isinstance(specs, dict):
        rep.err("parameters", "must be an object")
        return
    for name, spec in specs.items():
        where = f"parameters.{name}"
        if not ID.fullmatch(name):
            rep.err(where, "parameter names are lowercase identifiers")
        if not isinstance(spec, dict) or spec.get("type") not in PARAM_TYPES or set(spec) - {"type", "default", "options", "min", "max", "description"}:
            rep.err(where, f"needs a type from {PARAM_TYPES}")
            continue
        if spec["type"] == "enum" and (not isinstance(spec.get("options"), list) or not spec["options"]):
            rep.err(where, "enum parameters need options")
        if "default" in spec:
            _check_param_value(spec, spec["default"], f"{where}.default", rep, ctx)


def _top_keys(doc: dict, allowed: set[str], rep: _Report) -> None:
    extra = set(doc) - allowed - META_KEYS
    if extra:
        rep.err("document", f"unknown top-level keys {sorted(extra)}")
    for key in ("kind", "id", "version"):
        if key not in doc:
            rep.err("document", f"missing {key!r}")
    if not isinstance(doc.get("version"), int) or isinstance(doc.get("version"), bool) or doc.get("version", 0) < 1:
        rep.err("version", "must be a positive integer")


def validate_theme_doc(doc: dict, ctx: _Ctx) -> _Report:
    rep = _Report()
    _top_keys(doc, {"colors", "numbers", "fonts", "variants", "accessibility", "media_policy"}, rep)
    if doc.get("kind") != "theme":
        rep.err("kind", "must be 'theme'")
    colors, numbers, fonts = doc.get("colors"), doc.get("numbers"), doc.get("fonts", {})
    variants = doc.get("variants", {})
    if not isinstance(colors, dict) or not isinstance(numbers, dict):
        rep.err("document", "colors and numbers are required objects")
        return rep
    for name, value in colors.items():
        if not TOKEN.fullmatch(name) or not isinstance(value, str) or not COLOR.fullmatch(value):
            rep.err(f"colors.{name}", "needs a token name and a #rrggbb or #rrggbbaa value")
    for name, value in numbers.items():
        if not TOKEN.fullmatch(name) or isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= tuning.current("ui.blueprint_max_token"):
            rep.err(f"numbers.{name}", "needs a token name and a number from 0 to 512")
    for required in ("text.primary", "surface.base"):
        if required not in colors:
            rep.err("colors", f"missing required token {required!r}")
    if "size.md" not in numbers:
        rep.err("numbers", "missing required token 'size.md'")
    for name, font in (fonts or {}).items():
        valid = isinstance(font, dict) and (font == {"builtin": "default"} or (set(font) == {"asset"} and assets.valid_asset_id(font["asset"])))
        if not valid:
            rep.err(f"fonts.{name}", "must be {builtin: default} or {asset: <asset id>}")
    for name, variant in (variants or {}).items():
        if not isinstance(variant, dict) or set(variant) - (STYLE_KEYS - {"variant"}):
            rep.err(f"variants.{name}", f"accepts only {sorted(STYLE_KEYS - {'variant'})}")
            continue
        for key, token in variant.items():
            pool = colors if key in COLOR_STYLE else numbers if key in NUMBER_STYLE else fonts
            if token not in (pool or {}):
                rep.err(f"variants.{name}.{key}", f"unknown token {token!r}")
    access = doc.get("accessibility", {})
    if not isinstance(access, dict) or set(access) - {"min_font_px"} or not isinstance(access.get("min_font_px", tuning.current("ui.min_font_px")), int):
        rep.err("accessibility", "accepts only an integer min_font_px")
    policy = doc.get("media_policy", {})
    if not isinstance(policy, dict) or set(policy) - {"allowed_kinds", "style_tags"}:
        rep.err("media_policy", "accepts only allowed_kinds and style_tags")
    else:
        for kind in policy.get("allowed_kinds", []):
            if kind not in assets.KIND_LIMITS:
                rep.err("media_policy.allowed_kinds", f"unknown asset kind {kind!r}")
    _scan_strings(doc, "theme", rep)
    return rep


def validate_widget_doc(doc: dict, ctx: _Ctx) -> _Report:
    rep = _Report()
    _top_keys(doc, {"parameters", "root"}, rep)
    if doc.get("kind") != "widget":
        rep.err("kind", "must be 'widget'")
    params = doc.get("parameters", {})
    _validate_param_specs(params, rep, ctx)
    if "root" not in doc:
        rep.err("document", "missing 'root'")
        return rep
    root = doc["root"]
    if isinstance(root, dict) and ("widget" in root or root.get("type") == "slot"):
        rep.err("root", "a widget root must be a primitive")
    _validate_node(root, "root", ctx, rep, params=params if isinstance(params, dict) else {}, in_widget=True, is_root=True, allow_anchors=False)
    _scan_strings(doc, "widget", rep)
    if doc.get("id") and _widget_cycle(ctx, doc["id"], doc):
        rep.err("root", "widget graph contains a cycle")
    return rep


def _widget_cycle(ctx: _Ctx, start: str, start_doc: dict) -> bool:
    def visit(wid: str, doc: dict, stack: list[str]) -> bool:
        for node in _walk_nodes(doc.get("root", {})):
            child = node.get("widget")
            if not isinstance(child, str):
                continue
            if child == start or child in stack:
                return True
            target = ctx.widget(child)
            if target and visit(child, target, stack + [child]):
                return True
        return False
    return visit(start, start_doc, [start])


def validate_screen_doc(doc: dict, ctx: _Ctx) -> _Report:
    rep = _Report()
    _top_keys(doc, {"theme", "layer", "modal", "initial_focus", "root"}, rep)
    if doc.get("kind") != "screen":
        rep.err("kind", "must be 'screen'")
    if not isinstance(doc.get("theme"), str) or not (_ui(ctx.root) / "themes" / f"{doc.get('theme')}.json").exists():
        rep.err("theme", f"unknown theme {doc.get('theme')!r}")
    layer = doc.get("layer", tuning.current("ui.default_layer"))
    if isinstance(layer, bool) or not isinstance(layer, int) or not 0 <= layer <= tuning.current("ui.max_layer"):
        rep.err("layer", "must be an integer from 0 to 100")
    if "modal" in doc and not isinstance(doc["modal"], bool):
        rep.err("modal", "must be true or false")
    if "root" not in doc:
        rep.err("document", "missing 'root'")
        return rep
    _validate_node(doc["root"], "root", ctx, rep, params=None, in_widget=False, is_root=True, allow_anchors=True)
    _scan_strings(doc, "screen", rep)
    return rep


def _report_for(root: Path, kind: str, doc: dict, ctx: _Ctx | None = None) -> _Report:
    ctx = ctx or _Ctx(root)
    return {"theme": validate_theme_doc, "widget": validate_widget_doc, "screen": validate_screen_doc}[kind](doc, ctx)


def validate(root: Path, kind: str = "", doc_id: str = "") -> dict[str, Any]:
    """Validate one document, or all of them with compile status for every screen."""
    ctx = _Ctx(root)
    targets = [(kind, doc_id)] if kind and doc_id else [(k, i) for k in KINDS for i in list_ids(root, k)]
    reports: dict[str, Any] = {}
    for k, i in targets:
        rep = _report_for(root, k, load_doc(root, k, i), ctx)
        reports[f"{k}:{i}"] = {"errors": rep.errors, "warnings": rep.warnings}
    ok = all(not r["errors"] for r in reports.values())
    result: dict[str, Any] = {"ok": ok, "reports": reports}
    if not kind:
        compiled = compile_all(root, write=False)
        result["compile"] = compiled
        result["ok"] = ok and not compiled["failed"]
    return result


# -------------------------------------------------------------------- compiling

def _subst(value: Any, params: dict, where: str, errors: list[str]) -> Any:
    if isinstance(value, str):
        match = PARAM_REF.fullmatch(value)
        if match:
            name = match.group(1)
            if name not in params:
                errors.append(f"{where}: unresolved parameter ${name}")
                return value
            return copy.deepcopy(params[name])
        return value
    if isinstance(value, dict):
        return {k: _subst(v, params, where, errors) for k, v in value.items()}
    if isinstance(value, list):
        return [_subst(v, params, where, errors) for v in value]
    return value


def _resolve_params(wdoc: dict, given: dict, where: str, errors: list[str], ctx: _Ctx) -> dict[str, Any]:
    rep = _Report()
    resolved: dict[str, Any] = {}
    for name, spec in wdoc.get("parameters", {}).items():
        if name in given:
            resolved[name] = given[name]
        elif "default" in spec:
            resolved[name] = spec["default"]
        else:
            errors.append(f"{where}: missing required parameter {name!r}")
            continue
        _check_param_value(spec, resolved[name], f"{where}.params.{name}", rep, ctx)
    errors.extend(rep.errors)
    return resolved


def _expand(node: dict, params: dict, slots: dict | None, stack: list[str], ctx: _Ctx, state: dict, where: str) -> list[dict]:
    state["count"] += 1
    if state["count"] > tuning.current("ui.blueprint_max_nodes"):
        raise UIValidationError([f"{where}: expansion exceeds {tuning.current("ui.blueprint_max_nodes")} nodes"])
    if node.get("type") == "slot":
        return copy.deepcopy((slots or {}).get(node["id"], []))
    errors = state["errors"]
    base = _subst({k: v for k, v in node.items() if k not in ("children", "slots")}, params, where, errors)
    if "widget" in base:
        wid = base["widget"]
        if wid in stack or len(stack) >= tuning.current("ui.blueprint_max_depth"):
            raise UIValidationError([f"{where}: widget recursion through {wid!r}"])
        wdoc = ctx.widget(wid)
        state["widgets"].add(wid)
        resolved = _resolve_params(wdoc, base.get("params", {}), f"{where}/{base['id']}", errors, ctx)
        caller_slots = {name: [n for child in content for n in _expand(child, params, slots, stack, ctx, state, where)]
                        for name, content in (node.get("slots") or {}).items()}
        produced = _expand(wdoc["root"], resolved, caller_slots, stack + [wid], ctx, state, f"{where}/{base['id']}")
        if len(produced) != 1:
            raise UIValidationError([f"{where}: widget {wid} must expand to exactly one root node"])
        root = produced[0]
        root["id"] = base["id"]
        if base.get("layout"):
            root["layout"] = {**root.get("layout", {}), **base["layout"]}
        if "visible_when" in base:
            root["visible_when"] = base["visible_when"]
        return [root]
    if "children" in node:
        base["children"] = [n for child in node["children"] for n in _expand(child, params, slots, stack, ctx, state, where)]
    return [base]


def _finalize(node: dict, prefix: str, errors: list[str]) -> None:
    node["path"] = f"{prefix}/{node['id']}" if prefix else node["id"]
    seen: set[str] = set()
    for child in node.get("children", []):
        if child["id"] in seen:
            errors.append(f"{node['path']}: duplicate sibling id {child['id']!r} after expansion")
        seen.add(child["id"])
        _finalize(child, node["path"], errors)


def _parse_color(value: str) -> tuple[float, float, float, float]:
    r, g, b = (int(value[i:i + 2], 16) for i in (1, 3, 5))
    a = int(value[7:9], 16) / 255 if len(value) == 9 else 1.0
    return r / 255, g / 255, b / 255, a


def _blend(fg: tuple, bg: tuple) -> tuple:
    a = fg[3]
    return tuple(fg[i] * a + bg[i] * (1 - a) for i in range(3)) + (1.0,)


def _luminance(color: tuple) -> float:
    def channel(c: float) -> float:
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * channel(color[0]) + 0.7152 * channel(color[1]) + 0.0722 * channel(color[2])


def contrast_ratio(fg: str, bg: str) -> float:
    background = _blend(_parse_color(bg), (0, 0, 0, 1.0))
    foreground = _blend(_parse_color(fg), background)
    hi, lo = sorted((_luminance(foreground), _luminance(background)), reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _resolve_style(prim: str, style: dict, theme: dict, where: str, errors: list[str]) -> dict[str, Any]:
    variants = theme.get("variants", {})
    name = style.get("variant")
    if name and name not in variants:
        errors.append(f"{where}: unknown variant {name!r}")
    merged: dict[str, str] = {}
    for source in (variants.get(prim, {}), variants.get(name, {}) if name else {}, {k: v for k, v in style.items() if k != "variant"}):
        merged.update(source)
    out: dict[str, Any] = {}
    for key, token in merged.items():
        if key in COLOR_STYLE:
            pool, label = theme["colors"], "colour"
        elif key in NUMBER_STYLE:
            pool, label = theme["numbers"], "number"
        else:
            pool, label = theme.get("fonts", {}), "font"
        if token not in pool:
            errors.append(f"{where}: unknown {label} token {token!r}")
        elif key == "font":
            out["font"] = "default" if pool[token] == {"builtin": "default"} else {"asset": pool[token]["asset"]}
        else:
            out[key] = pool[token]
    if prim in ("label", "button"):
        out.setdefault("color", theme["colors"]["text.primary"])
        out.setdefault("font_size", theme["numbers"]["size.md"])
    return out


def _compile_tree(node: dict, parent_bg: str, theme: dict, ctx: _Ctx, errors: list[str], used: dict) -> dict:
    where = node["path"]
    out: dict[str, Any] = {"path": where, "type": node["type"]}
    for key in ("props", "layout", "bind", "visible_when", "on"):
        if node.get(key):
            out[key] = node[key]
    style = _resolve_style(node["type"], node.get("style", {}), theme, where, errors)
    if style:
        out["style"] = style
    bg = parent_bg
    if "background" in style:
        bg = "#%02x%02x%02x" % tuple(round(c * 255) for c in _blend(_parse_color(style["background"]), _parse_color(parent_bg))[:3])
    if node["type"] in ("label", "button"):
        _check_text(node, style, bg, theme, ctx, where, errors)
    for key, spec in ctx.prims[node["type"]]["props"].items():
        if spec["type"] == "asset" and key in node.get("props", {}):
            used[node["props"][key]] = (spec["kinds"], where)
    if isinstance(style.get("font"), dict):
        used[style["font"]["asset"]] = (["font"], where)
    for name, path in node.get("bind", {}).items():
        used.setdefault("__bindings__", set()).add(path)
    if node.get("visible_when"):
        used.setdefault("__bindings__", set()).add(node["visible_when"]["path"])
    for event in node.get("on", {}).values():
        used.setdefault("__actions__", set()).add(event["action"])
    if node.get("children"):
        out["children"] = [_compile_tree(c, bg, theme, ctx, errors, used) for c in node["children"]]
    return out


def _check_text(node: dict, style: dict, bg: str, theme: dict, ctx: _Ctx, where: str, errors: list[str]) -> None:
    size = style["font_size"]
    minimum = theme.get("accessibility", {}).get("min_font_px", tuning.current("ui.min_font_px"))
    if size < minimum:
        errors.append(f"{where}: font size {size}px is below the theme minimum of {minimum}px")
    ratio = contrast_ratio(style["color"], bg)
    needed = tuning.current("ui.contrast_large") if size >= tuning.current("ui.large_text_px") else tuning.current("ui.contrast_normal")
    if ratio < needed:
        errors.append(f"{where}: text contrast {ratio:.2f}:1 is below {needed}:1 ({style['color']} on {bg})")
    template = ctx.strings.get(node["props"]["text_key"], "")
    placeholders, binds = set(PLACEHOLDER.findall(template)), set(node.get("bind", {}))
    if node["type"] == "button" and placeholders:
        errors.append(f"{where}: button text cannot contain placeholders")
    elif placeholders - binds:
        errors.append(f"{where}: text uses {sorted(placeholders - binds)} but they are not bound")
    elif binds - placeholders:
        errors.append(f"{where}: binds {sorted(binds - placeholders)} are not used in the text")


def compile_screen(root: Path, screen_id: str, write: bool = True) -> dict[str, Any]:
    """Expand widgets, resolve theme tokens, enforce asset and accessibility rules, write the manifest."""
    ctx = _Ctx(root)
    doc = load_doc(root, "screen", screen_id)
    rep = validate_screen_doc(doc, ctx)
    if rep.errors:
        raise UIValidationError(rep.errors)
    theme = load_doc(root, "theme", doc["theme"])
    theme_rep = validate_theme_doc(theme, ctx)
    if theme_rep.errors:
        raise UIValidationError([f"theme {doc['theme']}: {e}" for e in theme_rep.errors])
    errors: list[str] = []
    state = {"count": 0, "errors": errors, "widgets": set()}
    produced = _expand(doc["root"], {}, None, [], ctx, state, "root")
    if len(produced) != 1:
        raise UIValidationError(["root must expand to exactly one node"])
    tree = produced[0]
    _finalize(tree, "", errors)
    if errors:
        raise UIValidationError(errors)
    final = _Report()
    _validate_expanded(tree, ctx, final, is_root=True)
    if final.errors:
        raise UIValidationError(final.errors)
    used: dict[str, Any] = {}
    compiled_root = _compile_tree(tree, theme["colors"]["surface.base"], theme, ctx, errors, used)
    bindings = sorted(used.pop("__bindings__", set()))
    actions = sorted(used.pop("__actions__", set()))
    records = _resolve_assets(root, used, theme, errors)
    _check_focus(doc, compiled_root, errors)
    if errors:
        raise UIValidationError(errors)
    template_keys = sorted(_text_keys(compiled_root))
    source = {"screen": doc, "theme": theme, "widgets": {w: ctx.widget(w) for w in sorted(state["widgets"])},
              "primitives": ctx.prims, "catalog": {"providers": ctx.providers, "actions": ctx.actions},
              "strings": {k: ctx.strings[k] for k in template_keys}, "assets": {r["asset_id"]: r["sha256"] for r in records}}
    compiled = {
        "format": SCHEMA_VERSION, "kind": "compiled_screen", "screen_id": screen_id, "theme_id": doc["theme"],
        "source_hash": hashlib.sha256(_canon(source).encode("utf-8")).hexdigest(),
        "layer": doc.get("layer", tuning.current("ui.default_layer")), "modal": doc.get("modal", False), "initial_focus": doc.get("initial_focus", ""),
        "root": compiled_root, "bindings": bindings, "actions": actions, "text_keys": template_keys,
        "assets": [{"id": r["asset_id"], "kind": r["kind"], "format": r["format"], "file": r["file"], "sha256": r["sha256"]} for r in records],
    }
    if write:
        _write(_ui(root) / "compiled" / f"{screen_id}.json", compiled)
    return compiled


def _validate_expanded(node: dict, ctx: _Ctx, rep: _Report, is_root: bool) -> None:
    check = {k: v for k, v in node.items() if k != "path"}
    check["children"] = []
    shallow = _Report()
    _validate_node(check, node["path"], ctx, shallow, params=None, in_widget=False, is_root=is_root, allow_anchors=is_root)
    rep.errors.extend(shallow.errors)
    for child in node.get("children", []):
        _validate_expanded(child, ctx, rep, False)


def _text_keys(node: dict) -> set[str]:
    keys = {node["props"]["text_key"]} if "text_key" in node.get("props", {}) else set()
    for child in node.get("children", []):
        keys |= _text_keys(child)
    return keys


def _resolve_assets(root: Path, used: dict, theme: dict, errors: list[str]) -> list[dict]:
    policy = theme.get("media_policy", {})
    records, total = [], 0
    for asset_id, (kinds, where) in sorted(used.items()):
        try:
            record = assets.resolve_asset(root, asset_id, kinds)
        except assets.AssetError as error:
            errors.append(f"{where}: {error}")
            continue
        if policy.get("allowed_kinds") and record["kind"] not in policy["allowed_kinds"]:
            errors.append(f"{where}: theme policy does not allow {record['kind']} assets")
        tags = policy.get("style_tags", [])
        if tags and not set(tags) & set(record["style_tags"]):
            errors.append(f"{where}: asset {asset_id} has style tags {record['style_tags']}; the theme requires one of {tags}")
        total += record["bytes"]
        records.append(record)
    if len(records) > tuning.current("ui.blueprint_max_assets"):
        errors.append(f"screen uses {len(records)} assets; the limit is {tuning.current("ui.blueprint_max_assets")}")
    if total > (tuning.current("ui.blueprint_max_asset_mb") * 1024 * 1024):
        errors.append(f"screen assets total {total} bytes; the limit is {(tuning.current("ui.blueprint_max_asset_mb") * 1024 * 1024)}")
    return records


def _check_focus(doc: dict, tree: dict, errors: list[str]) -> None:
    index: dict[str, str] = {}

    def walk(node: dict) -> None:
        index[node["path"]] = node["type"]
        for child in node.get("children", []):
            walk(child)
    walk(tree)
    interactive = [p for p, t in index.items() if t in INTERACTIVE]
    focus = doc.get("initial_focus", "")
    if interactive and not focus:
        errors.append("screen has interactive nodes and needs initial_focus")
    elif focus and index.get(focus) not in INTERACTIVE:
        errors.append(f"initial_focus {focus!r} must be the path of an interactive node (button, item_list, text_input, item_grid)")


def compile_all(root: Path, write: bool = True) -> dict[str, Any]:
    compiled, failed = [], {}
    for screen_id in list_ids(root, "screen"):
        try:
            compile_screen(root, screen_id, write)
            compiled.append(screen_id)
        except (UIValidationError, FileNotFoundError, assets.AssetError) as error:
            failed[screen_id] = getattr(error, "errors", [str(error)])
    return {"compiled": compiled, "failed": failed}


# ---------------------------------------------------------------------- editing

def merge_patch(target: Any, patch: Any) -> Any:
    """RFC 7386 JSON merge patch: objects merge, null deletes, everything else replaces."""
    if not isinstance(patch, dict):
        return copy.deepcopy(patch)
    result = copy.deepcopy(target) if isinstance(target, dict) else {}
    for key, value in patch.items():
        if value is None:
            result.pop(key, None)
        else:
            result[key] = merge_patch(result.get(key), value)
    return result


def _screens_ok(root: Path) -> dict[str, list[str]]:
    result = compile_all(root, write=False)
    return {**{s: [] for s in result["compiled"]}, **result["failed"]}


def _save(root: Path, kind: str, doc_id: str, new: dict, old: dict | None, role: str) -> dict[str, Any]:
    ctx = _Ctx(root)
    new = copy.deepcopy(new)
    new["kind"], new["id"] = kind, doc_id
    new["version"] = (old["version"] + 1) if old else 1
    classes = _check_role(kind, old or {}, new, role, ctx.prims)
    rep = _report_for(root, kind, new, ctx)
    if rep.errors:
        raise UIValidationError(rep.errors)
    path = _doc_path(root, kind, doc_id)
    before_bytes = path.read_bytes() if path.exists() else None
    before = _screens_ok(root)
    _write(path, new)
    after = _screens_ok(root)
    broken = {s: errs for s, errs in after.items() if errs and s in before and not before[s]}
    if broken:
        if before_bytes is None:
            path.unlink()
        else:
            path.write_bytes(before_bytes)
        raise UIValidationError([f"change would break screen {s}: {errs[0]}" for s, errs in broken.items()])
    result: dict[str, Any] = {"saved": True, "kind": kind, "id": doc_id, "version": new["version"],
                              "changed_classes": sorted(classes), "warnings": rep.warnings}
    if kind == "screen":
        errs = after.get(doc_id, [])
        result["compile"] = {"ok": not errs, "errors": errs}
    return result


def create_doc(root: Path, kind: str, doc_id: str, definition: dict[str, Any], role: str, overwrite: bool = False) -> dict[str, Any]:
    path = _doc_path(root, kind, doc_id)
    old = _read(path) if path.exists() else None
    if old and not overwrite:
        raise FileExistsError(f"{kind} already exists: {doc_id}")
    return _save(root, kind, doc_id, definition, old, role)


def update_doc(root: Path, kind: str, doc_id: str, patch: dict[str, Any], role: str) -> dict[str, Any]:
    old = load_doc(root, kind, doc_id)
    return _save(root, kind, doc_id, merge_patch(old, patch), old, role)


def get_doc(root: Path, kind: str, doc_id: str) -> dict[str, Any]:
    return load_doc(root, kind, doc_id)


def list_docs(root: Path, kind: str) -> dict[str, Any]:
    items = []
    for doc_id in list_ids(root, kind):
        doc = load_doc(root, kind, doc_id)
        items.append({"id": doc_id, "version": doc.get("version"), "description": doc.get("description", "")})
    return {"kind": kind, "count": len(items), "items": items}
