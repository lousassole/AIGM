"""Role tokens: proof of role for UI edits and GM decisions.

Without tokens, the `role` argument is a convention any caller can claim. A human issues tokens
with `tools/role_tokens.py` (a command-line tool, not an MCP tool), so an agent that reaches the
project only through MCP tools cannot mint one. Once any token exists, enforcement is on:
- ui_create, ui_update, and ui_asset_register take their role from a valid role_token.
- ui_asset_review and ui_asset_revoke need a token for the gm role.
Tokens are stored as SHA-256 hashes. With GM_INTEGRITY_KEY set (see integrity.py), the file is
signed, an edited file fails closed, and a missing file blocks every role-gated call instead of
turning enforcement off. Without the key, anyone with write access to the project files can issue
tokens.
"""
from __future__ import annotations

import hashlib
import json
import re
import secrets
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import integrity

ROLES = ("art", "gm", "coding", "director", "agent")  # director and agent may draft characters; only gm approves
_LABEL = re.compile(r"^[A-Za-z0-9_.-]{1,40}$")


def _path(root: Path) -> Path:
    return Path(root) / "content" / "ui" / "role_tokens.json"


def _hash(token: str) -> str:
    return hashlib.sha256(str(token).encode()).hexdigest()


def _load(root: Path) -> dict[str, Any]:
    p = _path(root)
    if not p.exists():
        if integrity.enabled():
            raise integrity.IntegrityError("Role token file is missing while GM_INTEGRITY_KEY is set. "
                                           "A human can create it with tools/integrity.py sign")
        return {"format": 1, "tokens": {}}
    data = json.loads(p.read_text(encoding="utf-8"))
    integrity.verify(data, "The role token file")
    return data


def _load_for_write(root: Path) -> dict[str, Any]:
    p = _path(root)
    return _load(root) if p.exists() else {"format": 1, "tokens": {}}


def _save(root: Path, data: dict[str, Any]) -> None:
    p = _path(root)
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(integrity.sign(data), indent=2) + "\n", encoding="utf-8")
    tmp.replace(p)


def enforced(root: Path) -> bool:
    return bool(_load(root)["tokens"])


def issue(root: Path, role: str, label: str) -> str:
    """Create a token for a role. The token is returned once and stored only as a hash."""
    if role not in ROLES:
        raise ValueError(f"role must be one of {ROLES}")
    if not _LABEL.match(str(label)):
        raise ValueError("label must be 1-40 letters, digits, dots, underscores, or hyphens")
    data = _load_for_write(root)
    if any(e["label"] == label for e in data["tokens"].values()):
        raise ValueError(f"label already in use: {label}")
    token = secrets.token_urlsafe(24)
    data["tokens"][_hash(token)] = {"role": role, "label": label,
                                    "issued_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    _save(root, data)
    return token


def revoke(root: Path, label: str) -> int:
    data = _load_for_write(root)
    keep = {h: e for h, e in data["tokens"].items() if e["label"] != label}
    removed = len(data["tokens"]) - len(keep)
    data["tokens"] = keep
    _save(root, data)
    return removed


def list_tokens(root: Path) -> list[dict[str, Any]]:
    return sorted((dict(e) for e in _load(root)["tokens"].values()), key=lambda e: e["label"])


def resolve(root: Path, role: str | None, role_token: str | None) -> str:
    """Return the role to act as. With no tokens issued, the stated role passes through unchanged."""
    data = _load(root)
    if not data["tokens"]:
        return role or ""
    if not role_token:
        raise PermissionError("Role tokens are enabled: pass role_token")
    entry = data["tokens"].get(_hash(role_token))
    if entry is None:
        raise PermissionError("Unknown or revoked role token")
    if role and role != entry["role"]:
        raise PermissionError(f"This token is for role {entry['role']!r}, not {role!r}")
    return entry["role"]


def require_gm(root: Path, role_token: str | None) -> None:
    """With enforcement on, only a gm token passes. Without it, nothing is checked here."""
    if enforced(root):
        if resolve(root, None, role_token) != "gm":
            raise PermissionError("This action needs a gm role token")
