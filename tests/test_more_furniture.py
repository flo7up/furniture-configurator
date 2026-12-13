"""Tables at a chosen height, stools, adult benches, cabinets in columns and beds."""
from __future__ import annotations

import pytest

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
from furniture_configurator.part_edits import inspect, preview
from furniture_configurator.spec import DesignSpec, pack_columns, per_column

NEW = ("TB-A", "SL-A", "CB-A", "CB-B", "CB-C", "CB-D", "BD-A")


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def check(r, title):
    return next(c for c in r.checks if c.title == title)


# -- every new style and every preset of it builds ---------------------------------------------------------


@pytest.mark.parametrize("option", NEW)
def test_new_styles_build_from_their_defaults_with_a_manual(cat, option):
    r = build(DesignSpec(option=option), cat)
    assert r.ok, r.errors
    assert r.purchase is not None and r.purchase.totals["total"] > 0 and not r.purchase.unpriced
    assert r.steps and len(r.steps) >= 6
    assert any(t.ok for t in r.tiers)


@pytest.mark.parametrize("option", NEW)
def test_every_preset_of_the_new_styles_builds(cat, option):
    t = cat.options[option].design
    for preset in t.presets:
        values = {k: v for k, v in preset.items() if k != "label"}
        r = build(DesignSpec(option=option, **values), cat)
        ok = r.ok or any(x.ok for x in r.tiers)  # a round coffee table needs a heavier wood than the default
        assert ok, (option, preset["label"], r.errors)


# -- tables, stools, benches -------------------------------------------------------------------------------


def test_a_table_takes_its_height_and_a_low_one_is_not_sat_at(cat):
    dining = build(DesignSpec(option="TB-A", length_mm=1200, width_mm=800, height_mm=750), cat)
    assert dining.ok and dining.assembly.height_mm == 750 and dining.assembly.seat_height_mm > 0
    assert any(c.title.startswith("Knee room") for c in dining.checks)
    coffee = build(DesignSpec(option="TB-A", length_mm=1100, width_mm=600, height_mm=450), cat)
    assert coffee.ok and coffee.assembly.height_mm == 450 and coffee.assembly.seat_height_mm == 0
    assert not any(c.title.startswith("Knee room") for c in coffee.checks)
    lean = check(coffee, "Tip-over when leaning")
    assert lean.status == "pass" and "hand presses" in lean.summary


def test_benches_and_stools_come_in_an_adult_size(cat):
    for option in ("BN-A", "BN-B", "SL-A"):
        r = build(DesignSpec(option=option, size_mark=7), cat)
        assert r.ok, (option, r.errors)
        assert r.assembly.height_mm == 460
    assert build(DesignSpec(option="SL-A", top_shape="round", length_mm=340, width_mm=340), cat).ok


# -- cabinets in columns -----------------------------------------------------------------------------------


def test_columns_put_dividers_between_full_width_shelves(cat):
    r = build(DesignSpec(option="CB-A"), cat)
    a = r.assembly
    assert r.ok and a.analysis["columns"] == 3
    ids = {p.id for p in a.parts}
    assert {"divider-1", "divider-2", "foot-1", "foot-2"} <= ids
    top = a.part("shelf-1")
    assert top.length_mm == pytest.approx(a.length_mm - 2 * a.part("side-1").thickness_mm)
    # a door in each column, a loose shelf behind each
    assert len([p for p in a.parts if p.id.startswith("door-")]) == 3
    assert len([p for p in a.parts if p.id.startswith("inner-")]) == 3


def test_a_wide_shelf_that_sags_is_told_to_add_a_column_and_then_passes(cat):
    wide = build(DesignSpec(option="SH-A", length_mm=1400), cat)
    sag = check(wide, "Shelf sag")
    assert not wide.ok and sag.status == "fail" and "Add a column" in sag.fix
    assert build(DesignSpec(option="SH-A", length_mm=1400, columns=2), cat).ok


def test_fronts_and_contents_are_stored_per_column_only_when_columns_differ():
    assert per_column(["doors", "drawer"], 2, 3, "open") == [["doors", "drawer"]] * 3
    assert per_column(["doors", "open", "drawer", "drawer"], 2, 2, "open") == [["doors", "open"], ["drawer", "drawer"]]
    assert per_column(["drawer"], 3, 1, "open") == [["open", "open", "drawer"]]
    assert pack_columns([["a"], ["a"]]) == ["a"] and pack_columns([["a"], ["b"]]) == ["a", "b"]


def test_a_wardrobe_has_a_clothes_rail_with_its_tube_and_sockets_priced(cat):
    r = build(DesignSpec(option="CB-D"), cat)
    assert r.ok, r.errors
    rails = [j for j in r.assembly.joints if j.kind == "clothes_rail"]
    assert len(rails) == 2 and all(j.connection == "CN-44" for j in rails)
    assert check(r, "Clothes rail").status == "pass"
    names = " ".join(ln.name for ln in r.purchase.lines)
    assert "Schrankrohr" in names
    assert any(s.id == "clothes_rail" or "rail" in s.title.lower() for s in r.steps)


