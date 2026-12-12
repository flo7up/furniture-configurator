"""A play tray on the Frame play table (PT-A): a rim of strips, compartments at the ends, a lid in two halves.

Nothing here calls the Claude API.
"""
from __future__ import annotations

from itertools import pairwise

import pytest

from furniture_configurator.api import catalog_json
from furniture_configurator.assistant.tools import (
    STRICT_TOOLS,
    DesignSession,
    SpecChanges,
    ToolError,
    options_overview,
    run_tool,
    tool_definitions,
)
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.instructions import to_markdown
from furniture_configurator.part_edits import inspect
from furniture_configurator.spec import DesignSpec, with_defaults


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def pt(cat, **kw):
    return build(DesignSpec(option="PT-A", **kw), cat)


def parts(r, role: str) -> dict:
    return {p.id: p for p in r.assembly.parts if p.role == role}


def joint(r, jid: str):
    return next(j for j in r.assembly.joints if j.id == jid)


def measure(r, mid: str):
    return next((m for m in r.assembly.measurements if m.id == mid), None)


def check(r, title: str):
    return next(c for c in r.checks if c.title == title)


# -- the rim and its fixing ---------------------------------------------------------------------------------------


def test_a_plain_top_builds_as_before(cat):
    r = pt(cat)
    assert r.ok, r.errors
    assert not parts(r, "rim") and "tray" not in r.assembly.analysis
    assert r.assembly.height_mm == measure(r, "table_height").value_mm
    # compartments and a rim height mean nothing without a tray
    s = with_defaults(DesignSpec(option="PT-A", tray="none", tray_compartments=4, rim_height_mm=55), cat)
    assert (s.tray_compartments, s.rim_height_mm) == (0, None)


def test_the_rim_stands_round_the_top_and_the_corners_only_butt(cat):
    r = pt(cat, tray="rim")
    assert r.ok, r.errors
    top = r.assembly.part("top")
    rim = parts(r, "rim")
    assert [rim[k].label for k in ("rim-1", "rim-2", "rim-3", "rim-4")] == ["R1", "R2", "R3", "R4"]
    rh, rt = 40, 20
    surface = top.center[2] + top.thickness_mm / 2
    for p in rim.values():
        assert (p.width_mm, p.thickness_mm) == (rh, rt)
        assert p.center[2] == pytest.approx(surface + rh / 2)
    # the end strips run the full depth, across the grain; front and back fit between them, along the grain
    assert rim["rim-2"].length_mm == top.width_mm and rim["rim-2"].grain == "y"
    assert rim["rim-1"].length_mm == top.length_mm - 2 * rt and rim["rim-1"].grain == "x"
    assert r.assembly.height_mm == round(surface + rh)
    assert measure(r, "rim_height").value_mm == rh
    assert measure(r, "table_height").label == "Table height"  # no lid, no drop
    info = r.assembly.analysis["tray"]
    assert info["kind"] == "rim" and info["drop_mm"] == 0 and info["rows"] == {}


