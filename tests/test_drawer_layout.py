"""More say in the design: drawer sizes and places, dividers, shelf compartments, more fittings, pros and cons.

Nothing here calls the Claude API.
"""
from __future__ import annotations

import pytest

from furniture_configurator.api import catalog_json
from furniture_configurator.assistant.tools import DesignSession, SpecChanges, options_overview, summary
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.instructions import to_markdown
from furniture_configurator.part_edits import inspect, preview
from furniture_configurator.spec import DesignSpec, with_defaults


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def fronts(r) -> list:
    return sorted((p for p in r.assembly.parts if p.id.startswith("drawer-") and p.id.endswith("-front")),
                  key=lambda p: p.center[0])


def knee(r) -> tuple[str, float]:
    m = next(m for m in r.assembly.measurements if m.id == "knee_room")
    return m.label, m.value_mm


# -- drawers under tables and desks ----------------------------------------------------------------------------


def test_unset_layout_builds_as_before_and_reports_what_fits(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1), cat)
    assert r.ok, r.errors
    [front] = fronts(r)
    lay = to_json(r, cat)["layout"]
    assert lay["front_width_mm"] == front.length_mm and lay["drawer_width_mm"][1] == front.length_mm
    assert lay["drawer_align"] == "center" and abs(front.center[0]) < 1
    lo, hi = lay["drawer_height_mm"]
    assert lay["front_height_mm"] == lo and hi == cat.options["PT-A"].design.limits["drawer_height_mm"][1]


def test_a_narrower_drawer_at_the_left_leg(cat):
    base = fronts(build(DesignSpec(option="PT-A", tier="select", drawers=1), cat))[0]
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1, drawer_width_mm=300, drawer_align="left"), cat)
    assert r.ok, r.errors
    [front] = fronts(r)
    assert front.length_mm == 300
    # the left end of the opening stays where the widest drawer starts: the drawer sits at the left leg
    assert front.center[0] - 150 == pytest.approx(base.center[0] - base.length_mm / 2, abs=0.5)
    right = fronts(build(DesignSpec(option="PT-A", tier="select", drawers=1, drawer_width_mm=300,
                                    drawer_align="right"), cat))[0]
    assert right.center[0] == pytest.approx(-front.center[0], abs=0.5)
    # every drawer part moves with the front, and the box is as wide as the opening
    sides = [p for p in r.assembly.parts if p.id in ("drawer-1-side-l", "drawer-1-side-r")]
    assert all(abs(p.center[0] - front.center[0]) < front.length_mm / 2 for p in sides)


def test_a_width_that_does_not_fit_says_the_range(cat):
    r = build(DesignSpec(option="DK-A", tier="select", drawers=3, drawer_width_mm=480), cat)
    assert not r.ok
    lo, hi = build(DesignSpec(option="DK-A", tier="select", drawers=3), cat).assembly.analysis["layout"][
        "drawer_width_mm"]
    assert f"room for fronts of {lo}-{hi} mm" in r.errors[0] and "fewer drawers" in r.errors[0]


def test_drawers_at_both_ends_keep_the_middle_free_for_knees(cat):
    spec = {"option": "DK-A", "tier": "select", "drawers": 2, "drawer_height_mm": 160, "length_mm": 1600}
    middle = build(DesignSpec(**spec), cat)
    assert not middle.ok  # deep drawers in the middle take the knee room
    label, mm = knee(middle)
    assert label == "Knee room under the drawers"
    fail = next(c for c in middle.checks if c.title == "Knee room")
    assert "under the drawers" in fail.summary and "both ends" in fail.fix
    ends = build(DesignSpec(**spec, drawer_align="sides"), cat)
    assert ends.ok, ends.errors
    label, mm_ends = knee(ends)
    assert label == "Knee room under the aprons" and mm_ends > mm
    left, right = fronts(ends)
    zone = cat.options["DK-A"].design.params["drawers"]["knee_zone_mm"] / 2
    assert left.center[0] + left.length_mm / 2 < -zone and right.center[0] - right.length_mm / 2 > zone
    assert left.width_mm == 160 and left.length_mm == right.length_mm


def test_one_drawer_cannot_go_to_both_ends(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1, drawer_align="sides"), cat)
    assert not r.ok and "2 drawers or more" in r.errors[0]


def test_a_taller_front_hangs_below_the_aprons(cat):
    flat = build(DesignSpec(option="PT-A", tier="select", drawers=1), cat)
    deep = build(DesignSpec(option="PT-A", tier="select", drawers=1, drawer_height_mm=95, length_mm=1000), cat)
    assert deep.ok, deep.errors
    [front] = fronts(deep)
    apron = deep.assembly.part("apron-1a")
    assert front.width_mm == 95 and front.width_mm > apron.width_mm
    # the bottom of the front is below the aprons, and the inside of the drawer is deeper
    assert front.center[2] - 95 / 2 < apron.center[2] - apron.width_mm / 2
    inside = lambda r: next(m for m in r.assembly.measurements if m.id == "drawer_inside").value_mm
    assert inside(deep) > inside(flat)


