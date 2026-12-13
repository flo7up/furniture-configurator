"""Access code, spend cap and chat limit for public deployments, and the Microsoft Foundry client."""
from __future__ import annotations

import json
from datetime import date, timedelta
from typing import Any

import pytest

anthropic = pytest.importorskip("anthropic")
from anthropic import DefaultAsyncHttpxClient
from fastapi.testclient import TestClient
from test_assistant import HX, MockAPI, run_chat, sse_message

from furniture_configurator import provider
from furniture_configurator.api import catalog, create_app
from furniture_configurator.assistant.agent import Assistant, status
from furniture_configurator.guard import COOKIE, DailyBudget, RateLimit, safe_next, today, turn_cost


@pytest.fixture(autouse=True)
def clean_env(monkeypatch: Any, tmp_path: Any) -> None:
    for key in ("FC_ACCESS_CODE", "FC_ACCESS_SCOPE", "FC_ACCESS_HELP_URL", "FC_VERIFY_META",
                "FC_DAILY_BUDGET_USD", "FC_CHAT_PER_HOUR", "FC_TRUST_PROXY", "ANTHROPIC_FOUNDRY_RESOURCE", "ANTHROPIC_FOUNDRY_BASE_URL", "ANTHROPIC_FOUNDRY_API_KEY"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("FC_DATA_DIR", str(tmp_path))
    monkeypatch.setenv("FC_RECORD", "0")


def events(r: Any) -> list[dict[str, Any]]:
    return [json.loads(line[6:]) for line in r.text.splitlines() if line.startswith("data: ")]


# -- access code ---------------------------------------------------------------------------------------

def test_without_an_access_code_everything_is_open() -> None:
    client = TestClient(create_app())
    assert client.get("/api/catalog").status_code == 200
    assert client.get("/healthz").json() == {"ok": True}


def test_the_access_code_guards_pages_and_api(monkeypatch: Any) -> None:
    monkeypatch.setenv("FC_ACCESS_CODE", "oak-and-ash")
    client = TestClient(create_app(), follow_redirects=False)
    page = client.get("/")
    assert page.status_code == 401 and 'name="code"' in page.text
    assert client.get("/api/catalog").status_code == 401
    assert client.get("/healthz").status_code == 200

    wrong = client.post("/access", data={"code": "pine", "next": "/"})
    assert wrong.status_code == 401 and "didn't match" in wrong.text
    assert COOKIE not in client.cookies

    right = client.post("/access", data={"code": "oak-and-ash", "next": "/#/quality"})
    assert right.status_code == 303 and right.headers["location"] == "/#/quality"
    assert client.get("/api/catalog").status_code == 200


def test_a_link_with_the_code_signs_in_and_drops_it_from_the_address(monkeypatch: Any) -> None:
    monkeypatch.setenv("FC_ACCESS_CODE", "oak-and-ash")
    client = TestClient(create_app(), follow_redirects=False)
    r = client.get("/?access=oak-and-ash&debug=1")
    assert r.status_code == 303 and r.headers["location"] == "/?debug=1"
    assert client.get("/api/catalog").status_code == 200
    assert TestClient(create_app()).get("/?access=wrong").status_code == 401


def test_with_scope_chat_the_designer_is_open_and_only_the_chat_needs_the_code(monkeypatch: Any) -> None:
    monkeypatch.setenv("FC_ACCESS_CODE", "oak-and-ash")
    monkeypatch.setenv("FC_ACCESS_SCOPE", "chat")
    monkeypatch.setenv("FC_ACCESS_HELP_URL", "https://example.org/issues")
    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Hello."}])])
    client = TestClient(create_app(assistant=Assistant(catalog(), client=api.client())), follow_redirects=False)

    # The designer, its 3D model, part details and the room check work without the code.
    assert client.get("/api/catalog").status_code == 200
    assert client.post("/api/design", json={"option": "PT-A"}).json()["ok"]
    assert client.post("/api/design/model", json={"option": "PT-A"}).status_code == 200
    # The chat and the stored conversations do not, and no Claude request is made.
    assert client.post("/api/chat", json={"message": "hi"}).status_code == 401
    assert client.get("/api/quality/generations").status_code == 401
    assert client.get("/api/quality").status_code == 401
    assert api.lead_requests() == []
    # The chat panel learns why, and where to ask for a code.
    status = client.get("/api/assistant").json()
    assert status["available"] is False and status["locked"] is True
    assert "by hand" in status["reason"] and status["access_help"] == "https://example.org/issues"

    # The code page offers the way back to the designer and the link to ask for a code.
    page = client.get("/access?next=/")
    assert page.status_code == 200 and "design chat" in page.text
    assert 'href="/"' in page.text and "https://example.org/issues" in page.text

    right = client.post("/access", data={"code": "oak-and-ash", "next": "/"})
    assert right.status_code == 303 and right.headers["location"] == "/"
    status = client.get("/api/assistant").json()
    assert status["available"] is True and "locked" not in status
    assert "".join(e.get("text", "") for e in events(client.post("/api/chat", json={"message": "hi"}))) == "Hello."


def test_with_scope_chat_a_link_with_the_code_still_signs_in(monkeypatch: Any) -> None:
    monkeypatch.setenv("FC_ACCESS_CODE", "oak-and-ash")
    monkeypatch.setenv("FC_ACCESS_SCOPE", "chat")
    client = TestClient(create_app(), follow_redirects=False)
    r = client.get("/?access=oak-and-ash")
    assert r.status_code == 303 and r.headers["location"] == "/"
    assert client.cookies.get(COOKIE)
    assert client.get("/api/quality/generations").status_code != 401


def test_an_unknown_scope_keeps_everything_behind_the_code(monkeypatch: Any) -> None:
    monkeypatch.setenv("FC_ACCESS_CODE", "oak-and-ash")
    monkeypatch.setenv("FC_ACCESS_SCOPE", "designer")
    client = TestClient(create_app(), follow_redirects=False)
    assert client.get("/api/catalog").status_code == 401
    assert "This demo is private" in client.get("/").text


def test_verification_tags_go_into_the_page_head(monkeypatch: Any, tmp_path: Any) -> None:
    from furniture_configurator import api as api_module

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<!doctype html><html><head><title>x</title></head><body></body></html>")
    monkeypatch.setattr(api_module, "WEB_DIST", dist)
    assert '<meta name="shipscreener-verify"' not in TestClient(create_app()).get("/").text

    monkeypatch.setenv("FC_VERIFY_META", 'shipscreener-verify=abc123, bad name=x, other-site=<"q">, empty=')
    client = TestClient(create_app())
    for path in ("/", "/index.html", "/some/route"):
        page = client.get(path).text
        head = page.split("</head>")[0]
        assert '<meta name="shipscreener-verify" content="abc123">' in head
        assert '<meta name="other-site" content="&lt;&quot;q&quot;&gt;">' in head
        assert "bad name" not in page and 'name="empty"' not in page


def test_after_entering_the_code_only_local_paths_are_followed() -> None:
    assert safe_next("/x?y=1") == "/x?y=1"
    assert safe_next("//evil.example") == "/" and safe_next("https://evil.example") == "/"


# -- spend cap and chat limit ----------------------------------------------------------------------------

def test_turn_cost_counts_cache_writes_and_reads() -> None:
    usage = {"input_tokens": 1_000_000, "output_tokens": 100_000, "cache_creation_input_tokens": 1_000_000,
             "cache_read_input_tokens": 1_000_000}
    assert turn_cost("claude-opus-5-5", usage) == pytest.approx(4 + 2 + 5 + 0.4)
    assert turn_cost("some-unknown-model", {"output_tokens": 1_000_000}) == pytest.approx(50)


def test_the_daily_budget_fills_up_and_resets_the_next_day(tmp_path: Any) -> None:
    budget = DailyBudget(tmp_path / "spend.json", limit_usd=1.0)
    assert not budget.exhausted()
    budget.add("claude-opus-5-5", {"output_tokens": 60_000})  # $1.20
    assert budget.exhausted() and budget.status()["spent_usd"] == 1.2
    assert DailyBudget(tmp_path / "spend.json", 1.0).exhausted()  # survives a restart
    yesterday = (date.fromisoformat(today()) - timedelta(days=1)).isoformat()
    (tmp_path / "spend.json").write_text(json.dumps({"date": yesterday, "usd": 99, "turns": 3}))
    assert not budget.exhausted()


def test_the_rate_limit_counts_per_visitor() -> None:
    limit = RateLimit(per_hour=2)
    assert limit.allow("a") and limit.allow("a") and not limit.allow("a")
    assert limit.allow("b")
    assert RateLimit(None).allow("a")


def test_chat_stops_once_the_budget_is_used_up(monkeypatch: Any, tmp_path: Any) -> None:
    cat = catalog()
    monkeypatch.setenv("FC_DAILY_BUDGET_USD", "0.5")
    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Hello."}])])
    client = TestClient(create_app(assistant=Assistant(cat, client=api.client())))
    first = events(client.post("/api/chat", json={"message": "hi"}))
    assert "".join(e.get("text", "") for e in first) == "Hello."
    ledger = json.loads((tmp_path / "spend.json").read_text())
    assert ledger["turns"] == 1 and ledger["usd"] > 0

    (tmp_path / "spend.json").write_text(json.dumps({"date": today(), "usd": 0.6, "turns": 5}))
    blocked = events(client.post("/api/chat", json={"message": "again"}))
    assert blocked[0]["type"] == "error" and "budget" in blocked[0]["message"]
    assert len(api.lead_requests()) == 1
    assert client.get("/api/assistant").json()["budget"]["exhausted"] is True


def test_one_visitor_cannot_start_too_many_turns(monkeypatch: Any) -> None:
    cat = catalog()
    monkeypatch.setenv("FC_CHAT_PER_HOUR", "1")
    monkeypatch.setenv("FC_TRUST_PROXY", "1")
    api = MockAPI(lead=[sse_message([{"type": "text", "text": "One."}]), sse_message([{"type": "text", "text": "Two."}])])
    client = TestClient(create_app(assistant=Assistant(cat, client=api.client())))
    headers = {"X-Forwarded-For": "203.0.113.9, 198.51.100.7"}
    assert events(client.post("/api/chat", json={"message": "hi"}, headers=headers))[-1]["type"] == "done"
    second = events(client.post("/api/chat", json={"message": "hi"}, headers=headers))
    assert second[0]["type"] == "error" and "hour" in second[0]["message"]
    other = events(client.post("/api/chat", json={"message": "hi"}, headers={"X-Forwarded-For": "198.51.100.8"}))
    assert "".join(e.get("text", "") for e in other) == "Two."


# -- Microsoft Foundry --------------------------------------------------------------------------------

def test_the_claude_api_is_the_default() -> None:
    assert not provider.on_foundry()
    assert provider.fallback_args() == {"betas": [provider.FALLBACK_BETA], "fallbacks": "default"}


def test_foundry_is_used_when_its_resource_is_set(monkeypatch: Any) -> None:
    monkeypatch.setenv("ANTHROPIC_FOUNDRY_RESOURCE", "my-foundry")
    monkeypatch.setenv("ANTHROPIC_FOUNDRY_API_KEY", "test-key")
    client = provider.make_client()
    assert isinstance(client, anthropic.AsyncAnthropicFoundry)
    assert str(client.base_url) == "https://my-foundry.services.ai.azure.com/anthropic/"
    assert provider.fallback_args() == {}
    info = status()
    assert info["available"] is True and info["provider"] == "foundry"


def test_foundry_requests_go_without_server_side_fallbacks(monkeypatch: Any) -> None:
    monkeypatch.setenv("ANTHROPIC_FOUNDRY_RESOURCE", "my-foundry")
    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Hi."}])])
    seen: list[str] = []

    def handler(request: Any) -> Any:
        seen.append(str(request.url))
        return api.handler(request)

    client = anthropic.AsyncAnthropicFoundry(
        api_key="test-key", resource="my-foundry", max_retries=0,
        http_client=DefaultAsyncHttpxClient(transport=HX.MockTransport(handler)))
    out = run_chat(Assistant(catalog(), client=client), "hi")
    assert "".join(e.get("text", "") for e in out) == "Hi."
    assert seen[0].startswith("https://my-foundry.services.ai.azure.com/anthropic/v1/messages")
    assert "fallbacks" not in api.requests[0]


def test_refused_request_reports_the_reason():
    import anthropic
    import httpx

    from furniture_configurator.assistant.agent import friendly

    req = httpx.Request("POST", "https://example.test/v1/messages")
    body = {"type": "error", "error": {"type": "invalid_request_error", "message": "tools.4: schema too complex"}}
    e = anthropic.BadRequestError("bad", response=httpx.Response(400, request=req), body=body)
    assert "(400)" in friendly(e) and "Reason: tools.4: schema too complex" in friendly(e)
    busy = anthropic.APIStatusError("busy", response=httpx.Response(503, request=req), body=body)
    assert "Reason" not in friendly(busy)