def test_strips_across_the_grain_are_fixed_only_in_the_middle(cat):
    r = pt(cat, tray="rim")
    along, across = joint(r, "rim-1-screws"), joint(r, "rim-2-screws")
    cp = cat.connections[along.connection].params
    assert along.connection == "CN-43" and along.parts == ["rim-1", "top"]
    # along the grain: glued its whole length, every screw fixed, no washers
    spots = along.params["screws_mm"]
    assert along.params["glue_mm"] == round(parts(r, "rim")["rim-1"].length_mm)
    assert along.params["fixed"] == list(range(len(spots))) and along.params["wide_hole_mm"] is None
    assert not [h for h in along.hardware if h.component == "fender-washer-4"]
    assert max(b - a for a, b in pairwise(spots)) <= cp["max_spacing_mm"]
    # across the grain: an odd number of screws, the middle one fixed and glued, the others in wide holes
    spots = across.params["screws_mm"]
    assert len(spots) % 2 == 1 and spots[len(spots) // 2] == 0
    assert across.params["fixed"] == [len(spots) // 2] and across.params["glue_mm"] == cp["glue_middle_mm"]
    assert across.params["wide_hole_mm"] == cp["slot_hole_mm"]
    qty = {h.component: h.qty for h in across.hardware}
    assert qty["wood-screw-4x45"] == len(spots) and qty["fender-washer-4"] == len(spots) - 1


def test_compartments_split_between_the_ends_left_first(cat):
    r = pt(cat, tray="rim", tray_compartments=3)
    assert r.ok, r.errors
    rim = parts(r, "rim")
    assert {k: rim[k].label for k in ("wall-l", "divider-l1", "wall-r")} == {"wall-l": "P1", "divider-l1": "P2",
                                                                             "wall-r": "P3"}
    assert "divider-r1" not in rim
    rows = r.assembly.analysis["tray"]["rows"]
    assert (rows["left"]["count"], rows["right"]["count"]) == (2, 1)
    W, rt, gap = r.assembly.part("top").width_mm, 20, 3
    # the walls run across the grain and stop short of the front and back strips, so the top can move
    assert rim["wall-l"].grain == "y" and rim["wall-l"].length_mm == W - 2 * rt - 2 * gap
    assert rim["divider-l1"].grain == "x" and rim["divider-l1"].length_mm == 150
    assert joint(r, "wall-l-screws").params["wide_hole_mm"] == 9
    left = measure(r, "compartments_left")
    assert left.value_mm == 40 and "150 x 270 mm" in left.note and "2 at this end" in left.note
    assert measure(r, "play_area").value_mm == 800 - 2 * rt - 2 * (150 + rt)


def test_too_many_compartments_say_why_and_the_designer_offers_what_fits(cat):
    r = pt(cat, length_mm=600, width_mm=450, tray="rim", tray_compartments=2)
    assert not r.ok
    assert "leave 220 mm to play" in r.errors[0] and "choose fewer compartments" in r.errors[0]
    ok = pt(cat, length_mm=600, width_mm=450, tray="rim", tray_compartments=1)
    assert ok.ok, ok.errors
    assert to_json(ok, cat)["layout"]["tray_compartments_max"] == 1
    assert to_json(pt(cat, tray="rim"), cat)["layout"]["tray_compartments_max"] == 6


# -- the lid ------------------------------------------------------------------------------------------------------


def test_with_a_lid_the_table_is_built_lower_so_both_surfaces_suit_the_child(cat):
    r = pt(cat, size_mark=3, tray="lid", tray_compartments=4)
    assert r.ok, r.errors
    info = r.assembly.analysis["tray"]
    lid = info["lid"]
    table = cat.size_marks[3].table_height_mm
    drop = round((40 + lid["thickness_mm"]) / 2)
    assert info["drop_mm"] == info["drop_wanted_mm"] == drop
    surface = measure(r, "table_height")
    assert surface.label == "Play surface height" and surface.value_mm == table - drop
    assert measure(r, "lid_height").value_mm == r.assembly.height_mm == table - drop + 40 + lid["thickness_mm"]
    assert check(r, "Play surface and lid heights").status == "pass"
    assert check(r, "Lid weight").status == "pass"
    assert check(r, "Lid sag and strength").status == "pass"
    # two halves, a block under each outer corner, each half lifts off
    halves = parts(r, "lid")
    assert set(halves) == {"lid-front", "lid-back"} and len(parts(r, "lid_blocks")) == 4
    movers = {m.id: m for m in r.assembly.movers}
    assert movers["lid-front"].params["lift_off"] and movers["lid-front"].axis == (0.0, 0.0, 1.0)
    assert set(movers["lid-back"].parts) == {"lid-back", "lid-back-block-l", "lid-back-block-r"}
    # the walls carry the lid nearer the middle
    assert lid["span_mm"] == info["play_mm"][0]


def test_knee_room_limits_how_far_the_table_goes_down(cat):
    r = pt(cat, size_mark=1, drawers=1, drawer_height_mm=80, tray="lid")
    assert r.ok, r.errors
    info = r.assembly.analysis["tray"]
    assert 0 < info["drop_mm"] < info["drop_wanted_mm"]
    assert check(r, "Knee room").status == "pass"
    heights = check(r, "Play surface and lid heights")
    assert heights.status == "warn" and "knees need the room" in heights.summary
    assert "drawers" in heights.fix


def test_a_high_rim_under_a_lid_warns_and_says_which_rim(cat):
    r = pt(cat, size_mark=3, tray="lid", rim_height_mm=55)
    assert r.ok, r.errors
    c = check(r, "Play surface and lid heights")
    assert c.status == "warn" and "40 mm rim" in c.fix


def test_a_long_lid_without_walls_sags_and_is_heavy(cat):
    r = pt(cat, size_mark=4, length_mm=1400, width_mm=800, tray="lid")
    assert not r.ok
    assert check(r, "Lid sag and strength").status == "fail"
    assert "Add compartments" in check(r, "Lid sag and strength").fix
    assert check(r, "Lid weight").status == "warn"
    # walls at the ends shorten the span; a lighter wood takes weight off
    ok = pt(cat, size_mark=4, length_mm=1400, width_mm=800, tray="lid", tray_compartments=2, tier="essential")
    assert ok.ok, ok.errors
    assert check(ok, "Lid sag and strength").status == "pass"


# -- what is not allowed -----------------------------------------------------------------------------------------


def test_a_tray_needs_a_rectangular_top_and_the_frame_style(cat):
    r = pt(cat, tray="rim", top_shape="round")
    assert not r.ok and "needs a rectangular top" in r.errors[0]
    slab = build(DesignSpec(option="PT-B", tray="rim"), cat)
    assert not slab.ok and "has no play tray" in slab.errors[0] and "Frame" in slab.errors[0]
    high = pt(cat, tray="rim", rim_height_mm=80)
    assert not high.ok and "outside" in high.errors[0]


# -- build guide, buy list, prices ---------------------------------------------------------------------------------


def test_the_build_guide_puts_the_tray_on_before_the_top_goes_on_the_frame(cat):
    r = pt(cat, size_mark=3, tray="lid", tray_compartments=2)
    ids = [s.id for s in r.steps]
    assert ids.index("tray") < ids.index("lid") < ids.index("oil") < ids.index("top")
    md = to_markdown(r.assembly, r.steps, "t")
    assert "9 mm" in md and "washer" in md and "4.5 mm" in md and "2.5 mm" in md
    assert "only butt together" in md
    tray = next(s for s in r.steps if s.id == "tray")
    assert set(tray.focus) == set(r.assembly.analysis["tray"]["strips"])


def test_the_buy_list_has_strips_screws_and_washers_and_the_tray_costs_extra(cat):
    plain = to_json(pt(cat), cat)
    rim = to_json(pt(cat, tray="rim"), cat)
    stocks = {line["stock"] for line in rim["purchase"]["lines"]}
    assert {"CP-51", "CP-52", "CP-28"} <= stocks
    assert rim["purchase"]["totals"]["total"] > plain["purchase"]["totals"]["total"]
    r = pt(cat, tray="rim")
    assert r.assembly.materials["rim"].stock == "CP-51"
    assert all(t.ok for t in r.tiers)


# -- designer panel, part pane, chat --------------------------------------------------------------------------------


def test_the_designer_panel_gets_the_kinds_with_pros_and_cons(cat):
    c = catalog_json(cat)
    opts = {o["id"]: o for o in c["options"]}
    kinds = opts["PT-A"]["tray"]["kinds"]
    assert [k["id"] for k in kinds] == ["none", "rim", "lid"]
    assert all(k["label"] and k["pros"] and k["cons"] for k in kinds)
    assert opts["PT-A"]["tray"]["rim_heights_mm"] == [40, 55]
    assert opts["PT-B"]["tray"] is None
    assert {"tray", "tray_compartments", "rim_height_mm"} <= set(opts["PT-A"]["controls"])


def test_the_part_pane_offers_the_tray_on_the_top_and_its_parts(cat):
    spec = {"option": "PT-A", "tier": "select"}
    edits = {e["id"]: e for e in inspect(spec, "top", cat)["edits"]}
    assert [c["value"] for c in edits["tray"]["choices"]] == ["none", "rim", "lid"]
    assert "tray_compartments" not in edits  # only once there is a tray
    lid = {"option": "PT-A", "tier": "select", "tray": "lid", "tray_compartments": 2}
    for part in ("rim-1", "lid-front"):
        edits = {e["id"]: e for e in inspect(lid, part, cat)["edits"]}
        assert {"tray", "tray_compartments", "rim_height_mm"} <= set(edits)
        assert edits["tray_compartments"]["value"] == 2
    # a lid half slides up off the rim, but it is not a drawer
    assert "drawer_insert" not in {e["id"] for e in inspect(lid, "lid-front", cat)["edits"]}


def test_set_play_top_sets_keeps_and_squares_off_a_round_top(cat):
    tool = next(t for t in tool_definitions(cat) if t["name"] == "set_play_top")
    assert "set_play_top" not in STRICT_TOOLS  # the strict grammar is near the API's size limit
    assert set(tool["input_schema"]["required"]) == {"tray", "compartments", "rim_height_mm", "note"}
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="PT-A"), by="test")
    out = run_tool(s, "set_play_top", {"tray": "lid", "compartments": 2, "rim_height_mm": 0, "note": ""})
    assert out["applied"], out
    assert (s.spec.tray, s.spec.tray_compartments) == ("lid", 2)
    run_tool(s, "set_play_top", {"tray": "keep", "compartments": -1, "rim_height_mm": 55, "note": ""})
    assert (s.spec.tray, s.spec.tray_compartments, s.spec.rim_height_mm) == ("lid", 2, 55)
    # a round top becomes a rectangle again, and the reply says so
    s.apply(SpecChanges(tray="none", top_shape="round"), by="test")
    out = run_tool(s, "set_play_top", {"tray": "rim", "compartments": -1, "rim_height_mm": 0, "note": ""})
    assert out["applied"] and s.spec.top_shape == "rectangle"
    assert any("straight strips" in n for n in out["notes"])


