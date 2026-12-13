"""Wall shelves: boards on hidden rods or brackets, a box on a French cleat or cabinet hangers. The wall decides the
plugs and screws, the fixing checks (FR-12) and the child check (SF-18) decide how many, and the guide drills the wall.

No Claude API call is made here.
"""
from __future__ import annotations

from typing import Any

import pytest

from furniture_configurator.api import catalog_json
from furniture_configurator.assistant.tools import (
    STRICT_TOOLS,
    DesignSession,
    SpecChanges,
    ToolError,
    run_tool,
    schema_errors,
    tool_definitions,
)
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.spec import DesignSpec
from furniture_configurator.wallmount import beam_sag, spacing


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def check(r: Any, rule: str) -> Any:
    return next(c for c in r.checks if c.rule == rule)


def bought(r: Any) -> dict[str, int]:
    """Shopping list: name -> packs."""
    return {ln.name: ln.qty for ln in r.purchase.lines}


def test_boards_hang_on_the_fewest_rods_that_hold(cat: Catalog) -> None:
    r = build(DesignSpec(option="WS-A"), cat, tiers=False)
    assert r.ok, r.errors
    m = r.assembly.analysis["mount"]
    assert (m["kind"], m["wall"], m["auto"]) == ("rods", "concrete", True)
    rods = [j for j in r.assembly.joints if j.kind == "mount"]
    assert len(rods) == m["count"] * 3  # three boards
    assert check(r, "FR-12").status == "pass"
    # one rod fewer bends past the rod's rating: the build stops and names the way out
    weaker = build(DesignSpec(option="WS-A", supports=m["count"] - 1), cat, tiers=False)
    assert not weaker.ok and weaker.purchase is None and not weaker.steps
    fr12 = check(weaker, "FR-12")
    assert fr12.status == "fail" and f"Use {m['count']} fixings" in fr12.fix and "brackets" in fr12.fix


def test_rods_ask_for_a_thick_board_and_a_solid_wall(cat: Catalog) -> None:
    r = build(DesignSpec(option="WS-A"), cat, tiers=False)
    rod = cat.connections["CN-46"].params
    assert all(p.thickness_mm >= rod["min_board_mm"] for p in r.assembly.parts if p.role == "boards")
    refused = build(DesignSpec(option="WS-A", wall="drywall"), cat, tiers=False)
    assert not refused.ok and "Choose brackets for this wall" in refused.errors[0]
    hangers = build(DesignSpec(option="WS-B", wall="aerated", hardware={"mount": "CN-49"}), cat, tiers=False)
    assert not hangers.ok and "Choose a French cleat for this wall" in hangers.errors[0]


def test_brackets_bring_the_plugs_and_screws_for_the_wall(cat: Catalog) -> None:
    r = build(DesignSpec(option="WS-A", wall="hollow_brick", hardware={"mount": "CN-47"}), cat, tiers=False)
    assert r.ok, r.errors
    m = r.assembly.analysis["mount"]
    holes = 3 * m["count"] * cat.connections["CN-47"].params["wall_screws"]
    lines = {ln.name: ln for ln in r.purchase.lines}
    plug = next(ln for name, ln in lines.items() if "DuoPower 8 x 40" in name)
    screw = next(ln for name, ln in lines.items() if "6 x 60" in name)
    assert plug.stock == "CP-30" and screw.stock == "CP-28"
    assert f"{holes} needed" in plug.uses and f"{holes} needed" in screw.uses
    assert any("Stahlblechkonsole" in name for name in lines)
    hung = to_json(r, cat)["hung"]
    assert hung["mount_height_mm"] == 900 and len(hung["wall_holes"]) == holes
    assert hung["mount"]["plug"].endswith("DuoPower 8 x 40 mm")


def test_a_box_on_plasterboard_takes_cavity_anchors_and_long_screws(cat: Catalog) -> None:
    r = build(DesignSpec(option="WS-B", wall="drywall"), cat, tiers=False)
    assert r.ok, r.errors
    names = bought(r)
    assert any("DuoTec 10" in n for n in names)
    # the screw reaches through the 20 mm strip and the 55 mm the anchor needs behind it
    assert any("5,0 x 80" in n for n in names)
    strips = {p.label: p for p in r.assembly.parts if p.role == "wall_strips"}
    assert set(strips) == {"C1", "C2"}  # the two bevelled strips; the wall one is shorter so it hides behind the box
    assert strips["C2"].length_mm == strips["C1"].length_mm - 6
    assert any(j.id == "lock-1" for j in r.assembly.joints)  # it cannot lift off the strip


def test_a_box_hangs_on_a_cleat_or_on_hangers(cat: Catalog) -> None:
    cleat = build(DesignSpec(option="WS-B"), cat, tiers=False)
    hangers = build(DesignSpec(option="WS-B", hardware={"mount": "CN-49"}), cat, tiers=False)
    assert cleat.ok and hangers.ok
    assert cleat.assembly.analysis["mount"]["kind"] == "cleat"
    assert hangers.assembly.analysis["mount"]["kind"] == "hangers"
    rated = cat.connections["CN-49"].params["rated_kg"]
    assert f"of {rated * 9.81:.0f} N" in check(hangers, "FR-12").summary


