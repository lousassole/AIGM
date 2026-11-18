#!/usr/bin/env python3
"""Adopt or check signed files. Run by a human with GM_INTEGRITY_KEY set; not an MCP tool.

  python mcp_server/tools/integrity.py verify          report the state of every signed file
  python mcp_server/tools/integrity.py sign            sign the token file (created empty if missing)
                                                       and every Director memory file as they are now
Signing trusts the current content. Inspect files you did not write before signing them.
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import integrity  # noqa: E402


def _files(root: Path) -> list[Path]:
    out = [root / "content" / "ui" / "role_tokens.json"]
    mem = root / "content" / "director_memory"
    if mem.is_dir():
        out += sorted(mem.glob("*.json"))
    return out


def main(argv=None) -> int:
    default = os.environ.get("GODOT_GAME_MASTER_PROJECT") or str(Path(__file__).resolve().parents[2] / "godot_project")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=default)
    parser.add_argument("cmd", choices=["verify", "sign"])
    args = parser.parse_args(argv)
    if not integrity.enabled():
        print(f"{integrity.ENV} is not set; nothing is signed or checked.")
        return 1
    root = Path(args.project)
    bad = 0
    for path in _files(root):
        rel = path.relative_to(root)
        if not path.exists():
            if args.cmd == "sign" and path.name == "role_tokens.json":
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(json.dumps(integrity.sign({"format": 1, "tokens": {}}), indent=2) + "\n")
                print(f"created  {rel}")
            else:
                print(f"missing  {rel}")
                bad += 1
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if args.cmd == "sign":
            path.write_text(json.dumps(integrity.sign(data), indent=2) + "\n", encoding="utf-8")
            print(f"signed   {rel}")
            continue
        try:
            integrity.verify(data, str(rel))
            print(f"ok       {rel}")
        except integrity.IntegrityError:
            print(f"CHANGED  {rel}")
            bad += 1
    return 1 if bad else 0


if __name__ == "__main__":
    raise SystemExit(main())