def test_a_low_shallow_wardrobe_warns_about_hanging_space(cat):
    r = build(DesignSpec(option="CB-D", height_mm=1200, width_mm=450, compartments_mm=[300, 0]), cat)
    rail = check(r, "Clothes rail")
    assert rail.status == "warn" and "hang" in rail.summary


def test_loose_shelves_and_rails_go_only_behind_doors(cat):
    r = build(DesignSpec(option="CB-D", fronts=["open", "doors"], inside=["2", "rail"]), cat)
    assert r.spec.inside == ["none", "rail"]  # the loose shelves went with the doors, not an error
    bad = build(DesignSpec(option="SH-A", inside=["rail"]), cat)
    assert not bad.ok and bad.errors


def test_clicking_a_door_in_a_column_edits_that_column_only(cat):
    spec = DesignSpec(option="CB-A")
    info = inspect(spec, "door-2", cat)
    front = next(e for e in info["edits"] if e["id"] == "front")
    assert front["label"] == "Compartment 1 in column 2"
    pv = preview(spec, "door-2", cat, edit="front", value="drawer")
    only, everywhere = pv["options"]
    assert only["patch"]["fronts"] == ["doors", "drawer", "doors"]
    assert everywhere["patch"]["fronts"] == ["drawer"]


# -- beds --------------------------------------------------------------------------------------------------


def test_a_bed_fits_its_mattress_and_comes_apart(cat):
    r = build(DesignSpec(option="BD-A", length_mm=2000, width_mm=900), cat)
    a = r.assembly
    assert r.ok, r.errors
    bed = a.analysis["bed"]
    assert bed["inside_mm"] == [2010, 910] and bed["beam"] is None
    assert a.length_mm > 2010 and a.width_mm > 910 and a.height_mm == 800
    assert len([j for j in a.joints if j.kind == "rail_end" and j.connection == "CN-05"]) == 4
    assert bed["slat_gap_mm"] <= bed["slat_gap_max_mm"]
    assert check(r, "Bed slats and rails").status == "pass"
    assert to_json(r, cat)["layout"]["mattress"]["size"][:2] == [2000, 900]
    assert [s.id for s in r.steps].count("slats") == 1


def test_a_wide_bed_gets_a_centre_beam_on_feet_and_no_headboard_is_low(cat):
    r = build(DesignSpec(option="BD-A", width_mm=1600, headboard=False), cat)
    a = r.assembly
    assert r.ok, r.errors
    assert a.analysis["bed"]["beam"]["feet"] == 2 and a.analysis["bed"]["beam"]["span_mm"] <= 800
    assert {"beam", "beam-foot-1", "beam-foot-2"} <= {p.id for p in a.parts}
    assert a.height_mm == r.spec.height_mm  # both ends as low as the rails
    assert any(s.id == "beam" for s in r.steps)


# -- the chat tools ----------------------------------------------------------------------------------------


def test_set_storage_lays_out_columns_fronts_and_contents(cat):
    tool = next(t for t in tool_definitions(cat) if t["name"] == "set_storage")
    assert "set_storage" not in STRICT_TOOLS and "strict" not in tool
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="CB-D"), by="test")
    out = run_tool(s, "set_storage", {"columns": 0, "fronts": [], "note": "",
                                      "inside": [["none", "rail"], ["none", "3"]]})
    assert out["applied"], out
    assert s.spec.inside == ["none", "rail", "none", "3"] and s.spec.fronts == ["doors", "doors"]
    out = run_tool(s, "set_storage", {"columns": 3, "fronts": [], "inside": [], "note": ""})
    assert out["applied"] and s.spec.columns == 3 and s.spec.inside == ["none", "rail"]
    with pytest.raises(ToolError, match="each column has 2 compartments"):
        run_tool(s, "set_storage", {"columns": 0, "fronts": [["doors"]], "inside": [], "note": ""})
    s.apply(SpecChanges(option="PT-A"), by="test")
    with pytest.raises(ToolError, match="no columns or fronts"):
        run_tool(s, "set_storage", {"columns": 2, "fronts": [], "inside": [], "note": ""})


def test_set_bed_and_switching_to_another_piece_starts_from_its_own_sizes(cat):
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="DK-A", length_mm=1600), by="test")
    out = s.apply(SpecChanges(option="BD-A"), by="test")
    assert out["applied"] and s.spec.length_mm == 2000 and s.spec.width_mm == 900
    assert run_tool(s, "set_bed", {"headboard": False})["applied"] and s.spec.headboard is False
    s.apply(SpecChanges(option="CB-A"), by="test")
    out = s.apply(SpecChanges(option="CB-D"), by="test")
    assert out["applied"] and s.spec.height_mm == 1900 and s.spec.columns == 2
    with pytest.raises(ToolError, match="not a bed"):
        run_tool(s, "set_bed", {"headboard": True})


