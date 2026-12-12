"""One test per check rule, with the numbers worked by hand where the rule computes something."""
import copy

import pytest

from furniture_configurator import checks
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat():
    return Catalog.load()


def result(r, rule):
    return next(c for c in r.checks if c.rule == rule)


def test_knee_room_needs_seat_plus_knee_plus_margin(cat):
    r = build(DesignSpec(option="PT-A", size_mark=2, tier="essential"), cat)
    c = result(r, "FR-01")
    # 530 table - 28 top - 74 apron = 428 mm; needs 310 seat + 70 knee + 20 margin = 400 mm
    assert c.status == "pass" and c.measured == "428 mm" and c.limit == "at least 400 mm"


def test_tip_ratio_matches_hand_calculation(cat):
    r = build(DesignSpec(option="PT-B", size_mark=2, tier="essential"), cat)
    a = r.assembly
    lean = cat.checks["lean"]
    body = cat.size_marks[2].body_mass_kg
    g = cat.checks["gravity_m_s2"]
    v = lean["body_share"] * body * g
    h = lean["horizontal_share"] * v
    weight = sum(p.volume_m3 * cat.species(p.material.species).density_kg_m3 for p in a.parts) * g
    # Front edge: legs 50 mm in, 44 mm square, glide radius 12 mm -> tipping line 300 - 50 - 22 + 12 = 240 mm
    # from the centre; the load acts 50 mm in = 250 mm from the centre, 10 mm outside.
    line = 300 - 50 - 22 + 12
    expected = weight * line / (v * 10 + h * 530)
    ratio, edge, out = checks.tip_ratio(a, cat, v, lean["edge_inset_mm"], h)
    assert edge == "front edge" and out == pytest.approx(10)
    assert ratio == pytest.approx(expected, rel=1e-6)


def test_light_minimal_table_fails_lean_for_big_children(cat):
    r = build(DesignSpec(option="PT-B", size_mark=4, length_mm=700, width_mm=500, tier="essential"), cat)
    assert not r.ok
    c = result(r, "FR-02")
    assert c.status == "fail" and "Frame design" in c.fix
    assert r.purchase is None and r.steps is None and r.assembly is not None


def test_sitting_on_a_plate_mounted_table_is_blocked(cat):
    r = build(DesignSpec(option="PT-B", sit_on=True), cat)
    c = result(r, "SF-14")
    assert c.status == "fail" and "CN-08" in c.summary
    j = to_json(r, cat)
    assert j["preview"] and j["parts"] and "purchase" not in j and "steps" not in j
    assert any(x["status"] == "fail" for x in j["checks"])


def test_frame_table_passes_sit_on(cat):
    r = build(DesignSpec(option="PT-A", sit_on=True), cat)
    assert r.ok, r.errors
    assert result(r, "SF-10").status == "pass"


def test_slab_bench_with_ends_far_in_tips_when_sat_on_the_end(cat):
    r = build(DesignSpec(option="BN-B", leg_inset_mm=150), cat)
    c = result(r, "SF-10")
    assert c.status == "fail" and "end" in c.summary


def test_top_sag_hand_calculation(cat):
    r = build(DesignSpec(option="DK-B", size_mark=7, tier="essential"), cat)
    a = r.assembly
    top = a.part("top")
    e = cat.species(top.material.species).e_mpa
    p = cat.checks["lean"]["body_share"] * 96 * cat.checks["gravity_m_s2"]
    span = a.analysis["top_span_mm"]
    i = 400 * top.thickness_mm**3 / 12
    sag = p * span**3 / (48 * e * i)
    c = result(r, "FR-03")
    assert c.measured.startswith(f"{sag:.1f} mm")


def test_shelf_sag_hand_calculation_and_fix(cat):
    r = build(DesignSpec(option="SH-A", length_mm=800, tier="essential"), cat)
    q = 40 * 9.81 / 1000
    span = 800 - 2 * 18
    i = 300 * 18**3 / 12
    sag = 5 * q * span**4 / (384 * 11000 * i)
    c = result(r, "FR-06")
    assert c.status == "pass" and c.measured == f"{sag:.2f} mm"
    wide = build(DesignSpec(option="SH-A", length_mm=900, tier="essential"), cat)
    c = result(wide, "FR-06")
    assert c.status == "fail" and "at most 840 mm wide" in c.fix


