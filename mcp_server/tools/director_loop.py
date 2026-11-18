#!/usr/bin/env python3
"""Run Director reasoning continuously: one think pass every --interval seconds.

  python mcp_server/tools/director_loop.py --director default_director --interval 5
A pass interrupted by a checkpoint restore is deferred to the next tick. Ctrl+C stops the loop.
"""
import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import director_brain  # noqa: E402
import embeddings  # noqa: E402


def run_once(root: Path, director_id: str) -> dict:
    profile = director_brain.load_profile(root, director_id)
    pair = director_brain.chat_caller(root, profile)
    chat, model = pair if pair else (None, "")
    try:
        epair = embeddings.endpoint_embedder(root)
    except ValueError:
        epair = None
    embed, embed_model = epair if epair else (None, "")
    return director_brain.think(root, director_id, chat=chat, model_id=model, embedder=embed, embed_model=embed_model)


def main(argv=None) -> int:
    default = os.environ.get("GODOT_GAME_MASTER_PROJECT") or str(Path(__file__).resolve().parents[2] / "godot_project")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=default)
    parser.add_argument("--director", default="default_director")
    parser.add_argument("--interval", type=float, default=5.0)
    parser.add_argument("--once", action="store_true", help="run one pass and exit")
    args = parser.parse_args(argv)
    root = Path(args.project)
    while True:
        try:
            result = run_once(root, args.director)
            if result.get("batches"):
                print(result, flush=True)
        except Exception as exc:  # noqa: BLE001 keep the loop alive; report and retry next tick
            print(f"director pass failed: {exc}", file=sys.stderr, flush=True)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(max(0.5, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
