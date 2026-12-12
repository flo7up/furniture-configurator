"""Feedback and evals: criteria, the store, recording, the grader, the suite and the Quality API.

Every Claude API call is answered by a local mock: nothing leaves the machine.
"""
from __future__ import annotations

import asyncio
import json
import time
from datetime import date
from pathlib import Path
from typing import Any

import pytest
import yaml

anthropic = pytest.importorskip("anthropic")

from test_assistant import HX, MockAPI, design_input, json_message, run_chat, sse_message, tool

from furniture_configurator.api import catalog, create_app
from furniture_configurator.assistant.agent import SYSTEM, Assistant
from furniture_configurator.evals.cli import BASELINE
from furniture_configurator.evals.criteria import Criteria, Criterion, load_criteria, save_criteria
from furniture_configurator.evals.grader import GRADER_SYSTEM, GradeError, Grader, grader_schema
from furniture_configurator.evals.store import Store
from furniture_configurator.evals.suite import (
    Case,
    Expect,
    add_case,
    case_from_generation,
    check,
    compare,
    load_cases,
    run_suite,
)


@pytest.fixture(scope="module")
def cat() -> Any:
    return catalog()


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "quality.sqlite3")


@pytest.fixture
def criteria() -> Criteria:
    return Criteria(criteria=[
        Criterion(id="fits", name="Fits", question="Fits the brief?", scale=5, weight=3),
        Criterion(id="safe", name="Safe", question="Safe?", scale=2, weight=1),
        Criterion(id="looks", name="Looks", question="Looks good?", scale=5, weight=1, graded=False),
    ])


def gen_record(**values: Any) -> dict[str, Any]:
    design = {"title": "Frame desk", "product": "desk", "buildable": True,
              "spec": {"option": "DK-A", "size_mark": 7, "tier": "select"},
              "dimensions_mm": {"length": 1400, "width": 700, "height": 740},
              "price": {"currency": "CHF", "total": 312.5}, "checks": {"failed": [], "passed": 9}}
    return {"conversation_id": "c1", "turn": 1, "brief": "A desk for two monitors", "reply": "Here it is.",
            "start_spec": {"option": "PT-A"}, "final_spec": design["spec"], "design": design, **values}


class EvalAPI(MockAPI):
    """The assistant mock, plus a grader that answers with fixed points (or `grade_reply`)."""

    def __init__(self, lead: list[bytes], points: dict[str, int] | None = None, **kw: Any) -> None:
        super().__init__(lead, **kw)
        self.points = points or {}
        self.grade_reply: dict[str, Any] | None = None
        self.grade_stop = "end_turn"

    def handler(self, request: Any) -> Any:
        body = json.loads(request.content)
        if not body.get("stream") and body["system"] == GRADER_SYSTEM:
            self.requests.append(body)
            schema = body["output_config"]["format"]["schema"]["properties"]["scores"]["properties"]
            reply = self.grade_reply or {
                "scores": {cid: {"reason": f"Because {cid}.", "points": self.points.get(cid, 4)} for cid in schema},
                "summary": "Good overall."}
            return HX.Response(200, json=json_message(reply, self.grade_stop))
        return super().handler(request)

    def grade_requests(self) -> list[dict[str, Any]]:
        return [r for r in self.requests if r.get("system") == GRADER_SYSTEM]


# -- criteria --------------------------------------------------------------------------------------


def test_the_shipped_criteria_load_and_weigh_up_to_100() -> None:
    c = load_criteria()
    assert {x.id for x in c.criteria} >= {"fits-brief", "sound", "value", "buildable"}
    assert abs(sum(c.shares().values()) - 100) < 0.5 and c.pass_score == 70


def test_scores_are_weighted_and_normalised(criteria: Criteria) -> None:
    scores = criteria.clean_scores({"fits": 5, "safe": 1})
    assert scores == {"fits": {"points": 5, "of": 5}, "safe": {"points": 1, "of": 2}}
    assert criteria.score(scores) == 75.0  # (3 x 1.0 + 1 x 0.0) / 4
    assert criteria.score({}) is None
    with pytest.raises(ValueError, match="Unknown criterion"):
        criteria.clean_scores({"nope": 3})
    with pytest.raises(ValueError, match="1 to 2"):
        criteria.clean_scores({"safe": 3})
    with pytest.raises(ValueError):
        criteria.clean_scores({"fits": True})
    # An old rating on a 10-point scale stays comparable after the scale became 5 points.
    assert criteria.score({"fits": {"points": 10, "of": 10}}) == 100.0


