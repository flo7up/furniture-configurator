"""Shaped tops, parts the designer drafts itself, openings, and the chat tools that make them.

Every Claude API call is answered by a local mock: nothing leaves the machine.
"""
from __future__ import annotations

import itertools
import math
from pathlib import Path
from typing import Any

import pytest

from furniture_configurator.assembly import Assembly
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.generators import custom
from furniture_configurator.spec import CutoutSpec, DesignSpec, round_limits

# keep values of the plain-typed drawer and compartment inputs (strict schema: every field present)
KEEP_DRAWERS = {"drawer_width_mm": 0, "drawer_height_mm": 0, "drawer_align": "keep", "drawer_insert": "keep",
                "compartments_mm": []}


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def fails(r: Any) -> list[str]:
    return [c.title for c in r.checks if c.status == "fail"]


def mid(span: tuple[float, float]) -> float:
    return (span[0] + span[1]) / 2


# -- shapes ----------------------------------------------------------------------------------------


def test_a_round_play_table_keeps_every_leg_under_the_circle(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-A", top_shape="round", length_mm=800), cat)
    assert r.ok, r.errors
    top = r.assembly.part("top")
    assert top.outline is not None and top.outline.shape == "round"
    assert r.spec.width_mm == r.spec.length_mm == 800 and top.length_mm == top.width_mm == 800
    for leg in r.assembly.parts_by_role("legs"):
        (x0, x1), (y0, y1), _ = leg.bounds()
        assert max(math.hypot(x, y) for x in (x0, x1) for y in (y0, y1)) < 400, leg.id
    # wood and oil follow the real shape; the shop still cuts the square blank
    assert top.face_mm2 == pytest.approx(math.pi * 400**2)
    square = build(DesignSpec(option="PT-A", length_mm=800, width_mm=800), cat).assembly.part("top")
    assert top.volume_m3 < 0.8 * square.volume_m3
    assert top.stock == square.stock
    # the manual shows how to draw and saw it
    shape = next(s for s in r.steps if s.id == "shape")
    assert any("trammel" in i for i in shape.items) and "Jigsaw" in shape.tools
    # the 3D view gets the outline
    top_json = next(p for p in to_json(r, cat)["parts"] if p["id"] == "top")
    assert top_json["outline"]["shape"] == "round"


@pytest.mark.parametrize("option,shape,extra", [
    ("PT-A", "oval", {"length_mm": 1000, "width_mm": 600}),
    ("PT-A", "rounded", {"corner_radius_mm": 120}),
    ("DK-A", "rounded", {}),
    ("BN-A", "round", {"length_mm": 350}),
    ("BN-B", "rounded", {"corner_radius_mm": 60}),
])
def test_shaped_tops_build_and_pass_their_checks(cat: Catalog, option: str, shape: str, extra: dict) -> None:
    r = build(DesignSpec(option=option, top_shape=shape, **extra), cat)
    assert r.ok and not fails(r), (r.errors, fails(r))
    shaped = [p for p in r.assembly.parts if p.outline is not None and p.outline.shape == shape]
    assert len(shaped) == 1 and shaped[0].role in ("top", "seat")
    if shape == "rounded":
        assert shaped[0].outline.corner_radius_mm == extra.get("corner_radius_mm", 60)
        assert any("compass or a trammel" in i for s in r.steps if s.id == "shape" for i in s.items)


def test_styles_offer_only_the_shapes_they_can_carry(cat: Catalog) -> None:
    shapes = {o: list(cat.options[o].design.shapes) for o in ("PT-A", "PT-B", "DK-A", "DK-B", "BN-A", "BN-B")}
    assert shapes["PT-A"] == ["rectangle", "rounded", "round", "oval"]
    assert shapes["DK-A"] == shapes["DK-B"] == ["rectangle", "rounded"]  # round and oval desks tip
    assert "round" not in shapes["PT-B"] and "oval" not in shapes["BN-B"]
    assert cat.options["SH-A"].design.shapes == []
    # a style without round tops says so, and only that (the depth is not forced to the diameter)
    r = build(DesignSpec(option="DK-A", top_shape="round"), cat)
    assert not r.ok and r.errors == ["The Frame style (DK-A) does not offer a round top (it offers: rectangle, rounded)"]


def test_shape_inputs_are_checked(cat: Catalog) -> None:
    lo, hi = round_limits(cat.options["PT-A"].design)
    assert (lo, hi) == (450, 800)
    r = build(DesignSpec(option="PT-A", top_shape="round", length_mm=900), cat)
    assert r.errors == ["Diameter 900 mm is outside 450-800 mm"]
    r = build(DesignSpec(option="PT-A", top_shape="rounded", width_mm=600, corner_radius_mm=301), cat)
    assert any("Corner radius 301 mm" in e for e in r.errors)
    r = build(DesignSpec(option="PT-A", top_shape="rounded", width_mm=500, corner_radius_mm=260), cat)
    assert any("more than half the depth" in e for e in r.errors)


# -- own parts -------------------------------------------------------------------------------------


def table(cat: Catalog, **kw: Any) -> Any:
    return build(DesignSpec(option="PT-A", length_mm=1000, width_mm=600, tier="select", **kw), cat, tiers=False)


def stretchers(asm: Assembly) -> list[custom.CustomPart]:
    """A left and a right stretcher between the front and back legs, 100-160 mm above the floor."""
    leg = {p.id: p.bounds() for p in asm.parts_by_role("legs")}
    out = []
    for name, a, b in (("left", "leg-1", "leg-4"), ("right", "leg-2", "leg-3")):
        x = mid(leg[a][0])
        out.append(custom.from_box(asm, {
            "id": f"stretcher-{name}", "name": f"{name.capitalize()} stretcher", "material": "timber",
            "box_mm": {"x": [x - 20, x + 20], "y": [leg[a][1][1], leg[b][1][0]], "z": [100, 160]},
        }))
    return out


def shelf_on(asm: Assembly) -> custom.CustomPart:
    """A shelf lying on the two stretchers, between the front and back legs, its grain from end to end."""
    left, right = asm.part("x-stretcher-left").bounds(), asm.part("x-stretcher-right").bounds()
    return custom.from_box(asm, {
        "id": "lower-shelf", "name": "Lower shelf", "material": "board", "carries": "storage",
        "box_mm": {"x": [left[0][0], right[0][1]], "y": list(left[1]), "z": [left[2][1], left[2][1] + 20]},
    })


@pytest.fixture(scope="module")
def shelf_table(cat: Catalog) -> Any:
    base = table(cat)
    s1 = stretchers(base.assembly)
    with_stretchers = table(cat, custom=s1)
    shelf = shelf_on(with_stretchers.assembly)
    return table(cat, custom=[*s1, shelf])


def test_stretchers_between_the_legs_get_steel_angles_out_of_sight(cat: Catalog, shelf_table: Any) -> None:
    """A stretcher goes in between two legs of the finished frame, where dowels could not be pushed home at both
    ends: it gets steel angles in the corners under its ends."""
    r = shelf_table
    assert r.ok and not fails(r), (r.errors, fails(r))
    unit = cat.custom_parts["connections"]["CN-09"]["unit"]
    for sid, legs in (("x-stretcher-left", ["leg-1", "leg-4"]), ("x-stretcher-right", ["leg-2", "leg-3"])):
        joints = [j for j in r.assembly.joints if j.kind == "custom" and j.parts[0] == sid]
        assert sorted(j.parts[1] for j in joints) == legs
        for j in joints:
            assert j.connection == "CN-09"
            assert j.params["flange_a"] == [0.0, 0.0, -1.0]  # down the leg, under the stretcher
            assert next(h.qty for h in j.hardware if h.component == unit) == len(j.params["points"])


def test_a_shelf_is_dowelled_only_into_what_it_rests_on(cat: Catalog, shelf_table: Any) -> None:
    """Lowered onto dowels in the stretchers; the legs it touches at its edges only hold it in line."""
    joints = [j for j in shelf_table.assembly.joints if j.kind == "custom" and j.parts[0] == "x-lower-shelf"]
    assert sorted(j.parts[1] for j in joints) == ["x-stretcher-left", "x-stretcher-right"]
    assert all(j.connection == "CN-02" and j.params["normal"] == [0.0, 0.0, 1.0] for j in joints)
    rule = cat.custom_parts["connections"]["CN-02"]
    for j in joints:
        pts = j.params["points"]
        assert len(pts) >= rule["min"]
        assert all(math.dist(a, b) >= rule["min_gap_mm"] for a, b in itertools.combinations(pts, 2))


def test_dowels_that_could_not_be_pushed_home_are_refused(cat: Catalog) -> None:
    base = table(cat)
    leg = {p.id: p.bounds() for p in base.assembly.parts_by_role("legs")}
    y = mid(leg["leg-1"][1])
    rail = custom.from_box(base.assembly, {
        "id": "rail", "name": "Front rail", "material": "timber", "connection": "CN-02",
        "box_mm": {"x": [leg["leg-1"][0][1], leg["leg-2"][0][0]], "y": [y - 20, y + 20], "z": [100, 160]},
    })
    assert [j.connection for j in rail.joints] == ["CN-02", "CN-02"]
    r = table(cat, custom=[rail])
    reason = r.assembly.analysis["custom_dropped"][0]["reason"]
    assert reason.startswith("it goes into the finished piece, so its dowels can only be pushed home from one side")
    assert "(leg-1) and leg, front right (leg-2)" in reason and "CN-09" in reason


def test_an_own_shelf_is_cut_from_stock_checked_priced_and_explained(cat: Catalog, shelf_table: Any) -> None:
    r = shelf_table
    shelf = r.assembly.part("x-lower-shelf")
    assert shelf.custom and shelf.role == "custom" and shelf.label.startswith("X")
    assert cat.stock_parts[shelf.stock].category == "Board"
    assert 18 <= shelf.thickness_mm <= 28  # snapped to a stocked board near the 20 mm asked for
    sag = next(c for c in r.checks if c.title == "Lower shelf: sag and strength")
    assert sag.status == "pass" and "mm allowed" in sag.summary
    assert any(ln.stock == shelf.stock and shelf.label in ln.uses for ln in r.purchase.lines)
    step = next(s for s in r.steps if s.id == "own-lower-shelf")
    assert step.title == "Fit the lower shelf" and step.focus == ["x-lower-shelf"]
    assert step.items[1][0].isupper()  # where it goes, as a sentence
    # the step shows the piece built so far, not parts that come later
    assert "x-lower-shelf" in step.show and set(step.show) >= {"top", "x-stretcher-left"}
    data = to_json(r, cat)
    assert [p["id"] for p in data["own"]["parts"]] == ["stretcher-left", "stretcher-right", "lower-shelf"]
    assert next(p for p in data["parts"] if p["id"] == "x-lower-shelf")["custom"] is True


def test_a_low_shelf_under_a_play_table_takes_the_leg_room(cat: Catalog, shelf_table: Any) -> None:
    r = shelf_table
    leg = next(c for c in r.checks if c.title == "Leg room")
    assert leg.status == "warn" and leg.rule == "FR-01"
    body = cat.size_marks[r.spec.size_mark]
    depth = round(cat.checks["knee_room"]["leg_depth_share"] * body.stature_mm[1] / 10) * 10
    assert f"Sitting at any side, shins and feet need {depth} mm free" in leg.summary
    assert "left stretcher, right stretcher and lower shelf come within" in leg.summary
    assert set(leg.focus) == {"x-stretcher-left", "x-stretcher-right", "x-lower-shelf"}
    assert r.purchase is not None and r.steps  # a warning keeps the shopping list and the build guide


def test_own_parts_above_the_knees_leave_the_leg_room_free(cat: Catalog) -> None:
    base = build(DesignSpec(option="DK-A", length_mm=1400, width_mm=700), cat, tiers=False)
    (x0, x1), (_, y1), (_, z1) = base.assembly.part("top").bounds()
    rim = custom.from_box(base.assembly, {
        "id": "rim", "name": "Back rim", "material": "timber",
        "box_mm": {"x": [x0 + 100, x1 - 100], "y": [y1 - 30, y1], "z": [z1, z1 + 40]},
    })
    r = build(DesignSpec(option="DK-A", length_mm=1400, width_mm=700, custom=[rim]), cat, tiers=False)
    assert [p.id for p in r.assembly.parts if p.custom] == ["x-rim"]
    assert r.ok and not fails(r), (r.errors, fails(r))
    leg = next(c for c in r.checks if c.title == "Leg room")
    assert leg.status == "pass" and leg.summary.startswith("Sitting at the front,")


def test_own_parts_follow_the_piece_when_it_grows(cat: Catalog, shelf_table: Any) -> None:
    was = shelf_table.assembly.part
    wider = build(shelf_table.spec.model_copy(update={"width_mm": 700}), cat, tiers=False)
    assert wider.ok and not wider.assembly.analysis.get("custom_dropped"), wider.errors
    for pid in ("x-stretcher-left", "x-stretcher-right"):
        assert wider.assembly.part(pid).length_mm == pytest.approx(was(pid).length_mm + 100, abs=1), pid
    assert wider.assembly.part("x-lower-shelf").width_mm == pytest.approx(was("x-lower-shelf").width_mm + 100, abs=1)
    # longer, the 18 mm shelf spans further between the stretchers and sags too much: the check says so and how
    long = build(shelf_table.spec.model_copy(update={"length_mm": 1100}), cat, tiers=False)
    assert long.assembly.part("x-lower-shelf").length_mm == pytest.approx(was("x-lower-shelf").length_mm + 100, abs=1)
    sag = next(c for c in long.checks if c.title == "Lower shelf: sag and strength")
    assert sag.status == "fail" and "more than the" in sag.summary and "thicker board" in sag.fix
    assert sag.focus == ["x-lower-shelf"] and not long.ok and long.steps is None


def test_an_own_part_whose_support_is_gone_is_left_out_with_the_reason(cat: Catalog, shelf_table: Any) -> None:
    keep = [c for c in shelf_table.spec.custom if c.id != "stretcher-left"]
    r = table(cat, custom=keep)
    dropped = r.assembly.analysis["custom_dropped"]
    assert [d["id"] for d in dropped] == ["lower-shelf"]
    assert "stretcher-left" in dropped[0]["reason"]
    note = next(c for c in r.checks if c.title == "Own parts left out")
    assert note.status == "warn" and note.rule == "" and "Lower shelf" in note.summary
    assert r.ok  # a warning: the rest of the piece is still built and priced


def test_floating_and_colliding_parts_are_refused(cat: Catalog) -> None:
    asm = table(cat).assembly
    floater = custom.from_box(asm, {"id": "floater", "name": "Floater", "material": "board",
                                    "box_mm": {"x": [-100, 100], "y": [-50, 50], "z": [300, 320]}})
    assert floater.joints == []  # touches nothing: the chat tool refuses it before building
    through = custom.CustomPart.model_validate({
        "id": "through", "name": "Board through a leg", "material": "board",
        "x": {"min": {"ref": "*", "face": "min", "offset": 0}, "size": 300},
        "y": {"min": {"ref": "leg-1", "face": "min", "offset": 0}, "size": 200},
        "z": {"min": {"ref": "*", "face": "min", "offset": 200}, "size": 20},
        "joints": [{"to": "leg-1", "connection": "CN-02"}],
    })
    r = table(cat, custom=[through])
    [d] = r.assembly.analysis["custom_dropped"]
    assert d == {"id": "through", "kind": "part", "name": "Board through a leg",
                 "reason": "it runs into leg, front left (leg-1)"}
    assert all(p.id != "x-through" for p in r.assembly.parts)


# -- openings --------------------------------------------------------------------------------------


def test_a_cable_outlet_goes_through_the_desk_top(cat: Catalog) -> None:
    hole = CutoutSpec(id="cable", part="top", shape="round", u=520, v=230, length_mm=80, label="Cable outlet")
    r = build(DesignSpec(option="DK-A", length_mm=1400, width_mm=700, cutouts=[hole]), cat)
    assert r.ok and not fails(r), (r.errors, fails(r))
    top = r.assembly.part("top")
    [cut] = top.outline.cutouts
    assert cut.label == "Cable outlet" and cut.radius == 40
    assert top.face_mm2 == pytest.approx(1400 * 700 - math.pi * 40**2)
    shape = next(s for s in r.steps if s.id == "shape")
    assert any("80 mm hole saw" in i for i in shape.items)
    heads = next(c for c in r.checks if c.title == "Openings and heads")
    assert heads.status == "pass"  # 80 mm: smaller than a child's head


def test_openings_keep_wood_to_the_edge_and_warn_about_heads(cat: Catalog) -> None:
    edge = CutoutSpec(id="edge", part="top", shape="round", u=370, v=0, length_mm=60)
    r = build(DesignSpec(option="PT-A", length_mm=800, width_mm=600, cutouts=[edge]), cat)
    [d] = r.assembly.analysis["custom_dropped"]
    assert d["id"] == "edge" and "40 mm to the edge" in d["reason"]
    tub = CutoutSpec(id="tub", part="top", shape="round", u=0, v=0, length_mm=180, label="Toy tub")
    r = build(DesignSpec(option="PT-A", length_mm=800, width_mm=600, cutouts=[tub]), cat)
    heads = next(c for c in r.checks if c.title == "Openings and heads")
    assert heads.status == "warn" and heads.rule == "SF-17" and "top" in heads.focus


def test_a_round_hole_beside_a_leg_is_measured_as_a_circle(cat: Catalog) -> None:
    """A hole whose square around it overlaps a leg, while the circle itself stays clear, fits."""
    base = build(DesignSpec(option="PT-A", length_mm=800, width_mm=600), cat, tiers=False).assembly
    (lx0, _), (ly0, _), _ = base.part("leg-3").bounds()  # back right
    d = 100
    # centre placed diagonally off the leg's inner corner, so the bounding square reaches over the corner
    off = d / 2 * 0.85
    u, v = lx0 - off, ly0 - off
    assert u + d / 2 > lx0 and v + d / 2 > ly0  # the square around the hole overlaps the leg
    assert math.hypot(lx0 - u, ly0 - v) > d / 2  # the circle does not
    hole = CutoutSpec(id="h", part="top", shape="round", u=u, v=v, length_mm=d)
    r = build(DesignSpec(option="PT-A", length_mm=800, width_mm=600, cutouts=[hole]), cat, tiers=False)
    assert not r.assembly.analysis.get("custom_dropped")
    assert [c.id for c in r.assembly.part("top").outline.cutouts] == ["h"]


# -- chat tools ------------------------------------------------------------------------------------


def unions(schema: Any) -> int:
    if isinstance(schema, dict):
        own = 1 if "anyOf" in schema or isinstance(schema.get("type"), list) else 0
        return own + sum(unions(v) for v in schema.values())
    if isinstance(schema, list):
        return sum(unions(v) for v in schema)
    return 0


def optional(schema: Any) -> int:
    if isinstance(schema, dict):
        props = schema.get("properties") or {}
        own = len(set(props) - set(schema.get("required", []))) if schema.get("type") == "object" else 0
        return own + sum(optional(v) for v in schema.values())
    if isinstance(schema, list):
        return sum(optional(v) for v in schema)
    return 0


def test_tool_schemas_stay_inside_the_strict_mode_limits(cat: Catalog) -> None:
    """The API's limits for strict schemas, across all tools of one request: 20 strict tools, 24 optional
    parameters, 16 parameters with a union type (anyOf or a type list)."""
    from furniture_configurator.assistant.team import ADVICE_SCHEMA, reviewer_schema
    from furniture_configurator.assistant.tools import DesignSession, tool_definitions

    strict = [t["input_schema"] for t in tool_definitions(cat) if t.get("strict")]
    assert len(strict) <= 20
    assert sum(optional(s) for s in strict) <= 24
    assert sum(unions(s) for s in strict) <= 16
    for schema in (ADVICE_SCHEMA, reviewer_schema(DesignSession(cat=cat))):  # the team's output schemas
        assert optional(schema) <= 24 and unions(schema) <= 16


def full_input(cat: Catalog, **values: Any) -> dict[str, Any]:
    from furniture_configurator.assistant.tools import tool_definitions

    props = tool_definitions(cat)[1]["input_schema"]["properties"]
    return {k: None for k in props} | {"note": "", "top_shape": "keep", "corner_radius_mm": 0, **KEEP_DRAWERS} | values


def part_input(**values: Any) -> dict[str, Any]:
    return {"joints": [], "connection": "auto", "carries": "nothing", "species": "auto", "shape": "rectangle",
            "corner_radius_mm": 0, "yaw_deg": 0, "repeat": {"kind": "none", "count": 0, "center_mm": [],
                                                            "step_mm": []}, "note": ""} | values


def test_the_designer_turns_a_square_table_round_and_keeps_its_own_parts(cat: Catalog) -> None:
    from furniture_configurator.assistant.tools import (
        DesignSession,
        run_tool,
        schema_errors,
        tool_definitions,
    )

    events: list[dict] = []
    s = DesignSession(cat=cat, on_event=events.append)
    schema = tool_definitions(cat)[1]["input_schema"]
    first = full_input(cat, option="PT-A", length_mm=1000, width_mm=600)
    assert schema_errors(schema, first) == []
    run_tool(s, "update_design", first)
    parts = run_tool(s, "get_design_details", {"section": "parts"})
    legs = {p["id"]: p["box_mm"] for p in parts if p["role"] == "legs"}
    y = mid(legs["leg-1"]["y"])
    args = part_input(id="x-stretcher", name="Front stretcher", material="timber", note="Stretcher",
                      box_mm={"x": [legs["leg-1"]["x"][1], legs["leg-2"]["x"][0]], "y": [y - 20, y + 20],
                              "z": [100, 160]})
    assert schema_errors(tool_definitions(cat)[4]["input_schema"], args) == []
    added = run_tool(s, "add_part", args)
    assert added["applied"] and added["part"]["id"] == "x-stretcher" and added["part"]["own"]
    assert {j["to"] for j in added["part"]["joints"]} == {"leg-1", "leg-2"}
    assert added["design"]["own_parts"][0].startswith("x-stretcher Front stretcher")

    # "make it round": keep values leave everything else as it is
    out = run_tool(s, "update_design", full_input(cat, top_shape="round", length_mm=800))
    assert out["applied"] and out["design"]["top_shape"] == "round"
    assert out["design"]["dimensions_mm"]["width"] == 800
    assert [c.id for c in s.spec.custom] == ["stretcher"]
    unchanged = run_tool(s, "update_design", full_input(cat, tier="essential"))
    assert unchanged["design"]["top_shape"] == "round" and unchanged["design"]["spec"]["tier"] == "essential"
    assert events and all(e["type"] == "design" for e in events)


def test_the_tools_refuse_what_cannot_be_built_with_the_reason(cat: Catalog) -> None:
    from furniture_configurator.assistant.tools import DesignSession, ToolError, run_tool

    s = DesignSession(cat=cat)
    run_tool(s, "update_design", full_input(cat, option="PT-A", length_mm=800, width_mm=600))
    with pytest.raises(ToolError, match="hang in the air"):
        s.add_part(part_input(id="floater", name="Floater", material="board",
                              box_mm={"x": [-100, 100], "y": [-50, 50], "z": [300, 320]}))
    edge = run_tool(s, "add_opening", {"id": "cable", "part": "top", "shape": "round",
                                       "center_mm": {"x": 370, "y": 0, "z": 0}, "length_mm": 60, "width_mm": 0,
                                       "corner_radius_mm": 0, "label": "Cable", "note": ""})
    assert edge["applied"] is False and "edge of top" in edge["errors"][0] and "hint" in edge
    ok = run_tool(s, "add_opening", {"id": "cable", "part": "top", "shape": "rect",
                                     "center_mm": {"x": 0, "y": 150, "z": 999}, "length_mm": 120, "width_mm": 60,
                                     "corner_radius_mm": 0, "label": "Cable", "note": ""})
    assert ok["applied"], ok
    [cut] = s.spec.cutouts
    assert (cut.u, cut.v, cut.width_mm, cut.corner_radius_mm) == (0, 150, 60, None)
    gone = run_tool(s, "remove_own", {"id": "cable"})
    assert gone["applied"] and s.spec.cutouts == []
    with pytest.raises(ToolError, match="has none"):
        run_tool(s, "remove_own", {"id": "cable"})
    assert run_tool(s, "note_wish", {"wish": "A table that folds flat", "closest": "A light frame table"}) == {
        "noted": True}


def test_switching_style_keeps_the_shape_where_the_new_style_has_it(cat: Catalog) -> None:
    from furniture_configurator.assistant.tools import DesignSession, SpecChanges

    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="PT-A", top_shape="rounded", corner_radius_mm=90), by="test")
    s.apply(SpecChanges(option="DK-A"), by="test")
    assert (s.spec.top_shape, s.spec.corner_radius_mm) == ("rounded", 90)
    s.apply(SpecChanges(option="PT-A", top_shape="round", length_mm=700), by="test")
    s.apply(SpecChanges(option="DK-A"), by="test")
    assert s.spec.top_shape == "rectangle"  # desks have no round top
    assert SpecChanges.model_validate({"top_shape": "keep", "corner_radius_mm": 0}).model_dump(
        exclude_none=True) == {}


