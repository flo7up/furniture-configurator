"""Fittings the person picks: handles, soft-close hinges, wooden shelf pins (spec.hardware)."""
from __future__ import annotations

import pytest

from furniture_configurator.api import catalog_json
from furniture_configurator.assistant.tools import DesignSession, SpecChanges, options_overview, spec_fields
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.part_edits import inspect, preview
from furniture_configurator.spec import DesignSpec

HANDLES = ["CN-23", "CN-32", "CN-33", "CN-34", "CN-35", "CN-36", "CN-37"]
SHELF = {"option": "SH-B", "shelves": 5, "fronts": ["doors", "drawer", "flap_down", "open"]}
WIDE = {"option": "SH-B", "length_mm": 800, "height_mm": 1200, "width_mm": 350, "shelves": 4,
        "fronts": ["doors", "drawer", "drawer"]}


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def joints(r, kind: str) -> list:
    return [j for j in r.assembly.joints if j.kind == kind]


def bought(r) -> str:
    return " | ".join(ln.name for ln in r.purchase.lines)


@pytest.mark.parametrize("option", ["PT-A", "DK-A", "SH-B"])
def test_every_handle_builds_prices_and_has_its_own_build_text(cat, option):
    base = {"option": option, "drawers": 1 if option == "PT-A" else 2} if option != "SH-B" else SHELF
    texts = set()
    for cn in HANDLES:
        r = build(DesignSpec(**base, hardware={"knob": cn}), cat)
        assert r.ok, (cn, r.errors)
        assert {j.connection for j in joints(r, "knob")} == {cn}
        assert r.purchase.totals["total"] > 0
        step = " ".join(" ".join(s.items) for s in r.steps)
        texts.add(next(t for t in ("finger hole", "two screw holes", "Drill a hole") if t in step))
    assert texts == {"finger hole", "two screw holes", "Drill a hole"}


def test_a_finger_hole_buys_no_handle_and_needs_a_forstner_bit(cat):
    knob = build(DesignSpec(option="DK-A", drawers=2), cat)
    hole = build(DesignSpec(option="DK-A", drawers=2, hardware={"knob": "CN-37"}), cat)
    assert "Möbelknopf" in bought(knob) and "Möbelknopf" not in bought(hole)
    assert hole.purchase.totals["total"] < knob.purchase.totals["total"]
    assert any("Forstner bit 30 mm" in t for s in hole.steps for t in s.tools)


def test_a_bar_handle_is_one_per_wide_drawer_and_runs_along_it(cat):
    r = build(DesignSpec(**SHELF, hardware={"knob": "CN-32"}), cat)
    drawer = [j for j in joints(r, "knob") if j.parts == ["drawer-2-front"]]
    door = next(j for j in joints(r, "knob") if j.parts == ["door-1l"])
    assert len(drawer) == 1 and drawer[0].params["axis"] == "x" and drawer[0].params["length_mm"] == 141
    assert door.params["axis"] == "z"


def test_a_long_handle_on_a_low_door_is_refused_with_the_way_out(cat):
    spec = DesignSpec(option="SH-B", height_mm=480, shelves=3, fronts=["doors", "open"], hardware={"knob": "CN-32"})
    r = build(spec, cat)
    assert not r.ok and r.assembly is None
    assert "141 mm long" in r.errors[0] and "Pick a smaller handle" in r.errors[0]
    assert build(spec.model_copy(update={"hardware": {"knob": "CN-36"}}), cat).ok


def test_a_fitting_the_style_does_not_offer_is_refused_with_the_choices(cat):
    r = build(DesignSpec(option="PT-A", hardware={"knob": "CN-99"}), cat)
    assert not r.ok and "CN-37 (Finger hole)" in r.errors[0]
    assert "no joint 'knob'" in build(DesignSpec(option="PT-B", hardware={"knob": "CN-33"}), cat).errors[0]


def test_a_pick_beats_a_preference_and_says_so(cat):
    # "wooden parts" keeps the wooden knob ...
    auto = build(DesignSpec(option="DK-A", drawers=1, prefs=["wood"]), cat)
    assert {j.connection for j in joints(auto, "knob")} == {"CN-23"}
    # ... but the metal knob the person picked stays, and the report says why
    r = build(DesignSpec(option="DK-A", drawers=1, prefs=["wood"], hardware={"knob": "CN-36"}), cat)
    assert r.ok and {j.connection for j in joints(r, "knob")} == {"CN-36"}
    kept = to_json(r, cat)["preferences"]["kept"]
    assert any(k["joint"] == "knob" and "picked it yourself" in k["note"] for k in kept)


def test_soft_close_hinges_buy_mounting_plates_and_say_so(cat):
    r = build(DesignSpec(**SHELF, hardware={"door_hinge": "CN-39"}), cat)
    assert r.ok
    names = bought(r)
    assert "Sensys" in names and "Kreuzmontageplatte" in names
    doors = next(s for s in r.steps if "door" in s.title.lower())
    assert any("damper in each hinge" in t for t in doors.items)


def test_wooden_shelf_pins_drill_only_the_holes_used(cat):
    r = build(DesignSpec(option="SH-A", hardware={"loose_shelf": "CN-38"}), cat)
    assert r.ok and all(c.status != "fail" for c in r.checks)
    assert "Holzdübel" in bought(r) and "Bodenträger" not in bought(r)
    assert any("Drill only these holes" in t for s in r.steps for t in s.items)


