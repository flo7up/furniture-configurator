"""The Quality API: ratings from the chat, and the owner's views (criteria, generations, eval runs).

GET   /api/quality/me                      is this browser the owner; is recording on
GET   /api/quality/criteria                the criteria people rate against
PUT   /api/quality/criteria                owner: save a new version of the criteria
POST  /api/quality/generations/{id}/rating anyone: thumbs, points per criterion, a comment
GET   /api/quality/summary                 owner: quality over time, per criterion, people vs Claude
GET   /api/quality/generations             owner: generations, worst-rated first (view=attention)
GET   /api/quality/generations/{id}        owner: one generation with its steps and ratings
PATCH /api/quality/generations/{id}        owner: use as an example, attach a lesson
POST  /api/quality/generations/{id}/grade  owner: have Claude grade it now (costs credits)
GET   /api/quality/cases                   owner: the regression cases
POST  /api/quality/cases                   owner: add a generation's brief as a regression case
GET   /api/quality/runs                    owner: eval runs and whether prompts or tools changed since
GET   /api/quality/runs/{id}               owner: one run, case by case, against the run before
POST  /api/quality/runs                    owner: start an eval run in the background (costs credits)
POST  /api/quality/runs/{id}/stop          owner: stop the running eval run

Owner requests carry the key set in FC_OWNER_KEY (header X-Owner-Key). Without a key, only requests
made directly on this machine count as the owner (loopback, no proxy headers). Set FC_OWNER_KEY whenever
the server can be reached from other machines or sits behind a proxy.
"""
from __future__ import annotations

import asyncio
import hmac
import ipaddress
import os
import re
from collections.abc import Callable
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field, ValidationError

from .evals.criteria import Criteria, load_criteria, save_criteria
from .evals.store import Store

PROXY_HEADERS = ("x-forwarded-for", "forwarded", "x-real-ip")


def is_owner(request: Request) -> bool:
    key = os.environ.get("FC_OWNER_KEY", "")
    if key:
        return hmac.compare_digest(request.headers.get("x-owner-key", "").encode(), key.encode())
    if any(h in request.headers for h in PROXY_HEADERS):
        return False
    try:
        return ipaddress.ip_address(request.client.host if request.client else "").is_loopback
    except ValueError:
        return False


def require_owner(request: Request) -> None:
    if not is_owner(request):
        raise HTTPException(403, "Only the owner can see this. Send the key from FC_OWNER_KEY as X-Owner-Key.")


class RatingIn(BaseModel):
    rater: str = Field(min_length=1, max_length=64, pattern=r"^[A-Za-z0-9_-]+$")
    thumb: int | None = None
    scores: dict[str, int | None] = Field(default_factory=dict)
    comment: str = Field(default="", max_length=2000)


class CurateIn(BaseModel):
    example: bool | None = None
    lesson: str | None = Field(default=None, max_length=600)


class CaseIn(BaseModel):
    generation_id: str
    id: str | None = Field(default=None, max_length=60)


class RunIn(BaseModel):
    cases: list[str] | None = None
    grade: bool = True
    note: str = Field(default="", max_length=300)


def with_scores(rating: dict[str, Any], criteria: Criteria) -> dict[str, Any]:
    return {**rating, "score": criteria.score(rating.get("scores"))}


