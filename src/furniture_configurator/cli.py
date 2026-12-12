"""Command line: `fc validate`, `fc show <ID>`, `fc list <layer>`, `fc design`, `fc manual`, `fc serve`."""
from __future__ import annotations

import argparse
import json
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
    for name, text in (("design", "Parts, shopping list and cost tiers for a play table"),
                       ("manual", "Build manual (Markdown) for a play table")):
        d = sub.add_parser(name, help=text)
        d.add_argument("option", help="Play-table option, e.g. PT-A")
        d.add_argument("--size-mark", type=int)
        d.add_argument("--top", help="Top size LENGTHxDEPTH in mm, e.g. 800x600")
        d.add_argument("--tier", help="Material tier: essential | select | premium")
        d.add_argument("--species", action="append", default=[], metavar="ROLE=SPECIES",
                       help="Override one role's species, e.g. top=Eiche")
        d.add_argument("--leg-section", type=int)
        d.add_argument("--leg-inset", type=int)
        if name == "design":
            d.add_argument("--json", action="store_true", help="Print the full result as JSON")
    srv = sub.add_parser("serve", help="Run the web configurator (needs the api extra)")
    srv.add_argument("--host", default="127.0.0.1")
    srv.add_argument("--port", type=int, default=8000)
    args = ap.parse_args(argv)

    if args.cmd == "serve":
        import uvicorn

        from .api import create_app

        uvicorn.run(create_app(), host=args.host, port=args.port)
        return 0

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

    if args.cmd in ("design", "manual"):
        return _design(args, cat)
    return 0


def _spec(args):
    from .spec import DesignSpec

    length = width = None
    if args.top:
        length, width = (int(v) for v in args.top.lower().split("x"))
    species = dict(item.split("=", 1) for item in args.species)
    return DesignSpec(
        option=args.option, size_mark=args.size_mark, length_mm=length, width_mm=width,
        tier=args.tier, species=species, leg_section_mm=args.leg_section, leg_inset_mm=args.leg_inset,
    )


def _design(args, cat: Catalog) -> int:
    from .design import build, to_json
    from .instructions import to_markdown

    result = build(_spec(args), cat, tiers=args.cmd == "design")
    if args.cmd == "design" and args.json:
        print(json.dumps(to_json(result, cat), indent=2, ensure_ascii=False))
        return 0 if result.ok else 1
    if not result.ok:
        print("No build outputs: the design cannot be built from the catalog.", file=sys.stderr)
        for e in result.errors:
            print(f"  - {e}", file=sys.stderr)
        return 1
    a, b = result.assembly, result.purchase
    if args.cmd == "manual":
        print(to_markdown(a, result.steps, f"Play table {a.option}, {int(a.length_mm)} x {int(a.width_mm)} mm"))
        return 0
    s = result.spec
    print(f"{a.option} ({a.structure})  size mark {s.size_mark}  top {s.length_mm} x {s.width_mm} mm  "
          f"height {a.height_mm} mm  tier {s.tier}")
    print("\nParts (cut sizes)")
    for p in a.parts:
        print(f"  {p.label:<3} {p.name:<24} {p.stock}  {p.material.species_name:<6} "
              f"{p.length_mm:>6.0f} x {p.width_mm:>4.0f} x {p.thickness_mm:>3.0f} mm")
    print(f"\nShopping list ({b.shop}, {b.currency}, prices from {b.retrieved})")
    for ln in b.lines:
        price = f"{ln.total:>8.2f}" if ln.total is not None else "       -"
        print(f"  {ln.qty:>3} x {ln.name:<62} {price}  {ln.uses}")
    print(f"  {'Total (priced items)':>68} {b.totals['total']:>8.2f}")
    if b.unpriced:
        print("  Not priced yet: " + ", ".join(b.unpriced))
    print(f"\nCut list ({b.cuts} cuts)")
    for piece in b.pieces:
        print(f"  {piece.sku.name}: {', '.join(piece.labels)} ({piece.offcut})")
    print("\nCost tiers for this design")
    for t in result.tiers:
        if t.ok:
            mats = ", ".join(f"{k} {v}" for k, v in t.materials.items())
            print(f"  {t.label:<10} {t.total:>8.2f}  {mats}")
        else:
            print(f"  {t.label:<10} {'n/a':>8}  {t.reason}")
    print("\nMeasurements")
    for m in a.measurements:
        print(f"  {m.label:<28} {m.value_mm:>5.0f} mm  {m.note}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