def test_drawer_heights_are_checked_against_the_style(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1, drawer_height_mm=400), cat)
    assert not r.ok
    bench = build(DesignSpec(option="BN-A", tier="select", drawer_width_mm=300), cat)
    assert not bench.ok  # only frame tables and desks have drawers under the top


def test_dividers_are_cut_from_the_bottom_sheet_and_move_with_the_drawer(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1, drawer_insert="grid"), cat)
    assert r.ok, r.errors
    divs = [p for p in r.assembly.parts if p.id.startswith("drawer-1-div-")]
    assert len(divs) == 3  # two along, one across: six compartments
    bottom = r.assembly.part("drawer-1-bottom")
    assert all(d.material.stock == bottom.material.stock for d in divs)
    [mover] = r.assembly.movers
    assert {d.id for d in divs} <= set(mover.parts)
    md = to_markdown(r.assembly, r.steps, "t")
    assert "divider" in md.lower() and "slot" in md.lower()
    plain = build(DesignSpec(option="PT-A", tier="select", drawers=1), cat)
    assert not any(p.id.startswith("drawer-1-div-") for p in plain.assembly.parts)


def test_dividers_in_a_drawer_too_small_say_why(cat):
    r = build(DesignSpec(option="PT-A", tier="select", drawers=1, drawer_width_mm=194, drawer_insert="three"), cat)
    least = cat.drawer_options["divider"]["min_compartment_mm"]
    assert not r.ok and f"3 compartments of {least} mm or more" in r.errors[0] and "fewer dividers" in r.errors[0]


def test_plywood_for_dividers_packs_on_one_sheet(cat):
    # plywood has no grain to follow, so the packer may turn the bottoms to fill a sheet
    r = build(DesignSpec(option="PT-A", tier="select", drawers=2, length_mm=1200, drawer_insert="grid"), cat)
    assert r.ok, r.errors
    ply = [ln for ln in r.purchase.lines if "Sperrholz" in ln.name]
    assert ply and sum(ln.qty for ln in ply) == 1


def test_roller_runners_open_part_way_and_are_cheaper(cat):
    spec = {"option": "PT-A", "tier": "select", "drawers": 1}
    full = build(DesignSpec(**spec), cat)
    roll = build(DesignSpec(**spec, hardware={"drawer_runner": "CN-41"}), cat)
    assert roll.ok, roll.errors
    m = roll.assembly.movers[0]
    loss = cat.connections["CN-41"].params["extension_loss_mm"]
    assert m.travel_mm <= m.params["runner_mm"] - loss[m.params["runner_mm"]]
    runner = lambda r: next(ln for ln in r.purchase.lines if "Schubladenschiene" in ln.name)
    assert "Rollschubführung" in runner(roll).name and runner(roll).total < runner(full).total
    assert "partial extension" in next(x.note for x in roll.assembly.measurements if x.id == "drawer_runner")
    assert "roll-out catch" in to_markdown(roll.assembly, roll.steps, "t")


# -- shelves ---------------------------------------------------------------------------------------------------


def test_compartments_take_the_heights_asked_for(cat):
    r = build(DesignSpec(option="SH-A", tier="select", shelves=4, height_mm=1200, compartments_mm=[400, 0, 200]),
              cat)
    assert r.ok, r.errors
    lay = to_json(r, cat)["layout"]
    gaps = lay["compartments_mm"]
    assert gaps[0] == 400 and gaps[2] == 200 and gaps[1] > 200
    assert sum(gaps) == pytest.approx(lay["compartments_total_mm"], abs=2)
    note = next(m for m in r.assembly.measurements if m.id == "shelf_gap")
    assert note.value_mm == min(gaps)


def test_compartments_that_do_not_add_up_say_so(cat):
    r = build(DesignSpec(option="SH-A", tier="select", shelves=3, height_mm=1200, compartments_mm=[300, 300]),
              cat)
    assert not r.ok and "add up to" in r.errors[0]
    tight = build(DesignSpec(option="SH-A", tier="select", shelves=4, height_mm=900,
                             compartments_mm=[600, 0, 0]), cat)
    assert not tight.ok and "needs" in tight.errors[0]