# -- part pane -------------------------------------------------------------------------------------


def test_the_part_pane_changes_the_top_shape_and_takes_out_own_parts(cat: Catalog, shelf_table: Any) -> None:
    from furniture_configurator.part_edits import inspect, preview

    spec = {"option": "PT-A", "length_mm": 1000, "width_mm": 600}
    info = inspect(spec, "top", cat)
    shape = next(e for e in info["edits"] if e["id"] == "top_shape")
    assert [c["value"] for c in shape["choices"]] == ["rectangle", "rounded", "round", "oval"]
    rnd = preview(spec, "top", cat, edit="top_shape", value="round")
    patch = rnd["options"][0]["patch"]
    assert patch["top_shape"] == "round" and patch["width_mm"] == patch["length_mm"] <= 800
    rounded = inspect({**spec, "top_shape": "rounded", "corner_radius_mm": 60}, "top", cat)
    radius = next(e for e in rounded["edits"] if e["id"] == "corner_radius_mm")
    assert radius["max"] <= 300

    own_spec = shelf_table.spec.model_dump()
    info = inspect(own_spec, "x-lower-shelf", cat)
    assert info["part"]["own"] is True
    own = next(e for e in info["edits"] if e["id"] == "own")
    assert [c["label"] for c in own["choices"]] == ["Keep", "Take it out"]
    woods = [s["title"] for s in info["suggestions"] if s["edit"] == "species"]
    assert woods and all(t.endswith(" lower shelf") for t in woods)  # named after the part, not "own part"
    out = preview(own_spec, "x-lower-shelf", cat, edit="own", value="remove")
    assert [c["id"] for c in out["options"][0]["patch"]["custom"]] == ["stretcher-left", "stretcher-right"]