def quality_router(get_store: Callable[[], Store | None], get_assistant: Callable[[], Any],
                   assistant_ready: Callable[[], tuple[bool, str]]) -> APIRouter:
    router = APIRouter(prefix="/api/quality")
    running: dict[str, Any] = {"id": None, "task": None}

    def store() -> Store:
        s = get_store()
        if s is None:
            raise HTTPException(503, "Recording is switched off on this server (FC_RECORD=0).")
        return s

    def generation(gid: str) -> dict[str, Any]:
        gen = store().generation(gid)
        if gen is None:
            raise HTTPException(404, "No such generation")
        return gen

    def ready() -> None:
        ok, reason = assistant_ready()
        if not ok:
            raise HTTPException(409, reason)

    @router.get("/me")
    def me(request: Request) -> dict[str, Any]:
        return {"owner": is_owner(request), "key_required": bool(os.environ.get("FC_OWNER_KEY")),
                "recording": get_store() is not None}

    @router.get("/criteria")
    def get_criteria() -> dict[str, Any]:
        c = load_criteria()
        return {**c.model_dump(), "shares": c.shares()}

    @router.put("/criteria")
    def put_criteria(body: dict[str, Any], request: Request) -> dict[str, Any]:
        require_owner(request)
        try:
            new = Criteria.model_validate(body)
        except ValidationError as e:
            first = e.errors()[0]
            where = ".".join(str(x) for x in first["loc"])
            raise HTTPException(422, f"{where}: {first['msg']}") from e
        if new.version != load_criteria().version:
            raise HTTPException(409, "The criteria changed since you opened them. Reload and try again.")
        saved = save_criteria(new)
        return {**saved.model_dump(), "shares": saved.shares()}

    @router.post("/generations/{gid}/rating")
    def rate(gid: str, body: RatingIn, request: Request) -> dict[str, Any]:
        criteria = load_criteria()
        try:
            scores = criteria.clean_scores(body.scores)
            owner = is_owner(request)
            rating = store().rate(gid, source="people", rater="owner" if owner else f"browser-{body.rater}",
                                  owner=owner, thumb=body.thumb, scores=scores, comment=body.comment,
                                  criteria_version=criteria.version)
        except KeyError as e:
            raise HTTPException(404, "No such generation") from e
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        return with_scores(rating, criteria)

    @router.get("/summary")
    def summary(request: Request, days: int = 30) -> dict[str, Any]:
        require_owner(request)
        return store().summary(load_criteria(), days=max(1, min(days, 365)))

    @router.get("/wishes")
    def wishes(request: Request, limit: int = 100) -> dict[str, Any]:
        """What people asked for that the designer could only come close to."""
        require_owner(request)
        return {"wishes": store().wishes(limit=max(1, min(limit, 500)))}

    @router.get("/generations")
    def generations(request: Request, view: str = "attention", limit: int = 50, offset: int = 0,
                    origin: str = "chat") -> dict[str, Any]:
        require_owner(request)
        try:
            return store().list_generations(load_criteria(), view=view, limit=max(1, min(limit, 200)),
                                            offset=max(0, offset), origin=origin)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e

    @router.get("/generations/{gid}")
    def get_generation(gid: str, request: Request) -> dict[str, Any]:
        require_owner(request)
        criteria = load_criteria()
        gen = generation(gid)
        gen["ratings"] = [with_scores(r, criteria) for r in gen["ratings"]]
        return gen

    @router.patch("/generations/{gid}")
    def curate(gid: str, body: CurateIn, request: Request) -> dict[str, Any]:
        require_owner(request)
        generation(gid)
        return store().curate(gid, example=body.example, lesson=body.lesson)

    @router.post("/generations/{gid}/grade")
    async def grade(gid: str, request: Request) -> dict[str, Any]:
        require_owner(request)
        ready()
        from .evals.grader import GradeError, Grader, grader_model

        gen, criteria, s = generation(gid), load_criteria(), store()
        try:
            result = await Grader(get_assistant().client, grader_model()).grade(
                gen, criteria, s.calibration(exclude=gid))
        except GradeError as e:
            raise HTTPException(502, f"Claude could not grade this: {e}") from e
        rating = s.rate(gid, source="claude", rater=grader_model(), criteria_version=criteria.version,
                        scores=result["scores"], reasons=result["reasons"], comment=result["comment"])
        return with_scores(rating, criteria)

    @router.get("/cases")
    def cases(request: Request) -> dict[str, Any]:
        require_owner(request)
        from .evals.suite import load_cases

        return {"cases": [c.model_dump(mode="json", exclude_defaults=True) for c in load_cases()]}

    @router.post("/cases")
    def add_case_from(body: CaseIn, request: Request) -> dict[str, Any]:
        require_owner(request)
        from .evals.suite import add_case, case_from_generation, load_cases

        gen = generation(body.generation_id)
        taken = {c.id for c in load_cases()}
        base = body.id or re.sub(r"[^a-z0-9]+", "-", gen["brief"].lower()).strip("-")[:40].strip("-") or "case"
        case_id, n = base, 2
        while not body.id and case_id in taken:
            case_id, n = f"{base}-{n}", n + 1
        try:
            case = add_case(case_from_generation(gen, case_id))
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        return case.model_dump(mode="json", exclude_defaults=True)

    def run_status() -> dict[str, Any]:
        s = store()
        last = s.previous_run()
        current = get_assistant().prompt_version()
        task = running["task"]
        return {
            "prompt_version": current,
            "last_run": {k: last[k] for k in ("id", "created_at", "fingerprint", "summary")} if last else None,
            "changed": last is not None and last["fingerprint"] != current,
            "running": running["id"] if task is not None and not task.done() else None,
        }

    @router.get("/runs")
    def runs(request: Request) -> dict[str, Any]:
        require_owner(request)
        return {"runs": store().runs(), **run_status()}

    @router.get("/runs/{rid}")
    def run(rid: str, request: Request) -> dict[str, Any]:
        require_owner(request)
        from .evals.suite import compare

        s = store()
        found = s.run(rid)
        if found is None:
            raise HTTPException(404, "No such run")
        return {**found, "comparison": compare(found, s.previous_run(rid))}

    @router.post("/runs")
    async def start_run(body: RunIn, request: Request) -> dict[str, Any]:
        require_owner(request)
        ready()
        from .evals.suite import load_cases, start

        if running["task"] is not None and not running["task"].done():
            raise HTTPException(409, "An eval run is already going.")
        chosen = [c for c in load_cases() if body.cases is None or c.id in body.cases]
        if not chosen:
            raise HTTPException(422, "No cases to run.")
        rid, coro = start(get_assistant(), store(), load_criteria(), chosen, grade=body.grade, note=body.note)
        running["id"], running["task"] = rid, asyncio.create_task(coro)
        return {"id": rid, "cases": len(chosen)}

    @router.post("/runs/{rid}/stop")
    async def stop_run(rid: str, request: Request) -> dict[str, Any]:
        require_owner(request)
        task = running["task"]
        if running["id"] != rid or task is None or task.done():
            raise HTTPException(409, "That run is not going.")
        task.cancel()
        # The run records its own outcome ("stopped"); wait for that, whatever it raises.
        await asyncio.gather(task, return_exceptions=True)
        return {"id": rid, "status": "stopped"}

    return router
