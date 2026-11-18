#!/usr/bin/env python3
"""Issue, list, or revoke role tokens. Run by a human; deliberately not an MCP tool.

Examples:
  python mcp_server/tools/role_tokens.py issue art art-agent
  python mcp_server/tools/role_tokens.py issue gm host
  python mcp_server/tools/role_tokens.py list
  python mcp_server/tools/role_tokens.py revoke art-agent
The project defaults to GODOT_GAME_MASTER_PROJECT, then ../godot_project. Use --project to override.
"""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import role_tokens  # noqa: E402


def main(argv=None) -> int:
    default = os.environ.get("GODOT_GAME_MASTER_PROJECT") or str(Path(__file__).resolve().parents[2] / "godot_project")
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--project", default=default)
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_issue = sub.add_parser("issue")
    p_issue.add_argument("role", choices=role_tokens.ROLES)
    p_issue.add_argument("label")
    sub.add_parser("list")
    p_rev = sub.add_parser("revoke")
    p_rev.add_argument("label")
    args = parser.parse_args(argv)
    root = Path(args.project)
    if args.cmd == "issue":
        token = role_tokens.issue(root, args.role, args.label)
        print(f"Token for {args.role} ({args.label}). Shown once; store it in that agent's secret configuration:")
        print(token)
    elif args.cmd == "list":
        for e in role_tokens.list_tokens(root):
            print(f"{e['label']}\t{e['role']}\t{e['issued_at']}")
        print("enforced" if role_tokens.enforced(root) else "not enforced (no tokens)")
    else:
        n = role_tokens.revoke(root, args.label)
        print(f"revoked {n}")
        return 0 if n else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
