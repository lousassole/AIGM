#!/usr/bin/env python3
"""Run the NPC agent runtime continuously: one think pass every --interval seconds.

  python mcp_server/tools/agent_loop.py --interval 1
Ctrl+C stops it. A pass interrupted by a checkpoint restore retries on the next tick.
"""
import argparse
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import agent_runtime  # noqa: E402


def main(argv=None) -> int:
    default = os.environ.get("GODOT_GAME_MASTER_PROJECT") or str(Path(__file__).resolve().parents[2] / "godot_project")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=default)
    parser.add_argument("--interval", type=float, default=1.0)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args(argv)
    root = Path(args.project)
    while True:
        try:
            out = agent_runtime.think(root, lambda profile: agent_runtime.chat_caller(root, profile))
            if out.get("batches"):
                print(out, flush=True)
        except Exception as exc:  # noqa: BLE001 keep the loop alive
            print(f"agent pass failed: {exc}", file=sys.stderr, flush=True)
            if args.once:
                return 1
        if args.once:
            return 0
        time.sleep(max(0.2, args.interval))


if __name__ == "__main__":
    raise SystemExit(main())