def test_compartments_follow_the_shelf_count(cat):
    s = with_defaults(DesignSpec(option="SH-A", tier="select", shelves=5, compartments_mm=[0, 300]), cat)
    assert s.compartments_mm == [0, 0, 0, 300]  # the bottom end is kept, new ones share the rest
    assert with_defaults(DesignSpec(option="SH-A", tier="select", compartments_mm=[0, 0]), cat).compartments_mm is None
    assert not build(DesignSpec(option="PT-A", tier="select", compartments_mm=[300]), cat).ok


def test_a_drawer_compartment_with_dividers_on_the_front_shelf(cat):
    r = build(DesignSpec(option="SH-B", tier="select", fronts=["open", "drawer", "doors"],
                         compartments_mm=[0, 180, 0], drawer_insert="two"), cat)
    assert r.ok, r.errors
    assert any("-div-" in p.id for p in r.assembly.parts)


# -- more fittings -----------------------------------------------------------------------------------------------


def test_shelf_locks_and_anti_tip_straps_are_choices(cat):
    r = build(DesignSpec(option="SH-A", tier="select", hardware={"loose_shelf": "CN-40", "wall": "CN-42"}), cat)
    assert r.ok, r.errors
    names = [ln.name for ln in r.purchase.lines]
    assert any("Fachbodensicherung" in n for n in names)
    assert any("Kipp" in n for n in names)
    md = to_markdown(r.assembly, r.steps, "t")
    assert "strap" in md.lower()
    hw = {h["joint"]: h for h in to_json(r, cat)["hardware"]}
    assert hw["wall"]["value"] == "CN-42" and hw["loose_shelf"]["value"] == "CN-40"
    assert all(o["pros"] and o["cons"] for h in hw.values() for o in h["options"])


def test_roller_runners_need_a_deep_enough_shelf_and_say_how_deep(cat):
    spec = {"option": "SH-B", "tier": "select", "fronts": ["open", "drawer"], "hardware": {"drawer_runner": "CN-41"}}
    shallow = build(DesignSpec(**spec, width_mm=300), cat)
    assert not shallow.ok and "at least" in shallow.errors[0] and "deep" in shallow.errors[0]
    deep = build(DesignSpec(**spec, width_mm=400), cat)
    assert deep.ok, deep.errors


# -- pros and cons -----------------------------------------------------------------------------------------------


def test_pros_and_cons_reach_the_designer_panel_and_the_chat(cat):
    c = catalog_json(cat)
    assert {a["id"] for a in c["drawers"]["aligns"]} == {"center", "left", "right", "sides"}
    assert all(i["pros"] and i["cons"] for i in c["drawers"]["inserts"])
    shelf = next(o for o in c["options"] if o["id"] == "SH-B")
    assert all(f["pros"] and f["cons"] for f in shelf["fronts"])
    styles = {o["id"]: o for p in options_overview(cat)["products"] for o in p["options"]}
    assert set(styles["PT-A"]["drawer_align"]) == {"center", "left", "right", "sides"}
    assert styles["SH-B"]["fronts_compared"]["doors"]["cons"]
    assert all("pros" in f for f in styles["SH-A"]["fittings"]["wall"])


def test_part_pane_offers_size_position_and_dividers_on_a_drawer(cat):
    spec = {"option": "PT-A", "tier": "select", "drawers": 1}
    info = inspect(spec, "drawer-1-front", cat)
    edits = {e["id"]: e for e in info["edits"]}
    assert edits["length"]["control"] == "drawer_width_mm" and edits["length"]["label"] == "Drawer width"
    assert edits["width"]["control"] == "drawer_height_mm"
    align = [c["value"] for c in edits["drawer_align"]["choices"]]
    assert align == ["center", "left", "right"]  # both ends needs two drawers
    assert all(c["pros"] and c["cons"] for c in edits["drawer_insert"]["choices"])
    p = preview(spec, "drawer-1-front", cat, edit="length", value=300)
    assert p["options"][0]["patch"] == {"drawer_width_mm": 300}
    two = inspect({**spec, "drawers": 2, "length_mm": 1200}, "drawer-1-front", cat)
    assert "sides" in [c["value"] for c in next(e for e in two["edits"] if e["id"] == "drawer_align")["choices"]]


# -- the chat ------------------------------------------------------------------------------------------------------


def test_chat_sentinels_keep_and_reset(cat):
    keep = SpecChanges.model_validate({"drawer_width_mm": 0, "drawer_height_mm": 0, "drawer_align": "keep",
                                       "drawer_insert": "keep", "compartments_mm": []})
    assert keep.model_dump(exclude_none=True) == {}
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="PT-A", drawers=2, length_mm=1200, drawer_align="sides", drawer_width_mm=300,
                        drawer_insert="two"), by="test")
    assert (s.spec.drawer_align, s.spec.drawer_width_mm, s.spec.drawer_insert) == ("sides", 300, "two")
    out = summary(s.current())
    assert out["layout"]["front_width_mm"] == 300 and out["layout"]["drawer_align"] == "sides"
    s.apply(SpecChanges(drawer_width_mm=-1, drawer_align="center", drawer_insert="none"), by="test")
    assert (s.spec.drawer_align, s.spec.drawer_width_mm, s.spec.drawer_insert) == (None, None, None)


