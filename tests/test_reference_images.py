"""Reference images in the chat: photos or sketches the person attaches to a message.

Every Claude API call is answered by a local mock: nothing leaves the machine.
"""
from __future__ import annotations

import asyncio
import base64
import json
from pathlib import Path
from typing import Any

import pytest

anthropic = pytest.importorskip("anthropic")

from fastapi.testclient import TestClient
from test_assistant import MockAPI, sse_message
from test_evals import EvalAPI, gen_record

from furniture_configurator.api import catalog, create_app
from furniture_configurator.assistant import references
from furniture_configurator.assistant.agent import SYSTEM, Assistant
from furniture_configurator.evals.criteria import Criteria, Criterion
from furniture_configurator.evals.grader import Grader
from furniture_configurator.evals.store import Store

JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 64).decode()
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 64).decode()
THUMB = base64.b64encode(b"\xff\xd8\xff\xdb" + b"\x01" * 32).decode()


def image(data: str = JPEG, media_type: str = "image/jpeg", thumb: str | None = THUMB) -> dict[str, Any]:
    return {"media_type": media_type, "data": data, "thumb": thumb}


def events_of(response: Any) -> list[dict[str, Any]]:
    return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]


@pytest.fixture(scope="module")
def cat() -> Any:
    return catalog()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "quality.sqlite3")


@pytest.fixture
def criteria() -> Criteria:
    return Criteria(criteria=[Criterion(id="fits", name="Fits", question="Fits the brief?", scale=5, weight=3),
                              Criterion(id="safe", name="Safe", question="Safe?", scale=2, weight=1)])


def chat(assistant: Assistant, message: str, images: list[dict[str, Any]], conversation: str | None = None,
         ) -> list[dict[str, Any]]:
    async def collect() -> list[dict[str, Any]]:
        return [e async for e in assistant.chat(conversation, message, {"option": "PT-A"}, images=images)]

    return asyncio.run(collect())


def test_images_reach_the_designer_before_the_words(cat: Any, store: Store) -> None:
    api = MockAPI(lead=[sse_message([{"type": "text", "text": "A low oak table, like the photo."}])])
    events = chat(Assistant(cat, client=api.client(), store=store), "like this, but for a 5-year-old",
                  [image(), image(PNG, "image/png", None)])
    content = api.lead_requests()[0]["messages"][0]["content"]
    kinds = [b["type"] for b in content]
    assert kinds[-3:] == ["image", "image", "text"] and content[-1]["text"] == "like this, but for a 5-year-old"
    assert content[-3]["source"] == {"type": "base64", "media_type": "image/jpeg", "data": JPEG}
    assert content[-2]["source"]["media_type"] == "image/png"
    # the quality store keeps the small previews only, and the list shows how many there were
    gid = next(e["id"] for e in events if e["type"] == "generation")
    gen = store.generation(gid)
    assert gen["images"] == [{"media_type": "image/jpeg", "data": THUMB}]
    assert gen["brief"] == "like this, but for a 5-year-old"


def test_an_image_without_words_is_still_a_message(cat: Any, store: Store) -> None:
    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Nice bench."}])])
    events = chat(Assistant(cat, client=api.client(), store=store), "  ", [image()])
    assert api.lead_requests()[0]["messages"][0]["content"][-1]["text"].startswith("(No words")
    gid = next(e["id"] for e in events if e["type"] == "generation")
    assert store.generation(gid)["brief"] == "(reference image only)"


def test_the_designer_is_told_how_to_use_references() -> None:
    assert "attach photos or sketches as a reference" in SYSTEM
    assert "review team does not see images" in SYSTEM


