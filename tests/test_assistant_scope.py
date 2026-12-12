"""The chat assistant can reach every feature: drawers, fronts, storage benches and build preferences."""
from __future__ import annotations

import pytest

from furniture_configurator.assistant.agent import SYSTEM
from furniture_configurator.assistant.tools import DesignSession, SpecChanges, options_overview, spec_fields
from furniture_configurator.catalog import Catalog
from furniture_configurator.evals.suite import Case, check, load_cases


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


def test_tool_inputs_cover_drawers_fronts_and_preferences(cat):
    fields = spec_fields(cat)
    assert {"drawers", "drawer_travel_mm", "fronts", "prefs"} <= set(fields)
    assert {"BN-C", "BN-D", "SH-B"} <= set(fields["option"]["anyOf"][0]["enum"])
    for word in ("drawers", "fronts", "prefs", "Storage"):
        assert word in SYSTEM


def test_options_overview_lists_every_control_with_fronts_and_lid(cat):
    styles = {o["id"]: o for p in options_overview(cat)["products"] for o in p["options"]}
    assert styles["PT-A"]["controls"]["drawers"] == [0, 3]
    assert "drawers" not in styles["PT-B"]["controls"]
    assert "fronts" in styles["SH-B"]["controls"]
    assert styles["SH-B"]["fronts"] == ["open", "doors", "drawer", "flap_down", "flap_up"]
    assert styles["BN-C"]["lid"] == "lift_off" and styles["BN-D"]["lid"] == "hinged"


def test_chat_adds_drawers_to_the_demo_table(cat):
    s = DesignSession(cat)
    s.apply(SpecChanges(option="PT-A", size_mark=2, length_mm=800, width_mm=600, tier="premium"), by="test")
    out = s.apply(SpecChanges(drawers=1), by="test")
    assert out["applied"] and out["design"]["buildable"]
    assert s.spec.drawers == 1


def test_eval_cases_load_and_check_the_new_expectations(cat):
    ids = {c.id for c in load_cases()}
    assert {"drawers-under-play-table", "shelf-doors-and-drawer", "storage-bench-toys", "drawers-wood-only"} <= ids
    case = Case(id="x", brief="b", expect={"drawers": [1, 3], "fronts_include": ["doors"], "prefs_include": ["wood"]})
    gen = {"design": {"spec": {"drawers": 2, "fronts": ["open", "doors"], "prefs": ["wood"]}}}
    assert all(r["ok"] for r in check(case, gen))
    gen = {"design": {"spec": {"drawers": None, "fronts": ["open"], "prefs": []}}}
    results = {r["name"]: r["ok"] for r in check(case, gen)}
    assert not results["Drawers 1-3"] and not results["Fronts include doors"]
    assert not results["Build settings include wood"]