# -- catalog, evals, quality page ------------------------------------------------------------------


def test_the_designer_ui_gets_the_shapes_each_style_offers(cat: Catalog) -> None:
    from furniture_configurator.api import catalog_json

    data = catalog_json(cat)
    opts = {o["id"]: o for o in data["options"]}
    assert opts["PT-A"]["shapes"] == ["rectangle", "rounded", "round", "oval"]
    assert opts["PT-A"]["round_limits"] == [450, 800]
    assert opts["DK-A"]["shapes"] == ["rectangle", "rounded"] and opts["DK-A"]["round_limits"] == []
    assert opts["PT-A"]["labels"]["top_shape"] == "Shape"


def test_eval_cases_can_expect_a_shape_own_parts_and_openings() -> None:
    from furniture_configurator.evals.suite import Case, Expect, check

    case = Case(id="c", brief="b", expect=Expect(top_shape=["round", "oval"], own_parts=[1, 3], openings=0))
    gen = {"design": {"spec": {"top_shape": "round", "custom": [{"id": "a"}, {"id": "b"}], "cutouts": []}}}
    results = {r["name"]: r["ok"] for r in check(case, gen)}
    assert results == {"Finished without an error": True, "Top shape round or oval": True,
                       "Own parts 1-3": True, "Openings 0": True}
    gen["design"]["spec"].update(top_shape="rectangle", custom=[])
    assert [r["ok"] for r in check(case, gen)] == [True, False, False, True]


