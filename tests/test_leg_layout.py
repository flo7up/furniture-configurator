"""Leg layouts (3 to 8 legs, rings, legs along the sides, free positions), the tip checks over the real foot print,
the top's overhang past the legs, and own parts set at an angle or repeated in a ring or a row.

Every Claude API call is answered by a local mock: nothing leaves the machine.
"""
from __future__ import annotations

import math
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
from furniture_configurator.checks import edge_name, hull, support_edges
from furniture_configurator.design import build, to_json
from furniture_configurator.generators import custom
from furniture_configurator.generators.legs import leg_yaw
from furniture_configurator.spec import DesignSpec, LegLayout, Repeat


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def check(r: Any, title: str) -> Any:
    return next(c for c in r.checks if c.title == title)


def ring(n: int, **kw: Any) -> LegLayout:
    return LegLayout(pattern="ring", count=n, **kw)


# -- geometry ---------------------------------------------------------------------------------------------


def test_hull_drops_inner_and_in_line_points() -> None:
    pts = [(0, 0), (10, 0), (5, 0), (10, 10), (0, 10), (5, 5)]
    assert sorted(hull(pts)) == [(0, 0), (0, 10), (10, 0), (10, 10)]
    assert edge_name(0, -1) == "front edge" and edge_name(-1, 0) == "left end"
    assert edge_name(0.7, 0.7) == "back right side"


def test_a_leg_meets_both_aprons_at_half_the_misfit() -> None:
    # square corner: no misfit; pentagon corner (108 degrees): 9 each; triangle corner (60): 15 each
    assert leg_yaw((-1, 0), (0, 0), (0, 1))[1] == pytest.approx(0, abs=1e-6)
    pent = [(math.cos(math.radians(90 + 72 * k)), math.sin(math.radians(90 + 72 * k))) for k in range(5)]
    assert leg_yaw(pent[4], pent[0], pent[1])[1] == pytest.approx(9, abs=0.01)
    tri = [(math.cos(math.radians(90 + 120 * k)), math.sin(math.radians(90 + 120 * k))) for k in range(3)]
    assert leg_yaw(tri[2], tri[0], tri[1])[1] == pytest.approx(15, abs=0.01)