def test_a_conversation_keeps_a_bounded_number_of_images(cat: Any) -> None:
    api = MockAPI(lead=[sse_message([{"type": "text", "text": f"Seen {i}."}]) for i in range(3)])
    assistant = Assistant(cat, client=api.client())
    first = chat(assistant, "one", [image()] * references.MAX_PER_MESSAGE)
    conv = first[0]["conversation_id"]
    for _ in range(references.MAX_PER_CONVERSATION // references.MAX_PER_MESSAGE - 1):
        chat(assistant, "more", [image()] * references.MAX_PER_MESSAGE, conv)
    assert references.count(assistant.conversations[conv].messages) == references.MAX_PER_CONVERSATION
    calls = len(api.lead_requests())
    refused = chat(assistant, "and another", [image()], conv)
    assert [e["type"] for e in refused] == ["start", "error", "done"]
    assert "Start a new chat" in refused[1]["message"] and len(api.lead_requests()) == calls
    # the history is never edited: earlier messages still carry their images
    assert references.count(assistant.conversations[conv].messages) == references.MAX_PER_CONVERSATION


def test_the_endpoint_passes_images_on(cat: Any) -> None:
    api = MockAPI(lead=[sse_message([{"type": "text", "text": "Got it."}])])
    client = TestClient(create_app(assistant=Assistant(cat, client=api.client())))
    r = client.post("/api/chat", json={"message": "like this", "images": [image()]})
    assert [e["type"] for e in events_of(r)][-1] == "done"
    assert api.lead_requests()[0]["messages"][0]["content"][-2]["type"] == "image"


@pytest.mark.parametrize("bad, reason", [
    (image(PNG, "image/jpeg"), "could not be read"),  # the bytes are a PNG
    (image("not base64!"), "could not be read"),
    (image(JPEG, "image/jpeg", PNG), "could not be read"),  # previews are JPEG
])
def test_the_endpoint_refuses_images_it_cannot_pass_on(cat: Any, bad: dict[str, Any], reason: str) -> None:
    api = MockAPI(lead=[])
    client = TestClient(create_app(assistant=Assistant(cat, client=api.client())))
    events = events_of(client.post("/api/chat", json={"message": "like this", "images": [bad]}))
    assert events[0]["type"] == "error" and reason in events[0]["message"]
    assert api.requests == []


def test_the_endpoint_limits_count_and_size(cat: Any) -> None:
    client = TestClient(create_app(assistant=Assistant(cat, client=MockAPI(lead=[]).client())))
    too_many = client.post("/api/chat", json={"message": "x", "images": [image()] * (references.MAX_PER_MESSAGE + 1)})
    assert too_many.status_code == 422
    huge = base64.b64encode(b"\xff\xd8\xff" + b"\x00" * (references.MAX_IMAGE_BYTES + 10)).decode()
    assert client.post("/api/chat", json={"message": "x", "images": [image(huge)]}).status_code == 422
    body = json.dumps({"message": "x", "pad": "y" * (references.MAX_CHAT_BODY + 1)})
    r = client.post("/api/chat", content=body, headers={"content-type": "application/json"})
    assert r.status_code == 413 and "smaller images" in r.json()["detail"]


def test_listing_counts_images_without_loading_them(store: Store, criteria: Criteria) -> None:
    with_images = store.record_generation(gen_record(brief="like the photo", images=[
        {"media_type": "image/jpeg", "data": THUMB}, {"media_type": "image/jpeg", "data": THUMB}]))
    store.record_generation(gen_record(brief="no photo"))
    items = {g["brief"]: g for g in store.list_generations(criteria, view="all")["items"]}
    assert items["like the photo"]["image_count"] == 2 and items["no photo"]["image_count"] == 0
    assert "images" not in items["like the photo"]
    assert len(store.generation(with_images)["images"]) == 2


def test_the_grader_sees_the_reference_images(store: Store, criteria: Criteria) -> None:
    gid = store.record_generation(gen_record(brief="like this", images=[{"media_type": "image/jpeg", "data": THUMB}]))
    api = EvalAPI([], points={"fits": 4, "safe": 2})
    asyncio.run(Grader(api.client(), "claude-opus-5-5").grade(store.generation(gid), criteria))
    content = api.grade_requests()[0]["messages"][0]["content"]
    assert content[0] == {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": THUMB}}
    assert "<reference_images>" in content[-1]["text"] and "<request>like this</request>" in content[-1]["text"]


def test_a_store_from_before_images_opens_and_records(tmp_path: Path) -> None:
    import sqlite3

    path = tmp_path / "old.sqlite3"
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE generations (id TEXT PRIMARY KEY, created_at TEXT NOT NULL, conversation_id TEXT, "
               "turn INTEGER, origin TEXT NOT NULL DEFAULT 'chat', eval_run_id TEXT, case_id TEXT, model TEXT, "
               "fingerprint TEXT, brief TEXT NOT NULL, reply TEXT NOT NULL DEFAULT '', start_spec TEXT, "
               "final_spec TEXT, design TEXT, steps TEXT NOT NULL DEFAULT '[]', usage TEXT NOT NULL DEFAULT '{}', "
               "duration_ms INTEGER, error TEXT NOT NULL DEFAULT '', example INTEGER NOT NULL DEFAULT 0, "
               "lesson TEXT NOT NULL DEFAULT '')")
    db.commit()
    db.close()
    old = Store(path)
    gid = old.record_generation(gen_record(images=[{"media_type": "image/jpeg", "data": THUMB}]))
    assert old.generation(gid)["images"] == [{"media_type": "image/jpeg", "data": THUMB}]