def test_switching_to_a_desk_keeps_the_drawer_layout(cat):
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="PT-A", drawers=1, drawer_align="left", drawer_insert="grid"), by="test")
    s.apply(SpecChanges(option="DK-A"), by="test")
    assert (s.spec.drawer_align, s.spec.drawer_insert) == ("left", "grid")
    s.apply(SpecChanges(option="SH-A"), by="test")
    assert s.spec.drawer_align is None  # a shelf has no drawers under a top


def test_show_in_3d_can_open_the_fronts(cat):
    from furniture_configurator.assistant.tools import run_tool

    events: list[dict] = []
    s = DesignSession(cat=cat, on_event=events.append)
    run_tool(s, "show_in_3d", {"view": "3d", "exploded": False, "opened": True, "highlight": [], "step": 0})
    assert events[-1]["opened"] is True
    run_tool(s, "show_in_3d", {"view": "3d", "exploded": True, "opened": True, "highlight": [], "step": 0})
    assert events[-1]["opened"] is False  # exploded and open do not mix


# -- motion in 3D: stays and lid supports follow their front ------------------------------------------------------


def _links(r):
    mover = {pid: m for m in r.assembly.movers for pid in m.parts}  # the front each link moves with
    return [(lk, mover[lk["part"]]) for j in r.assembly.joints for lk in j.params.get("links", [])]


def test_folding_stays_straighten_when_the_flap_is_open_and_fold_when_it_is_shut(cat):
    import math

    from furniture_configurator.generators.fronts import swing

    r = build(DesignSpec(option="SH-B", tier="select", fronts=["flap_up", "open", "flap_down"], shelves=4,
                         length_mm=500, height_mm=1500, compartments_mm=[350, 0, 0]), cat)
    assert r.ok, r.errors
    links = _links(r)
    assert {lk["kind"] for lk, _ in links} == {"fold", "strut"}
    for lk, m in links:
        assert lk["part"] in m.parts
        shut = math.dist(lk["moving"], lk["fixed"])
        opened = math.dist(swing(tuple(lk["moving"]), m.origin, m.axis[0], m.angle_deg), lk["fixed"])
        if lk["kind"] == "fold":  # two arms of the stay's length: bent when shut, straight when open
            assert shut < lk["length_mm"] and opened == pytest.approx(lk["length_mm"], abs=0.5)
        else:  # a spring stay slides out to about twice its shut length
            assert opened > 1.5 * shut


def test_lid_supports_hold_the_open_lid_straight(cat):
    import math

    from furniture_configurator.generators.fronts import swing

    r = build(DesignSpec(option="BN-D", tier="select"), cat)
    assert r.ok, r.errors
    links = _links(r)
    assert len(links) == 2 and all(lk["part"] == "top" and lk["knee"] == "down" for lk, _ in links)
    for lk, m in links:
        opened = swing(tuple(lk["moving"]), m.origin, m.axis[0], m.angle_deg)
        assert math.dist(opened, lk["fixed"]) == pytest.approx(lk["length_mm"], abs=0.5)
        assert opened[2] > lk["moving"][2]  # the lid's end of the support rises with the lid


def test_the_chat_sets_drawers_and_compartments_with_its_own_tool(cat):
    # set_layout is not strict, so update_design's compiled grammar stays the size the API accepts
    from furniture_configurator.assistant.tools import STRICT_TOOLS, run_tool, schema_errors, tool_definitions

    tools = {t["name"]: t for t in tool_definitions(cat)}
    assert "set_layout" not in STRICT_TOOLS and not tools["set_layout"].get("strict")
    layout = {"drawer_width_mm", "drawer_height_mm", "drawer_align", "drawer_insert", "compartments_mm"}
    assert not layout & set(tools["update_design"]["input_schema"]["properties"])
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="DK-A", drawers=2, length_mm=1600), by="test")
    args = {"drawer_width_mm": 0, "drawer_height_mm": 160, "drawer_align": "sides", "drawer_insert": "grid",
            "compartments_mm": [], "note": "Deep drawers at the ends"}
    assert schema_errors(tools["set_layout"]["input_schema"], args) == []
    out = run_tool(s, "set_layout", args)
    assert out["design"]["buildable"], out
    assert (s.spec.drawer_align, s.spec.drawer_height_mm, s.spec.drawer_insert) == ("sides", 160, "grid")
    assert s.spec.drawer_width_mm is None  # 0 kept it: at both ends the width leaves the middle free
