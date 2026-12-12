"""Storage benches (BN-C lift-off lid, BN-D hinged lid): the box, the lid, hand holes and the toy-chest check."""
from __future__ import annotations

import pytest

from furniture_configurator import checks
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.instructions import to_markdown
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def _check(r, rule):
    return next((c for c in r.checks if c.rule == rule), None)


def test_lift_off_box_is_closed_and_sits_at_seat_height(cat):
    r = build(DesignSpec(option="BN-C"), cat)
    assert r.ok, r.errors
    a = r.assembly
    ids = {p.id for p in a.parts}
    assert {"top", "end-1", "end-2", "wall-1", "wall-2", "bottom", "cleat-1", "cleat-2"} == ids
    lid = a.part("top")
    assert lid.center[2] + lid.thickness_mm / 2 == pytest.approx(r.assembly.seat_height_mm)
    # the walls and the bottom fit between the end panels
    inner = a.part("end-2").center[0] - a.part("end-1").center[0] - a.part("end-1").thickness_mm
    assert a.part("wall-1").length_mm == pytest.approx(inner)
    assert a.part("bottom").length_mm == pytest.approx(inner)
    # the lid overhangs the box at the front and the ends
    over = cat.options["BN-C"].design.params["lid_overhang_mm"]
    assert a.part("end-1").center[0] - a.part("end-1").thickness_mm / 2 == pytest.approx(-a.length_mm / 2 + over)
    assert len(a.joints_by_kind("box_corner")) == 4 and len(a.joints_by_kind("box_bottom")) == 4


def test_lift_off_lid_has_strips_no_hardware_to_fall_and_passes(cat):
    r = build(DesignSpec(option="BN-C"), cat)
    c = _check(r, "SF-16")
    assert c.status == "pass" and "lifts off" in c.summary and "no catch" in c.summary.lower()
    mover = r.assembly.movers[0]
    assert mover.kind == "slide" and mover.axis == (0.0, 0.0, 1.0)
    assert set(mover.parts) == {"top", "cleat-1", "cleat-2"}
    assert not r.purchase.unpriced
    names = [ln.name for ln in r.purchase.lines]
    assert any("Rechteckleiste Buche" in n for n in names)
    assert _check(r, "SF-12").status == "pass"  # screws go through the 8 mm strip first


def test_hinged_lid_needs_supports_that_hold_and_leaves_them_unpriced(cat):
    r = build(DesignSpec(option="BN-D"), cat)
    assert r.ok, r.errors
    assert _check(r, "SF-16").status == "pass"
    mover = r.assembly.movers[0]
    assert mover.kind == "hinge" and mover.angle_deg == 95
    lid = r.assembly.part("top")
    opened = checks.moved_center(lid, mover, 0.5)
    assert opened[2] > lid.center[2]  # the front of the lid goes up
    # the lid is flush with the box at the back, where the hinge is
    assert lid.center[1] + lid.width_mm / 2 == pytest.approx(mover.origin[1])
    hinge = next(ln for ln in r.purchase.lines if "Stangenscharnier" in ln.name)
    assert hinge.sku == "5651968"  # the box is 776 mm long: the 1200 mm hinge, cut down
    support = next(ln for ln in r.purchase.lines if "lid support" in ln.name.lower())
    assert support.total is None and "Not priced" in support.note
    assert r.purchase.unpriced


def test_hinged_lid_without_a_holding_support_fails(cat, monkeypatch):
    monkeypatch.setitem(cat.connections["CN-30"].params, "holds_any_position", False)
    r = build(DesignSpec(option="BN-D"), cat)
    c = _check(r, "SF-16")
    assert c.status == "fail" and "Storage style" in c.fix
    assert not r.ok and r.steps is None


def test_a_heavy_lift_off_lid_fails(cat, monkeypatch):
    monkeypatch.setitem(cat.checks["chest_lid"], "lift_off_max_kg", 1.0)
    r = build(DesignSpec(option="BN-C"), cat)
    assert _check(r, "SF-16").status == "fail"


def test_vents_sit_in_the_top_quarter_for_every_size_mark(cat):
    c = cat.checks["chest_lid"]
    for mark in (1, 2, 3, 4):
        for length, depth in ((500, 300), (1200, 400)):
            r = build(DesignSpec(option="BN-C", size_mark=mark, length_mm=length, width_mm=depth), cat)
            assert r.ok, (mark, length, r.errors)
            vents = r.assembly.analysis["chest"]["vents"]
            assert len(vents) == 2
            assert sum(v["area_mm2"] for v in vents) >= c["vent_area_mm2"]
            assert all(v["bottom_mm"] <= c["vent_band"] * v["wall_mm"] for v in vents)
            assert _check(r, "SF-16").status == "pass"
            assert _check(r, "FR-03").status == "pass"


def test_hand_holes_are_open_but_wider_than_a_finger(cat):
    r = build(DesignSpec(option="BN-C"), cat)
    assert len(r.assembly.joints_by_kind("hand_hole")) == 2
    c = _check(r, "SF-01")
    assert c.status == "pass" and "35 mm" in c.summary


def test_guide_cuts_hand_holes_first_and_ends_with_the_lid(cat):
    lift = build(DesignSpec(option="BN-C"), cat)
    titles = [s.title for s in lift.steps]
    assert titles.index("Cut the hand holes") < titles.index("Glue the box together") < titles.index("Fit the strips under the lid")
    md = to_markdown(lift.assembly, lift.steps, "t")
    assert "Never fit a catch or a lock" in md and "Forstner bit 35 mm" in md
    hinged = build(DesignSpec(option="BN-D"), cat)
    md = to_markdown(hinged.assembly, hinged.steps, "t")
    assert "Hang the lid" in [s.title for s in hinged.steps]
    assert "It must stay where you let go" in md


def test_wood_preference_keeps_the_hinge_and_says_why(cat):
    r = build(DesignSpec(option="BN-D", prefs=["wood"]), cat)
    assert r.ok, r.errors
    kept = {k.joint: k.note for k in r.choices.kept}
    assert "Storage style" in kept.get("lid", "")


def test_json_and_api_carry_the_lid(cat):
    out = to_json(build(DesignSpec(option="BN-C"), cat), cat)
    assert out["movers"][0]["id"] == "lid"
    from fastapi.testclient import TestClient

    from furniture_configurator.api import create_app

    options = {o["id"]: o for o in TestClient(create_app()).get("/api/catalog").json()["options"]}
    assert options["BN-C"]["lid"] == "lift_off" and options["BN-D"]["lid"] == "hinged"
    assert options["BN-A"]["lid"] is None and options["SH-B"]["fronts"] and not options["BN-C"]["fronts"]