def test_saving_criteria_bumps_the_version_and_keeps_the_file_readable(tmp_path: Path,
                                                                        criteria: Criteria) -> None:
    path = tmp_path / "criteria.yaml"
    first = save_criteria(criteria, path)
    second = save_criteria(first.model_copy(update={"pass_score": 60}), path)
    assert (first.version, second.version) == (2, 3)
    text = path.read_text()
    assert text.startswith("# What a good generation is") and load_criteria(path) == second
    with pytest.raises(ValueError, match="unique"):
        Criteria(criteria=[criteria.criteria[0], criteria.criteria[0]])


# -- store -----------------------------------------------------------------------------------------


def test_ratings_are_kept_per_rater_and_replaced_on_change(store: Store, criteria: Criteria) -> None:
    gid = store.record_generation(gen_record())
    store.rate(gid, source="people", rater="browser-a", thumb=1, criteria_version=1,
               scores=criteria.clean_scores({"fits": 4}))
    store.rate(gid, source="people", rater="browser-a", thumb=-1, criteria_version=1, comment="Too deep")
    store.rate(gid, source="claude", rater="claude-opus-5-5", criteria_version=1,
               scores=criteria.clean_scores({"fits": 2, "safe": 2}), reasons={"fits": "Too deep."})
    gen = store.generation(gid)
    assert gen is not None and len(gen["ratings"]) == 2
    people = next(r for r in gen["ratings"] if r["source"] == "people")
    assert people["thumb"] == -1 and people["comment"] == "Too deep" and people["scores"] == {}
    with pytest.raises(KeyError):
        store.rate("missing", source="people", rater="x", criteria_version=1)


def test_worst_rated_come_first_and_views_filter(store: Store, criteria: Criteria) -> None:
    good = store.record_generation(gen_record(brief="good"))
    bad = store.record_generation(gen_record(brief="bad"))
    down = store.record_generation(gen_record(brief="thumbs down, no scores"))
    store.record_generation(gen_record(brief="nobody rated me"))
    failed = store.record_generation(gen_record(brief="broke", error="Claude is busy right now."))
    store.rate(good, source="people", rater="a", criteria_version=1, scores=criteria.clean_scores({"fits": 5}))
    store.rate(bad, source="people", rater="a", criteria_version=1, scores=criteria.clean_scores({"fits": 2}))
    store.rate(down, source="people", rater="a", criteria_version=1, thumb=-1)
    order = [g["brief"] for g in store.list_generations(criteria)["items"]]
    assert order[:2] == ["thumbs down, no scores", "broke"] or order[:2] == ["broke", "thumbs down, no scores"]
    assert order[2:] == ["bad", "good"]
    assert [g["brief"] for g in store.list_generations(criteria, view="unrated")["items"]] == ["nobody rated me"]
    assert store.list_generations(criteria, view="down")["total"] == 1
    item = store.list_generations(criteria, view="all")["items"][-1]
    assert item["title"] == "Frame desk" and item["price"] == 312.5 and "_people" not in item
    assert failed in {g["id"] for g in store.list_generations(criteria)["items"]}


def test_summary_by_day_and_criterion_shows_where_claude_and_people_differ(store: Store,
                                                                          criteria: Criteria) -> None:
    today = date(2026, 12, 12)
    a = store.record_generation(gen_record(created_at="2026-12-10T09:00:00Z"))
    b = store.record_generation(gen_record(created_at="2026-12-12T09:00:00Z"))
    old = store.record_generation(gen_record(created_at="2026-11-20T09:00:00Z"))
    store.rate(a, source="people", rater="a", thumb=1, criteria_version=1,
               scores=criteria.clean_scores({"fits": 5, "safe": 2}))
    store.rate(a, source="claude", rater="m", criteria_version=1, scores=criteria.clean_scores({"fits": 3}))
    store.rate(b, source="people", rater="a", thumb=-1, criteria_version=1, scores=criteria.clean_scores({"fits": 1}))
    store.rate(old, source="people", rater="a", criteria_version=1, scores=criteria.clean_scores({"fits": 3}))
    s = store.summary(criteria, days=7, today=today)
    assert s["current"]["generations"] == 2 and s["current"]["rated"] == 2
    assert s["current"]["people_score"] == 50.0 and s["current"]["thumbs_up_share"] == 50
    assert s["current"]["good_share"] == 50 and s["previous"]["generations"] == 0
    assert len(s["daily"]) == 7 and s["daily"][-1]["date"] == "2026-12-12"
    assert s["daily"][-3]["people"] == 100.0 and s["daily"][-3]["claude"] == 50.0
    fits = next(c for c in s["criteria"] if c["id"] == "fits")
    assert fits["people"] == 50.0 and fits["claude"] == 50.0 and fits["disagreement"] == 50.0
    assert fits["share"] == 60.0
    month = store.summary(criteria, days=30, today=today)
    assert month["current"]["generations"] == 3


