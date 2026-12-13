"""Drawers on every side of a table's or desk's frame: at the back, at the ends, front and back meeting in the
middle (a cross rail or shared bearers), the tip check with the opposite drawers shut, the build guide, the
one-tap runner swap, the part pane and the chat assistant's set_drawers tool.

Every Claude API call is answered by a local mock: nothing leaves the machine.
"""
from __future__ import annotations

from typing import Any

import pytest

from furniture_configurator.assistant.tools import (
    DesignSession,
    ToolError,
    run_tool,
    schema_errors,
    tool_definitions,
)
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.fixes import suggest
from furniture_configurator.part_edits import inspect
from furniture_configurator.spec import DesignSpec, drawer_banks, drawer_count


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def table(**kw: Any) -> DesignSpec:
    base: dict[str, Any] = {"option": "PT-A", "tier": "select", "length_mm": 1200, "width_mm": 800}
    return DesignSpec(**(base | kw))


def slides(r: Any) -> dict[str, tuple[float, float]]:
    """Each drawer's mover id and the way it slides out (x, y)."""
    return {m.id: (round(m.axis[0]), round(m.axis[1])) for m in r.assembly.movers if m.kind == "slide"}


def drawers_by_side(r: Any) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for d in r.assembly.analysis["drawers"]:
        out.setdefault(d["side"], []).append(d)
    return out


def check(r: Any, title: str) -> Any:
    return next(c for c in r.checks if c.title == title)


# -- the spec ---------------------------------------------------------------------------------------


def test_banks_list_the_front_first_then_the_other_sides(cat: Catalog) -> None:
    spec = table(drawers=2, drawer_banks=[{"side": "right", "count": 1}, {"side": "back", "count": 1}])
    sides = [b.side for b in drawer_banks(spec)]
    assert sides == ["front", "back", "right"]
    assert drawer_count(spec) == 4


def test_a_side_given_twice_or_too_many_drawers_is_refused(cat: Catalog) -> None:
    r = build(table(drawers=1, drawer_banks=[{"side": "back", "count": 1}, {"side": "back", "count": 2}]), cat)
    assert not r.ok and any("back" in e for e in r.errors)
    r = build(table(drawers=1, drawer_banks=[{"side": "back", "count": 5}]), cat)  # the style takes 3 a side
    assert not r.ok and any("back" in e for e in r.errors)


# -- building -----------------------------------------------------------------------------------------


def test_front_and_back_drawers_that_mirror_share_their_bearers(cat: Catalog) -> None:
    r = build(table(width_mm=700, drawers=2, drawer_align="sides",
                    drawer_banks=[{"side": "back", "count": 2, "align": "sides"}]), cat)
    assert r.ok, r.errors
    ways = sorted(slides(r).values())
    assert ways == [(0, -1), (0, -1), (0, 1), (0, 1)]  # two slide out at the front, two at the back
    layout = r.assembly.analysis["layout"]
    assert layout["shared_bearers"] == ["back"] and layout["rails"] == []
    by = drawers_by_side(r)
    # each reaches in about half way: together they fill the frame's depth
    assert by["front"][0]["reach_mm"] <= 700 / 2
    assert not any(p.id.startswith("rail-") for p in r.assembly.parts)


def test_front_and_back_drawers_that_do_not_mirror_meet_at_a_middle_rail(cat: Catalog) -> None:
    r = build(table(drawers=2, drawer_align="sides", drawer_banks=[{"side": "back", "count": 1}]), cat)
    assert r.ok, r.errors
    assert r.assembly.analysis["layout"]["rails"] == ["rail-mid"]
    rail = r.assembly.part("rail-mid")
    assert rail.role == "bearers" and rail.length_mm > 1000  # across the frame, between the end aprons
    sides = r.assembly.analysis["layout"]["sides"]
    assert sides["front"]["count"] == 2 and sides["back"]["count"] == 1
    lo, hi = sides["back"]["depth_range_mm"]
    assert lo <= sides["back"]["depth_mm"] <= hi


def test_end_drawers_slide_out_sideways_behind_their_own_rails(cat: Catalog) -> None:
    r = build(table(drawers=1, drawer_banks=[{"side": "left", "count": 1}, {"side": "right", "count": 1}]), cat)
    assert r.ok, r.errors
    assert sorted(slides(r).values()) == [(-1, 0), (0, -1), (1, 0)]
    assert sorted(r.assembly.analysis["layout"]["rails"]) == ["rail-l", "rail-r"]
    # a bar or knob on an end drawer: the handle runs along the end, and the runner rails along x
    ends = [j for j in r.assembly.joints if j.kind == "drawer_runner" and j.params.get("along") == "x"]
    assert len(ends) == 2


