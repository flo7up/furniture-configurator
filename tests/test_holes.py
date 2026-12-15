"""Drill holes in 3D: every row of a drill plan places each hole it counts on its part (holes.py)."""
from __future__ import annotations

import math

import pytest

from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.holes import material
from furniture_configurator.spec import DesignSpec, LegLayout


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


VARIANTS = [
    {"option": o} for o in ["PT-A", "PT-B", "DK-A", "DK-B", "TB-A", "BN-A", "BN-B", "BN-C", "BN-D", "SL-A", "SH-A",
                            "SH-B", "CB-A", "CB-B", "CB-C", "CB-D", "BD-A", "WS-A", "WS-B"]
] + [
    {"option": "PT-A", "drawers": 1},
    {"option": "PT-A", "drawers": 1, "prefs": ["wood"]},
    {"option": "DK-A", "drawers": 2, "hardware": {"knob": "CN-37"}},
    {"option": "DK-A", "drawers": 2, "drawer_align": "sides"},
    {"option": "PT-A", "legs": LegLayout(pattern="sides", count=6)},
    {"option": "PT-A", "legs": LegLayout(pattern="ring", count=5)},
    {"option": "SH-B", "hardware": {"knob": "CN-33"}},
    {"option": "CB-D", "fronts": ["open", "doors"], "inside": ["2", "rail"]},
    # boards in a thickness the person chose: dowel and screw holes follow the board
    {"option": "PT-A", "drawers": 1, "tray": "rim", "thickness": {"top": 40}},
    {"option": "CB-B", "thickness": {r: 27 for r in ("sides", "shelves", "rails", "fronts", "drawer_box")}},
    {"option": "SH-A", "thickness": {"sides": 27, "shelves": 27}},
    {"option": "DK-B", "thickness": {"top": 40}},
]


def _local(p, v, is_dir=False):
    """A point (or a direction) in the part's own unturned frame, from its centre."""
    a = math.radians(-(p.yaw_deg or 0))
    x, y = (v[0], v[1]) if is_dir else (v[0] - p.center[0], v[1] - p.center[1])
    z = v[2] if is_dir else v[2] - p.center[2]
    return (math.cos(a) * x - math.sin(a) * y, math.sin(a) * x + math.cos(a) * y, z)


@pytest.mark.parametrize("spec", VARIANTS, ids=lambda s: "-".join(f"{v}" for v in s.values()))
def test_every_hole_of_the_drill_plan_sits_on_its_part(cat, spec):
    r = build(DesignSpec(**spec), cat)
    assert r.ok, r.errors
    asm = r.assembly
    rows = [(s, d) for s in r.steps for d in s.drill if not (d.kind == "kerf" and "bevel" in d.what)]
    assert rows
    for s, d in rows:
        # one spot per hole the manual counts, in the parts the row names (or the wall)
        assert len(d.spots) == d.count, (s.id, d.what, d.parts, len(d.spots))
        for sp in d.spots:
            assert math.isclose(math.hypot(*sp["dir"]), 1, abs_tol=1e-3)
            if sp["part"] == "":
                assert d.parts.startswith("wall"), (s.id, d.what)
                continue
            p = asm.part(sp["part"])
            assert p.label in d.parts or "–" in d.parts, (s.id, d.what, p.label, d.parts)
            at, dr = _local(p, sp["at"]), _local(p, sp["dir"], True)
            half = [x / 2 for x in p.size]
            # the bit enters on the part's surface and goes into the wood
            assert all(abs(at[k]) <= half[k] + 0.6 for k in range(3)), (s.id, d.what, p.label, sp)
            assert min(half[k] - abs(at[k]) for k in range(3)) <= 0.6, (s.id, d.what, p.label, sp)
            assert all(abs(at[k] + dr[k]) < half[k] for k in range(3)), (s.id, d.what, p.label, sp)


@pytest.mark.parametrize("spec", VARIANTS, ids=lambda s: "-".join(f"{v}" for v in s.values()))
def test_dowel_holes_never_come_out_of_the_other_face(cat, spec):
    """A dowel hole in an 18 mm board's face stays shallow enough to leave wood behind it; the hole across goes
    deeper so the two hold the whole dowel."""
    r = build(DesignSpec(**spec), cat)
    cp = cat.connections["CN-02"].params
    behind, need = cp["wall_behind_mm"], cp["dowel_len_mm"] + cp["glue_gap_mm"]
    by_dowel: dict[tuple, list[float]] = {}
    for s in r.steps:
        for d in s.drill:
            if d.what != "Dowel holes":
                continue
            for sp in d.spots:
                p = r.assembly.part(sp["part"])
                assert sp["depth_mm"] == d.depth_mm
                assert d.depth_mm <= material(p, sp["at"], sp["dir"]) - behind + 1e-6, (s.id, p.label, d.depth_mm)
                key = (s.id, sp["joint"], tuple(round(v) for v in sp["at"]))
                by_dowel.setdefault(key, []).append(d.depth_mm)
    # the two holes of a dowel meet on the joint line: together they hold the dowel
    pairs: dict[tuple, float] = {}
    for (sid, joint, at), ds in by_dowel.items():
        pairs[(sid, joint, at)] = sum(ds)
    for key, total in pairs.items():
        if len(by_dowel[key]) == 2:
            assert total >= need, (key, by_dowel[key])


def test_thin_boards_get_shallow_face_holes_and_deeper_end_holes(cat):
    r = build(DesignSpec(option="SH-B"), cat)
    st = next(s for s in r.steps if s.id == "dowels")
    rows = {d.parts: d for d in st.drill}
    assert rows["S1, S2"].depth_mm == 12  # 18 mm sides keep 6 mm of wood behind the hole
    assert rows["B1–B4"].depth_mm == 24  # the shelf ends take the rest of the 35 mm dowel
    assert any("12 mm deep" in it and "no deeper" in it for it in st.items)


def test_corner_bracket_holes_are_where_the_bracket_puts_them(cat):
    r = build(DesignSpec(option="PT-A"), cat)
    st = {s.id: s for s in r.steps}
    pilot = st["hanger-bolts"].drill[0]
    for sp in pilot.spots:
        # the pilot hole goes in at the leg's inside corner, 45 degrees to both faces, level
        assert abs(abs(sp["dir"][0]) - abs(sp["dir"][1])) < 1e-3 and sp["dir"][2] == 0
    kerf = st["kerfs"].drill[0]
    assert all(sp["len_mm"] == pytest.approx(r.assembly.part(sp["part"]).size[2]) for sp in kerf.spots)


def test_the_web_app_gets_the_spots(cat):
    j = to_json(build(DesignSpec(option="BD-A"), cat), cat)
    rows = [d for st in j["steps"] for d in st["drill"]]
    assert rows and all(len(d["spots"]) == d["count"] for d in rows)
    sp = rows[0]["spots"][0]
    assert set(sp) >= {"part", "joint", "at", "dir"}
