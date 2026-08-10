"""Validate every assembly pack. Exit 1 on the first failure."""
from __future__ import annotations

import argparse
import pathlib
import sys

from engine.packs import PackError, load_all


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate assembly packs")
    parser.add_argument("--dir", default="data/assemblies")
    args = parser.parse_args()

    try:
        packs = load_all(pathlib.Path(args.dir))
    except PackError as exc:
        print(f"FAIL: {exc}", file=sys.stderr)
        return 1

    print(f"OK: {len(packs)} assemblies validated in {args.dir}")
    for pid in sorted(packs):
        a = packs[pid]
        print(f"  {pid:<28} {a.trade:<10} {len(a.materials)} materials  {len(a.steps)} steps")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