def test_list_options_names_the_new_products_and_what_goes_behind_doors(cat):
    o = options_overview(cat)
    assert [p["id"] for p in o["products"]] == ["play-table", "desk", "table", "bench", "stool", "shelf", "cabinet", "bed",
                                              "wall-shelf"]
    wardrobe = next(x for p in o["products"] for x in p["options"] if x["id"] == "CB-D")
    assert "rail" in wardrobe["behind_doors"] and wardrobe["controls"]["columns"] == [1, 3]


def test_a_long_conversation_drops_its_oldest_turns_in_steps(cat):
    from furniture_configurator.assistant.agent import (
        MAX_TURNS_KEPT,
        TURNS_AFTER_TRIM,
        Assistant,
        Conversation,
    )

    conv = Conversation(id="c", session=DesignSession(cat=cat), known_spec={"option": "PT-A"})
    for i in range(MAX_TURNS_KEPT):
        conv.messages += [
            {"role": "user", "content": [{"type": "text", "text": f"turn {i}"}]},
            {"role": "assistant", "content": [{"type": "tool_use", "id": f"t{i}", "name": "list_options", "input": {}}]},
            {"role": "user", "content": [{"type": "tool_result", "tool_use_id": f"t{i}", "content": "{}"}]},
            {"role": "assistant", "content": [{"type": "text", "text": "ok"}]},
        ]
    Assistant._trim(conv)
    assert len(conv.messages) == 4 * MAX_TURNS_KEPT and conv.known_spec  # at the limit: untouched
    conv.messages += [{"role": "user", "content": [{"type": "text", "text": "one more"}]},
                      {"role": "assistant", "content": [{"type": "text", "text": "ok"}]}]
    Assistant._trim(conv)
    starts = [m for m in conv.messages if m["role"] == "user" and m["content"][0]["type"] == "text"]
    assert len(starts) == TURNS_AFTER_TRIM and conv.messages[0] is starts[0]
    assert conv.messages[-2]["content"][0]["text"] == "one more"
    assert conv.known_spec is None  # the design is sent along again


# -- finishes, build time, tools ---------------------------------------------------------------------------


def test_a_painted_piece_buys_paint_and_gets_a_painting_step(cat):
    oiled = build(DesignSpec(option="CB-C"), cat)
    painted = build(DesignSpec(option="CB-C", finish="paint-sage"), cat)
    assert oiled.ok and painted.ok
    line = next(ln for ln in painted.purchase.lines if ln.kind == "finish")
    assert "Buntlack" in line.name and "colour centre" in line.note
    assert next(ln for ln in oiled.purchase.lines if ln.kind == "finish").name != line.name
    step = next(s for s in painted.steps if s.id == "oil")
    assert step.title == "Prime and paint all parts" and any("primer" in i for i in step.items)
    assert check(painted, "Finish").status == "pass"
    j = to_json(painted, cat)
    assert j["finish"] == {"id": "paint-sage", "label": "Painted, sage green", "colour": "#A8B8A0"}
    assert to_json(oiled, cat)["finish"]["colour"] is None
    assert not build(DesignSpec(option="CB-C", finish="gold-leaf"), cat).ok


def test_the_result_says_how_long_the_build_takes_and_which_tools_it_needs(cat):
    small = to_json(build(DesignSpec(option="SL-A"), cat), cat)["effort"]
    big = to_json(build(DesignSpec(option="CB-D"), cat), cat)["effort"]
    assert 0.5 <= small["work_h"] < big["work_h"] < 40
    assert small["drying_h"] == 16  # two coats of oil
    assert "Drill/driver" in big["tools"] and len(big["tools"]) == len({t.lower() for t in big["tools"]})
    painted = to_json(build(DesignSpec(option="SL-A", finish="paint-white"), cat), cat)["effort"]
    assert painted["work_h"] >= small["work_h"] and painted["drying_h"] == 18  # primer and two coats


def test_set_finish_changes_the_finish_and_keeps_it_across_styles(cat):
    s = DesignSession(cat=cat)
    out = run_tool(s, "set_finish", {"finish": "paint-blue"})
    assert out["applied"] and out["design"]["finish"] == "Painted, dusty blue"
    s.apply(SpecChanges(option="BD-A"), by="test")
    assert s.spec.finish == "paint-blue"
    with pytest.raises(ToolError):
        run_tool(s, "set_finish", {"finish": "pink"})
    assert options_overview(cat)["finishes"][0]["id"] == "oil"
