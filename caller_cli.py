#!/usr/bin/env python3
"""CLI: caller_cli.py <operation>  (JSON object on stdin, JSON on stdout)"""
import json, sys
from caller.core import OPS

def main():
    if len(sys.argv) != 2 or sys.argv[1] not in OPS:
        print(json.dumps({"error": "usage: caller_cli.py <operation>", "operations": sorted(OPS)})); return 2
    raw = sys.stdin.read().strip()
    args = json.loads(raw) if raw else {}
    try:
        print(json.dumps(OPS[sys.argv[1]](args), indent=2)); return 0
    except Exception as e:
        print(json.dumps({"error": str(e)})); return 1

if __name__ == "__main__":
    raise SystemExit(main())
