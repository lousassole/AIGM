"""Measure Director memory recall quality: recall@k and mean reciprocal rank (MRR).

The built-in set pairs facts with paraphrased questions that share few words with them, which is
where keyword recall fails and embeddings should help. Run it per model to choose an embeddings
route. Custom cases can test a real palace: each case names the entry ids a query should find.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any, Callable

import director_memory as dm

BUILTIN = [
    ("The king was crowned in the great hall", "coronation of the monarch"),
    ("A plague swept through the river towns", "disease outbreak along the water"),
    ("The dwarves besieged the elven fortress", "siege of the elf stronghold"),
    ("Bandits robbed the merchant caravan", "thieves attacked traders"),
    ("The harvest failed and the people starved", "famine and crop failure"),
    ("A dragon burned the northern villages", "wyrm attack on settlements up north"),
    ("The queen signed a treaty with the goblins", "peace agreement with goblin tribes"),
    ("Miners found a silver seam under the mountain", "precious ore discovered in the peaks"),
    ("The prince was murdered in his sleep", "assassination of the heir"),
    ("Floods drowned the lowland farms", "rising waters destroyed the fields"),
    ("The guild raised taxes on imported cloth", "tariff on fabric"),
    ("A comet appeared and priests foretold doom", "omen in the sky"),
]


def _score(rank_lists: list[tuple[list[str], set[str]]], k: int) -> dict[str, float]:
    hits = rr = 0.0
    for ranked, expected in rank_lists:
        top = ranked[:k]
        if expected & set(top):
            hits += 1
        for i, eid in enumerate(ranked, 1):
            if eid in expected:
                rr += 1.0 / i
                break
    n = max(1, len(rank_lists))
    return {"recall_at_k": round(hits / n, 3), "mrr": round(rr / n, 3)}


def evaluate(root: Path, director_id: str, cases: list[dict], k: int = 3,
             embedder: Callable[[list[str]], list[list[float]]] | None = None, model_id: str = "") -> dict[str, Any]:
    """cases: [{"query": str, "expected": [entry ids]}]. Returns keyword and, with an embedder, semantic scores."""
    k = max(1, min(int(k), 20))
    modes: dict[str, Any] = {}
    for mode, emb in (("keyword", None), ("semantic", embedder)):
        if mode == "semantic" and emb is None:
            continue
        rows, details = [], []
        for case in cases:
            hits = dm.recall(root, director_id, case["query"], limit=50, embedder=emb, model_id=model_id)
            ranked = [h["id"] for h in hits]
            expected = set(case["expected"])
            rows.append((ranked, expected))
            first = next((i for i, eid in enumerate(ranked, 1) if eid in expected), None)
            details.append({"query": case["query"], "rank": first})
        modes[mode] = {**_score(rows, k), "cases": details}
    return {"k": k, "cases": len(cases), "model": model_id or None, "modes": modes}


def evaluate_builtin(k: int = 3, embedder: Callable[[list[str]], list[list[float]]] | None = None,
                     model_id: str = "") -> dict[str, Any]:
    """Score the built-in paraphrase set in a throwaway palace. Real memory is untouched."""
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        cases = []
        for i, (fact, query) in enumerate(BUILTIN):
            out = dm.remember(root, "eval", "w", "r", fact, 3, i)
            cases.append({"query": query, "expected": [out["id"]]})
        if embedder is not None:
            dm.embed_missing(root, "eval", embedder, model_id)
        return evaluate(root, "eval", cases, k, embedder, model_id)
