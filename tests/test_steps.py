"""The guided path: steps from catalog/steps.yaml, each with cards built for the design as it stands."""
from __future__ import annotations

import copy
import json

import pytest
from fastapi.testclient import TestClient

from furniture_configurator.api import create_app
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.spec import DesignSpec
from furniture_configurator.steps import open_steps, outline, step


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def with_patch(spec: dict, patch: dict) -> dict:
    """What the browser does with a card's change: fittings and species key by key, null removes a key."""
    out = dict(spec)
    for k, v in patch.items():
        if k in ("hardware", "species", "thickness") and isinstance(v, dict):
            merged = dict(out.get(k) or {})
            for sub, value in v.items():
                if value is None:
                    merged.pop(sub, None)
                else:
                    merged[sub] = value
            out[k] = merged
        else:
            out[k] = v
    return out


def styles(cat: Catalog) -> list[str]:
    return [o.id for o in cat.options.values() if o.design is not None]


def test_the_path_is_data_and_every_style_starts_and_ends_alike(cat: Catalog) -> None:
    order = [s["id"] for s in cat.steps["steps"]]
    assert order[0] == "piece" and order[-1] == "build"
    for oid in styles(cat):
        has = open_steps(oid, cat)
        alone = sum(cat.options[x].product == cat.options[oid].product for x in styles(cat)) == 1
        assert has[0] == ("size" if alone else order[0]), "no style to choose: the path starts with the size"
        assert has[-1] == order[-1]
        assert has == [s for s in order if s in has], "in the catalog's order"
        assert "size" in has and "wood" in has


def test_a_style_only_gets_the_steps_it_has_something_for(cat: Catalog) -> None:
    assert open_steps("PT-A", cat) == ["piece", "size", "layout", "wood", "details", "build"]
    assert "layout" not in open_steps("PT-B", cat)  # no drawers, no tray
    assert "details" not in open_steps("BN-C", cat)  # no shapes, no handles
    rail = outline(DesignSpec(option="BN-C"), cat)
    assert [s["id"] for s in rail] == [s["id"] for s in cat.steps["steps"]]
    assert {s["id"] for s in rail if not s["open"]} >= {"layout", "details"}


def test_no_step_is_empty_when_a_piece_starts(cat: Catalog) -> None:
    for oid in styles(cat):
        for sid in open_steps(oid, cat)[:-1]:
            assert step(DesignSpec(option=oid), cat, sid)["sets"], f"{oid} {sid}: nothing to choose"


def test_a_step_the_style_lacks_falls_back_to_the_first(cat: Catalog) -> None:
    assert step(DesignSpec(option="BN-C"), cat, "layout")["step"] == "piece"
    assert step(DesignSpec(option="PT-A"), cat, "nothing")["step"] == "piece"
    assert step(DesignSpec(option="PT-A"), cat)["step"] == "piece"


@pytest.mark.parametrize("oid", ["PT-A", "DK-A", "TB-A", "BN-A", "BN-C", "SL-A", "SH-A", "SH-B", "CB-A", "BD-A", "WS-A"])
def test_every_card_is_a_design_that_was_really_built(cat: Catalog, oid: str) -> None:
    spec = DesignSpec(option=oid)
    base = to_json(build(spec, cat), cat)["spec"]
    limit = cat.steps["max_cards"]
    asked = 0
    for sid in open_steps(oid, cat):
        data = step(spec, cat, sid)
        assert data["step"] == sid
        for s in data["sets"]:
            asked += 1
            cards = s["choices"]
            raw = next(x for st in cat.steps["steps"] if st["id"] == sid for x in st["sets"]
                       if (x.get("field") or x.get("joint") or x["kind"]) == s["key"])
            assert 2 <= len(cards) <= raw.get("max", limit)
            assert sum(c["current"] for c in cards) <= 1, f"{oid} {s['id']}: one card at most is the design as it is"
            assert len({c["label"] for c in cards}) == len(cards)
            for c in cards:
                assert c["id"] and c["label"]
                # a tap takes the card's design over: it builds to itself, with the checks the card names
                built = to_json(build(DesignSpec(**{k: v for k, v in c["spec"].items() if v is not None}), cat, tiers=False), cat)
                assert built["parts"], f"{oid} {s['id']} {c['label']}"
                assert built["spec"] == c["spec"], f"{oid} {s['id']} {c['label']}"
                assert built["ok"] == c["ok"]
                # and the change the card names leads from the design now to the card's
                assert with_patch(base, c["patch"]) == c["spec"]
                assert with_patch(c["spec"], c["revert"]) == base
                if c["current"]:
                    assert not c["delta"], "the ticked card costs what the design costs"
    assert asked >= 3