def test_four_corner_legs_give_the_same_support_as_before(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-A"), cat, tiers=False)
    edges = support_edges(r.assembly, cat)
    assert sorted(e[0] for e in edges) == ["back edge", "front edge", "left end", "right end"]
    assert all(abs(e[1]) in (0, 1) and abs(e[2]) in (0, 1) for e in edges)


# -- legs in a ring -----------------------------------------------------------------------------------------


@pytest.mark.parametrize("n", [3, 5, 6])
def test_a_round_frame_table_stands_on_a_ring_of_legs(cat: Catalog, n: int) -> None:
    r = build(DesignSpec(option="PT-A", top_shape="round", length_mm=800, legs=ring(n)), cat, tiers=False)
    a = r.assembly
    legs, aprons = a.parts_by_role("legs"), a.parts_by_role("aprons")
    assert len(legs) == n and len(aprons) == n
    radii = [math.hypot(p.center[0], p.center[1]) for p in legs]
    assert max(radii) - min(radii) < 1  # evenly round the circle
    misfit = {5: 9.0, 6: 15.0, 3: 15.0}[n]
    assert all(max(p.end_cuts_deg) == pytest.approx(misfit, abs=0.2) for p in aprons)
    assert {j.connection for j in a.joints_by_kind("leg_frame")} == {"CN-02"}  # glued: no bracket fits
    assert len(a.joints_by_kind("leg_frame")) == 2 * n and len(a.joints_by_kind("floor")) == n
    # every apron runs between two neighbouring legs, along the line between them
    for info in a.analysis["ring"]:
        p, q = (a.part(i) for i in info["legs"])
        along = math.degrees(math.atan2(q.center[1] - p.center[1], q.center[0] - p.center[0]))
        assert (a.part(info["apron"]).yaw_deg - along + 180) % 360 - 180 == pytest.approx(0, abs=0.01)
    js = to_json(r, cat)
    assert js["legs"] and any(p.get("yaw_deg") for p in js["parts"])


def test_three_legs_tip_where_five_stand(cat: Catalog) -> None:
    ratios = {}
    for n in (3, 4, 5, 6):
        r = build(DesignSpec(option="PT-B", top_shape="round", length_mm=700, legs=ring(n)), cat, tiers=False)
        assert r.assembly is not None, r.errors
        c = check(r, "Tip-over when leaning")
        ratios[n] = float(c.measured.split()[0])
        if c.status == "fail":
            assert "more legs in a ring" in c.fix
    assert ratios[3] < ratios[4] < ratios[5] < ratios[6]
    assert ratios[3] < 1.2 <= ratios[5]  # three legs tip on a round play table, five hold it


def test_round_needs_a_ring_where_the_style_leaves_it_out(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-B", top_shape="round", length_mm=700), cat, tiers=False)
    assert r.errors and "does not offer a round" in r.errors[0]
    r = build(DesignSpec(option="PT-B", top_shape="round", length_mm=700, legs=ring(6)), cat, tiers=False)
    assert r.ok, (r.errors, [c.title for c in r.checks if c.status == "fail"])
    assert r.spec.width_mm == 700  # the depth follows the diameter


def test_screw_on_legs_face_the_middle_and_their_plates_stay_under_the_top(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-B", top_shape="round", length_mm=700, legs=ring(5)), cat, tiers=False)
    a = r.assembly
    for j in a.joints_by_kind("leg_top"):
        x, y = j.params["at_mm"]
        w, d = j.params["plate_size_mm"]
        yaw = math.radians(j.params["yaw_deg"])
        for u in (-w / 2, w / 2):
            for v in (-d / 2, d / 2):
                px, py = x + u * math.cos(yaw) - v * math.sin(yaw), y + u * math.sin(yaw) + v * math.cos(yaw)
                assert math.hypot(px, py) <= 350 + 1e-6
    plates = next(s for s in r.steps if s.id == "plates")
    assert any("from the middle" in i and "L5" in i for i in plates.items)


# -- legs along the sides, free legs ----------------------------------------------------------------------


def test_middle_legs_carry_a_long_dining_table(cat: Catalog) -> None:
    spec = {"option": "TB-A", "length_mm": 2000, "width_mm": 800, "height_mm": 750}
    four = build(DesignSpec(**spec), cat, tiers=False)
    assert check(four, "Top sag and strength").status == "fail"
    six = build(DesignSpec(**spec, legs=LegLayout(pattern="sides", count=6)), cat, tiers=False)
    assert six.ok, [c.title for c in six.checks if c.status == "fail"]
    assert six.assembly.analysis["top_span_mm"] < 0.55 * four.assembly.analysis["top_span_mm"]
    # square corners all round: no apron end is sawn at an angle
    assert all(max(p.end_cuts_deg) < 0.5 for p in six.assembly.parts_by_role("aprons"))
    assert not any(s.id == "end-cuts" for s in six.steps)


def test_a_frame_wants_every_leg_on_the_outside(cat: Catalog) -> None:
    lay = LegLayout(pattern="free", positions_mm=[[-400, -200], [400, -200], [400, 200], [-400, 200], [0, 0]])
    r = build(DesignSpec(option="TB-A", length_mm=1000, width_mm=600, height_mm=750, legs=lay), cat, tiers=False)
    assert r.errors and "inside the ring" in r.errors[0]
    # screw-on legs can stand anywhere under the top
    r = build(DesignSpec(option="PT-B", length_mm=1000, width_mm=600, legs=lay), cat, tiers=False)
    assert r.assembly is not None and len(r.assembly.parts_by_role("legs")) == 5


def test_three_free_legs_are_checked_over_their_triangle(cat: Catalog) -> None:
    lay = LegLayout(pattern="free", positions_mm=[[-380, -200], [380, -200], [0, 200]])
    r = build(DesignSpec(option="PT-B", length_mm=1000, width_mm=600, legs=lay), cat, tiers=False)
    c = check(r, "Tip-over when leaning")
    assert c.status == "fail" and "side" in c.summary  # the triangle's sloping sides, not the bounding box
    names = {e[0] for e in support_edges(r.assembly, cat)}
    assert names == {"front edge", "back left side", "back right side"}


def test_layouts_need_legs_and_leave_drawers_to_the_corners(cat: Catalog) -> None:
    r = build(DesignSpec(option="SH-A", legs=ring(5)), cat, tiers=False)
    assert r.errors and "not legs" in r.errors[0]
    r = build(DesignSpec(option="PT-A", drawers=1, legs=ring(5)), cat, tiers=False)
    assert r.errors and "four corner legs" in r.errors[0]
    with pytest.raises(ValueError):
        LegLayout(pattern="sides", count=5)
    # one leg in each corner is the style's own layout and is stored as unset
    r = build(DesignSpec(option="PT-A", legs=LegLayout(pattern="corners")), cat, tiers=False)
    assert r.spec.legs is None and r.ok


def test_the_top_reaching_far_past_three_legs_is_checked_as_an_overhang(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-A", top_shape="round", length_mm=800, legs=ring(3)), cat, tiers=False)
    over = r.assembly.analysis["top_overhang_mm"]
    five = build(DesignSpec(option="PT-A", top_shape="round", length_mm=800, legs=ring(5)), cat, tiers=False)
    assert over > 2 * five.assembly.analysis["top_overhang_mm"]
    assert "reaches" in check(r, "Top sag and strength").summary


def test_the_ring_frame_guide_saws_the_angles_and_glues_on_a_drawing(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-A", top_shape="round", length_mm=800, legs=ring(5)), cat, tiers=False)
    assert r.ok
    ids = [s.id for s in r.steps]
    assert ids.index("end-cuts") < ids.index("layout") < ids.index("dowel-holes") < ids.index("frame")
    cuts = next(s for s in r.steps if s.id == "end-cuts")
    assert "Mitre box or mitre saw" in cuts.tools and any("9 and 9 degrees" in i for i in cuts.items)
    frame = next(s for s in r.steps if s.id == "frame")
    assert "Ratchet strap or band clamp" in frame.tools


# -- own parts at an angle, in a ring or a row -----------------------------------------------------------


def test_a_ring_of_stretchers_joins_every_pair_of_neighbouring_legs(cat: Catalog) -> None:
    spec = {"option": "PT-A", "top_shape": "round", "length_mm": 800, "tier": "select", "legs": ring(5)}
    a = build(DesignSpec(**spec), cat, tiers=False).assembly
    l1, l2 = a.part("leg-1"), a.part("leg-2")
    y = l1.center[1]
    st = custom.from_box(a, {"id": "stretcher", "name": "Stretcher", "material": "timber",
                             "box_mm": {"x": [l1.bounds()[0][1], l2.bounds()[0][0]], "y": [y - 15, y + 15],
                                        "z": [100, 140]}})
    st = st.model_copy(update={"repeat": Repeat(kind="ring", count=5, center_mm=[0, 0])})
    r = build(DesignSpec(**spec, custom=[st]), cat, tiers=False)
    assert not r.assembly.analysis["custom_dropped"]
    own = [p for p in r.assembly.parts if p.custom]
    assert len(own) == 5 and sorted(round(p.yaw_deg) for p in own) == [0, 72, 144, 216, 288]
    pairs = {p.id: sorted(j.parts[1] for j in r.assembly.joints if j.kind == "custom" and j.parts[0] == p.id)
             for p in own}
    assert pairs["x-stretcher"] == ["leg-1", "leg-2"] and pairs["x-stretcher-3"] == ["leg-3", "leg-4"]
    assert all(len(v) == 2 for v in pairs.values())
    step = next(s for s in r.steps if s.id == "own-stretcher-2")
    assert any("copy of X1" in i for i in step.items)


def test_a_turned_part_rests_on_the_top_and_its_joint_turns_with_it(cat: Catalog) -> None:
    spec = {"option": "PT-A", "top_shape": "round", "length_mm": 800, "tier": "select"}
    a = build(DesignSpec(**spec), cat, tiers=False).assembly
    z = a.part("top").bounds()[2][1]
    d = custom.from_box(a, {"id": "divider", "name": "Divider", "material": "timber",
                            "box_mm": {"x": [100, 300], "y": [-20, 20], "z": [z, z + 40]}})
    r = build(DesignSpec(**spec, custom=[d.model_copy(update={"yaw_deg": 30.0})]), cat, tiers=False)
    p = r.assembly.part("x-divider")
    assert p.yaw_deg == 30.0
    j = next(j for j in r.assembly.joints if j.kind == "custom")
    assert j.parts == ["x-divider", "top"] and j.connection == "CN-02"
    for q in j.params["points"]:  # the dowels lie along the turned part
        lx, ly = p.to_local(q[0], q[1])
        assert abs(ly) < p.size[1] / 2 + 1e-6 and abs(lx) < p.size[0] / 2 + 1e-6


def test_a_row_of_slats_on_two_stretchers(cat: Catalog) -> None:
    spec = {"option": "TB-A", "length_mm": 1100, "width_mm": 600, "height_mm": 450, "tier": "select"}
    a = build(DesignSpec(**spec), cat, tiers=False).assembly
    legs = {p.id: p.bounds() for p in a.parts_by_role("legs")}
    parts = []
    for name, l1, l2 in (("left", "leg-1", "leg-4"), ("right", "leg-2", "leg-3")):
        x = sum(legs[l1][0]) / 2
        parts.append(custom.from_box(a, {"id": f"stretcher-{name}", "name": f"{name} stretcher", "material": "timber",
                                         "box_mm": {"x": [x - 20, x + 20], "y": [legs[l1][1][1], legs[l2][1][0]],
                                                    "z": [100, 160]}}))
    a2 = build(DesignSpec(**spec, custom=parts), cat, tiers=False).assembly
    left, right = a2.part("x-stretcher-left").bounds(), a2.part("x-stretcher-right").bounds()
    slat = custom.from_box(a2, {"id": "slat", "name": "Slat", "material": "board",
                                "box_mm": {"x": [left[0][0], right[0][1]], "y": [-200, -100],
                                           "z": [left[2][1], left[2][1] + 20]}})
    slat = slat.model_copy(update={"repeat": Repeat(kind="row", count=3, step_mm=[0, 150, 0])})
    r = build(DesignSpec(**spec, custom=[*parts, slat]), cat, tiers=False)
    assert not r.assembly.analysis["custom_dropped"]
    slats = [p for p in r.assembly.parts if p.id.startswith("x-slat")]
    assert [round(p.center[1]) for p in slats] == [-150, 0, 150]
    for p in slats:
        assert {j.parts[1] for j in r.assembly.joints if j.parts[0] == p.id} == {"x-stretcher-left", "x-stretcher-right"}


# -- the chat tools -----------------------------------------------------------------------------------------


def test_set_legs_lays_out_the_legs_and_says_where_they_stand(cat: Catalog) -> None:
    s = DesignSession(cat=cat)
    tools = {t["name"]: t for t in tool_definitions(cat)}
    args = {"pattern": "ring", "count": 5, "start_deg": None, "positions_mm": [], "note": "Five legs"}
    assert schema_errors(tools["set_legs"]["input_schema"], args) == []
    out = run_tool(s, "set_legs", args)
    assert out["applied"] and out["design"]["spec"]["legs"]["count"] == 5
    assert len(out["design"]["legs"]) == 5 and out["design"]["legs"][0].startswith("L1 front left")
    out = run_tool(s, "set_legs", {"pattern": "corners", "count": 0, "start_deg": None, "positions_mm": [], "note": ""})
    assert out["design"]["spec"]["legs"] is None
    with pytest.raises(ToolError):
        run_tool(s, "set_legs", {"pattern": "sides", "count": 5, "start_deg": None, "positions_mm": [], "note": ""})


def test_add_part_takes_a_turn_and_a_ring(cat: Catalog) -> None:
    s = DesignSession(cat=cat, spec=DesignSpec(option="PT-A", top_shape="round", length_mm=800, width_mm=800))
    run_tool(s, "set_legs", {"pattern": "ring", "count": 5, "start_deg": None, "positions_mm": [], "note": ""})
    parts = {p["id"]: p for p in run_tool(s, "get_design_details", {"section": "parts"})}
    assert parts["leg-1"]["yaw_deg"] and parts["leg-1"]["outer_box_mm"]["x"][1] > parts["leg-1"]["box_mm"]["x"][1]
    l1, l2 = parts["leg-1"]["outer_box_mm"], parts["leg-2"]["outer_box_mm"]
    y = (l1["y"][0] + l1["y"][1]) / 2
    args = {"id": "stretcher", "name": "Stretcher", "material": "timber",
            "box_mm": {"x": [l1["x"][1], l2["x"][0]], "y": [y - 15, y + 15], "z": [100, 140]},
            "joints": [], "connection": "auto", "carries": "nothing", "species": "auto", "shape": "rectangle",
            "corner_radius_mm": 0, "yaw_deg": 0,
            "repeat": {"kind": "ring", "count": 5, "center_mm": [0, 0], "step_mm": []}, "note": ""}
    assert schema_errors(next(t for t in tool_definitions(cat) if t["name"] == "add_part")["input_schema"], args) == []
    out = run_tool(s, "add_part", args)
    assert out["applied"] and "copies_left_out" not in out
    assert sum(1 for p in s.current()["parts"] if p.get("custom")) == 5
