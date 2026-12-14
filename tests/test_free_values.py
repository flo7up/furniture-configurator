"""Values of one's own for settings the part pane offers as a few values: a rim height between the shop's strips,
a table or seat at a height of its own instead of its age group's.

Nothing here calls the Claude API.
"""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from furniture_configurator.api import create_app
from furniture_configurator.assistant.tools import DesignSession, SpecChanges, run_tool
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build
from furniture_configurator.instructions import to_markdown
from furniture_configurator.part_edits import PartError, inspect, preview
from furniture_configurator.spec import DesignSpec, free_height
from furniture_configurator.steps import step


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


RIM = {"option": "PT-A", "tray": "rim", "length_mm": 1000, "width_mm": 600, "species": {"rim": "Buche"}}


def edit(info: dict, edit_id: str) -> dict:
    return next(e for e in info["edits"] if e["id"] == edit_id)


def check(r, title: str):
    return next((c for c in r.checks if c.title == title), None)


# -- a rim between the shop's strips ------------------------------------------------------------------------------


def test_the_rim_height_offers_the_shops_strips_and_any_height_between(cat: Catalog) -> None:
    e = edit(inspect(RIM, "rim-1", cat), "rim_height_mm")
    assert [c["value"] for c in e["choices"]] == [40, 55]
    free = e["free"]
    # from what the screws through the top need to the highest beech strip the shop has
    assert 25 <= free["min"] < 40 and free["max"] == 55 and free["step"] == 1 and free["value"] is None
    assert "40 and 55 mm" in e["note"] and "sawn down" in e["note"]
    assert "_free" not in e  # how a value is turned into a change stays on the server


def test_a_rim_between_the_strips_is_sawn_down_from_the_next_higher_one(cat: Catalog) -> None:
    pv = preview(RIM, "rim-1", cat, edit="rim_height_mm", value=48, free=True)
    first = pv["options"][0]
    assert first["patch"] == {"rim_height_mm": 48}
    assert first["summary"]["changes"][0]["detail"] == "height 40 → 48 mm"
    r = build(DesignSpec(**{**RIM, "rim_height_mm": 48}), cat)
    assert r.ok, r.errors
    rim = [p for p in r.assembly.parts if p.role == "rim"]
    assert {p.width_mm for p in rim} == {48}
    assert r.assembly.materials["rim"].width_mm == 55  # bought as the 55 mm strip
    assert r.assembly.analysis["tray"]["rim_stock_mm"] == 55
    # priced as the strip that is bought: the same as the 55 mm rim
    same = build(DesignSpec(**{**RIM, "rim_height_mm": 55}), cat)
    assert r.purchase.totals["total"] == pytest.approx(same.purchase.totals["total"])
    guide = to_markdown(r.assembly, r.steps, "t")
    assert "down from 55 mm to 48 mm" in guide and "Jigsaw" in guide
    assert "down from" not in to_markdown(same.assembly, same.steps, "t")  # a rim the shop has needs no sawing


def test_the_pane_shows_a_rim_of_its_own_as_the_free_value(cat: Catalog) -> None:
    e = edit(inspect({**RIM, "rim_height_mm": 48}, "rim-2", cat), "rim_height_mm")
    assert e["free"]["value"] == 48 and e["value"] == 48
    back = preview({**RIM, "rim_height_mm": 48}, "rim-2", cat, edit="rim_height_mm", value=40)
    assert back["options"][0]["patch"] == {"rim_height_mm": 40}


def test_a_free_value_stays_within_what_can_be_built(cat: Catalog) -> None:
    high = preview(RIM, "rim-1", cat, edit="rim_height_mm", value=70, free=True)
    assert high["options"][0]["patch"] == {"rim_height_mm": 55}  # the highest beech strip
    low = preview(RIM, "rim-1", cat, edit="rim_height_mm", value=5, free=True)
    assert low["options"][0]["patch"]["rim_height_mm"] >= 25
    with pytest.raises(PartError, match="needs a number"):
        preview(RIM, "rim-1", cat, edit="rim_height_mm", value="high", free=True)
    with pytest.raises(PartError, match="only its choices"):
        preview(RIM, "rim-1", cat, edit="tray_compartments", value=2, free=True)


def test_a_rim_higher_than_any_strip_in_that_wood_says_how_high_it_can_go(cat: Catalog) -> None:
    r = build(DesignSpec(**{**RIM, "rim_height_mm": 58}), cat)
    assert not r.ok and "55 mm at most" in r.errors[0]


def test_the_rim_is_as_high_as_chosen_in_every_wood(cat: Catalog) -> None:
    # spruce strips are 40 and 60 mm: a 55 mm rim is the 60 mm strip sawn down, not a 60 mm rim
    r = build(DesignSpec(**{**RIM, "species": {"rim": "Fichte"}, "rim_height_mm": 55}), cat)
    assert r.ok, r.errors
    assert {p.width_mm for p in r.assembly.parts if p.role == "rim"} == {55}
    assert r.assembly.materials["rim"].width_mm == 60


def test_the_chat_can_set_a_rim_of_its_own(cat: Catalog) -> None:
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="PT-A"), by="test")
    out = run_tool(s, "set_play_top", {"tray": "rim", "compartments": -1, "rim_height_mm": 48, "note": ""})
    assert out["applied"], out
    assert s.spec.rim_height_mm == 48


