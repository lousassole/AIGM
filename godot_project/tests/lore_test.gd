extends Node
## Headless test for GMLore and the book screens.
## Run: godot --headless --path godot_project res://tests/lore_test.tscn

var failures: Array[String] = []

func _check(condition: bool, label: String) -> void:
    if condition:
        print("PASS  %s" % label)
    else:
        print("FAIL  %s" % label)
        failures.append(label)

func _write(path: String, data: Variant) -> void:
    DirAccess.make_dir_recursive_absolute(path.get_base_dir())
    var file := FileAccess.open(path, FileAccess.WRITE)
    file.store_string(JSON.stringify(data))

func _ready() -> void:
    await _run()
    print("---")
    print("%d failure(s)" % failures.size())
    get_tree().quit(1 if failures.size() > 0 else 0)

func _run() -> void:
    var root := "user://lore_test"
    _write(root + "/active.json", {"world_id": "t"})
    _write(root + "/worlds/t/books/index.json", {"world_id": "t", "books": [
        {"id": "b1", "title": "Chronicle of Test", "kind": "chronicle", "pages": 3, "year_written": 9},
        {"id": "b2", "title": "Gazetteer", "kind": "gazetteer", "pages": 1, "year_written": 9}]})
    _write(root + "/worlds/t/books/b1.json", {"id": "b1", "title": "Chronicle of Test", "pages": ["Year 1: A.", "Year 2: B.", "Year 3: C."]})
    _write(root + "/worlds/t/books/b2.json", {"id": "b2", "title": "Gazetteer", "pages": ["Town."]})
    var long_page := ""
    for i in 12:
        long_page += "Year %d: A long line about a king, a war, and a town.\n" % i
    _write(root + "/worlds/t/books/b3.json", {"id": "b3", "title": "Long Book", "pages": [long_page]})

    # Empty world: screens still open and nothing crashes.
    _check(GMLore.books().is_empty() or GMLore.world_id != "t", "no books before pointing at the fixture")
    var host0 := Control.new()
    host0.size = Vector2(1280, 720)
    add_child(host0)
    _check(GMUI.open_screen("book_reader", host0), "book_reader opens with no book")
    _check(GMUI.open_screen("library", host0), "library opens with no books")
    GMUI.close_all()
    host0.queue_free()

    GMLore.lore_root = root
    GMLore.reload()
    _check(GMLore.world_id == "t", "active world read")
    _check(GMLore.books().size() == 2, "index lists two books")
    _check(not GMLore.open_book("nope"), "missing book refused")
    _check(not GMLore.open_book("../b1"), "path traversal refused")
    _check(GMLore.open_book("b1"), "book opens")
    _check(GMLore.page_count() == 3 and GMLore.page_number() == 1, "starts on page 1 of 3")
    _check(GMLore.page_text() == "Year 1: A.", "page text")
    _check(not GMLore.prev_page(), "cannot page before the first")
    _check(GMLore.next_page() and GMLore.next_page(), "pages forward")
    _check(not GMLore.next_page() and GMLore.page_number() == 3, "cannot page past the last")

    _check(GMUI.get_value("lore.book.title") == "Chronicle of Test", "title provider")
    _check(str(GMUI.get_value("lore.book.page")) == "Year 3: C.", "page provider")
    _check(int(GMUI.get_value("lore.book.page_count")) == 3, "count provider")
    var items: Array = GMUI.get_value("lore.books.list")
    _check(items.size() == 2 and str(items[0].id) == "b1", "list provider")

    var host := Control.new()
    host.size = Vector2(1280, 720)
    add_child(host)
    GMLore.open_book("b1")
    _check(GMUI.open_screen("book_reader", host), "book_reader opens")
    await get_tree().process_frame
    GMUI.refresh()
    var page_label := GMUI.get_control("book_reader", "book_reader/column/page/text") as Label
    var counter := GMUI.get_control("book_reader", "book_reader/column/counter") as Label
    _check(page_label != null and page_label.text == "Year 1: A.", "screen shows page 1")
    _check(counter != null and counter.text == "Page 1 of 3", "screen shows counter")
    _check(GMUI.dispatch({"action": "lore_next_page", "args": {}}), "next page action runs")
    GMUI.refresh()
    _check(page_label.text == "Year 2: B." and counter.text == "Page 2 of 3", "screen follows the page")
    GMUI.revoke("ui")
    _check(not GMUI.dispatch({"action": "lore_next_page", "args": {}}), "action denied without the ui permission")
    GMUI.grant("ui")
    _check(GMUI.dispatch({"action": "open_book", "args": {}}, "b2"), "open_book action opens the selection")
    _check(GMLore.page_text() == "Town." and GMUI.is_open("book_reader"), "selected book shows")
    _check(not GMUI.dispatch({"action": "open_book", "args": {}}, "zzz"), "open_book refuses an unknown id")
    GMUI.close_all()
    host.queue_free()

    # A full page of text stays on a small screen.
    GMLore.open_book("b3")
    var small := Control.new()
    small.size = Vector2(800, 450)
    add_child(small)
    GMUI.open_screen("book_reader", small)
    await get_tree().process_frame
    await get_tree().process_frame
    var bounds := Rect2(Vector2.ZERO, small.size).grow(1.0)
    var inside := true
    for item in GMUI.dump_layout("book_reader"):
        if not str(item.path).begins_with("book_reader/column/page/"):  # clipped by the scroll area
            inside = inside and bounds.encloses(item.rect)
    _check(inside, "book_reader with a full page stays inside 800x450")
    var text := GMUI.get_control("book_reader", "book_reader/column/page/text") as Label
    _check(text.size.y > 200.0, "long page overflows into the scroll area")
    GMUI.close_all()
    small.queue_free()