def test_design_json_lists_the_fittings_to_choose(cat):
    j = to_json(build(DesignSpec(**SHELF, hardware={"knob": "CN-33"}), cat), cat)
    by = {h["joint"]: h for h in j["hardware"]}
    assert set(by) >= {"knob", "door_hinge", "drawer_runner"}
    assert by["knob"]["value"] == "CN-33" and by["knob"]["picked"] and by["knob"]["label"] == "Handles"
    assert [o["id"] for o in by["knob"]["options"]] == HANDLES
    assert all(o["blurb"] for o in by["knob"]["options"])
    assert not by["door_hinge"]["picked"] and by["door_hinge"]["count"] == 4
    opts = {o["id"]: o for o in catalog_json(cat)["options"]}
    assert opts["SH-A"]["hardware"] == {"loose_shelf": ["CN-20", "CN-38", "CN-40"], "wall": ["CN-21", "CN-42"]}
    assert opts["PT-B"]["hardware"] == {}


def test_clicking_a_door_offers_handles_and_hinges_for_the_whole_piece(cat):
    info = inspect(WIDE, "door-1l", cat)
    by = {e["id"]: e for e in info["edits"]}
    handle, hinge = by["hardware:knob"], by["hardware:door_hinge"]
    assert handle["control"] == "hardware" and handle["value"] == "CN-23" and handle["scope"].startswith("all ")
    finger = next(c for c in handle["choices"] if c["value"] == "CN-37")
    assert finger["delta"] < 0 and finger["blurb"] and finger["shape"] == "hole"
    assert next(c for c in hinge["choices"] if c["value"] == "CN-39")["delta"] > 0
    p = preview(WIDE, "door-1l", cat, edit="hardware:knob", value="CN-33")
    # counted in fronts: two knobs on a wide drawer become one pull, so "6 handles" would read wrong
    assert handle["scope"] == "all 4 fronts" and hinge["scope"] == "all 4 hinges"
    assert p["title"] == "Apply to the handles on all 4 fronts?"
    change = p["options"][0]["summary"]["changes"][0]
    assert change["role"] == "hardware:knob" and change["detail"] == "wooden knob → leather pull"
    assert change["label"] == "The handles on all 4 fronts"
    assert p["options"][0]["patch"] == {"hardware": {"knob": "CN-33"}}


def test_chat_picks_a_handle_keeps_it_across_styles_and_hands_it_back(cat):
    fields = spec_fields(cat)
    item = fields["hardware"]["anyOf"][0]["items"]
    assert "knob" in item["properties"]["joint"]["enum"] and "auto" in item["properties"]["fitting"]["enum"]
    styles = {o["id"]: o for p in options_overview(cat)["products"] for o in p["options"]}
    assert [f["id"] for f in styles["PT-A"]["fittings"]["knob"]] == HANDLES
    s = DesignSession(cat)
    s.apply(SpecChanges(option="PT-A", drawers=1), by="test")
    out = s.apply(SpecChanges.model_validate({"hardware": [{"joint": "knob", "fitting": "CN-33"}]}), by="test")
    assert out["applied"] and s.spec.hardware == {"knob": "CN-33"}
    assert {"joint": "knob", "label": "Handles", "now": "CN-33", "name": "Leather pull", "count": 1,
            "picked_by_person": True} in out["design"]["fittings"]
    s.apply(SpecChanges(option="DK-A"), by="test")  # the desk offers the same handles
    assert s.spec.hardware == {"knob": "CN-33"}
    s.apply(SpecChanges(option="SH-A"), by="test")  # an open shelf has none
    assert s.spec.hardware == {}
    s.apply(SpecChanges(option="PT-A", drawers=1), by="test")
    s.apply(SpecChanges.model_validate({"hardware": [{"joint": "knob", "fitting": "CN-36"}]}), by="test")
    s.apply(SpecChanges.model_validate({"hardware": [{"joint": "knob", "fitting": "auto"}]}), by="test")
    assert s.spec.hardware == {}


def test_strict_tool_schemas_stay_inside_the_union_limit(cat):
    from furniture_configurator.assistant.tools import tool_definitions

    def unions(schema) -> int:
        if isinstance(schema, dict):
            own = 1 if "anyOf" in schema or isinstance(schema.get("type"), list) else 0
            return own + sum(unions(v) for v in schema.values())
        if isinstance(schema, list):
            return sum(unions(v) for v in schema)
        return 0

    assert sum(unions(t["input_schema"]) for t in tool_definitions(cat) if t.get("strict")) <= 16


def test_strict_tool_schemas_stay_inside_the_grammar_size_that_worked(cat):
    # The API compiles all strict schemas into one grammar and refuses it past an unstated size
    # ("The compiled grammar is too large"). Mocked tests cannot see that, so keep the strict schemas,
    # without descriptions, at or below 3064 bytes: the largest set a real chat turn on the demo accepted.
    # 3485 bytes was refused. Put new options in a non-strict tool instead.
    import json

    from furniture_configurator.assistant.tools import tool_definitions

    def bare(schema):
        if isinstance(schema, dict):
            return {k: bare(v) for k, v in schema.items() if k != "description"}
        if isinstance(schema, list):
            return [bare(v) for v in schema]
        return schema

    size = sum(len(json.dumps(bare(t["input_schema"]), separators=(",", ":")))
               for t in tool_definitions(cat) if t.get("strict"))
    assert size <= 3064, size
