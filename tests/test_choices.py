"""Choice cards: the design team offers a few ways to go (offer_choices); the browser pictures each in 3D and a tap
applies it. Every Claude API call here is answered by a local mock."""
from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest

pytest.importorskip("anthropic")
from test_assistant import MockAPI, design_input, sse_message, tool

from furniture_configurator.api import catalog, create_app
from furniture_configurator.assistant.agent import Assistant
from furniture_configurator.assistant.tools import (
    STRICT_TOOLS,
    DesignSession,
    SpecChanges,
    ToolError,
    offer_choices,
    run_tool,
    spec_patch,
    tool_definitions,
)


@pytest.fixture(scope="module")
def cat() -> Any:
    return catalog()


def knob(cid: str) -> dict[str, Any]:
    return {"tool": "update_design", "input": {"hardware": [{"joint": "knob", "fitting": cid}]}}


def session(cat: Any, **spec: Any) -> DesignSession:
    s = DesignSession(cat=cat)
    out = s.apply(SpecChanges(**spec), by="test")
    assert out["applied"], out
    return s


def test_only_one_card_stands_for_the_design_as_it_is(cat: Any) -> None:
    # "as wide as fits" when the drawers already are: the same piece as now, so it is not a second "now" card
    events: list[dict[str, Any]] = []
    s = session(cat, option="PT-A", length_mm=1000, drawers=2, drawer_align="sides")
    s.on_event = events.append
    update = {"tool": "update_design"}
    reply = run_tool(s, "offer_choices", {"question": "How big should the drawers be?", "choices": [
        {"label": "Flat (now)", "why": "", **update, "input": {"drawer_height_mm": 60}},
        {"label": "Wider", "why": "", **update, "input": {"drawer_width_mm": -1}},
        {"label": "Narrower", "why": "", **update, "input": {"drawer_width_mm": 200}},
    ]})
    cards = events[0]["choices"]
    assert [(c["label"], c["current"]) for c in cards] == [("Flat (now)", True), ("Narrower", False)]
    assert reply["left_out"] == [{"label": "Wider", "reason": "builds the same piece as the design now (Flat (now))"}]


def test_cards_show_each_choice_without_changing_the_design(cat: Any) -> None:
    events: list[dict[str, Any]] = []
    s = session(cat, option="PT-A", length_mm=1000, drawers=2)
    s.on_event = events.append
    before = s.current()["spec"]
    reply = run_tool(s, "offer_choices", {"question": "Which handles?", "choices": [
        {"label": "Wooden knob", "why": "Round, no corners.", **knob("CN-23")},
        {"label": "Leather pull", "why": "Soft.", **knob("CN-33")},
        {"label": "Finger hole", "why": "No hardware.", **knob("CN-37")},
        {"label": "Leather again", "why": "", **knob("CN-33")},
        {"label": "A shelf", "why": "", "tool": "add_part", "input": {}},
    ]})
    assert s.current()["spec"] == before  # nothing changes until the person taps
    assert [e["type"] for e in events] == ["choices"]
    cards = events[0]["choices"]
    assert events[0]["question"] == "Which handles?"
    assert [c["label"] for c in cards] == ["Wooden knob", "Leather pull", "Finger hole"]
    # naming the knob the table already has is the current choice, priced the same
    assert cards[0]["current"] is True and cards[0]["delta"] == 0
    leather = cards[1]
    assert leather["current"] is False and leather["ok"] is True and leather["delta"] > 0
    assert leather["patch"] == {"hardware": {"knob": "CN-33"}} and leather["revert"] == {"hardware": {"knob": None}}
    assert leather["spec"]["hardware"] == {"knob": "CN-33"} and leather["currency"] == "CHF"
    # a handle is pictured close up on a drawer front; the current knob is framed like the others
    assert leather["view"] == "front" and set(leather["focus"]) == {"drawer-1-front", "drawer-2-front"}
    assert cards[0]["view"] == "front" and cards[0]["focus"] == leather["focus"]
    assert leather["glyph"] == {"kind": "handle", "shape": "pull", "finish": "leather"}
    # Claude learns which cards are shown, their price and what was left out and why
    assert reply["shown"] == 3 and [c["label"] for c in reply["choices"]] == ["Wooden knob", "Leather pull", "Finger hole"]
    assert {d["label"] for d in reply["left_out"]} == {"Leather again", "A shelf"}
    assert "same change as Leather pull" in reply["left_out"][0]["reason"]