def test_curated_examples_and_lessons_change_the_revision(store: Store) -> None:
    gid = store.record_generation(gen_record())
    store.rate(gid, source="people", rater="owner", owner=True, criteria_version=1, comment="Right size, fair price")
    assert store.revision() == 0
    store.curate(gid, example=True, lesson="Offer oak only for tops.")
    assert store.revision() == 1
    g = store.guidance()
    assert g["lessons"] == ["Offer oak only for tops."]
    assert g["examples"][0]["brief"] == "A desk for two monitors"
    assert g["examples"][0]["comment"] == "Right size, fair price"


# -- recording and guidance ------------------------------------------------------------------------


def design_turn(cat: Any) -> list[bytes]:
    return [
        sse_message([{"type": "text", "text": "A desk."},
                     tool("update_design", design_input(cat, option="DK-A", length_mm=1400, note="Two screens"))],
                    "tool_use"),
        sse_message([tool("review_with_team", {"brief": "Desk for two screens"}, "toolu_2")], "tool_use"),
        sse_message([{"type": "text", "text": "Here it is."}]),
    ]


def test_every_turn_is_stored_with_its_steps_design_and_tokens(cat: Any, store: Store) -> None:
    api = EvalAPI(design_turn(cat))
    assistant = Assistant(cat, client=api.client(), store=store)
    events = run_chat(assistant, "I need a desk for two screens", spec={"option": "PT-A"})
    assert [e["type"] for e in events][-2:] == ["generation", "done"]
    gen = store.generation(events[-2]["id"])
    assert gen is not None and gen["brief"] == "I need a desk for two screens"
    assert gen["reply"] == "A desk.\n\nHere it is." and gen["error"] == ""
    assert gen["start_spec"]["option"] == "PT-A" and gen["final_spec"]["option"] == "DK-A"
    assert gen["design"]["product"] == "desk" and gen["design"]["buildable"] is True
    tools = [s for s in gen["steps"] if s["kind"] == "tool"]
    assert [t["tool"] for t in tools] == ["update_design", "review_with_team"]
    assert tools[0]["applied"] is True and tools[0]["failed_checks"] == []
    assert {s["agent"] for s in gen["steps"] if s["kind"] == "advice"} == {"structure", "materials", "guide"}
    assert gen["usage"]["input_tokens"] == 3 * 10 + 3 * 10  # three lead calls, three specialists
    assert gen["fingerprint"] == assistant.fingerprint() and gen["duration_ms"] >= 0

    # A failed turn is stored with its error, so failures show up in the quality view.
    api.lead.append(sse_message([{"type": "text", "text": "No."}], "refusal"))
    events = run_chat(assistant, "something odd", conversation_id=events[0]["conversation_id"])
    failed = store.generation(events[-2]["id"])
    assert failed is not None and "declined" in failed["error"] and failed["turn"] == 2
    assert failed["earlier"] == ["I need a desk for two screens"]


def test_without_a_store_nothing_is_recorded(cat: Any) -> None:
    api = EvalAPI([sse_message([{"type": "text", "text": "Hi."}])])
    events = run_chat(Assistant(cat, client=api.client()), "hi")
    assert "generation" not in [e["type"] for e in events]