def test_wishes_reach_the_owners_quality_page(tmp_path: Path, monkeypatch: Any) -> None:
    pytest.importorskip("anthropic")
    from fastapi.testclient import TestClient

    from furniture_configurator.api import create_app
    from furniture_configurator.evals.store import Store

    store = Store(tmp_path / "q.sqlite3")
    wish = {"kind": "tool", "tool": "note_wish", "ok": True,
            "input": {"wish": "Folding legs", "closest": "A light frame table"}}
    failed = {"kind": "tool", "tool": "note_wish", "ok": False, "input": {"wish": "x", "closest": "y"}}
    gid = store.record_generation({"conversation_id": "c", "turn": 1, "brief": "A table that folds away",
                                   "steps": [wish, failed, {"kind": "tool", "tool": "update_design", "ok": True}]})
    store.record_generation({"conversation_id": "d", "turn": 1, "brief": "A desk", "steps": []})
    [row] = store.wishes()
    assert row == {"generation_id": gid, "created_at": row["created_at"], "brief": "A table that folds away",
                   "wish": "Folding legs", "closest": "A light frame table"}
    monkeypatch.setenv("FC_OWNER_KEY", "k")
    client = TestClient(create_app(store=store))
    assert client.get("/api/quality/wishes").status_code == 403
    listed = client.get("/api/quality/wishes", headers={"X-Owner-Key": "k"}).json()
    assert [w["wish"] for w in listed["wishes"]] == ["Folding legs"]
