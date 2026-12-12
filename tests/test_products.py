"""Hand calculations for the desk, bench and shelf generators."""
import pytest

from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat():
    return Catalog.load()


def test_slab_desk_geometry(cat):
    # Spruce 28 mm top, ends and rail (Essential); adult override 740 mm; end panels 80 mm in.
    r = build(DesignSpec(option="DK-B", size_mark=7, length_mm=1200, width_mm=650, tier="essential"), cat)
    assert r.ok, r.errors
    a = r.assembly
    p = cat.options["DK-B"].design.params
    end, rail, top = a.part("end-1"), a.part("rail"), a.part("top")
    assert a.height_mm == 740
    assert end.length_mm == 740 - top.thickness_mm
    assert end.width_mm == 650 - 2 * p["end_side_inset_mm"]
    assert rail.length_mm == 1200 - 2 * 80 - 2 * end.thickness_mm
    assert rail.width_mm == p["rail_height_mm"]
    # the rail sits right under the top, at the back
    assert rail.center[2] + rail.width_mm / 2 == 740 - top.thickness_mm
    assert rail.center[1] > 0
    kinds = [j.kind for j in a.joints]
    assert kinds.count("rail_end") == 2 and kinds.count("floor") == 4
    bolts = sum(h.qty for j in a.joints_by_kind("rail_end") for h in j.hardware)
    assert bolts == 4
    assert a.measurement("knee_room") == 740 - top.thickness_mm


def test_bench_takes_the_seat_height_and_is_checked_as_a_seat(cat):
    r = build(DesignSpec(option="BN-A", size_mark=2), cat)
    assert r.ok, r.errors
    seat = r.assembly.part("top")
    assert seat.label == "S" and seat.name == "Seat"
    assert r.assembly.height_mm == 310
    assert r.spec.sit_on is True
    assert any(c.rule == "SF-10" and c.status == "pass" for c in r.checks)


def test_slab_bench_stretcher_is_centred_under_the_seat(cat):
    r = build(DesignSpec(option="BN-B", size_mark=2), cat)
    assert r.ok, r.errors
    rail = r.assembly.part("rail")
    assert rail.center[1] == 0
    assert r.assembly.analysis["top_helpers"] == ["rail"]


def test_shelf_layout(cat):
    r = build(DesignSpec(option="SH-A", length_mm=800, width_mm=300, height_mm=1200, shelves=4, tier="essential"), cat)
    assert r.ok, r.errors
    a = r.assembly
    p = cat.options["SH-A"].design.params
    ts = a.part("side-1").thickness_mm
    shelves = a.parts_by_role("shelves")
    assert len(shelves) == 4
    assert shelves[0].length_mm == 800 - 2 * ts  # fixed
    assert shelves[1].length_mm == 800 - 2 * ts - 2 * p["loose_clearance_mm"]  # loose
    t = shelves[0].thickness_mm
    gap = (1200 - t - (p["bottom_clearance_mm"] + t) - 2 * t) / 3
    assert a.measurement("shelf_gap") == pytest.approx(gap)
    # top shelf flush with the top, bottom shelf at the clearance
    assert shelves[0].center[2] + t / 2 == 1200
    assert shelves[-1].center[2] - t / 2 == p["bottom_clearance_mm"]
    kinds = [j.kind for j in a.joints]
    assert kinds.count("loose_shelf") == 2 * p["pins_per_shelf"]
    assert kinds.count("wall") == cat.connections["CN-21"].params["per_unit"]
    # two dowels per rail end (template override), three per fixed shelf end
    rail_dowels = [h.qty for j in a.joints_by_kind("rail") for h in j.hardware if h.component == "dowel-8x35"]
    assert set(rail_dowels) == {2}
    shelf_dowels = [h.qty for j in a.joints_by_kind("fixed_shelf") for h in j.hardware if h.component == "dowel-8x35"]
    assert set(shelf_dowels) == {3}


def test_too_many_shelves_for_the_height(cat):
    r = build(DesignSpec(option="SH-A", height_mm=600, shelves=4), cat)
    assert not r.ok and r.assembly is None
    assert "at most" in r.errors[0]


def test_shelf_is_not_a_seat(cat):
    r = build(DesignSpec(option="SH-A", sit_on=True), cat)
    assert not r.ok and "cannot be checked for sitting on" in r.errors[0]
