# UI Blueprints

Agents build UI from declarative data. They never write scene files or scripts.

## Artifacts

| Kind | Location | Purpose |
| --- | --- | --- |
| theme | `content/ui/themes/<id>.json` | Named colors, numbers, fonts, variants, accessibility minimums, media policy |
| widget | `content/ui/widgets/<id>.json` | Reusable subtree with typed parameters and slots |
| screen | `content/ui/screens/<id>.json` | Root node, layer, modal flag, initial focus |
| compiled | `content/ui/compiled/<id>.json` | Generated. Every token resolved. The only file the engine reads |

Fixed vocabularies, edited only by coding agents in reviewed code:

- `primitives.json`: the primitives (panel, vbox, hbox, grid, margin, scroll, label, button, progress, texture, item_list, text_input, spacer, separator, avatar, world_map, color_picker, item_grid). `color_picker` binds `color` (`#rrggbb`) and sends `changed` with the new color as the selection. `item_grid` binds `grid` (a provider of type `grid`, see docs/INVENTORY.md), sends `selected` with an item's uid and `moved` with a JSON move as the selection, and takes focus. `item_list` entries may carry `color`.
- `catalog.json`: data providers, actions, and permissions.
- `strings/en.json`: all visible text. Nodes carry `text_key`, never raw text.

## Roles

Every field belongs to one class. A caller declares a role. Updates are diffed by class and fail closed.

| Role | Classes |
| --- | --- |
| art | style, media |
| gm | layout, content, logic |
| coding | every class, including policy and unclassified |

An update that would break a screen that compiled before is rolled back and reported.

## Compile checks

- Paths, URLs, and data URIs are refused in every string field.
- Colors and sizes must be theme tokens. Raw hex values are refused.
- Providers, actions, and screens must exist. Provider types must match the bound property.
- `takes_selection` actions are allowed only on a `selected` event.
- Widget cycles, missing parameters, unknown slots, and duplicate sibling ids are refused.
- WCAG contrast: 4.5:1 for normal text, 3:1 at 24 px and above. Font size must meet the theme minimum.
- Every `{placeholder}` in a string must be bound, and every bind must be used.
- Screens with interactive nodes need a valid `initial_focus`.
- Limits: 8 levels, 400 nodes, 24 assets, and 4 MB of assets per screen.

## Asset governance

Media is the risk. The pipeline blocks it at four points.

1. **Register.** Source files must sit in `generated_resources/creative_services/incoming`. Magic bytes decide the format. GIF, APNG, animated WebP, and files with trailing data are refused. Per-kind size and dimension limits apply. A license and provenance record is required. Status starts as `pending`.
2. **Review.** A GM approves or rejects after viewing the file. Approval pins the SHA-256. Imported assets also need `rights_confirmed`. Rejection adds the bytes and a perceptual hash to a denylist. The same file cannot return under another id. A re-encoded, rescaled, recolored, or mirrored copy is flagged as a near match and needs `allow_near_match=true` from the GM. Images must fully decode, and decoded dimensions must match the header.
3. **Compile.** Only approved assets of the right kind, matching the theme `media_policy` style tags, resolve. Hash mismatches quarantine the asset.
4. **Load.** `GMUI` re-checks status and hash before decoding any texture. A swapped file draws nothing.

Tools: `ui_asset_register`, `ui_asset_get`, `ui_asset_list`, `ui_asset_review`, `ui_asset_revoke`, `ui_asset_verify`.

## Runtime (`GMUI`)

- `open_screen(id, host = null)`, `close_screen(id = "")`, `close_all()`, `is_open`, `top_screen`.
- `publish(path, value)` pushes provider values. `register_getter(path, callable)` pulls them. Bindings refresh at 10 Hz.
- `register_action(name, handler)` adds an action. Add it to `catalog.json` as well.
- `grant(permission)` and `revoke(permission)`. Default grants: `ui`, `events`. The GM grants `checkpoint` and `profiles`.
- `emit_event` publishes under the `ui.` prefix only.
- `dump_layout(id)` returns the global rectangle of every control, for tests.

## MCP tools

`ui_catalog`, `ui_list`, `ui_get`, `ui_create`, `ui_update`, `ui_validate`, `ui_compile`, `ui_compile_all`, plus the six asset tools above.

## Adding a primitive

1. Add it to `primitives.json` with per-prop classes.
2. Add `_build_<name>` to `gm_ui_manager.gd`.
3. Run the tests. `test_ui_runtime_parity.py` fails if either side is missing.

## Limits

- Perceptual matching (dHash) also stores each refused image at four rotations and eight crops, and checks candidates at two center crops to catch added frames. Original pairs match within 10 of 64 bits; variant pairs within 8. It misses heavy edits, collages, crops below 70 percent, and near-flat images. It cannot recognize a copyrighted character or logo. Human review is the control.
- Role tokens: until a human issues one with `python mcp_server/tools/role_tokens.py issue <role> <label>`, the `role` argument is a declared label and the host must confirm `ui_asset_review` and `ui_asset_revoke`. Once any token exists, `ui_create`, `ui_update`, and `ui_asset_register` take the role from `role_token`, and review and revoke need a gm token. Tokens are stored hashed. With `GM_INTEGRITY_KEY` set, the token file is signed: an edited file fails closed, and a deleted file blocks role-gated calls. Without the key, anyone with write access to the project files can issue tokens.
- Theme fonts are not applied yet. Screens use the engine default font.
- Only English strings ship. The structure supports more.
- The vertical slice still uses hard-coded labels.
- Gamepad focus order follows the tree. Custom neighbors are not supported.
