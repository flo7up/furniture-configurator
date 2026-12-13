"""The room the 3D view shows a piece in: settings kept inside room.yaml, fit notes, the chat's set_room tool
and the <room> block. Every Claude API call here is answered by a local mock."""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

from furniture_configurator.api import catalog, create_app
from furniture_configurator.assistant.tools import (
    DesignSession,
    SpecChanges,
    run_tool,
    schema_errors,
    tool_definitions,
)
from furniture_configurator.room import piece_box, place_for, resolve, room_fit


@pytest.fixture(scope="module")
def cat() -> Any:
    return catalog()


def box(length: float, width: float, top: float) -> dict[str, float]:
    return {"length_mm": length, "width_mm": width, "top_mm": top}


def room(cat: Any, **values: Any) -> dict[str, Any]:
    return resolve(values, cat)


def texts(fit: dict[str, Any], status: str) -> list[str]:
    return [n["text"] for n in fit["notes"] if n["status"] == status]


def test_settings_fall_back_to_the_defaults_and_stay_inside_the_limits(cat: Any) -> None:
    d = cat.room["default"]
    r = resolve(None, cat)
    assert r == {"on": True, "width_mm": d["width_mm"], "depth_mm": d["depth_mm"], "height_mm": d["height_mm"],
                 "place": "auto", "floor": d["floor"], "walls": d["walls"]}
    hi = cat.room["limits"]["height_mm"][1]
    odd = resolve({"height_mm": 99_999, "width_mm": 10, "depth_mm": 3333, "floor": "lava", "place": "roof"}, cat)
    assert odd["height_mm"] == hi and odd["width_mm"] == cat.room["limits"]["width_mm"][0]
    assert odd["depth_mm"] == 3330  # whole centimetres
    assert odd["floor"] == d["floor"] and odd["place"] == "auto"


def test_each_kind_of_piece_stands_where_it_usually_does(cat: Any) -> None:
    assert place_for("auto", "carcass", "shelf", cat) == "wall"
    assert place_for("auto", "table", "desk", cat) == "wall"
    assert place_for("auto", "table", "play-table", cat) == "middle"
    assert place_for("auto", "bed", "bed", cat) == "wall"
    assert place_for("left", "table", "play-table", cat) == "left"
    assert place_for("middle", "wall", "wall-shelf", cat) == "wall"  # a wall shelf never stands free


def test_a_piece_that_is_too_big_does_not_fit(cat: Any) -> None:
    fit = room_fit(room(cat, width_mm=2000, height_mm=2400), "carcass", "cabinet", box(2400, 600, 2500), cat)
    assert not fit["fits"] and fit["status"] == "fail"
    fails = texts(fit, "fail")
    assert any("along the wall" in t for t in fails) and any("ceiling" in t for t in fails)
    assert not texts(fit, "pass")  # no "free in front" once it does not fit at all


def test_a_tall_cabinet_that_cannot_be_tipped_up_is_built_standing(cat: Any) -> None:
    # 2200 tall, 600 deep: the corner sweeps hypot(2200, 600) = 2280 mm on the way up
    tight = room_fit(room(cat, height_mm=2280), "carcass", "cabinet", box(1000, 600, 2200), cat)
    assert tight["fits"] and tight["status"] == "warn"
    assert any("standing up" in t and "2.28 m" in t for t in texts(tight, "warn"))
    roomy = room_fit(room(cat, height_mm=2400), "carcass", "cabinet", box(1000, 600, 2200), cat)
    assert roomy["status"] == "pass" and not texts(roomy, "warn")
    # tables are not built lying down
    table = room_fit(room(cat, height_mm=2000), "table", "table", box(1800, 900, 1990), cat)
    assert not any("standing up" in t for t in texts(table, "warn"))


def test_free_floor_depends_on_where_it_stands(cat: Any) -> None:
    r = room(cat, width_mm=3000, depth_mm=2000)
    wall = room_fit({**r, "place": "wall"}, "carcass", "cabinet", box(1000, 600, 1800), cat)
    assert wall["free_mm"] == {"front_mm": 1400, "left_mm": 1000, "right_mm": 1000}
    corner = room_fit({**r, "place": "left"}, "carcass", "cabinet", box(1000, 600, 1800), cat)
    assert corner["free_mm"] == {"front_mm": 1400, "right_mm": 2000}
    middle = room_fit({**r, "place": "middle"}, "table", "table", box(1600, 900, 750), cat)
    assert middle["free_mm"] == {"front_mm": 550, "back_mm": 550, "left_mm": 700, "right_mm": 700}
    need = cat.room["fit"]["clearance_by_family"]["table"]
    assert any(f"{need / 10:.0f} cm" in t and "all round" in t for t in texts(middle, "warn"))