def test_back_drawers_alone_build_and_get_their_own_travel_stop(cat: Catalog) -> None:
    r = build(table(width_mm=600, length_mm=1000, drawer_banks=[{"side": "back", "count": 1}]), cat)
    assert r.ok, r.errors
    assert list(slides(r).values()) == [(0, 1)]


def test_shallow_tops_with_steel_runners_say_how_to_make_it_fit(cat: Catalog) -> None:
    spec = table(length_mm=1000, width_mm=600, drawers=2, drawer_align="sides",
                 drawer_banks=[{"side": "back", "count": 2, "align": "sides"}])
    r = build(spec, cat)
    assert not r.ok
    msg = r.errors[0]
    assert "meet inside the frame" in msg and "wooden strip runners" in msg and "deeper top" in msg
    wood = build(spec.model_copy(update={"hardware": {"drawer_runner": "CN-25"}}), cat)
    assert wood.ok, wood.errors
    # the one-tap fixes offer the swap of runners
    fixes = suggest(spec, cat)
    swap = [f for f in fixes if "hardware" in f["patch"]]
    assert swap and swap[0]["patch"]["hardware"] == {"drawer_runner": "CN-25"}
    assert swap[0]["label"].startswith("Wooden runners instead of")


def test_the_tip_check_opens_one_side_with_the_other_shut(cat: Catalog) -> None:
    r = build(table(drawers=2, drawer_align="sides", drawer_banks=[{"side": "back", "count": 1}]), cat)
    c = check(r, "Tip-over with a drawer open")
    assert c.status == "pass"
    assert "shut" in c.summary


def test_the_inside_sizes_name_each_side_when_they_differ(cat: Catalog) -> None:
    r = build(table(drawers=1, drawer_banks=[{"side": "left", "count": 1}, {"side": "right", "count": 1}]), cat)
    inside = next(m for m in r.assembly.measurements if m.id == "drawer_inside")
    assert "at the front" in inside.note and "at the left end and at the right end" in inside.note


def test_the_guide_fits_the_cross_rail_and_each_side_s_bearers(cat: Catalog) -> None:
    r = build(table(drawers=2, drawer_align="sides", drawer_banks=[{"side": "back", "count": 1}]), cat)
    step = next(s for s in r.steps if s.id == "bearers")
    text = " ".join([step.summary, *step.items])
    assert "cross rail" in text and "RM" in text
    assert "each apron with drawer openings" in step.summary
    assert "at the front" in text and "at the back" in text
    assert "rail-mid" in step.focus


def test_the_json_carries_the_sides_for_the_designer(cat: Catalog) -> None:
    r = build(table(drawers=2, drawer_align="sides", drawer_banks=[{"side": "back", "count": 1}]), cat)
    out = to_json(r, cat)
    assert set(out["layout"]["sides"]) == {"front", "back"}
    assert out["spec"]["drawer_banks"] == [
        {"side": "back", "count": 1, "width_mm": None, "align": None, "depth_mm": None}]


# -- the part pane ------------------------------------------------------------------------------------


def test_a_back_drawer_offers_its_own_side_s_count_and_position(cat: Catalog) -> None:
    spec = table(width_mm=700, drawers=2, drawer_align="sides",
                 drawer_banks=[{"side": "back", "count": 2, "align": "sides"}])
    r = build(spec, cat)
    back = next(m for m in r.assembly.movers if m.kind == "slide" and m.axis[1] > 0)
    out = inspect(spec, back.parts[0], cat)
    edits = {e["id"]: e for e in out["edits"]}
    assert "drawers" not in edits  # the front's count is not this drawer's
    assert edits["drawer_count"]["label"] == "Drawers, back" and edits["drawer_count"]["value"] == 2
    none = next(c for c in edits["drawer_count"]["choices"] if c["value"] == 0)
    assert none["patch"] == {"drawer_banks": []} and none["ok"]
    align = edits["drawer_align"]
    assert align["label"].endswith(", back") and align["control"] == "drawer_banks"
    ends = next(c for c in align["choices"] if c["value"] == "sides")
    assert ends["patch"]["drawer_banks"][0]["align"] == "sides"


