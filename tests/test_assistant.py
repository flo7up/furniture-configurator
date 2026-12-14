"""Design assistant tests. Every Claude API call is answered by a local mock: nothing leaves the machine."""
from __future__ import annotations

import asyncio
import json
from collections.abc import Callable
from typing import Any

import pytest

anthropic = pytest.importorskip("anthropic")
from anthropic import DefaultAsyncHttpxClient

from furniture_configurator.api import catalog, create_app
from furniture_configurator.assistant.agent import SYSTEM, Assistant, echo_content, status
from furniture_configurator.assistant.team import ADVICE_SCHEMA, REVIEWER_TASK
from furniture_configurator.assistant.tools import (
    DesignSession,
    SpecChanges,
    ToolError,
    run_tool,
    schema_errors,
    tool_definitions,
)

# keep values of the plain-typed drawer and compartment inputs (strict schema: every field present)
KEEP_DRAWERS = {"drawer_width_mm": 0, "drawer_height_mm": 0, "drawer_align": "keep", "drawer_insert": "keep",
                "compartments_mm": []}


def _transport_module() -> Any:
    """The httpx flavour the installed SDK is built on (httpx2 for anthropic 2.x)."""
    try:
        import httpx2

        return httpx2
    except ImportError:  # pragma: no cover
        import httpx as httpx1

        return httpx1


HX = _transport_module()


# -- mock API --------------------------------------------------------------------------------------