def test_a_bed_stands_with_its_head_at_the_wall(cat: Any) -> None:
    # 2000 long, 1000 wide: 1000 along the wall, 2000 into the room
    r = room(cat, width_mm=1700, depth_mm=3000, place="left")
    fit = room_fit(r, "bed", "bed", box(2000, 1000, 800), cat)
    assert fit["free_mm"] == {"front_mm": 1000, "right_mm": 700}
    assert fit["status"] == "pass" and any("beside it" in t for t in texts(fit, "pass"))
    narrow = room_fit({**r, "width_mm": 1500}, "bed", "bed", box(2000, 1000, 800), cat)
    assert any("beside it" in t for t in texts(narrow, "warn"))


def test_piece_box_reads_the_top_from_the_parts(cat: Any) -> None:
    s = DesignSession(cat=cat)
    assert s.apply(SpecChanges(option="SH-A"), by="test")["applied"]
    r = s.current()
    b = piece_box(r)
    assert b["length_mm"] == r["dimensions"]["length_mm"] and b["top_mm"] == pytest.approx(r["dimensions"]["height_mm"])


def test_set_room_shows_the_room_and_reports_the_fit(cat: Any) -> None:
    pytest.importorskip("anthropic")
    from test_assistant import design_input

    events: list[dict[str, Any]] = []
    s = DesignSession(cat=cat, on_event=events.append)
    assert s.apply(SpecChanges(option="CB-D", height_mm=2100), by="test")["applied"]
    tool = next(t for t in tool_definitions(cat) if t["name"] == "set_room")
    assert not tool.get("strict")  # the strict grammar must not grow
    args = {"width_mm": 3000, "depth_mm": 0, "height_mm": 2150, "place": "keep", "floor": "spruce",
            "walls": "keep", "show": True}
    assert schema_errors(tool["input_schema"], args) == []
    out = run_tool(s, "set_room", args)
    assert out["shown"] and out["room"]["width_mm"] == 3000 and out["room"]["floor"] == "spruce"
    assert out["room"]["depth_mm"] == cat.room["default"]["depth_mm"]
    assert out["fit"]["place"] == "wall" and any("standing up" in t for t in texts(out["fit"], "warn"))
    assert events[-1] == {"type": "room", "room": out["room"]}
    # design changes now report how the piece fits the room
    changed = run_tool(s, "update_design", design_input(cat, height_mm=1900))
    assert changed["applied"] and changed["room_fit"] == "fits the room"
    hidden = run_tool(s, "set_room", {**args, "width_mm": 99_999, "show": False})
    assert not hidden["shown"] and hidden["room"]["width_mm"] == cat.room["limits"]["width_mm"][1]
    assert hidden["notes"] and "room_fit" not in run_tool(s, "update_design", design_input(cat, height_mm=2000))


def test_the_room_reaches_the_designer_once_per_change(cat: Any) -> None:
    pytest.importorskip("anthropic")
    from test_assistant import MockAPI, sse_message

    from furniture_configurator.assistant.agent import Assistant

    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Ok."}]) for _ in range(3)])
    assistant = Assistant(cat, client=api.client())
    r = {"width_mm": 3200, "depth_mm": 2800, "height_mm": 2400, "place": "auto"}

    def say(conv: str | None, text: str, room: dict[str, Any] | None) -> str:
        async def go() -> list[dict[str, Any]]:
            return [e async for e in assistant.chat(conv, text, None, room=room)]

        return asyncio.run(go())[0]["conversation_id"]

    conv = say(None, "Does it fit?", r)
    blocks = [b["text"] for b in api.lead_requests()[-1]["messages"][-1]["content"]]
    block = next(b for b in blocks if b.startswith("<room>"))
    state = json.loads(block.removeprefix("<room>").removesuffix("</room>"))
    assert state["room"]["width_mm"] == 3200 and state["fit"]["notes"]
    say(conv, "And now?", r)  # the same room: not repeated
    assert not any(b["text"].startswith("<room>") for b in api.lead_requests()[-1]["messages"][-1]["content"])
    say(conv, "Hide it", {**r, "on": False})  # switched off: said once
    off = next(b["text"] for b in api.lead_requests()[-1]["messages"][-1]["content"] if b["text"].startswith("<room>"))
    assert '"on": false' in off


def test_the_api_fits_a_room_and_lists_the_room_in_the_catalog(cat: Any) -> None:
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    info = client.get("/api/catalog").json()["room"]
    assert info["default"]["floor"] == info["floors"][0]["id"] and len(info["walls"]) >= 3
    assert {p["id"] for p in info["places"]} == {"wall", "left", "right", "middle"}
    r = client.post("/api/room/fit", json={"room": {"height_mm": 2300}, "family": "carcass", "product": "cabinet",
                                           "length_mm": 1000, "width_mm": 600, "top_mm": 2250})
    assert r.status_code == 200
    body = r.json()
    assert body["room"]["height_mm"] == 2300 and body["fit"]["place"] == "wall" and body["fit"]["status"] == "warn"
    bad = client.post("/api/room/fit", json={"room": {}, "family": "table", "length_mm": -1, "width_mm": 1,
                                             "top_mm": 1})
    assert bad.status_code == 422