def test_the_owners_lessons_and_examples_reach_the_designer(cat: Any, store: Store) -> None:
    gid = store.record_generation(gen_record())
    api = EvalAPI([sse_message([{"type": "text", "text": "Hi."}]), sse_message([{"type": "text", "text": "Hi."}])])
    assistant = Assistant(cat, client=api.client(), store=store)
    before = assistant.prompt_version()
    run_chat(assistant, "hi")
    assert api.lead_requests()[0]["system"] == SYSTEM
    store.curate(gid, example=True, lesson="Desks for adults are size mark 7.")
    run_chat(assistant, "hi again")
    system = api.lead_requests()[1]["system"]
    assert system.startswith(SYSTEM) and "- Desks for adults are size mark 7." in system
    assert "<request>A desk for two monitors</request>" in system and "140 x 70 x 74 cm" in system
    assert assistant.fingerprint() == before.split("+")[0] and assistant.prompt_version() == before + "+g1"


def test_the_fingerprint_follows_prompts_tools_and_models(cat: Any, monkeypatch: Any) -> None:
    monkeypatch.delenv("FC_TEAM_MODEL", raising=False)
    a = Assistant(cat, client=object())
    assert a.fingerprint() == Assistant(cat, client=object()).fingerprint()
    assert Assistant(cat, client=object(), model="claude-sonnet-5-5").fingerprint() != a.fingerprint()
    before = a.fingerprint()
    monkeypatch.setattr("furniture_configurator.assistant.agent.SYSTEM", SYSTEM + " Be brief.")
    assert a.fingerprint() != before
    monkeypatch.setattr("furniture_configurator.assistant.agent.SYSTEM", SYSTEM)
    b = Assistant(cat, client=object())
    b.tools = [*b.tools[:-1], {**b.tools[-1], "description": "changed"}]
    assert b.fingerprint() != a.fingerprint()


def test_autograde_grades_chat_turns_in_the_background(cat: Any, store: Store, monkeypatch: Any,
                                                       tmp_path: Path, criteria: Criteria) -> None:
    path = tmp_path / "criteria.yaml"
    save_criteria(criteria, path)
    monkeypatch.setenv("FC_CRITERIA", str(path))
    api = EvalAPI([sse_message([{"type": "text", "text": "Hi."}])], points={"fits": 5, "safe": 2})
    assistant = Assistant(cat, client=api.client(), store=store, autograde=True)

    async def go() -> str:
        events = [e async for e in assistant.chat(None, "hi")]
        await asyncio.gather(*assistant._background)
        return events[-2]["id"]

    gid = asyncio.run(go())
    gen = store.generation(gid)
    assert gen is not None and [r["source"] for r in gen["ratings"]] == ["claude"]
    assert gen["ratings"][0]["scores"] == {"fits": {"points": 5, "of": 5}, "safe": {"points": 2, "of": 2}}


# -- grader ----------------------------------------------------------------------------------------


def test_the_grader_scores_only_graded_criteria_on_their_scales(store: Store, criteria: Criteria) -> None:
    schema = grader_schema(criteria)["properties"]["scores"]
    assert set(schema["properties"]) == {"fits", "safe"} and schema["additionalProperties"] is False
    assert schema["properties"]["safe"]["properties"]["points"]["enum"] == [1, 2]
    assert list(schema["properties"]["fits"]["properties"]) == ["reason", "points"]  # reason first

    owner = store.record_generation(gen_record(brief="owner rated"))
    store.rate(owner, source="people", rater="owner", owner=True, criteria_version=1, comment="Spot on",
               scores=criteria.clean_scores({"fits": 5}))
    target = store.record_generation(gen_record(brief="grade me"))
    api = EvalAPI([], points={"fits": 3, "safe": 2})
    result = asyncio.run(Grader(api.client(), "claude-opus-5-5").grade(
        store.generation(target), criteria, store.calibration(exclude=target)))
    assert result["scores"] == {"fits": {"points": 3, "of": 5}, "safe": {"points": 2, "of": 2}}
    assert result["reasons"]["fits"] == "Because fits." and result["comment"] == "Good overall."
    body = api.grade_requests()[0]
    content = body["messages"][0]["content"]
    assert "<calibration>" in content and "Spot on" in content and "<request>grade me</request>" in content
    assert body["output_config"]["effort"] == "medium" and body["fallbacks"] == "default"
    assert "thinking" not in body and "tool_choice" not in body


