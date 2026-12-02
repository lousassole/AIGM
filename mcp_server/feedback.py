"""Player feedback for the GM: bug reports, issues, questions, requests, ideas.

Godot's GMFeedback writes each message to content/feedback/inbox/ with context (scene, build,
player position, recent events, latest checkpoint). This module files them under
content/feedback/items/, tracks their status, and sends GM replies back to the game through
content/feedback/replies/. Feedback lives outside checkpoints: restoring a save never loses it.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Any
import tuning

KINDS = ("bug", "issue", "question", "request", "idea")
STATUSES = ("open", "acknowledged", "answered", "resolved", "wont_fix")
_ID = re.compile(r"^fb_[0-9]{1,20}_[0-9]{1,6}$")


class FeedbackError(ValueError):
    pass


def _dir(root: Path) -> Path:
    return Path(root) / "content" / "feedback"


def _write(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def ingest(root: Path) -> int:
    """File new messages from the inbox as open items. Invalid files move to inbox/rejected/."""
    inbox = _dir(root) / "inbox"
    count = 0
    for path in sorted(inbox.glob("fb_*.json")) if inbox.is_dir() else []:
        try:
            item = json.loads(path.read_text(encoding="utf-8"))
            valid = (isinstance(item, dict) and _ID.match(str(item.get("id", ""))) and item.get("kind") in KINDS
                     and isinstance(item.get("text"), str) and item["text"].strip() and path.stem == item["id"])
        except (OSError, ValueError):
            valid = False
        if not valid:
            dest = inbox / "rejected" / path.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            path.replace(dest)
            continue
        item.update(status="open", text=item["text"][:tuning.current("feedback.max_text")], history=[{"at": time.time(), "status": "open"}], replies=[])
        _write(_dir(root) / "items" / f"{item['id']}.json", item)
        path.unlink()
        count += 1
    return count


def _load(root: Path, item_id: str) -> dict:
    if not _ID.match(str(item_id)):
        raise FeedbackError(f"Invalid feedback id: {item_id}")
    path = _dir(root) / "items" / f"{item_id}.json"
    if not path.exists():
        raise FeedbackError(f"Unknown feedback: {item_id}")
    return json.loads(path.read_text(encoding="utf-8"))


def list_items(root: Path, status: str | None = None, kind: str | None = None, limit: int = 50) -> dict:
    new = ingest(root)
    items = []
    d = _dir(root) / "items"
    for path in sorted(d.glob("fb_*.json"), reverse=True) if d.is_dir() else []:
        item = json.loads(path.read_text(encoding="utf-8"))
        if (status is None or item["status"] == status) and (kind is None or item["kind"] == kind):
            items.append({k: item[k] for k in ("id", "kind", "status", "text", "created_unix")} | {"replies": len(item["replies"])})
    counts: dict[str, int] = {}
    for path in d.glob("fb_*.json") if d.is_dir() else []:
        st = json.loads(path.read_text(encoding="utf-8"))["status"]
        counts[st] = counts.get(st, 0) + 1
    return {"new": new, "counts": counts, "items": items[: max(1, min(int(limit), tuning.current("tools.page_max")))]}


def get(root: Path, item_id: str) -> dict:
    ingest(root)
    return _load(root, item_id)


def update(root: Path, item_id: str, status: str, note: str = "", agent_id: str | None = None) -> dict:
    if status not in STATUSES:
        raise FeedbackError(f"status must be one of {STATUSES}")
    item = _load(root, item_id)
    item["status"] = status
    item["history"].append({"at": time.time(), "status": status, "note": str(note)[:tuning.current("feedback.note_chars")]})
    _write(_dir(root) / "items" / f"{item_id}.json", item)
    if status == "resolved" and agent_id:
        import agent_framework as agents
        try:
            agents.add_memory(root, agent_id, f"Feedback {item_id} resolved: {note}", kind="resolution", importance=2)
        except Exception:
            pass
    return item


def reply(root: Path, item_id: str, text: str, status: str = "answered") -> dict:
    """Answer the player in game. The reply shows as an announcement the next time the game polls."""
    if not str(text).strip():
        raise FeedbackError("A reply needs text")
    item = update(root, item_id, status, "replied")
    message = " ".join(str(text).split())[:tuning.current("feedback.reply_max")]
    item["replies"].append({"at": time.time(), "text": message})
    _write(_dir(root) / "items" / f"{item_id}.json", item)
    _write(_dir(root) / "replies" / f"{item_id}_{len(item['replies'])}.json", {"id": item_id, "reply": message, "status": status})
    return item