def test_set_play_top_on_a_style_without_a_tray_says_which_style(cat):
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="PT-B"), by="test")
    with pytest.raises(ToolError, match="PT-A"):
        run_tool(s, "set_play_top", {"tray": "rim", "compartments": 0, "rim_height_mm": 0, "note": ""})


def test_switching_styles_keeps_the_tray_only_where_it_fits(cat):
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="PT-A", tray="rim", tray_compartments=2), by="test")
    assert s.spec.tray == "rim"
    s.apply(SpecChanges(option="PT-B"), by="test")
    assert (s.spec.tray or "none") == "none" and not s.spec.tray_compartments
    overview = {o["id"]: o for p in options_overview(cat)["products"] for o in p["options"]}
    assert set(overview["PT-A"]["play_top"]) == {"none", "rim", "lid"}
    assert "play_top" not in overview["PT-B"]


def test_the_eval_suite_can_expect_a_play_tray():
    from furniture_configurator.evals.suite import Case, Expect, check, load_cases

    gen = {"design": {"spec": {"option": "PT-A", "tray": "rim", "tray_compartments": 0}}, "final_spec": {}}
    want = Case(id="t", brief="b", expect=Expect(tray="lid", tray_compartments=(1, 6)))
    assert {r["name"]: r["ok"] for r in check(want, gen)} == {
        "Finished without an error": True, "Play top lid": False, "Tray compartments 1-6": False}
    assert any(c.expect.tray for c in load_cases())