def test_the_grader_rejects_refusals_and_unusable_answers(store: Store, criteria: Criteria) -> None:
    gen = store.generation(store.record_generation(gen_record()))
    api = EvalAPI([])
    grader = Grader(api.client(), "claude-opus-5-5")
    api.grade_stop = "refusal"
    with pytest.raises(GradeError, match="declined"):
        asyncio.run(grader.grade(gen, criteria))
    api.grade_stop = "end_turn"
    api.grade_reply = {"scores": {"fits": {"reason": "x", "points": 9}}, "summary": ""}
    with pytest.raises(GradeError, match="no usable scores"):
        asyncio.run(grader.grade(gen, criteria))


# -- suite -----------------------------------------------------------------------------------------


def test_expectations_are_checked_one_by_one() -> None:
    gen = gen_record()
    case = Case(id="desk", brief="b", expect=Expect(product="desk", buildable=True, length_mm=(1350, 1600),
                                                     size_mark=(6, 7), tier=["select", "premium"], max_price=300))
    results = {r["name"]: r["ok"] for r in check(case, gen)}
    assert results == {"Finished without an error": True, "Product is desk": True, "Passes every check": True,
                       "Length 1350-1600 mm": True, "Size mark 6-7": True, "Cost level select or premium": True,
                       "Costs at most CHF 300": False}
    same = gen_record(start_spec={"option": "PT-A", "size_mark": 2}, final_spec={"option": "PT-A", "size_mark": 2})
    assert check(Case(id="sofa", brief="b", expect=Expect(unchanged=True)), same)[-1]["ok"] is True
    assert check(Case(id="sofa", brief="b", expect=Expect(unchanged=True)), gen)[-1]["ok"] is False


def test_the_shipped_cases_load() -> None:
    cases = load_cases()
    assert len(cases) >= 10 and len({c.id for c in cases}) == len(cases)
    assert any(c.expect.unchanged for c in cases) and any(c.start for c in cases)


def test_a_case_can_be_added_from_a_generation_without_losing_comments(tmp_path: Path, store: Store) -> None:
    path = tmp_path / "cases.yaml"
    path.write_text("# my notes\ncases:\n- id: first\n  brief: A bench\n")
    gen = store.generation(store.record_generation(gen_record(created_at="2026-12-12T10:00:00Z")))
    case = add_case(case_from_generation(gen, "two-monitors"), path)
    assert case.expect.product == "desk" and case.expect.buildable is True
    assert path.read_text().startswith("# my notes") and [c.id for c in load_cases(path)] == ["first", "two-monitors"]
    with pytest.raises(ValueError, match="exists"):
        add_case(case, path)


def suite_api(cat: Any, points: dict[str, int]) -> EvalAPI:
    """Lead answers by brief: a desk brief builds a desk, anything else just replies."""
    api = EvalAPI([], points=points)
    base = api.handler

    def handler(request: Any) -> Any:
        body = json.loads(request.content)
        if body.get("stream"):
            api.requests.append(body)
            api.headers.append(request.headers)
            last = body["messages"][-1]["content"]
            if last[0]["type"] == "tool_result":
                return HX.Response(200, headers={"content-type": "text/event-stream"},
                                   content=sse_message([{"type": "text", "text": "Done."}]))
            if "desk" in last[-1]["text"]:
                blocks = [tool("update_design", design_input(cat, option="DK-A", size_mark=7, length_mm=1400))]
                return HX.Response(200, headers={"content-type": "text/event-stream"},
                                   content=sse_message(blocks, "tool_use"))
            return HX.Response(200, headers={"content-type": "text/event-stream"},
                               content=sse_message([{"type": "text", "text": "I can't build that."}]))
        return base(request)

    api.handler = handler  # type: ignore[method-assign]
    return api