# -- a height of its own instead of the age group's ----------------------------------------------------------------


def test_styles_sized_by_age_also_take_a_height_of_their_own(cat: Catalog) -> None:
    by_age = [o.id for o in cat.options.values() if o.design and o.design.height_from in ("table", "seat")
              and len(o.design.size_marks) > 1]
    assert by_age and all(free_height(cat.options[oid].design) for oid in by_age)
    # a style whose height is one of its controls (the dining table) is not sized by age
    assert not free_height(cat.options["TB-A"].design)


def test_a_table_at_a_height_of_its_own_is_built_there_and_checked_against_its_age(cat: Catalog) -> None:
    near = build(DesignSpec(option="PT-A", size_mark=2, height_mm=560), cat)
    assert near.ok, near.errors
    assert near.assembly.height_mm == 560
    c = check(near, "Table height for the age")
    assert c.status == "pass" and c.rule == "FR-04" and "530 mm" in c.summary
    table = next(m for m in near.assembly.measurements if m.id == "table_height")
    assert table.value_mm == 560 and "own height" in table.note and "530 mm" in table.note
    # nearer the next age group's height: a warning that names it
    far = build(DesignSpec(option="PT-A", size_mark=2, height_mm=600), cat)
    c = check(far, "Table height for the age")
    assert c.status == "warn" and "6-7 years" in c.summary and "6-7 years" in c.fix
    # the knees still decide how low it can go (FR-01)
    low = build(DesignSpec(option="PT-A", size_mark=4, height_mm=520), cat)
    assert check(low, "Knee room").status == "fail"
    # without a height of its own nothing changes
    plain = build(DesignSpec(option="PT-A", size_mark=2), cat)
    assert plain.assembly.height_mm == 530 and check(plain, "Table height for the age") is None


def test_a_bench_at_a_seat_height_of_its_own(cat: Catalog) -> None:
    r = build(DesignSpec(option="BN-A", size_mark=3, height_mm=330), cat)
    assert r.ok, r.errors
    assert r.assembly.height_mm == 330
    c = check(r, "Seat height for the age")
    assert c.status == "pass" and "350 mm" in c.summary
    seat = next(m for m in r.assembly.measurements if m.id == "seat_height")
    assert seat.value_mm == 330
    matching = next(m for m in r.assembly.measurements if m.id == "table_height")
    assert matching.value_mm == 590  # the table that goes with it stays the age group's


def test_a_leg_takes_a_length_of_its_own_through_the_table_height(cat: Catalog) -> None:
    spec = {"option": "PT-A", "size_mark": 2}
    e = edit(inspect(spec, "leg-1", cat), "length")
    assert e["control"] == "size_mark" and e["free"]["value"] is None
    leg = e["value_label"]
    assert e["free"]["min"] < int(leg.split()[0]) < e["free"]["max"]
    pv = preview(spec, "leg-1", cat, edit="length", value=480, free=True)
    first = pv["options"][0]
    assert set(first["patch"]) == {"height_mm"} and pv["title"] == "Apply to all 4 legs?"
    r = build(DesignSpec(**{**spec, **first["patch"]}), cat)
    assert {round(p.length_mm) for p in r.assembly.parts if p.role == "legs"} == {480}
    # the pane shows it as the free value; an age group's choice brings that age's height back
    again = edit(inspect({**spec, **first["patch"]}, "leg-1", cat), "length")
    assert again["free"]["value"] == 480 and "of its own" in again["note"]
    age = next(c for c in again["choices"] if c["value"] == 3)
    assert age["patch"] == {"size_mark": 3, "height_mm": None}


def test_a_size_mark_sent_as_a_choice_is_never_read_as_a_length(cat: Catalog) -> None:
    with pytest.raises(PartError, match="not a choice"):
        preview({"option": "PT-A"}, "leg-1", cat, edit="length", value=9)


def test_another_age_group_brings_its_own_height_back(cat: Catalog) -> None:
    s = DesignSession(cat=cat)
    s.apply(SpecChanges(option="PT-A", height_mm=560), by="test")
    assert s.spec.height_mm == 560
    s.apply(SpecChanges(size_mark=3), by="test")
    assert s.spec.height_mm is None
    # the guided path's age cards do the same
    sizes = step(DesignSpec(option="PT-A", height_mm=560), cat, "size")
    marks = [c for qs in sizes["sets"] for c in qs["choices"] if "size_mark" in c["patch"]]
    assert marks and all(c["spec"].get("height_mm") is None for c in marks)


def test_the_api_takes_a_value_of_its_own() -> None:
    client = TestClient(create_app())
    body = {"spec": RIM, "part": "rim-1", "edit": "rim_height_mm", "value": 48, "free": True}
    r = client.post("/api/part/preview", json=body)
    assert r.status_code == 200 and r.json()["options"][0]["patch"] == {"rim_height_mm": 48}
    r = client.post("/api/part/preview", json={**body, "free": False})
    assert r.status_code == 400 and "not a choice" in r.json()["detail"]


def test_a_size_typed_into_the_pane_is_kept_to_the_millimetre(cat: Catalog) -> None:
    pv = preview({"option": "PT-A"}, "top", cat, edit="length", value=1073)
    assert pv["options"][0]["patch"] == {"length_mm": 1073}