def test_cards_are_framed_on_what_the_choice_changes(cat: Any) -> None:
    s = session(cat, option="SH-B", shelves=4, fronts=["doors", "drawer", "open"])
    event, _ = offer_choices(s, {"question": "", "choices": [
        {"label": "Soft close", "why": "", "tool": "update_design",
         "input": {"hardware": [{"joint": "door_hinge", "fitting": "CN-39"}]}},
        {"label": "Trays", "why": "", "tool": "update_design", "input": {"drawer_insert": "grid"}},
        {"label": "Sage", "why": "", "tool": "set_finish", "input": {"finish": "paint-sage"}},
        {"label": "Oiled", "why": "", "tool": "set_finish", "input": {"finish": "oil"}},
    ]})
    hinge, trays, sage, oil = event["choices"]
    assert hinge["opened"] is True and set(hinge["focus"]) == {"door-1l", "door-1r"}  # the doors, not the sides
    assert trays["opened"] is True and all(f.startswith("drawer-2-div") for f in trays["focus"])
    assert sage["focus"] == [] and sage["glyph"] == {"kind": "colour", "colour": "#A8B8A0"}  # a finish: the whole piece
    assert oil["current"] is True and oil["delta"] == 0  # oil is the default finish


def test_a_play_tray_is_seen_from_higher_up(cat: Any) -> None:
    s = session(cat, option="PT-A")
    event, _reply = offer_choices(s, {"question": "", "choices": [
        {"label": "Rim", "why": "", "tool": "set_play_top", "input": {"tray": "rim"}},
        {"label": "Lid", "why": "", "tool": "set_play_top", "input": {"tray": "lid", "compartments": 2}},
    ]})
    assert [c["view"] for c in event["choices"]] == ["high", "high"]
    assert event["choices"][1]["patch"]["tray"] == "lid"


def test_a_choice_that_cannot_be_built_is_left_out_with_the_reason(cat: Any) -> None:
    s = session(cat, option="PT-A", length_mm=1000, drawers=2)
    event, reply = offer_choices(s, {"question": "", "choices": [
        {"label": "Five legs", "why": "", "tool": "set_legs", "input": {"pattern": "ring", "count": 5}},
        {"label": "Sage", "why": "", "tool": "set_finish", "input": {"finish": "paint-sage"}},
        {"label": "Odd", "why": "", "tool": "update_design", "input": {"length_mm": "long"}},
    ]})
    assert [c["label"] for c in event["choices"]] == ["Sage"]
    reasons = {d["label"]: d["reason"] for d in reply["left_out"]}
    assert "corner legs" in reasons["Five legs"] and reasons["Odd"].startswith("INVALID_INPUT")
    with pytest.raises(ToolError, match="None of the choices"):
        offer_choices(s, {"question": "", "choices": [
            {"label": "Five legs", "why": "", "tool": "set_legs", "input": {"pattern": "ring", "count": 5}}]})
    with pytest.raises(ToolError):
        offer_choices(s, {"question": "", "choices": []})


def test_a_choice_that_fails_a_check_is_shown_and_says_so(cat: Any) -> None:
    s = session(cat, option="PT-B", length_mm=700, top_shape="round", legs={"pattern": "ring", "count": 4})
    event, reply = offer_choices(s, {"question": "How many legs?", "choices": [
        {"label": "Four", "why": "", "tool": "set_legs", "input": {"pattern": "ring", "count": 4}},
        {"label": "Three", "why": "", "tool": "set_legs", "input": {"pattern": "ring", "count": 3}},
    ]})
    four, three = event["choices"]
    assert four["current"] is True
    assert three["ok"] is False and three["failed"] and three["delta"] is None
    assert reply["choices"][1]["buildable"] is False and reply["choices"][1]["failed_checks"]


def test_spec_patch_goes_key_by_key_for_fittings() -> None:
    base = {"option": "PT-A", "hardware": {"knob": "CN-33", "drawer_runner": "CN-41"}, "finish": None}
    new = {"option": "PT-A", "hardware": {"knob": "CN-36", "drawer_runner": "CN-41"}, "finish": "paint-blue"}
    patch, revert = spec_patch(base, new)
    assert patch == {"hardware": {"knob": "CN-36"}, "finish": "paint-blue"}
    assert revert == {"hardware": {"knob": "CN-33"}, "finish": None}
    assert spec_patch(base, base) == ({}, {})


