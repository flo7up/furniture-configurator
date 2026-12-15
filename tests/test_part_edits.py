"""The part pane: what a click on a part offers to change, and what a change does before it is applied."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from furniture_configurator.api import create_app
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build
from furniture_configurator.part_edits import PartError, inspect, preview
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


TABLE = {"option": "PT-A", "tier": "essential"}


def edit(info: dict, edit_id: str) -> dict:
    return next(e for e in info["edits"] if e["id"] == edit_id)


def test_a_leg_offers_its_length_by_age_its_section_inset_and_wood(cat: Catalog) -> None:
    info = inspect(TABLE, "leg-1", cat)
    assert info["part"]["group"]["count"] == 4 and info["part"]["group"]["many"] == "legs"
    length = edit(info, "length")
    assert length["control"] == "size_mark" and length["kind"] == "choice" and length["group"]
    marks = cat.options["PT-A"].design.size_marks
    assert [c["value"] for c in length["choices"]] == marks
    heights = [int(c["label"].split()[0]) for c in length["choices"]]
    assert heights == sorted(heights) and all(c["note"].startswith("age") for c in length["choices"])
    section = edit(info, "section")
    assert section["control"] == "leg_section_mm" and section["value_label"].endswith("mm")
    assert edit(info, "leg_inset_mm")["kind"] == "number"
    wood = edit(info, "species")
    assert {c["value"] for c in wood["choices"]} == {s.id for s in cat.materials.species}
    assert any(not c["ok"] and c["reason"] for c in wood["choices"])  # a species not stocked as legs says why


def test_one_leg_taller_asks_to_apply_to_all_four(cat: Catalog) -> None:
    p = preview(TABLE, "leg-2", cat, edit="length", value=3)
    assert p["title"] == "Apply to all 4 legs?" and "same length" in p["why"]
    [only] = p["options"]
    assert only["label"] == "All 4 legs" and only["patch"] == {"size_mark": 3}
    s = only["summary"]
    assert s["group"] and set(s["focus"]) >= {"leg-1", "leg-2", "leg-3", "leg-4"}
    assert s["changes"][0]["label"] == "All 4 legs" and s["changes"][0]["detail"].startswith("height ")
    assert s["dims"] and s["dims"][0].startswith("Height ")
    assert s["checks"]["verdict"] == "pass" and s["price"]["after"] is not None
    # the patch builds the design the summary describes
    after = build(DesignSpec(**{**TABLE, **only["patch"]}), cat)
    assert after.ok and after.assembly.height_mm > build(DesignSpec(**TABLE), cat).assembly.height_mm


def test_moving_the_legs_in_is_a_group_change_too(cat: Catalog) -> None:
    p = preview(TABLE, "leg-1", cat, edit="leg_inset_mm", value=40)
    assert p["title"] == "Apply to all 4 legs?" and p["options"][0]["patch"] == {"leg_inset_mm": 40}
    assert p["options"][0]["summary"]["changes"][0]["detail"].startswith("moved ")


def test_a_size_typed_on_an_apron_becomes_the_table_size_it_needs(cat: Catalog) -> None:
    info = inspect(TABLE, "apron-3", cat)
    length = edit(info, "length")
    assert length["control"] == "length_mm" and length["kind"] == "number"
    assert length["note"] == "Changes the table's length."
    target = length["value"] + 100
    p = preview(TABLE, "apron-3", cat, edit="length", value=target)
    patch = p["options"][0]["patch"]
    after = build(DesignSpec(**{**TABLE, **patch}), cat)
    apron = next(x for x in after.assembly.parts if x.id == "apron-3")
    assert abs(apron.length_mm - target) <= cat.part_edits["step_mm"]
    s = p["options"][0]["summary"]
    assert any(c["label"] == "Top" for c in s["changes"]) and s["dims"][0].startswith("Length ")


def test_the_top_has_no_group_and_its_own_length(cat: Catalog) -> None:
    p = preview(TABLE, "top", cat, edit="length", value=1000)
    assert p["title"] == "Apply this change?" and not p["why"]
    assert p["options"][0]["label"] == "Apply" and p["options"][0]["patch"] == {"length_mm": 1000}
    assert edit(inspect(TABLE, "top", cat), "length")["note"] == ""  # the top is the length itself
    with pytest.raises(PartError):
        preview(TABLE, "top", cat, edit="length", value="long")


def test_wood_for_the_legs_or_the_whole_table(cat: Catalog) -> None:
    p = preview(TABLE, "leg-1", cat, edit="species", value="Eiche")
    main, whole = p["options"]
    assert main["label"] == "All 4 legs" and main["patch"] == {"species": {"legs": "Eiche"}}
    assert whole["label"] == "The whole table" and whole["scope"] == "all"
    assert whole["patch"]["species"]["legs"] == "Eiche" and len(whole["patch"]["species"]) > 1
    assert "spruce → oak" in main["summary"]["changes"][0]["detail"]
    assert whole["summary"]["price"]["delta"] > main["summary"]["price"]["delta"] > 0


def test_a_door_changes_its_compartment_or_every_compartment_with_doors(cat: Catalog) -> None:
    shelf = {"option": "SH-B", "fronts": ["doors", "doors", "drawer"]}
    info = inspect(shelf, "door-2l", cat)
    front = edit(info, "front")
    assert front["label"] == "Compartment 2" and front["value"] == "doors"
    assert edit(info, "width")["label"] == "Height" and edit(info, "length")["label"] == "Width"
    p = preview(shelf, "door-2l", cat, edit="front", value="flap_down")
    only, both = p["options"]
    assert only["label"] == "Only compartment 2" and both["label"] == "Both compartments with doors"
    assert only["patch"]["fronts"] == ["doors", "flap_down", "drawer"]
    assert both["patch"]["fronts"] == ["flap_down", "flap_down", "drawer"]
    assert p["title"].startswith("Only compartment 2, or both")
    assert {c["detail"] for c in only["summary"]["changes"]} == {"removed", "added"}


def test_suggestions_are_built_and_checked(cat: Catalog) -> None:
    info = inspect(TABLE, "leg-1", cat)
    assert 0 < len(info["suggestions"]) <= cat.part_edits["suggestions"]
    for s in info["suggestions"]:
        assert s["summary"]["checks"]["verdict"] in ("pass", "warn")
        assert build(DesignSpec(**{**TABLE, **s["patch"]}), cat).ok
    # a drawer's suggestions never take the drawer away
    drawer = inspect({**TABLE, "drawers": 1}, "drawer-1-front", cat)
    assert all("drawers" not in s["patch"] for s in drawer["suggestions"])


def test_a_failing_design_gets_fixes_first(cat: Catalog) -> None:
    sagging = {"option": "SH-A", "length_mm": 900, "tier": "essential"}
    info = inspect(sagging, "shelf-2", cat)
    assert info["verdict"] == "fail" and info["suggestions"]
    for s in info["suggestions"]:
        assert s["reason"] == "Passes the shelf sag check"
        assert build(DesignSpec(**{**sagging, **s["patch"]}), cat).ok


def test_every_part_of_every_style_can_be_inspected(cat: Catalog) -> None:
    for oid, option in cat.options.items():
        if option.design is None:
            continue
        spec = {"option": oid}
        result = build(DesignSpec(**spec), cat, tiers=False)
        seen: set[str] = set()
        for part in result.assembly.parts:
            if part.role in seen:
                continue
            seen.add(part.role)
            info = inspect(spec, part.id, cat)
            ids = [e["id"] for e in info["edits"]]
            # the wood last, and the board's thickness after it where the part can take another
            assert ids[-1] == "species" or ids[-2:] == ["species", "thickness"], (oid, part.id)
            for e in info["edits"]:
                assert e["label"] and e["kind"] in ("number", "choice"), (oid, part.id, e)


def test_bad_requests_say_what_is_wrong(cat: Catalog) -> None:
    with pytest.raises(PartError, match="no part"):
        inspect(TABLE, "leg-9", cat)
    with pytest.raises(PartError, match="Not a valid change"):
        preview(TABLE, "leg-1", cat, patch={"bogus": 1})
    with pytest.raises(PartError, match="not a choice"):
        preview(TABLE, "leg-1", cat, edit="length", value=9)
    with pytest.raises(PartError):
        inspect({"option": "PT-A", "length_mm": 5000}, "top", cat)


def test_part_endpoints() -> None:
    client = TestClient(create_app())
    r = client.post("/api/part", json={"spec": TABLE, "part": "leg-1"})
    assert r.status_code == 200 and r.json()["part"]["name"] == "Leg, front left"
    r = client.post("/api/part/preview", json={"spec": TABLE, "part": "leg-1", "edit": "length", "value": 3})
    assert r.status_code == 200 and r.json()["title"] == "Apply to all 4 legs?"
    r = client.post("/api/part/preview", json={"spec": TABLE, "part": "leg-1", "patch": {"leg_inset_mm": 30}})
    assert r.status_code == 200 and r.json()["options"][0]["patch"] == {"leg_inset_mm": 30}
    assert client.post("/api/part", json={"spec": TABLE, "part": "nope"}).status_code == 400
