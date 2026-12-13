"""The calm-and-clear round: one-tap fixes, the start gallery, plain words, one note per specialist."""
from __future__ import annotations

import json

import pytest

from furniture_configurator.assistant import team
from furniture_configurator.assistant.agent import SYSTEM
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.fixes import suggest
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def passes(spec: DesignSpec, cat: Catalog) -> bool:
    try:
        return build(spec, cat, tiers=False).ok
    except ValueError:
        return False


# -- one-tap fixes -----------------------------------------------------------------------------------


def test_a_passing_design_needs_no_fix(cat: Catalog) -> None:
    assert suggest(DesignSpec(option="PT-A"), cat) == []


def test_a_sagging_shelf_gets_a_narrower_width_or_a_second_column(cat: Catalog) -> None:
    spec = DesignSpec(option="SH-A", length_mm=1200, height_mm=1800)
    assert not passes(spec, cat)
    fixes = suggest(spec, cat)
    assert 1 <= len(fixes) <= 3
    by_key = {next(iter(f["patch"])): f for f in fixes}
    assert by_key["columns"]["patch"] == {"columns": 2}
    width = by_key["length_mm"]["patch"]["length_mm"]
    # the widest width that passes, to the step: one step wider fails again
    assert passes(spec.model_copy(update={"length_mm": width}), cat)
    assert not passes(spec.model_copy(update={"length_mm": width + 10}), cat)
    assert by_key["length_mm"]["label"] == f"Width {width} mm instead of 1200"


@pytest.mark.parametrize("values", [
    {"option": "SH-A", "length_mm": 1200, "height_mm": 1800},
    {"option": "PT-B", "sit_on": True},
    {"option": "TB-A", "length_mm": 2000, "width_mm": 400},
    {"option": "DK-A", "length_mm": 800, "drawers": 3},
])
def test_every_offered_fix_really_passes_and_has_a_price(cat: Catalog, values: dict) -> None:
    spec = DesignSpec(**values)
    assert not passes(spec, cat)
    fixes = suggest(spec, cat)
    assert fixes, "a way out should be found"
    for f in fixes:
        assert len(f["patch"]) == 1  # one change, so one tap and one undo
        assert passes(spec.model_copy(update=f["patch"]), cat), f["label"]
        assert f["total"] > 0 and f["currency"] == "CHF"
        assert "_" not in f["label"]  # words, not field names


def test_fixes_are_served_for_a_failing_design() -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from furniture_configurator.api import create_app

    client = TestClient(create_app())
    j = client.post("/api/design/fixes", json={"option": "SH-A", "length_mm": 1200, "height_mm": 1800}).json()
    assert {next(iter(f["patch"])) for f in j["fixes"]} == {"length_mm", "columns"}
    assert client.post("/api/design/fixes", json={"option": "PT-A"}).json() == {"fixes": []}


def test_the_drawer_stop_settles_so_a_long_table_with_one_drawer_builds(cat: Catalog) -> None:
    # one round of shortening the travel used to stop a step short of what the tip-over check asks
    r = build(DesignSpec(option="PT-A", length_mm=1000, width_mm=600, drawers=1), cat, tiers=False)
    assert r.ok, [c.title for c in r.checks if c.status == "fail"]


# -- the start gallery -------------------------------------------------------------------------------


def test_each_product_names_the_design_its_gallery_card_starts_from() -> None:
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from furniture_configurator.api import create_app

    j = TestClient(create_app()).get("/api/catalog").json()
    options = {o["id"]: o for o in j["options"]}
    for p in j["products"]:
        start = p["start"]
        assert options[start["option"]]["product"] == p["id"]
        assert start["from_total"] > 0 and start["currency"] == "CHF"
        assert start["length_mm"] > 0 and start["width_mm"] > 0 and start["height_mm"] > 0


# -- plain words -------------------------------------------------------------------------------------


@pytest.mark.parametrize("option", ["PT-A", "PT-B", "DK-A", "BN-A", "SL-A"])
def test_a_design_speaks_of_age_groups_not_size_marks(cat: Catalog, option: str) -> None:
    # everything the app shows of a design: checks, measurements, shopping list, manual
    shown = json.dumps(to_json(build(DesignSpec(option=option), cat), cat))
    assert "size mark" not in shown.lower()


# -- the chat ----------------------------------------------------------------------------------------


def test_each_specialist_leaves_one_note() -> None:
    assert team.NOTES_EACH == 1
    assert "Exactly one note" in team.ADVICE_SCHEMA["properties"]["notes"]["description"]


def test_the_lead_is_told_to_be_brief_offer_next_steps_and_review_on_request() -> None:
    assert "at most 60 words" in SYSTEM
    assert 'starting with ">> "' in SYSTEM
    assert "needs no team review" in SYSTEM
    assert 'never an id (PT-A, CN-33, SF-04) or "size mark"' in SYSTEM