def test_a_suite_run_checks_grades_and_compares(cat: Any, store: Store, criteria: Criteria) -> None:
    cases = [
        Case(id="desk", brief="A desk, 140 cm", expect=Expect(product="desk", length_mm=(1350, 1450))),
        Case(id="sofa", brief="A sofa", start={"option": "PT-A", "size_mark": 2}, expect=Expect(unchanged=True)),
        Case(id="wrong", brief="A desk please", expect=Expect(product="shelf")),
    ]

    def one_run(points: dict[str, int]) -> dict[str, Any]:
        api = suite_api(cat, points)
        assistant = Assistant(cat, client=api.client(), store=store)
        rid = store.create_run(fingerprint=assistant.prompt_version(), model=assistant.model,
                               grader_model="g", criteria_version=1, cases=len(cases))
        seen: list[str] = []
        run = asyncio.run(run_suite(assistant, store, criteria, cases, Grader(api.client(), "g"), run_id=rid,
                                    on_result=lambda cid, r: seen.append(cid)))
        assert sorted(seen) == ["desk", "sofa", "wrong"]
        return run

    first = one_run({"fits": 5, "safe": 2})
    assert first["status"] == "done"
    results = {r["case_id"]: r for r in first["results"]}
    assert results["desk"]["passed"] and results["sofa"]["passed"] and not results["wrong"]["passed"]
    assert results["desk"]["score"] == 100.0
    assert first["summary"]["passed"] == 2 and first["summary"]["cases"] == 3
    assert first["summary"]["criteria"]["fits"] == 100.0 and first["summary"]["tokens"]["input_tokens"] > 0
    gens = store.list_generations(criteria, view="all", origin="eval")["items"]
    assert {g["case_id"] for g in gens} == {"desk", "sofa", "wrong"}
    assert store.list_generations(criteria, view="all")["total"] == 0  # eval runs stay out of the chat views

    second = one_run({"fits": 2, "safe": 2})  # the grade drops below the pass score
    diff = compare(second, store.previous_run(second["id"]))
    assert diff["previous"] == first["id"] and diff["same_fingerprint"]
    assert diff["newly_failing"] == ["desk", "sofa"] and diff["score_change"] == -56.2  # 100 -> 43.8


# -- API -------------------------------------------------------------------------------------------


@pytest.fixture
def files(tmp_path: Path, monkeypatch: Any, criteria: Criteria) -> dict[str, Path]:
    crit, cases = tmp_path / "criteria.yaml", tmp_path / "cases.yaml"
    save_criteria(criteria, crit)
    cases.write_text(yaml.safe_dump({"cases": [{"id": "desk", "brief": "A desk, 140 cm",
                                                "expect": {"product": "desk"}}]}))
    monkeypatch.setenv("FC_CRITERIA", str(crit))
    monkeypatch.setenv("FC_CASES", str(cases))
    monkeypatch.delenv("FC_OWNER_KEY", raising=False)
    return {"criteria": crit, "cases": cases}


def test_anyone_can_rate_but_only_the_owner_sees_the_quality_views(cat: Any, store: Store, files: Any,
                                                                   monkeypatch: Any) -> None:
    from fastapi.testclient import TestClient

    gid = store.record_generation(gen_record())
    client = TestClient(create_app(assistant=Assistant(cat, client=EvalAPI([]).client(), store=store), store=store))
    assert client.get("/api/quality/me").json() == {"owner": False, "key_required": False, "recording": True}
    r = client.post(f"/api/quality/generations/{gid}/rating",
                    json={"rater": "abc123", "thumb": 1, "scores": {"fits": 4}, "comment": "Nice"})
    assert r.status_code == 200 and r.json()["score"] == 75.0 and r.json()["rater"] == "browser-abc123"
    assert client.post(f"/api/quality/generations/{gid}/rating",
                       json={"rater": "abc123", "scores": {"fits": 9}}).status_code == 422
    assert client.post("/api/quality/generations/nope/rating", json={"rater": "abc123"}).status_code == 404
    for path in ("summary", "generations", f"generations/{gid}", "cases", "runs"):
        assert client.get(f"/api/quality/{path}").status_code == 403, path
    # Behind a proxy, loopback alone is not enough.
    local = TestClient(create_app(store=store), client=("127.0.0.1", 5000))
    assert local.get("/api/quality/me").json()["owner"] is True
    assert local.get("/api/quality/me", headers={"X-Forwarded-For": "8.8.8.8"}).json()["owner"] is False
    # With a key, only the key counts.
    monkeypatch.setenv("FC_OWNER_KEY", "s3cret")
    assert local.get("/api/quality/summary").status_code == 403
    assert client.get("/api/quality/summary", headers={"X-Owner-Key": "s3cret"}).status_code == 200


