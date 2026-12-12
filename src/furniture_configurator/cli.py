"""Command line: `fc validate`, `fc show <ID>`, `fc list <layer>`."""
from __future__ import annotations

import argparse
import sys

from .catalog import Catalog

LAYERS = {
    "structures": "structures",
    "connections": "connections",
    "parts": "stock_parts",
    "safety": "safety_rules",
    "options": "play_table_options",
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="fc", description="Furniture configurator")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("validate", help="Load the catalog and check all cross-references")
    ls = sub.add_parser("list", help="List entries of a layer")
    ls.add_argument("layer", choices=LAYERS)
    show = sub.add_parser("show", help="Show one entry by ID, e.g. ST-01")
    show.add_argument("id")
    args = ap.parse_args(argv)

    cat = Catalog.load()

    if args.cmd == "validate":
        counts = {k: len(getattr(cat, v)) for k, v in LAYERS.items()}
        print("Loaded:", ", ".join(f"{k}={n}" for k, n in counts.items()))
        if cat.errors:
            print("\n".join(cat.errors), file=sys.stderr)
            return 1
        print("All references resolve.")
        return 0

    if args.cmd == "list":
        for key, item in getattr(cat, LAYERS[args.layer]).items():
            label = getattr(item, "pattern", None) or getattr(item, "connection", None) or getattr(
                item, "item", None) or getattr(item, "rule", None) or getattr(item, "concept", "")
            print(f"{key}  {label}")
        return 0

    if args.cmd == "show":
        for attr in LAYERS.values():
            entry = getattr(cat, attr).get(args.id)
            if entry:
                for k, v in entry.model_dump().items():
                    print(f"{k:>22}: {v}")
                return 0
        print(f"Unknown ID {args.id}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