def test_cards_carry_a_second_line_where_the_step_says_so(cat: Catalog) -> None:
    size = step(DesignSpec(option="PT-A"), cat, "size")
    marks = next(s for s in size["sets"] if s["key"] == "marks")
    assert all(c["detail"].endswith(" cm high") for c in marks["choices"])
    presets = next(s for s in size["sets"] if s["key"] == "presets")
    assert all(" × " in c["detail"] and c["detail"].endswith(" cm") for c in presets["choices"])
    wood = step(DesignSpec(option="PT-A"), cat, "wood")
    tiers = next(s for s in wood["sets"] if s["key"] == "tiers")
    assert [c["label"] for c in tiers["choices"]] == [t.label for t in cat.materials.tiers]
    assert all(c["detail"] for c in tiers["choices"])  # the wood of the level, by name
    assert size["hint"] and wood["intro"]


def test_handles_are_offered_only_once_there_is_a_drawer(cat: Catalog) -> None:
    keys = lambda d: [s["key"] for s in d["sets"]]
    assert "knob" not in keys(step(DesignSpec(option="PT-A", drawers=0), cat, "details"))
    with_drawers = step(DesignSpec(option="PT-A", length_mm=1000, drawers=2), cat, "details")
    assert "knob" in keys(with_drawers)
    knobs = next(s for s in with_drawers["sets"] if s["key"] == "knob")
    other = next(c for c in knobs["choices"] if not c["current"])
    assert list(other["patch"]) == ["hardware"] and list(other["patch"]["hardware"]) == ["knob"]
    assert other["view"] == "front", "a handle is shown close up"


def test_a_tapped_card_becomes_the_current_one_and_its_row_keeps_its_pictures(cat: Catalog) -> None:
    spec = DesignSpec(option="PT-A", length_mm=1000)
    before = step(spec, cat, "layout")
    drawers = next(s for s in before["sets"] if s["key"] == "drawers")
    two = next(c for c in drawers["choices"] if c["label"] == "Two drawers")
    assert not two["current"] and two["delta"] > 0
    after = step(DesignSpec(**two["spec"]), cat, "layout")
    again = next(s for s in after["sets"] if s["key"] == "drawers")
    assert next(c for c in again["choices"] if c["current"])["label"] == "Two drawers"
    assert again["id"] == drawers["id"], "the same designs on the cards: the browser keeps their pictures"
    tray_before = next(s for s in before["sets"] if s["key"] == "tray")
    tray_after = next(s for s in after["sets"] if s["key"] == "tray")
    assert tray_after["id"] != tray_before["id"], "these cards now show the piece with its drawers"


def test_a_failing_design_still_gets_its_steps(cat: Catalog) -> None:
    spec = DesignSpec(option="SH-A", length_mm=1200, height_mm=1800)
    assert not build(spec, cat, tiers=False).ok
    data = step(spec, cat, "size")
    assert data["piece"]["ok"] is False
    assert data["sets"], "the way on is still offered"
    assert any(c["ok"] for s in data["sets"] for c in s["choices"]), "some card leads to a design that passes"


def test_the_api_serves_steps_and_the_catalog_names_them(cat: Catalog) -> None:
    client = TestClient(create_app())
    info = client.get("/api/catalog").json()
    assert [s["id"] for s in info["steps"]] == [s["id"] for s in cat.steps["steps"]]
    by_id = {o["id"]: o for o in info["options"]}
    assert by_id["PT-A"]["steps"] == open_steps("PT-A", cat)
    r = client.post("/api/design/steps?step=wood", json={"option": "DK-A"})
    assert r.status_code == 200
    data = r.json()
    assert data["step"] == "wood" and data["title"] == "Wood"
    assert [s["key"] for s in data["sets"]] == ["tiers", "thickness", "finishes"]
    assert json.dumps(data)  # plain JSON all the way down
    assert client.post("/api/design/steps", json={"option": "DK-A"}).json()["step"] == "piece"
    assert client.post("/api/design/steps?step=size", json={"option": "nope"}).status_code == 404


def test_the_steps_file_is_checked_with_the_catalog(cat: Catalog) -> None:
    assert cat._check_steps() == []
    broken = copy.copy(cat)
    broken.steps = copy.deepcopy(cat.steps)
    broken.steps["steps"][1]["sets"].append({"kind": "sliders", "question": "?"})
    broken.steps["steps"][2]["sets"].append({"kind": "count", "field": "wheels", "question": "Wheels?"})
    broken.steps["steps"][4]["sets"].append({"kind": "fittings", "joint": "zip", "question": "Zip?"})
    errors = " | ".join(broken._check_steps())
    assert "unknown kind sliders" in errors
    assert "no style has the control wheels" in errors
    assert "no style has the joint zip" in errors