def sse_message(blocks: list[dict[str, Any]], stop_reason: str = "end_turn") -> bytes:
    """A streamed Messages response made of the given content blocks."""
    out = [("message_start", {"type": "message_start", "message": {
        "id": "msg_mock", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "content": [],
        "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 1}}})]
    for i, b in enumerate(blocks):
        if b["type"] == "text":
            out.append(("content_block_start", {"type": "content_block_start", "index": i,
                                                "content_block": {"type": "text", "text": ""}}))
            for piece in (b["text"][: len(b["text"]) // 2], b["text"][len(b["text"]) // 2:]):
                out.append(("content_block_delta", {"type": "content_block_delta", "index": i,
                                                    "delta": {"type": "text_delta", "text": piece}}))
        elif b["type"] == "tool_use":
            out.append(("content_block_start", {"type": "content_block_start", "index": i, "content_block": {
                "type": "tool_use", "id": b["id"], "name": b["name"], "input": {}}}))
            raw = json.dumps(b["input"])
            for piece in (raw[: len(raw) // 2], raw[len(raw) // 2:]):
                out.append(("content_block_delta", {"type": "content_block_delta", "index": i,
                                                    "delta": {"type": "input_json_delta", "partial_json": piece}}))
        elif b["type"] == "thinking":
            out.append(("content_block_start", {"type": "content_block_start", "index": i,
                                                "content_block": {"type": "thinking", "thinking": "", "signature": ""}}))
            out.append(("content_block_delta", {"type": "content_block_delta", "index": i,
                                                "delta": {"type": "signature_delta", "signature": "sig"}}))
        else:  # fallback: start/stop only
            out.append(("content_block_start", {"type": "content_block_start", "index": i, "content_block": b}))
        out.append(("content_block_stop", {"type": "content_block_stop", "index": i}))
    out.append(("message_delta", {"type": "message_delta", "delta": {"stop_reason": stop_reason,
                                                                      "stop_sequence": None},
                                  "usage": {"output_tokens": 20}}))
    out.append(("message_stop", {"type": "message_stop"}))
    return "".join(f"event: {e}\ndata: {json.dumps(d)}\n\n" for e, d in out).encode()


def json_message(payload: dict[str, Any], stop_reason: str = "end_turn") -> dict[str, Any]:
    return {"id": "msg_team", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
            "content": [{"type": "text", "text": json.dumps(payload)}], "stop_reason": stop_reason,
            "stop_sequence": None, "usage": {"input_tokens": 10, "output_tokens": 10}}


def tool(name: str, input: dict[str, Any], id: str = "toolu_1") -> dict[str, Any]:
    return {"type": "tool_use", "id": id, "name": name, "input": input}


def design_input(cat: Any, **values: Any) -> dict[str, Any]:
    """A full update_design input: every field present (strict schema), null (or its keep value) unless given."""
    props = tool_definitions(cat)[1]["input_schema"]["properties"]
    return {k: None for k in props} | {"note": "", "top_shape": "keep", "corner_radius_mm": 0, **KEEP_DRAWERS} | values


ADVICE = {
    "summary": "Solid and simple.",
    "notes": [{"part": "top", "text": "Round the corners."}, {"part": "nope", "text": "dropped: unknown part"}],
    "suggestions": [],
}


class MockAPI:
    """Answers the lead designer's streamed requests from a script, and the team's requests by role."""

    def __init__(self, lead: list[bytes], reviewer: list[dict[str, Any]] | None = None,
                 advice: Callable[[str], dict[str, Any]] = lambda system: ADVICE) -> None:
        self.lead = list(lead)
        self.reviewer = list(reviewer or [])
        self.advice = advice
        self.requests: list[dict[str, Any]] = []
        self.headers: list[Any] = []

    def handler(self, request: Any) -> Any:
        body = json.loads(request.content)
        self.requests.append(body)
        self.headers.append(request.headers)
        if body.get("stream"):
            return HX.Response(200, headers={"content-type": "text/event-stream"}, content=self.lead.pop(0))
        if REVIEWER_TASK in body["system"]:
            return HX.Response(200, json=json_message(self.reviewer.pop(0)))
        return HX.Response(200, json=json_message(self.advice(body["system"])))

    def client(self) -> Any:
        return anthropic.AsyncAnthropic(
            api_key="test-key", max_retries=0,
            http_client=DefaultAsyncHttpxClient(transport=HX.MockTransport(self.handler)),
        )

    def lead_requests(self) -> list[dict[str, Any]]:
        return [r for r in self.requests if r.get("stream")]

    def team_requests(self) -> list[dict[str, Any]]:
        return [r for r in self.requests if not r.get("stream")]


def run_chat(assistant: Assistant, message: str, conversation_id: str | None = None,
             spec: dict[str, Any] | None = None) -> list[dict[str, Any]]:
    async def collect() -> list[dict[str, Any]]:
        return [e async for e in assistant.chat(conversation_id, message, spec)]

    return asyncio.run(collect())


@pytest.fixture(scope="module")
def cat() -> Any:
    return catalog()


# -- tools -----------------------------------------------------------------------------------------


def test_tool_schemas_are_strict(cat: Any) -> None:
    tools = tool_definitions(cat)
    assert [t["name"] for t in tools] == [
        "list_options", "update_design", "get_design_details", "show_in_3d", "add_part", "add_opening",
        "set_play_top", "set_storage", "set_drawers", "set_legs", "set_wall", "set_bed", "set_finish", "set_thickness",
        "remove_own", "note_wish", "offer_choices", "set_room", "review_with_team"]
    # Only the big inputs are strict: one grammar for all strict tools must stay small enough for the API.
    assert [t["name"] for t in tools if t.get("strict")] == ["update_design"]
    for t in tools:
        assert t["eager_input_streaming"] is True
        schema = t["input_schema"]
        assert schema["additionalProperties"] is False
        assert set(schema["required"]) == set(schema["properties"])


def test_schema_errors_catch_cut_off_and_wrong_inputs(cat: Any) -> None:
    schema = tool_definitions(cat)[1]["input_schema"]
    assert schema_errors(schema, design_input(cat, option="DK-A", length_mm=1400)) == []
    assert "input.width_mm: missing" in schema_errors(schema, {"option": "DK-A"})
    assert schema_errors(schema, design_input(cat, option="XX-9"))
    assert schema_errors(schema, design_input(cat, length_mm="long"))
    assert schema_errors(schema, design_input(cat) | {"colour": "red"})
    assert schema_errors(schema, None) == ["input: expected object"]


def test_update_design_changes_the_design_and_reports_checks(cat: Any) -> None:
    events: list[dict[str, Any]] = []
    session = DesignSession(cat=cat, on_event=events.append)
    out = run_tool(session, "update_design", design_input(cat, option="DK-A", length_mm=1400, note="Desk"))
    assert out["applied"] is True
    assert out["design"]["product"] == "desk" and out["design"]["spec"]["length_mm"] == 1400
    assert {"failed", "warnings", "passed"} <= set(out["design"]["checks"])
    assert events == [{"type": "design", "spec": out["design"]["spec"], "by": "designer", "note": "Desk"}]


def test_out_of_range_input_keeps_the_design(cat: Any) -> None:
    session = DesignSession(cat=cat)
    before = session.current()["spec"]
    out = run_tool(session, "update_design", design_input(cat, length_mm=99999))
    assert out["applied"] is False and out["errors"]
    assert session.current()["spec"] == before


def test_switching_style_keeps_only_sizes_the_new_style_allows(cat: Any) -> None:
    session = DesignSession(cat=cat)
    session.apply(SpecChanges(option="PT-A", length_mm=1400), by="test")
    out = session.apply(SpecChanges(option="SH-A"), by="test")
    spec = out["design"]["spec"]
    lo, hi = cat.options["SH-A"].design.limits["length_mm"]
    assert spec["option"] == "SH-A" and lo <= spec["length_mm"] <= hi
    with pytest.raises(ToolError):
        session.apply(SpecChanges(option="nope"), by="test")


def test_show_in_3d_only_points_at_real_parts(cat: Any) -> None:
    events: list[dict[str, Any]] = []
    session = DesignSession(cat=cat, on_event=events.append)
    out = run_tool(session, "show_in_3d", {"view": "front", "exploded": True, "highlight": ["top", "x"], "step": 99})
    assert out == {"shown": True, "highlight": ["top"], "step": None}
    assert events[-1] == {"type": "view", "view": "front", "exploded": True, "opened": False, "highlight": ["top"],
                          "step": None}


def test_details_and_overview(cat: Any) -> None:
    session = DesignSession(cat=cat)
    assert {p["id"] for p in run_tool(session, "get_design_details", {"section": "parts"})} >= {"top"}
    assert run_tool(session, "get_design_details", {"section": "shopping"})["currency"] == "CHF"
    assert run_tool(session, "get_design_details", {"section": "steps"})[0]["n"] == 1
    overview = run_tool(session, "list_options", {})
    assert {p["id"] for p in overview["products"]} >= {"play-table", "desk", "bench", "shelf"}


# -- fallback echo ---------------------------------------------------------------------------------


def test_echo_drops_thinking_and_tool_calls_before_a_mid_output_fallback() -> None:
    content = [
        {"type": "thinking", "thinking": "", "signature": "a"},
        {"type": "text", "text": "Partial"},
        {"type": "tool_use", "id": "toolu_old", "name": "list_options", "input": {}},
        {"type": "fallback", "from": {"model": "claude-opus-5-5"}, "to": {"model": "claude-opus-4-8"},
         "trigger": {"type": "refusal"}},
        {"type": "thinking", "thinking": "", "signature": "b"},
        {"type": "tool_use", "id": "toolu_new", "name": "list_options", "input": {}},
    ]
    kept, calls = echo_content(content)
    assert [b["type"] for b in kept] == ["text", "fallback", "thinking", "tool_use"]
    assert kept[1]["from"] == {"model": "claude-opus-5-5"}
    assert [c["id"] for c in calls] == ["toolu_new"]
    kept, calls = echo_content(content[:3])  # no fallback: everything goes back unchanged
    assert kept == content[:3] and [c["id"] for c in calls] == ["toolu_old"]


# -- the lead loop ---------------------------------------------------------------------------------


def test_a_turn_designs_reviews_and_answers(cat: Any) -> None:
    api = MockAPI(lead=[
        sse_message([{"type": "thinking"}, {"type": "text", "text": "A desk for two screens."},
                     tool("update_design", design_input(cat, option="DK-A", length_mm=1400, note="Two screens"))],
                    "tool_use"),
        sse_message([tool("review_with_team", {"brief": "Desk for two screens"}, "toolu_2")], "tool_use"),
        sse_message([{"type": "text", "text": "Here it is: 140 x 70 cm."}]),
    ])
    assistant = Assistant(cat, client=api.client())
    events = run_chat(assistant, "I need a desk for two screens", spec={"option": "PT-A"})
    types = [e["type"] for e in events]
    assert types[0] == "start" and types[-1] == "done" and "error" not in types
    text = "".join(e["text"] for e in events if e["type"] == "text")
    assert text == "A desk for two screens.\n\nHere it is: 140 x 70 cm."  # one paragraph per text block
    designs = [e for e in events if e["type"] == "design"]
    assert designs[0]["by"] == "designer" and designs[0]["spec"]["option"] == "DK-A"
    notes = [e for e in events if e["type"] == "notes"]
    assert {n["agent"] for n in notes} == {"structure", "materials", "guide"}
    assert all(n["notes"] == [{"part": "top", "text": "Round the corners."}] for n in notes)

    lead = api.lead_requests()
    assert len(lead) == 3
    for body in lead:
        assert body["model"] == "claude-opus-5-5" and body["max_tokens"] == 64000
        assert body["output_config"] == {"effort": "medium"} and body["fallbacks"] == "default"
        assert body["cache_control"] == {"type": "ephemeral"} and body["system"] == SYSTEM
        assert "thinking" not in body and "tool_choice" not in body
    assert all("server-side-fallback-2026-07-01" in h.get("anthropic-beta", "") for h in api.headers)
    first_user = lead[0]["messages"][0]["content"]
    assert first_user[0]["text"].startswith("<editor_state>") and first_user[-1]["text"].startswith("I need")
    # the second request sends the first answer back unchanged, then the tool result
    assert lead[1]["messages"][1]["content"][0] == {"type": "thinking", "thinking": "", "signature": "sig"}
    result = lead[1]["messages"][2]["content"][0]
    assert result["type"] == "tool_result" and json.loads(result["content"])["applied"] is True

    team = api.team_requests()
    assert len(team) == 3  # the desk passes every check: no reviewer round, three specialists
    for body in team:
        assert body["output_config"]["effort"] == "low" and body["fallbacks"] == "default"
        assert body["output_config"]["format"] == {"type": "json_schema", "schema": ADVICE_SCHEMA}

    # the conversation continues from the stored history, without repeating the editor state
    api.lead.append(sse_message([{"type": "text", "text": "Sure."}]))
    run_chat(assistant, "Thanks", conversation_id=events[0]["conversation_id"],
             spec=assistant.conversations[events[0]["conversation_id"]].session.spec.model_dump())
    last = api.lead_requests()[-1]["messages"]
    assert len(last) == 7 and last[-1]["content"] == [{"type": "text", "text": "Thanks"}]


def test_the_reviewer_fixes_a_failing_check_in_rounds(cat: Any) -> None:
    session_spec = {"option": "SH-A", "length_mm": 800, "width_mm": 200, "height_mm": 2000}
    api = MockAPI(
        lead=[sse_message([tool("review_with_team", {"brief": "Tall bookshelf"})], "tool_use"),
              sse_message([{"type": "text", "text": "Fixed."}])],
        reviewer=[{"changes": {"length_mm": 700}, "explanation": "Narrower shelves sag less."}],
    )
    assistant = Assistant(cat, client=api.client())
    events = run_chat(assistant, "Check it", spec=session_spec)
    review = [e for e in events if e["type"] == "review"]
    assert review == [{"type": "review", "round": 1, "issues": ["Shelf sag"], "fixed": True,
                       "explanation": "Narrower shelves sag less.", "changes": {"length_mm": 700}}]
    designs = [e for e in events if e["type"] == "design"]
    assert designs[-1]["by"] == "reviewer" and designs[-1]["spec"]["length_mm"] == 700
    reviewer_body = next(r for r in api.team_requests() if REVIEWER_TASK in r["system"])
    changes = reviewer_body["output_config"]["format"]["schema"]["properties"]["changes"]
    assert changes["additionalProperties"] is False and "length_mm" in changes["required"]


def test_invalid_tool_input_is_returned_as_an_error_not_run(cat: Any) -> None:
    api = MockAPI(lead=[
        sse_message([tool("update_design", {"option": "DK-A"})], "tool_use"),
        sse_message([{"type": "text", "text": "Retrying."}]),
    ])
    assistant = Assistant(cat, client=api.client())
    events = run_chat(assistant, "desk please")
    assert not [e for e in events if e["type"] == "design"]
    result = api.lead_requests()[1]["messages"][-1]["content"][0]
    assert result["is_error"] is True and "INVALID_INPUT" in result["content"]


def test_cut_off_tool_input_is_not_run(cat: Any) -> None:
    api = MockAPI(lead=[
        sse_message([tool("update_design", design_input(cat, option="DK-A"))], "max_tokens"),
        sse_message([{"type": "text", "text": "Ok."}]),
    ])
    events = run_chat(Assistant(cat, client=api.client()), "desk")
    assert not [e for e in events if e["type"] == "design"]
    assert api.lead_requests()[1]["messages"][-1]["content"][0]["is_error"] is True


def test_a_refusal_ends_the_turn_and_keeps_the_history_valid(cat: Any) -> None:
    api = MockAPI(lead=[sse_message([], "refusal")])
    assistant = Assistant(cat, client=api.client())
    events = run_chat(assistant, "something else entirely")
    errors = [e for e in events if e["type"] == "error"]
    assert errors and "declined" in errors[0]["message"]
    assert events[-1]["type"] == "done"
    assert assistant.conversations[events[0]["conversation_id"]].messages == []


def test_a_mid_output_fallback_skips_the_declined_tool_call(cat: Any) -> None:
    fallback = {"type": "fallback", "from": {"model": "claude-opus-5-5"}, "to": {"model": "claude-opus-4-8"},
                "trigger": {"type": "refusal", "category": None}}
    api = MockAPI(lead=[
        sse_message([{"type": "text", "text": "Start"}, tool("update_design", design_input(cat, option="DK-A")),
                     fallback, {"type": "text", "text": "A desk."}]),
    ])
    assistant = Assistant(cat, client=api.client())
    events = run_chat(assistant, "desk")
    assert not [e for e in events if e["type"] == "design"]
    history = assistant.conversations[events[0]["conversation_id"]].messages
    assert [b["type"] for b in history[-1]["content"]] == ["text", "fallback", "text"]


def test_api_errors_reach_the_browser_without_changing_the_design(cat: Any) -> None:
    def handler(request: Any) -> Any:
        return HX.Response(401, json={"type": "error", "error": {"type": "authentication_error",
                                                                  "message": "invalid x-api-key"}})

    client = anthropic.AsyncAnthropic(api_key="bad", max_retries=0,
                                      http_client=DefaultAsyncHttpxClient(transport=HX.MockTransport(handler)))
    events = run_chat(Assistant(cat, client=client), "desk")
    assert [e["type"] for e in events][-2:] == ["error", "done"]
    assert "credentials" in events[-2]["message"]


# -- HTTP ------------------------------------------------------------------------------------------


def test_chat_endpoint_streams_server_sent_events(cat: Any) -> None:
    from fastapi.testclient import TestClient

    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Hello there."}])])
    client = TestClient(create_app(assistant=Assistant(cat, client=api.client())))
    info = client.get("/api/assistant").json()
    assert info["available"] is True and {a["id"] for a in info["agents"]} >= {"designer", "reviewer"}
    r = client.post("/api/chat", json={"message": "hi"})
    assert r.headers["content-type"].startswith("text/event-stream")
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert events[0]["type"] == "start" and events[-1]["type"] == "done"
    assert "".join(e.get("text", "") for e in events) == "Hello there."


def test_without_credentials_chat_explains_how_to_sign_in(monkeypatch: Any, tmp_path: Any) -> None:
    from fastapi.testclient import TestClient

    for key in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "ANTHROPIC_PROFILE", "FC_ASSISTANT"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("ANTHROPIC_CONFIG_DIR", str(tmp_path / "none"))
    assert status()["available"] is False
    client = TestClient(create_app())
    assert client.get("/api/assistant").json()["available"] is False
    r = client.post("/api/chat", json={"message": "hi"})
    events = [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]
    assert events[0]["type"] == "error" and "ant auth login" in events[0]["message"]


# -- review fixes ----------------------------------------------------------------------------------


def test_switching_style_drops_sit_on_where_the_new_style_has_no_such_choice(cat: Any) -> None:
    session = DesignSession(cat=cat)
    session.apply(SpecChanges(option="BN-A"), by="test")
    assert session.current()["spec"]["sit_on"] is True  # a bench is a seat
    out = session.apply(SpecChanges(option="SH-A"), by="test")
    assert out["applied"] is True and out["design"]["buildable"] is True
    session.apply(SpecChanges(option="BN-A"), by="test")
    out = session.apply(SpecChanges(option="PT-B"), by="test")  # sitting on a bench was never a choice
    assert out["design"]["spec"]["sit_on"] is False and out["design"]["buildable"] is True
    session.apply(SpecChanges(option="PT-A", sit_on=True), by="test")
    out = session.apply(SpecChanges(option="PT-B"), by="test")  # chosen on a table: carried over
    assert out["design"]["spec"]["sit_on"] is True


def test_a_specialist_api_failure_skips_that_specialist_only(cat: Any) -> None:
    api = MockAPI(lead=[
        sse_message([tool("review_with_team", {"brief": "Play table"})], "tool_use"),
        sse_message([{"type": "text", "text": "Done."}]),
    ])
    inner = api.handler

    def handler(request: Any) -> Any:
        body = json.loads(request.content)
        if not body.get("stream") and "wood and cost" in body["system"]:
            api.requests.append(body)
            return HX.Response(529, json={"type": "error", "error": {"type": "overloaded_error", "message": "busy"}})
        return inner(request)

    client = anthropic.AsyncAnthropic(api_key="test-key", max_retries=0,
                                      http_client=DefaultAsyncHttpxClient(transport=HX.MockTransport(handler)))
    events = run_chat(Assistant(cat, client=client), "check it")
    assert "error" not in [e["type"] for e in events]
    assert {e["agent"] for e in events if e["type"] == "notes"} == {"structure", "guide"}
    skipped = [e for e in events if e["type"] == "activity" and e["agent"] == "materials" and e["status"] == "error"]
    assert skipped and "could not be reached" in skipped[0]["label"]
    assert "".join(e.get("text", "") for e in events) == "Done."


def test_a_failed_turn_puts_the_design_back(cat: Any) -> None:
    def handler(request: Any) -> Any:
        body = json.loads(request.content)
        if len(body["messages"]) == 1:
            return HX.Response(200, headers={"content-type": "text/event-stream"}, content=sse_message(
                [tool("update_design", design_input(cat, option="DK-A"))], "tool_use"))
        return HX.Response(500, json={"type": "error", "error": {"type": "api_error", "message": "boom"}})

    client = anthropic.AsyncAnthropic(api_key="test-key", max_retries=0,
                                      http_client=DefaultAsyncHttpxClient(transport=HX.MockTransport(handler)))
    assistant = Assistant(cat, client=client)
    events = run_chat(assistant, "desk", spec={"option": "PT-A"})
    designs = [e for e in events if e["type"] == "design"]
    assert [d["spec"]["option"] for d in designs] == ["DK-A", "PT-A"]
    assert designs[-1]["note"].startswith("Back to")
    conv = assistant.conversations[events[0]["conversation_id"]]
    assert conv.session.spec.option == "PT-A" and conv.messages == []
    assert [e for e in events if e["type"] == "error"]


def test_a_retried_stream_takes_back_the_text_it_already_showed(cat: Any) -> None:
    broken = sse_message([{"type": "text", "text": "Half a thought"},
                          {"type": "tool_use", "id": "toolu_x", "name": "list_options", "input": {}}], "tool_use")
    broken = broken.replace(b'"partial_json": "}"', b'"partial_json": "]"')  # "{]" is not JSON
    api = MockAPI(lead=[broken, sse_message([{"type": "text", "text": "Clean answer."}])])
    events = run_chat(Assistant(cat, client=api.client()), "hi")
    kinds = [e["type"] for e in events]
    assert "rewind" in kinds and "error" not in kinds
    text = ""
    for e in events:
        if e["type"] == "text":
            text += e["text"]
        elif e["type"] == "rewind":
            text = text[: e["to"]]
    assert text == "Clean answer."


def test_a_part_selected_in_3d_is_named_in_the_message(cat: Any) -> None:
    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Thicker legs, then."}]),
                        sse_message([{"type": "text", "text": "Which part?"}])])
    assistant = Assistant(cat, client=api.client())

    async def collect(part: str, conversation: str | None = None) -> list[dict[str, Any]]:
        return [e async for e in assistant.chat(conversation, "make this thicker", {"option": "PT-A"}, part=part)]

    events = asyncio.run(collect("leg-1"))
    content = api.lead_requests()[0]["messages"][0]["content"]
    selected = [b["text"] for b in content if b["text"].startswith("<selected_part>")]
    assert len(selected) == 1 and '"name": "Leg, front left"' in selected[0] and '"role": "legs"' in selected[0]
    assert content[-1]["text"] == "make this thicker"
    # a part the design does not have is left out rather than passed on
    asyncio.run(collect("<b>not a part</b>", events[0]["conversation_id"]))
    last = api.lead_requests()[-1]["messages"][-1]["content"]
    assert not any(b["text"].startswith("<selected_part>") for b in last)