def test_sway_hand_calculation_for_screw_on_legs(cat):
    r = build(DesignSpec(option="PT-B", tier="essential"), cat)
    a = r.assembly
    leg = a.part("leg-1")
    e = cat.species(leg.material.species).e_mpa
    k = cat.checks["sway"]["joint_stiffness_knm_per_rad"]["CN-08"] * 1e6
    i = leg.width_mm**4 / 12
    lf = leg.length_mm
    d = cat.checks["sway"]["push_n"] / 4 * (lf**3 / (3 * e * i) + lf**2 / k)
    assert checks.sway_mm(a, cat) == pytest.approx(d)
    assert result(r, "FR-05").status in ("pass", "warn")


def test_shelf_needs_and_gets_wall_anchors(cat):
    r = build(DesignSpec(option="SH-A", height_mm=1200), cat)
    c = result(r, "SF-15")
    assert c.status == "pass" and "required" in c.summary and "2 wall anchors" in c.summary


def test_shelf_pin_holes_are_outside_the_finger_band(cat):
    r = build(DesignSpec(option="SH-A"), cat)
    assert result(r, "SF-01").status == "pass"


def test_open_holes_in_the_finger_band_fail(cat):
    bad = copy.deepcopy(cat)
    bad.connections["CN-20"].params["holes"] = [{"d_mm": 10, "depth_mm": 12, "open": True}]
    r = build(DesignSpec(option="SH-A"), bad)
    assert result(r, "SF-01").status == "fail" and not r.ok


def test_screw_cover(cat):
    r = build(DesignSpec(option="SH-A"), cat)
    c = result(r, "SF-12")
    # 16 mm screw through a 1 mm angle into the 18 mm rail leaves 3 mm
    assert c.status == "pass" and c.measured == "3 mm"
    strict = copy.deepcopy(cat)
    strict.checks["screws"]["min_cover_mm"] = 4
    assert result(build(DesignSpec(option="SH-A"), strict), "SF-12").status == "fail"


def test_finish_must_be_declared(cat):
    assert result(build(DesignSpec(option="PT-A"), cat), "SF-13").status == "pass"
    bad = copy.deepcopy(cat)
    for item in bad.shops["hornbach-ch"].items:
        item.declared = []
    r = build(DesignSpec(option="PT-A"), bad)
    assert result(r, "SF-13").status == "fail" and not r.ok


def test_rough_timber_fails(cat):
    bad = copy.deepcopy(cat)
    bad.checks["rough_stock"]["stock"] = ["CP-07"]  # pretend the legs' stock were rough-sawn
    r = build(DesignSpec(option="PT-A", tier="essential"), bad)
    assert result(r, "SF-11").status == "fail"


def test_edges_need_the_minimum_radius(cat):
    bad = copy.deepcopy(cat)
    bad.options["PT-A"].design.edge_radius_mm = 1
    assert result(build(DesignSpec(option="PT-A"), bad), "SF-04").status == "fail"


def test_age_range_and_pairing(cat):
    r = build(DesignSpec(option="BN-A", size_mark=2), cat)
    assert result(r, "SF-07").status == "pass"
    assert result(r, "FR-04").status == "info" and "530 mm" in result(r, "FR-04").summary


def test_failing_tier_shows_no_price(cat):
    r = build(DesignSpec(option="PT-B", size_mark=4, length_mm=700, width_mm=500), cat)
    for t in r.tiers:
        if not t.checks_ok:
            assert t.total is None and t.failed and t.reason.startswith("Fails the")


def test_knee_room_fix_names_only_this_products_styles(cat):
    from types import SimpleNamespace

    from furniture_configurator.checks import _knee_fix

    desk = _knee_fix(SimpleNamespace(cat=cat, option=cat.options["DK-A"]))
    assert "Slab" in desk and "Minimal" not in desk
    table = _knee_fix(SimpleNamespace(cat=cat, option=cat.options["PT-A"]))
    assert "Minimal" in table
