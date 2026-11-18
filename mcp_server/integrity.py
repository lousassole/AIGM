"""File integrity for trust-bearing state: role tokens and Director memory.

Set GM_INTEGRITY_KEY (16+ characters) in the MCP server's environment. Every save then carries
an HMAC-SHA256 over the file's content, and every load verifies it. A file changed by anything
other than these modules fails closed. The key lives in the environment, not the project, so an
agent that can write project files but cannot read the server's environment cannot forge a file.

This protects integrity only. Files stay readable by design: the bundle hides nothing, and the key
exists to stop unrecorded changes to rules and memory.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
from typing import Any

ENV = "GM_INTEGRITY_KEY"
FIELD = "mac"


class IntegrityError(PermissionError):
    pass


def key() -> bytes | None:
    value = os.environ.get(ENV, "")
    if not value:
        return None
    if len(value) < 16:
        raise IntegrityError(f"{ENV} must be at least 16 characters")
    return value.encode()


def enabled() -> bool:
    return key() is not None


def _digest(k: bytes, data: dict[str, Any]) -> str:
    body = json.dumps({n: v for n, v in data.items() if n != FIELD}, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return hmac.new(k, body.encode(), hashlib.sha256).hexdigest()


def sign(data: dict[str, Any]) -> dict[str, Any]:
    """Add or refresh the MAC when a key is set. Without a key the data is returned unchanged."""
    k = key()
    if k is None:
        data.pop(FIELD, None)
        return data
    data[FIELD] = _digest(k, data)
    return data


def verify(data: dict[str, Any], what: str) -> None:
    """Raise IntegrityError when a key is set and the MAC is missing or wrong."""
    k = key()
    if k is None:
        return
    if not hmac.compare_digest(str(data.get(FIELD, "")), _digest(k, data)):
        raise IntegrityError(f"{what} was changed outside its tools, or was saved before {ENV} was set. "
                             "A human can adopt it with tools/integrity.py sign")
