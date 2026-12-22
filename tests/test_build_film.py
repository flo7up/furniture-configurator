"""What the build film in the 3D view reads from the build steps: how the piece lies, and the buying step as data."""

from __future__ import annotations

import pytest

from furniture_configurator.catalog import Catalog
from furniture_configurator.design import DesignSpec, build, to_json

POSES = {"upright", "upside_down", "on_side", "hung"}


def _steps(cat: Catalog, **spec):
    r = build(DesignSpec(**spec), cat)
    assert r.ok, r.errors
    return r, {s.id: s for s in r.steps}


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


@pytest.mark.parametrize("option", ["PT-A", "PT-B", "DK-A", "BN-A", "BN-C", "SH-A", "CB-A", "BD-A", "WS-A", "WS-B"])
def test_every_step_says_how_the_piece_lies(cat, option):
    r, _ = _steps(cat, option=option)
    assert {s.pose for s in r.steps} <= POSES
    last = r.steps[-1]
    if last.pose == "upside_down":  # the glides go on first, and the step itself turns the piece over
        assert "turn" in " ".join(last.items).lower()
    else:
        assert last.pose == ("hung" if option.startswith("WS") else "upright")


def test_poses_follow_the_words_of_the_steps(cat):
    _, table = _steps(cat, option="PT-A")
    assert table["frame"].pose == table["top"].pose == "upside_down"
    _, cabinet = _steps(cat, option="CB-A")
    assert cabinet["carcass"].pose == "on_side" and cabinet["anchor"].pose == "upright"


def test_a_table_is_turned_over_before_its_drawers_go_in(cat):
    r, steps = _steps(cat, option="DK-A", drawers=2)
    ids = [s.id for s in r.steps]
    assert ids.index("turn-over") < ids.index("drawer-boxes") < ids.index("finish")
    turn, last = steps["turn-over"], steps["finish"]
    assert turn.pose == "upside_down" and steps["drawer-boxes"].pose == "upright"
    boxes = {p for m in r.assembly.movers for p in m.parts}
    assert boxes and not boxes & set(turn.show)  # no drawer is drawn before it is built
    # the glides moved with the turn: they are fitted once
    assert turn.joints and not last.joints and turn.items and last.items


def test_a_table_without_drawers_keeps_the_turn_in_its_last_step(cat):
    _, steps = _steps(cat, option="PT-A")
    assert "turn-over" not in steps and steps["finish"].joints


@pytest.mark.parametrize("option", ["PT-A", "CB-A", "WS-B"])
def test_the_buying_step_lists_every_part_once_and_the_whole_basket(cat, option):
    r, _ = _steps(cat, option=option)
    buy = to_json(r, cat)["steps"][0]
    rows = [row for c in buy["cuts"] for row in c["parts"]]
    assert sum(row["count"] for row in rows) == len(r.assembly.parts)
    assert all(row["marks"] and row["size"].endswith(" mm") for row in rows)
    # the tables stand for these items, which the web guide then leaves out
    n = len(buy["cuts"])
    assert all(c["board"] in item for c, item in zip(buy["cuts"], buy["items"], strict=False))
    assert not buy["items"][n].startswith("Also buy")
    also = [i for i in buy["items"] if i.startswith("Also buy: ")]
    assert len(also) == len(buy["buys"]) > 0
    assert all(b["name"] in i for b, i in zip(buy["buys"], also, strict=True))


def test_tip_over_is_said_in_words(cat):
    r, _ = _steps(cat, option="PT-A")
    lean = next(c for c in r.checks if c.title == "Tip-over when leaning")
    assert lean.measured.endswith("times the tipping force") and float(lean.measured.split()[0]) > 1.2