def test_offer_choices_is_not_strict(cat: Any) -> None:
    tool = next(t for t in tool_definitions(cat) if t["name"] == "offer_choices")
    assert "offer_choices" not in STRICT_TOOLS and "strict" not in tool
    item = tool["input_schema"]["properties"]["choices"]["items"]
    assert item["properties"]["tool"]["enum"] == [
        "update_design", "set_finish", "set_legs", "set_drawers", "set_play_top", "set_storage", "set_bed", "set_wall",
        "set_thickness"]


# -- through a chat turn and the API ---------------------------------------------------------------


def test_a_turn_streams_the_cards_between_its_words(cat: Any) -> None:
    api = MockAPI(lead=[
        sse_message([{"type": "text", "text": "A play table with two drawers."},
                     tool("update_design", design_input(cat, option="PT-A", length_mm=1000, drawers=2))], "tool_use"),
        sse_message([tool("offer_choices", {"question": "Which handles?", "choices": [
            {"label": "Wooden knob", "why": "Round.", **knob("CN-23")},
            {"label": "Black bar", "why": "Contrast.", **knob("CN-34")}]}, "toolu_2")], "tool_use"),
        sse_message([{"type": "text", "text": "Tap one to see it on the table."}]),
    ])
    assistant = Assistant(cat, client=api.client())

    async def collect() -> list[dict[str, Any]]:
        return [e async for e in assistant.chat(None, "A play table with drawers, which handles?", {"option": "PT-A"})]

    events = asyncio.run(collect())
    types = [e["type"] for e in events]
    assert "error" not in types and types.count("choices") == 1
    at = types.index("choices")
    assert types.index("design") < at < max(i for i, t in enumerate(types) if t == "text")
    choices = events[at]
    assert [c["label"] for c in choices["choices"]] == ["Wooden knob", "Black bar"]
    result = api.lead_requests()[2]["messages"][-1]["content"][0]
    assert result["type"] == "tool_result" and json.loads(result["content"])["shown"] == 2
    conv = assistant.conversations[events[0]["conversation_id"]]
    assert conv.session.spec.hardware == {}  # offering changed nothing

    # the next message says which card the person tapped; the design they send has it
    api.lead.append(sse_message([{"type": "text", "text": "Good pick."}]))
    spec = {**conv.session.spec.model_dump(), "hardware": {"knob": "CN-34"}}

    async def again() -> list[dict[str, Any]]:
        return [e async for e in assistant.chat(conv.id, "Nice", spec, picked=["Which handles?: Black bar"])]

    asyncio.run(again())
    content = api.lead_requests()[-1]["messages"][-1]["content"]
    texts = [b["text"] for b in content]
    assert texts[0].startswith("<editor_state>") and '"knob": "CN-34"' in texts[0]
    assert texts[1] == '<cards_picked>["Which handles?: Black bar"]</cards_picked>' and texts[-1] == "Nice"


def test_the_model_endpoint_sends_only_what_the_3d_view_draws(cat: Any) -> None:
    from fastapi.testclient import TestClient

    client = TestClient(create_app())
    r = client.post("/api/design/model", json={"option": "PT-A", "drawers": 1, "length_mm": 1000})
    assert r.status_code == 200
    body = r.json()
    assert {"parts", "joints", "movers", "dimensions", "spec"} <= set(body)
    assert "purchase" not in body and "steps" not in body and "tiers" not in body
    full = client.post("/api/design", json={"option": "PT-A", "drawers": 1, "length_mm": 1000}).json()
    assert body["parts"] == full["parts"]
    bad = client.post("/api/design/model", json={"option": "PT-A", "length_mm": 99999}).json()
    assert bad["errors"] and "parts" not in bad


def test_the_chat_endpoint_takes_the_picked_cards(cat: Any) -> None:
    from fastapi.testclient import TestClient

    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Noted."}])])
    client = TestClient(create_app(assistant=Assistant(cat, client=api.client())))
    r = client.post("/api/chat", json={"message": "ok", "picked": ["Finish: Sage green"]})
    assert r.status_code == 200
    content = api.lead_requests()[0]["messages"][0]["content"]
    assert any(b["text"] == '<cards_picked>["Finish: Sage green"]</cards_picked>' for b in content)
    too_many = client.post("/api/chat", json={"message": "ok", "picked": ["x"] * 9})
    assert too_many.status_code == 422