def test_an_end_drawer_names_its_positions_towards_the_front_and_back(cat: Catalog) -> None:
    spec = table(drawers=1, drawer_banks=[{"side": "left", "count": 1}, {"side": "right", "count": 1}])
    r = build(spec, cat)
    left = next(m for m in r.assembly.movers if m.kind == "slide" and m.axis[0] < 0)
    edits = {e["id"]: e for e in inspect(spec, left.parts[0], cat)["edits"]}
    labels = [c["label"] for c in edits["drawer_align"]["choices"]]
    assert "Towards the front" in labels and "Towards the back" in labels


# -- the chat assistant -----------------------------------------------------------------------------------


def drawers_args(*sides: dict[str, Any], **kw: Any) -> dict[str, Any]:
    rows = [{"side": "front", "count": 0, "width_mm": 0, "align": "keep", "depth_mm": 0} | s for s in sides]
    return {"sides": rows, "height_mm": 0, "insert": "keep", "note": ""} | kw


def test_set_drawers_is_a_plain_tool_with_every_field_required(cat: Catalog) -> None:
    tool = next(t for t in tool_definitions(cat) if t["name"] == "set_drawers")
    assert "strict" not in tool
    schema = tool["input_schema"]
    assert schema_errors(schema, drawers_args({"side": "back", "count": 2})) == []
    assert schema_errors(schema, {"sides": []})  # missing fields


def test_set_drawers_puts_drawers_at_the_back_and_takes_them_away(cat: Catalog) -> None:
    s = DesignSession(cat=cat, spec=table(drawers=2, drawer_align="sides"))
    out = run_tool(s, "set_drawers", drawers_args({"side": "back", "count": 1}))
    assert out["applied"], out.get("errors")
    assert s.current()["spec"]["drawer_banks"][0]["side"] == "back"
    assert s.current()["spec"]["drawers"] == 2  # the front is left as it was
    run_tool(s, "set_drawers", drawers_args({"side": "back", "count": 0}))
    assert s.current()["spec"]["drawer_banks"] == []


def test_set_drawers_on_a_shallow_top_returns_the_reason(cat: Catalog) -> None:
    s = DesignSession(cat=cat, spec=table(length_mm=1000, width_mm=600, drawers=2, drawer_align="sides"))
    out = run_tool(s, "set_drawers", drawers_args({"side": "back", "count": 2, "align": "sides"}))
    assert not out["applied"]
    assert "wooden strip runners" in out["errors"][0]


def test_set_drawers_resets_the_front_width_and_depth_with_minus_one(cat: Catalog) -> None:
    s = DesignSession(cat=cat, spec=table(drawers=1, drawer_width_mm=300, drawer_depth_mm=400))
    run_tool(s, "set_drawers", drawers_args({"side": "front", "count": 1, "width_mm": -1, "depth_mm": -1}))
    spec = s.current()["spec"]
    assert spec["drawer_width_mm"] is None and spec["drawer_depth_mm"] is None


def test_set_drawers_on_a_style_without_table_drawers_says_where_they_are(cat: Catalog) -> None:
    s = DesignSession(cat=cat, spec=DesignSpec(option="PT-B"))
    with pytest.raises(ToolError, match="no drawers under a top"):
        run_tool(s, "set_drawers", drawers_args({"side": "back", "count": 1}))


# -- the guided path -------------------------------------------------------------------------------------


def test_the_layout_step_asks_which_sides_once_there_are_drawers(cat: Catalog) -> None:
    from furniture_configurator.steps import step

    out = step(DesignSpec(option="DK-A", drawers=1), cat, "layout")  # its own size, ball-bearing runners
    sides = next(s for s in out["sets"] if s["key"] == "drawer_sides")
    labels = [c["label"] for c in sides["choices"]]
    assert labels[:2] == ["Front only", "Front and back"]
    assert sides["choices"][0]["current"]
    back = sides["choices"][1]
    # half the desk's depth is too short for bought runners: the card offers the drawers on wooden runners
    assert back["detail"] == "on wooden runners"
    assert back["spec"]["hardware"]["drawer_runner"] == "CN-25"
    assert back["spec"]["drawer_banks"][0]["side"] == "back"
    none = step(table(drawers=0), cat, "layout")
    assert not any(s["key"] == "drawer_sides" for s in none["sets"])
