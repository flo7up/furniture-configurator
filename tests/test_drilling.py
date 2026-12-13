"""Drill plans and sketches in the build manual, and how a corner bracket (CN-07) fits the corner."""
from __future__ import annotations

import math

import pytest

from furniture_configurator.assistant.tools import DesignSession, run_tool
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.drilling import labels
from furniture_configurator.instructions import to_markdown
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def steps(r) -> dict:
    return {s.id: s for s in r.steps}


@pytest.mark.parametrize("spec", [{"option": "PT-A"}, {"option": "BN-A"}, {"option": "BN-A", "leg_section_mm": 54},
                                  {"option": "DK-A"}, {"option": "TB-A"}])
def test_corner_bracket_clears_the_leg_and_the_cap_nut_can_tighten(cat, spec):
    r = build(DesignSpec(**spec), cat)
    assert r.ok, r.errors
    p = cat.connections["CN-07"].params
    for j in [j for j in r.assembly.joints if j.connection == "CN-07"]:
        f = j.params
        # the plate stays clear of the leg's corner, so tightening pulls the leg in
        assert f["gap_mm"] >= p["min_gap_mm"] - 0.1
        assert 8 <= f["tab_mm"] <= p["bracket_tab_mm"]
        # the bolt end stops inside the cap nut: no more out than gap + plate + washer + the nut's thread
        room = f["gap_mm"] + p["plate_thickness_mm"] + p["washer_mm"] + p["cap_nut_depth_mm"]
        assert f["bolt_out_mm"] <= room
        assert f["bolt_out_mm"] > f["gap_mm"] + p["plate_thickness_mm"] + p["washer_mm"]  # the nut gets a bite
        # the pilot hole is deeper than the part of the bolt that goes into the leg
        assert f["pilot_depth_mm"] >= p["bolt_len_mm"] - f["bolt_out_mm"]
        # the arms end between the kerf and the leg, on the aprons' inside faces
        (ax, ay), (bx, by) = j.params["ends"]
        (tx, ty), (ux, uy) = f["tab_ends"]
        cx, cy = f["leg_corner"]
        assert ty == ay and ux == bx
        assert abs(tx - ax) == pytest.approx(f["tab_mm"]) and abs(tx - cx) < abs(ax - cx)
        assert abs(uy - by) == pytest.approx(f["tab_mm"]) and abs(uy - cy) < abs(by - cy)
        # the plate's middle lies on the bolt's line, 45 degrees out of the leg's corner
        mx, my = (tx + ux) / 2, (ty + uy) / 2
        assert abs(abs(mx - cx) - abs(my - cy)) < 1
        assert math.hypot(mx - cx, my - cy) == pytest.approx(f["gap_mm"], abs=1)


def test_bracket_manual_gives_kerfs_pilot_holes_and_a_corner_sketch(cat):
    r = build(DesignSpec(option="PT-A"), cat)
    s = steps(r)
    n = len([j for j in r.assembly.joints if j.connection == "CN-07"])
    p = cat.connections["CN-07"].params
    fit = next(j for j in r.assembly.joints if j.connection == "CN-07").params
    kerf = s["kerfs"].drill[0]
    assert kerf.kind == "kerf" and kerf.count == 2 * n
    assert (kerf.d_mm, kerf.depth_mm) == (p["kerf_width_mm"], p["kerf_depth_mm"])
    pilot = s["hanger-bolts"].drill[0]
    assert pilot.count == 4 and pilot.d_mm == 6 and pilot.depth_mm == fit["pilot_depth_mm"] and "45" in pilot.angle
    assert pilot.parts == "L1–L4"
    text = " ".join(s["hanger-bolts"].items)
    assert f"{fit['bolt_out_mm']} mm stands out" in text and f"{fit['pilot_depth_mm']} mm deep" in text
    screws = s["frame"].drill[0]
    assert screws.count == 2 * p["screws_per_tab"] * n and screws.d_mm == 3
    assert s["kerfs"].sketches and s["hanger-bolts"].sketches
    sk = s["kerfs"].sketches[0]
    kinds = {x["t"] for x in sk.shapes}
    assert {"rect", "poly", "path", "dim", "text"} <= kinds
    assert any(x["t"] == "dim" and x["text"] == "50" for x in sk.shapes)
    # the top's slotted angles get their pilot holes too
    assert s["top"].drill and s["top"].drill[0].d_mm == 3


def test_corner_brackets_buy_the_short_hanger_bolt(cat):
    r = build(DesignSpec(option="PT-A"), cat)
    line = next(ln for ln in r.purchase.lines if "Stockschraube" in ln.name)
    assert "M8 x 50" in line.name and line.total is not None


@pytest.mark.parametrize("option", ["PT-A", "PT-B", "DK-A", "DK-B", "TB-A", "BN-A", "BN-B", "BN-C", "SL-A", "SH-A",
                                    "SH-B", "CB-A", "CB-B", "CB-C", "CB-D", "BD-A"])
def test_every_drilling_step_has_a_drill_plan(cat, option):
    r = build(DesignSpec(option=option), cat)
    assert r.ok, r.errors
    drilling = {"kerfs", "hanger-bolts", "dowel-holes", "dowels", "drill", "pins", "plates", "hand-holes", "ledgers",
                "slats", "doors", "drawer-boxes"}
    have = [s for s in r.steps if s.id in drilling]
    assert have, [s.id for s in r.steps]
    for s in have:
        assert s.drill, s.id
    for s in r.steps:
        for d in s.drill:
            assert d.count > 0 and d.d_mm > 0 and d.parts and d.at, (s.id, d)
            assert d.depth_mm is None or d.depth_mm > 0
    # the JSON the web app reads carries the plan, and the markdown manual lists it
    j = to_json(r, cat)
    assert any(st.get("drill") for st in j["steps"])
    assert "Drill plan:" in to_markdown(r.assembly, r.steps, "t")


def test_dowel_frame_sketch_marks_both_faces(cat):
    r = build(DesignSpec(option="SL-A"), cat)
    s = steps(r)["dowel-holes"]
    rows = {d.parts: d for d in s.drill}
    assert rows["L1–L4"].count == rows["A1–A4"].count == 16
    sk = s.sketches[0]
    assert sum(1 for x in sk.shapes if x["t"] == "circle") == 4  # two on the apron end, two on the leg face
    assert {x["text"] for x in sk.shapes if x["t"] == "text"} >= {"Apron end", "Leg, inside face"}


def test_assistant_reads_the_drill_plan(cat):
    session = DesignSession(cat=cat)  # starts on the frame play table (PT-A)
    out = run_tool(session, "get_design_details", {"section": "steps"})
    lines = [x for st in out for x in st.get("drill", [])]
    assert any("Pilot hole for the hanger bolt" in x and "45°" in x for x in lines), out


def test_labels_shorten_runs():
    class P:
        def __init__(self, label):
            self.label = label

    assert labels([P("L1"), P("L2"), P("L3"), P("L4")]) == "L1–L4"
    assert labels([P("A1"), P("A3")]) == "A1, A3"
    assert labels([P("A1a"), P("A1b"), P("A2")]) == "A1a, A1b, A2"
    assert labels([P("S1"), P("S2"), P("V1"), P("V2")]) == "S1, S2, V1, V2"
