extends Node
## In-game books generated from simulated history (see mcp_server/lore_api.py).
## Reads content/lore/active.json, then worlds/<id>/books/. Feeds GMUI providers for the
## book_reader and library screens. A book is paginated JSON: {id, title, kind, pages[]}.

signal book_opened(book_id: String)

var lore_root := "res://content/lore"
var world_id := ""

var _index: Array = []
var _book: Dictionary = {}
var _page := 0

func _ready() -> void:
    reload()
    var ui := get_node_or_null("/root/GMUI")
    if ui == null:
        return
    ui.register_getter("lore.book.title", func() -> Variant: return str(_book.get("title", "")))
    ui.register_getter("lore.book.page", func() -> Variant: return page_text())
    ui.register_getter("lore.book.page_number", func() -> Variant: return page_number())
    ui.register_getter("lore.book.page_count", func() -> Variant: return page_count())
    ui.register_getter("lore.books.list", func() -> Variant:
        var items: Array = []
        for entry in _index:
            items.append({"id": str(entry.id), "text": "%s (%d pp.)" % [str(entry.title), int(entry.pages)]})
        return items)
    ui.register_action("lore_next_page", func(_args: Dictionary, _sel: String) -> bool: return next_page())
    ui.register_action("lore_prev_page", func(_args: Dictionary, _sel: String) -> bool: return prev_page())
    ui.register_action("open_book", func(_args: Dictionary, sel: String) -> bool:
        if not open_book(sel):
            return false
        return ui.open_screen("book_reader"))

func _read_json(path: String) -> Variant:
    if not FileAccess.file_exists(path):
        return null
    var file := FileAccess.open(path, FileAccess.READ)
    if file == null:
        return null
    return JSON.parse_string(file.get_as_text())

func reload() -> void:
    _index = []
    _book = {}
    _page = 0
    world_id = ""
    var active: Variant = _read_json("%s/active.json" % lore_root)
    if active is Dictionary:
        world_id = str((active as Dictionary).get("world_id", ""))
    if world_id.is_empty():
        return
    var index: Variant = _read_json("%s/worlds/%s/books/index.json" % [lore_root, world_id])
    if index is Dictionary and (index as Dictionary).get("books") is Array:
        _index = (index as Dictionary).books

func books() -> Array:
    return _index.duplicate(true)

func open_book(book_id: String) -> bool:
    if book_id.is_empty() or book_id.contains("/") or book_id.contains("\\") or book_id.contains(".."):
        return false
    var data: Variant = _read_json("%s/worlds/%s/books/%s.json" % [lore_root, world_id, book_id])
    if not (data is Dictionary) or not ((data as Dictionary).get("pages") is Array) or (data as Dictionary).pages.is_empty():
        return false
    _book = data
    _page = 0
    book_opened.emit(book_id)
    return true

func close_book() -> void:
    _book = {}
    _page = 0

func page_count() -> int:
    return (_book.get("pages", []) as Array).size()

func page_number() -> int:
    return _page + 1 if page_count() > 0 else 0

func page_text() -> String:
    if page_count() == 0:
        return ""
    return str((_book.pages as Array)[_page])

func next_page() -> bool:
    if _page + 1 >= page_count():
        return false
    _page += 1
    return true

func prev_page() -> bool:
    if _page <= 0:
        return false
    _page -= 1
    return true
