"""Write the designs the web tests run on (web/src/tests/designs/*.json), as the API sends them.

    uv run python scripts/web_fixtures.py

The build film and the people are planned from whole designs, so their tests use real ones. Only what they read is
kept. Run this again when a design's parts, joints or build steps get new fields.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from furniture_configurator.catalog import Catalog
from furniture_configurator.design import DesignSpec, build, to_json

OUT = Path(__file__).parent.parent / "web/src/tests/designs"
SPECS: dict[str, dict[str, Any]] = {
    "play-table": {"option": "PT-A"},
    "desk-drawers": {"option": "DK-A", "drawers": 2},
    "bench": {"option": "BN-A"},
    "sideboard": {"option": "CB-A"},
    "wall-shelf": {"option": "WS-A"},
}
KEEP = ("family", "dimensions", "parts", "joints", "movers", "hung", "seat_height_mm", "steps")
WORDS = ("items", "tools", "rules", "sketches", "cuts", "buys")  # of a step: not read by the film


def short(v: Any) -> Any:
    """Tenths of a millimetre are plenty for a picture."""
    if isinstance(v, float):
        return round(v, 3) if abs(v) < 2 else round(v, 1)
    if isinstance(v, dict):
        return {k: short(x) for k, x in v.items()}
    return [short(x) for x in v] if isinstance(v, list | tuple) else v


def main() -> None:
    cat = Catalog.load()
    OUT.mkdir(parents=True, exist_ok=True)
    for name, spec in SPECS.items():
        r = build(DesignSpec(**spec), cat)
        if not r.ok:
            raise SystemExit(f"{name}: {r.errors}")
        d = to_json(r, cat)
        d["steps"] = [{k: v for k, v in s.items() if k not in WORDS} for s in d["steps"]]
        text = json.dumps(short({k: d[k] for k in KEEP if k in d}), ensure_ascii=False, separators=(",", ":"))
        (OUT / f"{name}.json").write_text(text + "\n")
        print(f"{name}: {len(text) / 1000:.0f} KB")


if __name__ == "__main__":
    main()
