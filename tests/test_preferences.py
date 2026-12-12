"""Build preferences: wooden joints, one store, no power tools, first build."""
from __future__ import annotations

import pytest

from furniture_configurator.assistant.tools import DesignSession, SpecChanges
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.purchase import plan
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def _connections(r, kind):
    return {j.connection for j in r.assembly.joints if j.kind == kind}


def _stock(r):
    return {h.stock for j in r.assembly.joints for h in j.hardware}


def test_catalog_lists_four_preferences_with_known_avoid_kinds(cat):
    assert list(cat.preferences) == ["wood", "one_shop", "hand_tools", "beginner"]
    assert {p.avoid for p in cat.preferences.values()} == {"metal", "other_shop", "power_tools", "above_t0"}
    assert cat.connections["CN-07"].metal and not cat.connections["CN-02"].metal
    assert cat.connections["CN-21"].power_tools


def test_no_preferences_changes_nothing(cat):
    r = build(DesignSpec(option="PT-A"), cat)
    j = to_json(r, cat)
    assert j["preferences"] == {"active": [], "changes": [], "kept": []}
    assert _connections(r, "leg_frame") == {"CN-07"}
    assert r.steps[0].id == "buy"


def test_wood_swaps_brackets_angles_and_runners_for_wood(cat):
    r = build(DesignSpec(option="PT-A", drawers=1, prefs=["wood"]), cat)
    assert r.ok, r.errors
    assert _connections(r, "leg_frame") == {"CN-02"}
    assert _connections(r, "bearer_end") == {"CN-02"}
    assert _connections(r, "drawer_runner") == {"CN-25"}
    # no corner brackets, steel angles or metal runners left; the slotted angles for the top stay
    assert not _stock(r) & {"CP-26", "CP-16", "CP-31"}
    assert "CP-27" in _stock(r)
    j = to_json(r, cat)
    assert [c["joint"] for c in j["preferences"]["changes"]] == ["leg_frame", "bearer_end", "drawer_runner"]
    assert all(c["because"] == ["wood"] for c in j["preferences"]["changes"])
    assert [(k["joint"], k["against"]) for k in j["preferences"]["kept"]] == [("top_fixing", ["wood"])]
    assert "groove" in j["preferences"]["kept"][0]["note"]


def test_dowelled_frame_has_two_joints_per_leg_and_still_passes_sway(cat):
    r = build(DesignSpec(option="PT-A", prefs=["wood"]), cat)
    frame = [j for j in r.assembly.joints if j.kind == "leg_frame"]
    assert len(frame) == 8
    assert all(len(j.params["dowels_from_top_mm"]) == 2 for j in frame)
    dowels = sum(h.qty for j in frame for h in j.hardware if h.component.startswith("dowel"))
    assert dowels == 16
    sway = next(c for c in r.checks if c.title == "Side sway")
    assert sway.status == "pass"


def test_wooden_runners_are_strips_with_a_stop_and_ride_on_each_other(cat):
    r = build(DesignSpec(option="PT-A", drawers=1, prefs=["wood"]), cat)
    strips = [p for p in r.assembly.parts if p.role == "runners"]
    assert len(strips) == 4 and {p.stock for p in strips} == {"CP-34"}
    mover = r.assembly.movers[0]
    moving = [p for p in strips if p.id in mover.parts]
    fixed = [p for p in strips if p.id not in mover.parts]
    assert len(moving) == 2 and len(fixed) == 2
    # the drawer's strip sits on top of the bearer's strip and overlaps it sideways
    for m in moving:
        f = min(fixed, key=lambda f: abs(f.center[0] - m.center[0]))
        assert m.center[2] - m.size[2] / 2 == pytest.approx(f.center[2] + f.size[2] / 2)
        overlap = min(m.center[0] + m.size[0] / 2, f.center[0] + f.size[0] / 2) - max(
            m.center[0] - m.size[0] / 2, f.center[0] - f.size[0] / 2)
        assert overlap > 5
    # no end stop on strips: the travel stop is always there, at most two thirds of the box depth
    assert any(j.kind == "drawer_stop" for j in r.assembly.joints)
    depth = mover.params["runner_mm"]
    assert mover.travel_mm <= depth * cat.connections["CN-25"].params["max_travel_ratio"]
    line = next(ln for ln in r.purchase.lines if ln.sku == "8867532")
    assert line.qty >= 2
    ids = [s.id for s in r.steps]
    assert ids.index("bearers") < ids.index("frame") < ids.index("runner-rails")
    assert next(s for s in r.steps if s.id == "bearers").title == "Glue the drawer ladder"
    assert "candle wax" in " ".join(next(s for s in r.steps if s.id == "drawers-in").items)


