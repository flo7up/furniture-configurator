"""Shelf with fronts (SH-B): doors on cup hinges, drawers, and flaps that open down or up."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from furniture_configurator import checks
from furniture_configurator.api import create_app
from furniture_configurator.assistant.tools import DesignSession, SpecChanges
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.instructions import to_markdown
from furniture_configurator.spec import DesignSpec, with_defaults


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def _check(r, rule):
    return next((c for c in r.checks if c.rule == rule), None)


def _front(r, kind):
    return next(f for f in r.assembly.analysis["fronts"] if f["kind"] == kind)


def _line(r, sku):
    return next((ln for ln in r.purchase.lines if ln.sku == sku), None)


def test_default_shelf_has_doors_and_a_drawer_on_fixed_shelves(cat):
    r = build(DesignSpec(option="SH-B"), cat)
    assert r.ok, r.errors
    assert r.spec.fronts == ["open", "doors", "drawer"]
    assert r.spec.drawers == 1
    assert {m.id for m in r.assembly.movers} == {"drawer-3", "door-2l", "door-2r"}
    # every shelf borders a compartment with a front (or is top/bottom), so none sits loose on pins
    assert r.assembly.analysis["fixed_shelves"] == ["shelf-1", "shelf-2", "shelf-3", "shelf-4"]
    assert not r.assembly.joints_by_kind("loose_shelf")
    assert len(r.assembly.joints_by_kind("fixed_shelf")) > 0


def test_doors_sit_inset_with_even_gaps_and_swing_forward(cat):
    r = build(DesignSpec(option="SH-B"), cat)
    f = _front(r, "doors")
    assert f["leaves"] == 2 and f["hinges"] == 2 and f["reveal_mm"] == 3
    left, right = r.assembly.part("door-2l"), r.assembly.part("door-2r")
    inner = next(m.value_mm for m in r.assembly.measurements if m.id == "inner_width")
    # two leaves of equal width with three 3 mm gaps across the opening
    assert left.size[0] == pytest.approx(right.size[0])
    assert 2 * left.size[0] + 3 * 3 == pytest.approx(inner)
    movers = {m.id: m for m in r.assembly.movers}
    for pid in ("door-2l", "door-2r"):
        m = movers[pid]
        assert m.kind == "hinge" and m.angle_deg == 110
        part = r.assembly.part(pid)
        y_open = checks.moved_center(part, m, 0.5)[1]
        assert y_open < part.center[1]  # front is -y: the door comes towards the user
    # the two leaves swing apart, away from the middle
    assert checks.moved_center(left, movers["door-2l"], 1.0)[0] < left.center[0]
    assert checks.moved_center(right, movers["door-2r"], 1.0)[0] > right.center[0]
    assert _check(r, "SF-02").status == "pass"


def test_a_narrow_shelf_has_one_door_and_a_tall_door_more_hinges(cat):
    r = build(DesignSpec(option="SH-B", length_mm=500, fronts=["open", "doors", "open"]), cat)
    assert r.ok, r.errors
    f = _front(r, "doors")
    assert f["leaves"] == 1 and f["parts"] == ["door-2"]
    tall = build(DesignSpec(option="SH-B", length_mm=400, shelves=2, height_mm=1900, fronts=["doors"]), cat)
    assert tall.ok, tall.errors
    f = _front(tall, "doors")
    assert f["hinges"] == 4
    assert tall.assembly.part("door-1").grain == "z"  # grain along the tall side, cut from a 400 mm board
    assert len(tall.assembly.joints_by_kind("door_hinge")) == 4
    assert _line(tall, "7781516").qty == 4


def test_flap_that_opens_down_is_a_small_desk(cat):
    r = build(DesignSpec(option="SH-B", fronts=["open", "flap_down", "drawer"]), cat)
    assert r.ok, r.errors
    f = _front(r, "flap_down")
    assert f["hinge_cut_mm"] == pytest.approx(f["width_mm"] - 2 * 20)
    assert f["hinge_length_mm"] == 1200  # the 600 mm piano hinge is too short for 718 mm
    m = next(m for m in r.assembly.movers if m.id == "flap-2")
    part = r.assembly.part("flap-2")
    opened = checks.moved_center(part, m, 1.0)
    assert opened[1] < part.center[1] and opened[2] < part.center[2]  # forward and down
    assert any(ms.label == "Open flap, top surface" for ms in r.assembly.measurements)
    assert _check(r, "FR-08").status == "pass"
    assert _check(r, "SF-03").status == "warn"  # unbraked and low: open it with a hand on it
    assert _line(r, "5651968").qty == 1  # piano hinge 1200 mm
    assert _line(r, "6794604").qty == 1  # pair of stays
    assert _line(r, "8673890").qty == 1  # magnetic catch


def test_flap_load_fails_when_more_is_put_on_it(cat, monkeypatch):
    monkeypatch.setitem(cat.checks["flap_load"], "load_kg", 20)
    r = build(DesignSpec(option="SH-B", fronts=["open", "flap_down", "drawer"]), cat)
    c = _check(r, "FR-08")
    assert c.status == "fail" and c.fix
    assert not r.ok and r.steps is None


def test_flap_that_opens_up_must_be_out_of_reach(cat):
    low = build(DesignSpec(option="SH-B", length_mm=500, height_mm=700, shelves=3, fronts=["open", "flap_up"]), cat)
    c = _check(low, "SF-03")
    assert c.status == "fail" and "doors" in c.fix
    assert not low.ok and low.steps is None and low.purchase is None
    high = build(
        DesignSpec(option="SH-B", length_mm=500, height_mm=1800, shelves=5, fronts=["flap_up", "open", "open", "open"]), cat
    )
    assert high.ok, high.errors
    assert _check(high, "SF-03").status == "pass"
    f = _front(high, "flap_up")
    assert f["stays"] == 2 and f["bottom_z"] >= cat.checks["flap_hold"]["reach_mm"]
    assert _line(high, "7832616").qty == 2  # Lift Basic stays, one per side
    assert _line(high, "7781516").qty == 2  # two cup hinges along the top edge
    m = next(m for m in high.assembly.movers if m.id == "flap-1")
    part = high.assembly.part("flap-1")
    assert checks.moved_center(part, m, 1.0)[2] > part.center[2]  # it swings up


def test_flap_that_opens_up_too_big_says_what_to_change(cat):
    tall = build(DesignSpec(option="SH-B", length_mm=500, height_mm=700, shelves=2, fronts=["flap_up"]), cat)
    assert not tall.ok
    assert "more shelves" in tall.errors[0] and "narrower" not in tall.errors[0]
    wide = build(DesignSpec(option="SH-B", height_mm=1800, shelves=5, fronts=["flap_up", "open", "open", "open"]), cat)
    assert not wide.ok
    assert "a narrower shelf" in wide.errors[0] and "more shelves" not in wide.errors[0]


def test_fronts_follow_the_shelf_count(cat):
    more = with_defaults(DesignSpec(option="SH-B", shelves=5, fronts=["doors", "drawer"]), cat)
    assert more.fronts == ["open", "open", "doors", "drawer"]  # the bottom end is kept, open added on top
    fewer = with_defaults(DesignSpec(option="SH-B", shelves=3, fronts=["flap_down", "doors", "drawer"]), cat)
    assert fewer.fronts == ["doors", "drawer"]
    assert fewer.drawers == 1


def test_fronts_are_checked_when_the_style_has_none_or_the_kind_is_unknown(cat):
    r = build(DesignSpec(option="SH-A", fronts=["doors", "open", "open"]), cat)
    assert not r.ok and "no fronts" in r.errors[0]
    r = build(DesignSpec(option="SH-B", fronts=["hatch", "open", "open"]), cat)
    assert not r.ok and "Unknown front hatch" in r.errors[0]


def test_loose_shelves_stay_on_pins_between_open_compartments(cat):
    r = build(DesignSpec(option="SH-B", height_mm=1800, shelves=6, fronts=["open", "open", "open", "doors", "drawer"]), cat)
    assert r.ok, r.errors
    fixed = r.assembly.analysis["fixed_shelves"]
    assert "shelf-1" in fixed and "shelf-6" in fixed
    assert {"shelf-4", "shelf-5"} <= set(fixed)  # they border the door compartment
    assert "shelf-2" not in fixed and "shelf-3" not in fixed
    assert len(r.assembly.joints_by_kind("loose_shelf")) > 0


def test_wood_only_preference_swaps_the_runners_and_keeps_the_hinges(cat):
    r = build(DesignSpec(option="SH-B", length_mm=800, width_mm=350, prefs=["wood"]), cat)
    assert r.ok, r.errors
    assert r.assembly.joints_by_kind("drawer_runner")[0].connection == "CN-25"
    assert r.assembly.joints_by_kind("door_hinge")[0].connection == "CN-26"
    kept = {k.joint: k.note for k in r.choices.kept}
    assert kept.get("door_hinge")  # metal hinges stay, and the guide says why
    assert "drawer_runner" not in kept


def test_guide_hangs_the_fronts_after_the_frame_stands(cat):
    r = build(DesignSpec(option="SH-B", tier="select", height_mm=1500, shelves=5,
                         fronts=["open", "flap_down", "doors", "drawer"]), cat)
    assert r.ok, r.errors
    titles = [s.title for s in r.steps]
    i = {t: n for n, t in enumerate(titles)}
    assert titles.index("Fit the runners and hinge plates to the sides") < i["Glue the frame together"]
    anchor = i["Stand it up and anchor it to the wall"]
    assert anchor < i["Hang the doors"] and anchor < next(n for t, n in i.items() if t.startswith("Hang the flap"))
    assert i["Hang the doors"] < i["Build the drawer box"]
    md = to_markdown(r.assembly, r.steps, "t")
    assert "hacksaw" in md and "35 mm" in md
    only_flap = build(DesignSpec(option="SH-B", fronts=["open", "flap_down", "open"]), cat)
    assert not any(s.id == "fittings" for s in only_flap.steps)
    only_doors = build(DesignSpec(option="SH-B", fronts=["open", "doors", "open"]), cat)
    assert any(s.title == "Fit the hinge plates to the sides" for s in only_doors.steps)


def test_json_has_hinge_movers(cat):
    out = to_json(build(DesignSpec(option="SH-B", fronts=["open", "flap_down", "doors"]), cat), cat)
    kinds = {m["id"]: m["kind"] for m in out["movers"]}
    assert kinds == {"flap-2": "hinge", "door-3l": "hinge", "door-3r": "hinge"}
    for m in out["movers"]:
        assert len(m["axis"]) == 3 and len(m["origin"]) == 3 and m["angle_deg"] > 0


def test_chat_tool_sets_fronts_and_drops_them_for_the_open_style(cat):
    s = DesignSession(cat)
    out = s.apply(SpecChanges(option="SH-B", fronts=["open", "doors", "drawer"]), by="test")
    assert out["applied"], out
    assert s.spec.fronts == ["open", "doors", "drawer"]
    assert out["design"]["fronts_top_to_bottom"] == ["open", "doors", "drawer"]
    s.apply(SpecChanges(option="SH-A"), by="test")
    assert s.spec.fronts is None


def test_api_catalog_lists_the_front_kinds():
    client = TestClient(create_app())
    options = {o["id"]: o for o in client.get("/api/catalog").json()["options"]}
    assert [f["id"] for f in options["SH-B"]["fronts"]] == ["open", "doors", "drawer", "flap_down", "flap_up"]
    assert "fronts" in options["SH-B"]["controls"]
    assert not options["SH-A"].get("fronts")


def test_a_front_larger_than_any_board_prices_the_other_levels_instead_of_crashing(cat):
    # one 1.3 m tall drawer front: no oak board is that large, spruce and beech are
    r = build(DesignSpec(option="SH-B", height_mm=1380, shelves=2, fronts=["drawer"]), cat)
    assert r.ok
    premium = next(t for t in r.tiers if t.id == "premium")
    assert not premium.ok and "No board is large enough" in premium.reason
    assert any(t.ok and t.total for t in r.tiers)


def test_switching_an_open_shelf_to_fronts_starts_from_sizes_that_build(cat):
    # the open shelf is 300 mm deep; the default drawer of the shelf with fronts needs 330 mm
    s = DesignSession(cat)
    s.apply(SpecChanges(option="SH-A", width_mm=300), by="test")
    out = s.apply(SpecChanges(option="SH-B"), by="test")
    assert out["applied"] and out["design"]["buildable"]
    assert s.spec.width_mm == cat.options["SH-B"].design.defaults["width_mm"]
    assert any("starts from the style's own sizes" in n for n in out["notes"])
