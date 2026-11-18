"""Embedding client for Director memory. Uses the model route "embeddings" and an OpenAI-compatible
endpoint. Memory text may be private, so the endpoint must be loopback."""
from __future__ import annotations

import json
import math
import os
import urllib.request
from pathlib import Path
from typing import Callable
from urllib.parse import urlparse

import model_registry as models
import tuning

LOOPBACK = {"127.0.0.1", "localhost", "::1"}


def cosine(a: list[float], b: list[float]) -> float:
    if not a or len(a) != len(b):
        return 0.0
    dot = sum(x * y for x, y in zip(a, b))
    na, nb = math.sqrt(sum(x * x for x in a)), math.sqrt(sum(y * y for y in b))
    return dot / (na * nb) if na and nb else 0.0


def endpoint_embedder(root: Path, timeout: float = 20.0) -> tuple[Callable[[list[str]], list[list[float]]], str] | None:
    """Return (embed, model_id) for the configured route, or None when no route exists."""
    route = models.resolve_route(root, "embeddings")
    if not route["configured"]:
        return None
    base = route["base_url"].rstrip("/")
    if urlparse(base).hostname not in LOOPBACK:
        raise ValueError("Embeddings must use a loopback endpoint because memory text is private")
    url = base + ("/embeddings" if base.endswith("/v1") else "/v1/embeddings")
    model = route["model_id"]
    env = route.get("credential_env_var")

    def embed(texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for i in range(0, len(texts), tuning.current("embeddings.batch")):
            chunk = texts[i:i + tuning.current("embeddings.batch")]
            headers = {"Content-Type": "application/json"}
            if env and os.environ.get(env):
                headers["Authorization"] = "Bearer " + os.environ[env]
            req = urllib.request.Request(url, json.dumps({"model": model, "input": chunk}).encode(), headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 loopback checked above
                data = json.loads(resp.read().decode())["data"]
            data = sorted(data, key=lambda d: d["index"])
            vecs = [[float(x) for x in d["embedding"]] for d in data]
            if len(vecs) != len(chunk) or any(not v for v in vecs):
                raise ValueError("Embedding endpoint returned the wrong number of vectors")
            out += vecs
        return out

    return embed, model
