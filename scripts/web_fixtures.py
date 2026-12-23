"""Write the designs the web tests run on (web/src/tests/designs/*.json), as the API sends them.

    uv run python scripts/web_fixtures.py

The build film and the people are planned from whole designs, so their tests use real ones. Only what they read is
kept. Run this again when a design's parts, joints or build steps get new fields.

handles.json holds pulls of the handles in the 3D view: a design before and after each of them, so a test can check
that a handle ends up on the piece where the hand let go. Run it again when a style's sizes or layout change.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from furniture_configurator.api import create_app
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

# The pulls: what is designed, the part tapped (or none), the handle, the value it is let go at, and the change of
# the design that value stands for.
DRAWER = {"option": "PT-A", "length_mm": 1000, "drawers": 1, "drawer_width_mm": 220}
PAIR = {"option": "DK-A", "drawers": 2, "drawer_width_mm": 300}
TRAY = {"option": "PT-A", "tray": "rim"}
PULLS: list[tuple[dict[str, Any], str | None, str, float, dict[str, Any]]] = [
    ({"option": "PT-A"}, None, "len", 1000, {"length_mm": 1000}),
    ({"option": "PT-A"}, None, "wid", 700, {"width_mm": 700}),
    ({"option": "PT-A"}, None, "hgt", 560, {"height_mm": 560}),
    ({"option": "PT-A", "height_mm": 560}, None, "hgt", 530, {"size_mark": 2, "height_mm": None}),
    ({"option": "PT-A", "top_shape": "round", "length_mm": 700, "width_mm": 700}, None, "len", 780,
     {"length_mm": 780, "width_mm": 780}),
    ({"option": "BN-A"}, None, "wid", 350, {"width_mm": 350}),
    ({"option": "SH-A"}, None, "hgt", 1400, {"height_mm": 1400}),
    ({"option": "BD-A"}, None, "hgt", 400, {"height_mm": 400}),
    ({"option": "WS-A"}, None, "mount", 1200, {"mount_height_mm": 1200}),
    ({"option": "WS-A"}, None, "len", 700, {"length_mm": 700}),
    ({"option": "SH-A"}, "shelf-2", "part:shelf", 420, {}),
    ({"option": "CB-D"}, "shelf-2", "part:shelf", 1300, {}),
    ({"option": "WS-A"}, "board-2", "part:shelf", 350, {}),
    (DRAWER, "drawer-1-front", "part:place", 1, {"drawer_align": "right"}),
    (DRAWER, "drawer-1-front", "part:width", 300, {"drawer_width_mm": 300}),
    (DRAWER, "drawer-1-front", "part:height", 80, {"drawer_height_mm": 80}),
    (PAIR, "drawer-1-front", "part:width", 360, {"drawer_width_mm": 360}),
    (PAIR | {"drawer_align": "left"}, "drawer-2-front", "part:width", 360, {"drawer_width_mm": 360}),
    (PAIR | {"drawer_align": "right"}, "drawer-1-front", "part:width", 360, {"drawer_width_mm": 360}),
    (PAIR | {"drawer_align": "sides"}, "drawer-1-front", "part:width", 360, {"drawer_width_mm": 360}),
    (PAIR | {"drawer_align": "sides"}, "drawer-2-front", "part:width", 360, {"drawer_width_mm": 360}),
    (TRAY, "rim-1", "part:rim", 45, {"rim_height_mm": 45}),
    ({"option": "DK-A"}, "leg-1", "part:inset", 60, {"leg_inset_mm": 60}),
    ({"option": "PT-A"}, "leg-3", "part:inset", 40, {"leg_inset_mm": 40}),
    ({"option": "BN-B"}, "end-2", "part:inset", 90, {"leg_inset_mm": 90}),
]
PULL_KEEP = ("ok", "errors", "family", "spec", "dimensions", "layout", "movers", "hung")
PART_KEEP = ("id", "name", "role", "kind", "center", "size", "custom")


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
    pulls(cat)


def pulls(cat: Catalog) -> None:
    """Every pull with the design before it and after it, and what the web app knows of the styles."""
    info = TestClient(create_app()).get("/api/catalog").json()
    used = {p[0]["option"] for p in PULLS}
    designs: list[dict[str, Any]] = []

    def built(spec: dict[str, Any]) -> int:
        d = to_json(build(DesignSpec(**spec), cat, tiers=False), cat)
        if "parts" not in d:
            raise SystemExit(f"{spec}: {d['errors']}")
        out = {k: d[k] for k in PULL_KEEP if k in d}
        out["parts"] = [{k: p[k] for k in PART_KEEP if k in p} for p in d["parts"]]
        designs.append(short(out))
        return len(designs) - 1

    cases = []
    for spec, part, key, value, change in PULLS:
        if key == "part:shelf":  # its change is every gap, from the top: the one above takes what is left
            gaps = to_json(build(DesignSpec(**spec), cat, tiers=False), cat)["layout"]["compartments_mm"]
            below = int(part.split("-")[1]) - 1 if part else 0
            change = {"compartments_mm": [value if i == below else 0 if i == below - 1 else round(g) for i, g in enumerate(gaps)],
                      "drawer_travel_mm": None}
        cases.append({"spec": spec, "part": part, "key": key, "value": value, "change": change,
                      "before": built(spec), "after": built(spec | change)})
    text = json.dumps({
        "options": [o for o in info["options"] if o["id"] in used], "size_marks": info["size_marks"],
        "designs": designs, "pulls": cases,
    }, ensure_ascii=False, separators=(",", ":"))
    (OUT / "handles.json").write_text(text + "\n")
    print(f"handles: {len(text) / 1000:.0f} KB, {len(cases)} pulls")


if __name__ == "__main__":
    main()