def test_one_shop_drops_the_second_shop(cat):
    base = build(DesignSpec(option="PT-A"), cat)
    assert base.purchase.shops == ["Hornbach CH", "OBI CH"]
    r = build(DesignSpec(option="PT-A", prefs=["one_shop"]), cat)
    assert r.ok
    assert r.purchase.shops == ["Hornbach CH"]
    assert _connections(r, "leg_frame") == {"CN-02"}
    assert to_json(r, cat)["preferences"]["changes"][0]["because"] == ["one_shop"]


def test_one_shop_leaves_what_the_store_lacks_unpriced(cat):
    r = build(DesignSpec(option="PT-A"), cat)
    buy = plan(r.assembly, cat, cat.shops["hornbach-ch"], ["one_shop"])
    assert buy.shops == ["Hornbach CH"]
    line = next(ln for ln in buy.lines if "Corner bracket" in ln.name)
    assert line.total is None and "Not stocked at Hornbach CH" in line.note
    assert any("Corner bracket" in u for u in buy.unpriced)


def test_hand_tools_renames_power_tools_and_keeps_the_wall_anchor(cat):
    r = build(DesignSpec(option="PT-A", prefs=["hand_tools"]), cat)
    tools = {t for s in r.steps for t in s.tools}
    assert "Drill/driver" not in tools and "Hand saw or jigsaw" not in tools
    assert {"Hand drill (crank)", "Screwdriver", "Hand saw"} <= tools
    assert r.steps[0].id == "before"
    shelf = build(DesignSpec(option="SH-A", prefs=["hand_tools"]), cat)
    kept = to_json(shelf, cat)["preferences"]["kept"]
    assert [k["joint"] for k in kept] == ["wall"]
    assert "hammer drill" in kept[0]["note"]


def test_beginner_adds_tips_and_explains_what_stays(cat):
    r = build(DesignSpec(option="PT-A", drawers=1, prefs=["beginner"]), cat)
    first = r.steps[0]
    assert first.id == "before" and any("Dry-fit" in i for i in first.items)
    kept = {k.joint for k in r.choices.kept}
    assert kept == {"leg_frame", "drawer_box"}


def test_an_earlier_preference_outweighs_a_later_one(cat):
    # wood (first) and beginner (last): dowelled bearers break only the beginner preference, steel angles break wood
    r = build(DesignSpec(option="PT-A", drawers=1, prefs=["beginner", "wood"]), cat)
    assert r.spec.prefs == ["wood", "beginner"]
    assert _connections(r, "bearer_end") == {"CN-02"}
    note = next(k.note for k in r.choices.kept if k.joint == "bearer_end")
    assert note.startswith("An angle bracket would avoid") and "metal fittings" in note


def test_styles_without_alternatives_say_why(cat):
    r = build(DesignSpec(option="PT-B", prefs=["wood"]), cat)
    kept = to_json(r, cat)["preferences"]["kept"]
    assert [k["joint"] for k in kept] == ["leg_top"] and "Frame style" in kept[0]["note"]


def test_unknown_preference_is_refused(cat):
    r = build(DesignSpec(option="PT-A", prefs=["gold"]), cat)
    assert not r.ok and "Unknown build preference gold" in r.errors[0]


def test_catalog_refuses_an_alternative_outside_the_option(cat):
    c = Catalog.load()
    t = c.options["BN-A"].design
    t.alternatives["leg_frame"][0] = t.alternatives["leg_frame"][0].model_copy(update={"connection": "CN-22"})
    assert any("BN-A: joint leg_frame uses CN-22" in e for e in c.check_references())


def test_chat_tool_sets_preferences_and_reports_the_swaps(cat):
    s = DesignSession(cat)
    out = s.apply(SpecChanges(option="PT-A", drawers=1, prefs=["wood"]), by="test")
    assert out["applied"]
    bp = out["design"]["build_preferences"]
    assert bp["active"] == ["wood"]
    assert any(c.startswith("Drawer runners: wooden drawer runners") for c in bp["changed"])
    assert any(k.startswith("Top fixing") for k in bp["stays"])
    # switching style keeps the preferences
    out = s.apply(SpecChanges(option="BN-A"), by="test")
    assert s.spec.prefs == ["wood"]
    with pytest.raises(Exception, match="Unknown build preference"):
        s.apply(SpecChanges(prefs=["gold"]), by="test")


def test_catalog_json_offers_the_preferences(cat):
    from furniture_configurator.api import catalog_json

    prefs = catalog_json(cat)["preferences"]
    assert [p["id"] for p in prefs] == list(cat.preferences)
    assert all(p["label"] and p["short"] and p["help"] for p in prefs)