def test_a_child_hanging_on_it_is_checked_only_within_reach(cat: Catalog) -> None:
    low = build(DesignSpec(option="WS-A"), cat, tiers=False)
    sf = check(low, "SF-18")
    assert sf.status == "warn" and "within a child's reach" in sf.summary and "brackets" in sf.fix
    high = build(DesignSpec(option="WS-A", shelves=1, mount_height_mm=1400), cat, tiers=False)
    assert check(high, "SF-18").status == "pass" and "out of a child's reach" in check(high, "SF-18").summary
    # brackets are not told to swap for the weaker rods
    brackets = build(DesignSpec(option="WS-A", hardware={"mount": "CN-47"}, shelf_load="books", length_mm=1600),
                     cat, tiers=False)
    assert "rods" not in check(brackets, "SF-18").fix


def test_the_top_stays_within_reach_of_a_ladder(cat: Catalog) -> None:
    r = build(DesignSpec(option="WS-A", mount_height_mm=2200), cat, tiers=False)
    assert not r.ok and "at most 2400 mm" in r.errors[0]


def test_the_guide_marks_and_drills_the_wall(cat: Catalog) -> None:
    r = build(DesignSpec(option="WS-A", wall="solid_brick", hardware={"mount": "CN-47"}), cat, tiers=False)
    wall = next(s for s in r.steps if s.title == "Mark and drill the wall")
    row = wall.drill[0]
    plug = cat.wall("solid_brick")["plug"]
    assert row.parts.startswith("wall") and row.d_mm == plug["d_mm"] and row.count == len(
        r.assembly.analysis["wall_holes"])
    assert "detector" in " ".join(wall.items).lower()
    sketch = wall.sketches[0]
    assert sketch.title == "Where the holes go in the wall"
    heights = {round(h["z_mm"]) for h in r.assembly.analysis["wall_holes"]}
    assert {sh["text"] for sh in sketch.shapes if sh["t"] == "text"} == {str(z) for z in heights}
    assert "height above the floor" in sketch.note
    box = build(DesignSpec(option="WS-B"), cat, tiers=False)
    titles = [s.title for s in box.steps]
    assert titles.index("Mark and drill the wall") < titles.index("Hang the box")
    assert any(d.kind == "kerf" for s in box.steps for d in s.drill)  # the 45° bevel


def test_holes_space_the_fixings_so_the_ends_reach_out_a_little() -> None:
    between, past = spacing(1000, 3, 0.4, 60)
    assert between == pytest.approx(1000 / 2.8) and past == pytest.approx(0.4 * between)
    assert 2 * past + 2 * between == pytest.approx(1000)
    between, past = spacing(300, 3, 0.4, 60)  # a short board keeps the fixings away from its ends
    assert past == 60 and between == 90
    # the overhang counts as its own cantilever: a long one sags more than the span between
    sag_span, _, where = beam_sag(0.25, 10000, 200, 18, 400, 50)
    assert where == "span" and sag_span > 0
    _, _, where = beam_sag(0.25, 10000, 200, 18, 300, 350)
    assert where == "overhang"


# -- the chat --------------------------------------------------------------------------------------------------------


def test_set_wall_changes_the_wall_the_load_and_the_fixings(cat: Catalog) -> None:
    s = DesignSession(cat=cat)
    with pytest.raises(ToolError, match="stands on the floor"):
        run_tool(s, "set_wall", {"wall": "solid_brick"})
    out = s.apply(SpecChanges(option="WS-A"), by="test")
    assert out["applied"], out
    tools = {t["name"]: t for t in tool_definitions(cat)}
    assert "set_wall" not in STRICT_TOOLS
    args = {"wall": "solid_brick", "mount_height_mm": 1000, "supports": -1, "shelf_load": "books", "note": "Books"}
    assert schema_errors(tools["set_wall"]["input_schema"], args) == []
    out = run_tool(s, "set_wall", args)
    spec = out["design"]["spec"]
    assert out["applied"] and (spec["wall"], spec["mount_height_mm"], spec["shelf_load"]) == ("solid_brick", 1000, "books")
    assert spec["supports"] is None  # -1: the fewest that pass
    with pytest.raises(ToolError):
        run_tool(s, "set_wall", {"wall": "glass"})


def test_switching_between_wall_styles_keeps_the_wall(cat: Catalog) -> None:
    s = DesignSession(cat=cat)
    assert s.apply(SpecChanges(option="WS-A", wall="solid_brick", shelf_load="light"), by="test")["applied"]
    spec, _ = s.merged(SpecChanges(option="WS-B"))
    assert (spec.wall, spec.shelf_load) == ("solid_brick", "light")


def test_the_designer_lists_walls_and_loads(cat: Catalog) -> None:
    data = catalog_json(cat)
    walls = {w["id"]: w for w in data["walls"]}
    assert set(walls) == {"concrete", "solid_brick", "hollow_brick", "aerated", "drywall"}
    assert walls["drywall"]["load_n"] < walls["concrete"]["load_n"]
    assert {x["id"] for x in data["shelf_loads"]} == {"books", "mixed", "light"}
    assert data["products"] and any(p["id"] == "wall-shelf" for p in data["products"])
