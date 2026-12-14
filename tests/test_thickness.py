"""Board thickness a person chooses: per part role, among the boards the shop sells in that wood and size, with the
nearest board and a warning (FR-13) when the wood does not come in the chosen thickness.

Nothing here calls the Claude API.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from furniture_configurator.api import create_app
from furniture_configurator.assistant.tools import (
    DesignSession,
    ToolError,
    offer_choices,
    run_tool,
    schema_errors,
    tool_definitions,
)
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.instructions import to_markdown
from furniture_configurator.part_edits import inspect, preview
from furniture_configurator.spec import DesignSpec, validate
from furniture_configurator.steps import step


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def fr13(r):
    return next((c for c in r.checks if c.rule == "FR-13"), None)


def top(r):
    return r.assembly.parts_by_role("top")[0]


def thickness_edit(info: dict) -> dict:
    return next(e for e in info["edits"] if e["id"] == "thickness")


# -- the core: the board nearest the chosen thickness ------------------------------------------------------------


def test_a_chosen_thickness_builds_the_shops_board_of_it(cat: Catalog) -> None:
    plain = build(DesignSpec(option="PT-A"), cat)
    r = build(DesignSpec(option="PT-A", thickness={"top": 40}), cat)
    assert r.ok, r.errors
    assert top(r).thickness_mm == 40 and top(r).material.stock == "CP-58"
    assert fr13(r).status == "pass" and "40 mm" in fr13(r).summary
    assert fr13(plain) is None, "nothing chosen, nothing to report"
    # the thicker board costs more, and the legs get shorter so the table keeps its height
    assert r.purchase.totals["total"] > plain.purchase.totals["total"]
    assert r.assembly.height_mm == plain.assembly.height_mm


def test_a_thickness_the_wood_does_not_come_in_gets_the_nearest_board_and_says_so(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-A", thickness={"top": 18}), cat)
    assert r.ok
    assert top(r).thickness_mm == 20
    c = fr13(r)
    assert c.status == "warn" and "18 mm chosen" in c.summary and "so it is 20 mm" in c.summary


def test_the_cost_levels_name_the_board_they_fall_back_to(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-A", thickness={"top": 40}), cat)
    essential = next(t for t in r.tiers if t.id == "essential")
    assert essential.ok and any("40 mm" in f and "28 mm" in f for f in essential.fallbacks)


def test_only_choosable_roles_and_thicknesses_in_range_pass_validation(cat: Catalog) -> None:
    def errors(**th):
        return [e for e in validate(DesignSpec(option="PT-A", size_mark=2, tier="select", thickness=th), cat)
                if "hickness" in e or "role" in e]

    assert errors(top=40) == []
    assert any("outside 18-40 mm" in e for e in errors(top=60))
    assert any("cannot be chosen" in e for e in errors(legs=27))
    assert any("no part role" in e for e in errors(sides=27))


def test_a_fitting_that_needs_another_board_keeps_it_and_says_why(cat: Catalog) -> None:
    # cup hinges take thin doors: a thick front is refused with what to choose instead
    r = build(DesignSpec(option="CB-A", thickness={"fronts": 28}), cat)
    assert not r.ok and "Choose fronts" in r.errors[0]
    # hidden rods need a thick board: a thin choice is built thick enough, and the check says why
    r = build(DesignSpec(option="WS-A", thickness={"boards": 18}), cat)
    assert r.ok and r.assembly.parts_by_role("boards")[0].thickness_mm >= 26
    assert fr13(r).status == "warn" and "hidden rods need a board at least 26 mm thick" in fr13(r).summary


def test_every_board_of_a_cabinet_can_be_thicker(cat: Catalog) -> None:
    roles = ("sides", "shelves", "rails", "fronts", "drawer_box")
    r = build(DesignSpec(option="CB-B", thickness=dict.fromkeys(roles, 27)), cat)
    assert r.ok, r.errors
    for role in roles:
        assert {p.thickness_mm for p in r.assembly.parts_by_role(role)} == {27}, role


def test_a_thicker_top_takes_longer_tray_screws_through_it(cat: Catalog) -> None:
    r = build(DesignSpec(option="PT-A", tray="rim", thickness={"top": 40}), cat)
    assert r.ok, r.errors
    screws = {h.component for j in r.assembly.joints_by_kind("tray_fixing") for h in j.hardware if h.length_mm}
    assert screws == {"wood-screw-4x60"}
    guide = to_markdown(r.assembly, r.steps, "t")
    assert "4 x 60 mm" in guide and "4 x 45 mm" not in guide
    plain = build(DesignSpec(option="PT-A", tray="rim"), cat)
    assert {h.component for j in plain.assembly.joints_by_kind("tray_fixing") for h in j.hardware
            if h.length_mm} == {"wood-screw-4x45"}


# -- where a person chooses it -----------------------------------------------------------------------------------


def test_the_design_lists_the_thicknesses_on_offer(cat: Catalog) -> None:
    out = to_json(build(DesignSpec(option="PT-A"), cat), cat)
    assert out["thickness"]["top"] == {"now": 20, "chosen": None, "offered": [20, 26, 27, 40], "range": [18, 40]}
    assert "legs" not in out["thickness"]


def test_the_part_pane_offers_the_sold_thicknesses(cat: Catalog) -> None:
    e = thickness_edit(inspect(DesignSpec(option="PT-A"), "top", cat))
    assert [c["value"] for c in e["choices"]] == [20, 26, 27, 40]
    assert e["value"] == 20 and e["reset"] is None and "screws" in e["note"]
    p = preview(DesignSpec(option="PT-A"), "top", cat, edit="thickness", value=40)
    assert p["options"][0]["patch"] == {"thickness": {"top": 40}}
    # chosen: the pane offers the way back to the style's own board
    e = thickness_edit(inspect(DesignSpec(option="PT-A", thickness={"top": 40}), "top", cat))
    assert e["value"] == 40 and "20 mm" in e["reset"]["label"] and e["reset"]["patch"] == {"thickness": {}}
    # a thickness a fitting rules out is shown, but not offered as fitting
    board = to_json(build(DesignSpec(option="WS-A"), cat), cat)["parts"][0]["id"]
    e = thickness_edit(inspect(DesignSpec(option="WS-A"), board, cat))
    thin = [c for c in e["choices"] if c["value"] < 26]
    assert thin and all(not c["ok"] and "Hidden rods" in c["reason"] for c in thin)


def test_the_wood_step_asks_how_thick(cat: Catalog) -> None:
    data = step(DesignSpec(option="CB-B"), cat, "wood")
    s = next(s for s in data["sets"] if s["key"] == "thickness")
    assert s["question"] == "How thick should the shelves be?"
    assert [c["label"] for c in s["choices"]] == ["18 mm", "27 mm"]
    assert [c["current"] for c in s["choices"]] == [True, False]
    thick = s["choices"][1]
    assert thick["patch"] == {"thickness": {"shelves": 27}} and thick["focus"]
    assert all(p.startswith("shelf") for p in thick["focus"])


def test_the_api_names_the_range_per_role() -> None:
    info = TestClient(create_app()).get("/api/catalog").json()
    roles = next(o for o in info["options"] if o["id"] == "PT-A")["roles"]
    assert roles["top"]["thickness"] == [18, 40] and roles["legs"]["thickness"] is None


# -- the chat --------------------------------------------------------------------------------------------------


def test_the_chat_sets_a_thickness_and_takes_it_back(cat: Catalog) -> None:
    s = DesignSession(cat, DesignSpec(option="PT-A"))
    tool = next(t for t in tool_definitions(cat) if t["name"] == "set_thickness")
    args = {"boards": [{"role": "top", "thickness_mm": 40}], "note": "Dickere Platte"}
    assert "strict" not in tool and schema_errors(tool["input_schema"], args) == []
    out = run_tool(s, "set_thickness", args)
    assert out["applied"] and out["design"]["spec"]["thickness"] == {"top": 40}
    assert out["design"]["board_thickness"]["top"]["now_mm"] == 40
    out = run_tool(s, "set_thickness", {"boards": [{"role": "top", "thickness_mm": 0}]})
    assert out["design"]["spec"]["thickness"] == {} and out["design"]["board_thickness"]["top"]["now_mm"] == 20


def test_the_chat_is_told_what_cannot_be(cat: Catalog) -> None:
    s = DesignSession(cat, DesignSpec(option="PT-A"))
    with pytest.raises(ToolError, match="18-40 mm"):
        run_tool(s, "set_thickness", {"boards": [{"role": "top", "thickness_mm": 60}]})
    with pytest.raises(ToolError, match="cannot be chosen"):
        run_tool(s, "set_thickness", {"boards": [{"role": "sides", "thickness_mm": 27}]})


def test_all_sets_every_board_and_a_style_switch_keeps_what_fits(cat: Catalog) -> None:
    s = DesignSession(cat, DesignSpec(option="CB-B"))
    out = run_tool(s, "set_thickness", {"boards": [{"role": "all", "thickness_mm": 27}]})
    assert set(out["design"]["spec"]["thickness"].values()) == {27} and len(out["design"]["spec"]["thickness"]) == 5
    s = DesignSession(cat, DesignSpec(option="PT-A", thickness={"top": 27}))
    out = run_tool(s, "update_design", {"option": "PT-B"})
    assert out["design"]["spec"]["thickness"] == {"top": 27}


def test_thickness_cards_point_at_the_boards(cat: Catalog) -> None:
    s = DesignSession(cat, DesignSpec(option="CB-B"))
    event, reply = offer_choices(s, {"question": "Wie dick?", "choices": [
        {"label": "18 mm", "tool": "set_thickness", "input": {"boards": [{"role": "shelves", "thickness_mm": 18}]}},
        {"label": "27 mm", "tool": "set_thickness", "input": {"boards": [{"role": "shelves", "thickness_mm": 27}]}},
    ]})
    thin, thick = event["choices"]
    assert thin["current"] and not thick["current"]
    assert thick["patch"] == {"thickness": {"shelves": 27}} and thick["revert"] == {"thickness": {"shelves": None}}
    assert thick["focus"] and all(p.startswith("shelf") for p in thick["focus"])
    assert reply["shown"] == 2
