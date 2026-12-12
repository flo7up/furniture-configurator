"""Drawers under the top of frame tables and desks: parts, runners, travel stop and the open-drawer checks."""
from __future__ import annotations

import pytest

from furniture_configurator import checks
from furniture_configurator.assistant.tools import DesignSession, SpecChanges
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.instructions import to_markdown
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def _check(r, rule):
    return next(c for c in r.checks if c.rule == rule)


def test_one_drawer_replaces_the_front_apron_with_segments_and_a_front(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1), cat)
    assert r.ok, r.errors
    ids = {p.id for p in r.assembly.parts}
    assert "apron-1" not in ids
    assert {"apron-1a", "apron-1b", "bearer-1l", "bearer-1r"} <= ids
    assert {f"drawer-1-{k}" for k in ("front", "side-l", "side-r", "back", "bottom")} <= ids
    front = r.assembly.part("drawer-1-front")
    apron = r.assembly.part("apron-1a")
    # the front is cut from the apron stock, so the grain runs on across the front
    assert front.material.stock == apron.material.stock and front.thickness_mm == apron.thickness_mm
    # every new part comes from a stock item, the bottom is the one plywood part
    assert r.assembly.part("drawer-1-bottom").stock == "CP-32"
    assert len(r.assembly.movers) == 1 and r.assembly.movers[0].kind == "slide"


def test_runner_pair_and_knob_are_on_the_shopping_list(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1), cat)
    names = [ln.name for ln in r.purchase.lines]
    assert any("Schubladenschiene" in n for n in names)
    assert any("Möbelknopf" in n for n in names)
    assert any("Sperrholz" in n for n in names)
    runner = next(ln for ln in r.purchase.lines if "Schubladenschiene" in ln.name)
    assert runner.qty == 1  # one pair per drawer


def test_a_light_table_gets_a_travel_stop_and_passes(cat):
    r = build(DesignSpec(option="PT-A", tier="essential", drawers=1), cat)
    assert r.ok, r.errors
    mover = r.assembly.movers[0]
    assert mover.params["stop"] is True
    assert mover.travel_mm < mover.params["runner_mm"]
    assert mover.travel_mm >= cat.checks["drawer_tip"]["min_travel_mm"]
    assert _check(r, "FR-07").status == "pass"
    assert r.assembly.joints_by_kind("drawer_stop")
    assert "Travel stop (FR-07)" in to_markdown(r.assembly, r.steps, "t")


def test_opening_too_far_fails_the_tip_check_and_names_a_safe_travel(cat):
    r = build(DesignSpec(option="PT-A", tier="essential", drawers=1, drawer_travel_mm=500), cat)
    assert not r.ok
    c = _check(r, "FR-07")
    assert c.status == "fail"
    assert "at most" in c.fix
    assert r.purchase is None and r.steps is None  # no build outputs for a failed check


def test_safe_travel_is_the_edge_of_passing(cat):
    r = build(DesignSpec(option="PT-A", tier="essential", drawers=1, drawer_travel_mm=500), cat)
    from furniture_configurator.design import _context

    ctx = _context(r.spec, cat)
    safe = checks.safe_drawer_travel(r.assembly, ctx)
    assert safe is not None
    minr = cat.checks["drawer_tip"]["min_ratio"]
    assert checks._drawer_case(r.assembly, ctx, safe)[0] >= minr
    assert checks._drawer_case(r.assembly, ctx, safe + 20)[0] < minr


def test_drawer_gaps_are_outside_the_finger_band(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1), cat)
    c = _check(r, "SF-02")
    assert c.status == "pass"
    lo, _ = cat.checks["moving_gaps"]["finger_band_mm"]
    assert float(c.measured.split()[0]) < lo


def test_knee_room_and_drawer_measurements(cat):
    plain = build(DesignSpec(option="PT-A", tier="select"), cat)
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1), cat)
    reveal = cat.options["PT-A"].design.params["drawers"]["reveal_mm"]
    assert r.assembly.measurement("knee_room") == plain.assembly.measurement("knee_room") - reveal
    assert r.assembly.measurement("drawer_runner") in cat.connections["CN-22"].params["lengths_mm"]
    assert r.assembly.measurement("drawer_inside") > 0


def test_too_many_drawers_for_a_short_top(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=3, length_mm=800), cat)
    assert not r.ok
    assert "drawers need" in r.errors[0]


def test_desk_takes_two_drawers(cat):
    r = build(DesignSpec(option="DK-A", drawers=2), cat)
    assert r.ok, r.errors
    assert len(r.assembly.movers) == 2
    xs = [m.parts[0] for m in r.assembly.movers]
    assert xs == ["drawer-1-front", "drawer-2-front"]


def test_styles_without_drawers_refuse_them(cat):
    r = build(DesignSpec(option="BN-A", drawers=1), cat)
    assert not r.ok
    assert "cannot take drawers" in r.errors[0]


def test_json_exports_movers(cat):
    out = to_json(build(DesignSpec(option="PT-A", tier="select", drawers=1), cat), cat)
    assert out["movers"][0]["kind"] == "slide"
    assert out["movers"][0]["travel_mm"] > 0
    assert set(out["movers"][0]["parts"]) <= {p["id"] for p in out["parts"]}
    assert set(out["movers"][0]["joints"]) <= {j["id"] for j in out["joints"]}


def test_chat_tool_adds_drawers_and_travel_zero_means_automatic(cat):
    s = DesignSession(cat)
    s.apply(SpecChanges(option="PT-A", tier="essential", drawers=1, drawer_travel_mm=300), by="test")
    assert s.spec.drawer_travel_mm == 300
    out = s.apply(SpecChanges(drawer_travel_mm=0), by="test")
    assert out["applied"]
    assert s.spec.drawer_travel_mm is None
    assert any(m.startswith("Drawer opens") for m in out["design"]["measurements"])