def test_the_owner_edits_criteria_curates_and_adds_cases(cat: Any, store: Store, files: Any,
                                                        monkeypatch: Any) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("FC_OWNER_KEY", "k")
    h = {"X-Owner-Key": "k"}
    gid = store.record_generation(gen_record())
    client = TestClient(create_app(assistant=Assistant(cat, client=EvalAPI([]).client(), store=store), store=store))
    crit = client.get("/api/quality/criteria").json()
    assert crit["version"] == 2 and crit["shares"]["fits"] == 60.0
    crit["criteria"][0]["weight"] = 1
    saved = client.put("/api/quality/criteria", json=crit, headers=h)
    assert saved.status_code == 200 and saved.json()["version"] == 3 and saved.json()["shares"]["fits"] == 33.3
    assert client.put("/api/quality/criteria", json=crit, headers=h).status_code == 409  # stale version
    bad = {**saved.json(), "criteria": [{**saved.json()["criteria"][0], "scale": 1}]}
    assert client.put("/api/quality/criteria", json=bad, headers=h).status_code == 422

    owner_rating = client.post(f"/api/quality/generations/{gid}/rating", headers=h,
                               json={"rater": "abc", "scores": {"fits": 5}})
    assert owner_rating.json()["owner"] is True and owner_rating.json()["rater"] == "owner"
    curated = client.patch(f"/api/quality/generations/{gid}", json={"example": True, "lesson": "Keep it simple."},
                           headers=h).json()
    assert curated["example"] is True and curated["lesson"] == "Keep it simple."
    listed = client.get("/api/quality/generations?view=curated", headers=h).json()
    assert listed["total"] == 1
    detail = client.get(f"/api/quality/generations/{gid}", headers=h).json()
    assert detail["ratings"][0]["score"] == 100.0
    case = client.post("/api/quality/cases", json={"generation_id": gid}, headers=h).json()
    assert case["id"] == "a-desk-for-two-monitors" and case["expect"]["product"] == "desk"
    again = client.post("/api/quality/cases", json={"generation_id": gid}, headers=h).json()
    assert again["id"] == "a-desk-for-two-monitors-2"
    assert len(client.get("/api/quality/cases", headers=h).json()["cases"]) == 3


def test_the_owner_grades_and_runs_the_suite_from_the_api(cat: Any, store: Store, files: Any,
                                                          monkeypatch: Any) -> None:
    from fastapi.testclient import TestClient

    monkeypatch.setenv("FC_OWNER_KEY", "k")
    h = {"X-Owner-Key": "k"}
    api = suite_api(cat, {"fits": 4, "safe": 2})
    gid = store.record_generation(gen_record())
    with TestClient(create_app(assistant=Assistant(cat, client=api.client(), store=store), store=store)) as client:
        graded = client.post(f"/api/quality/generations/{gid}/grade", headers=h)
        assert graded.status_code == 200 and graded.json()["source"] == "claude" and graded.json()["score"] == 81.2
        started = client.post("/api/quality/runs", json={"grade": True, "note": "first"}, headers=h)
        assert started.status_code == 200 and started.json()["cases"] == 1
        for _ in range(100):
            runs = client.get("/api/quality/runs", headers=h).json()
            if runs["running"] is None:
                break
            time.sleep(0.05)
        assert runs["running"] is None and runs["runs"][0]["status"] == "done" and runs["changed"] is False
        run = client.get(f"/api/quality/runs/{started.json()['id']}", headers=h).json()
        assert run["results"][0]["passed"] is True and run["comparison"] == {"previous": None}
        assert run["note"] == "first"


def test_a_baseline_run_exists_for_the_current_prompts_and_tools(cat: Any, monkeypatch: Any) -> None:
    """Once evals/baseline.json is committed, a change to prompts or tools needs a new eval run."""
    if not BASELINE.is_file():
        pytest.skip("No eval baseline yet: run `fc eval run`, then `fc eval baseline`.")
    for key in ("FC_MODEL", "FC_TEAM_MODEL"):
        monkeypatch.delenv(key, raising=False)
    baseline = json.loads(BASELINE.read_text())
    assert Assistant(cat, client=object()).fingerprint() == baseline["fingerprint"], (
        "Prompts or tools changed since the last eval baseline: run `fc eval run`, check the result against "
        "the last run, then `fc eval baseline` and commit evals/baseline.json.")
