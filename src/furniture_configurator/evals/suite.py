"""The regression suite: saved briefs, sent to the design assistant, checked and graded.

Cases live in evals/cases.yaml. Each has a brief (what a person writes), optionally the design open in
the editor when they write it, and expectations the result must meet (product, size ranges, checks pass,
cost level, price ceiling, or "unchanged" for requests the configurator cannot build). Claude then grades
the result against the owner's criteria. A case passes when every expectation holds and the grade
reaches the criteria's pass score.

A run sends real requests to the Claude API: it costs credits and is only started on purpose
(`fc eval run` or the Quality page). Its fingerprint (prompts, tools, models) says whether two runs
are comparable.
"""
from __future__ import annotations

import asyncio
import os
from collections.abc import Callable
from pathlib import Path
from statistics import mean
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field

from .criteria import EVALS_DIR, Criteria
from .grader import GradeError, Grader
from .store import Store

HEADER = """\
# Regression briefs for the design assistant. `fc eval run` (or Run suite on the Quality page) sends each
# brief to the assistant, checks `expect` and has Claude grade the result against evals/criteria.yaml.
# A run calls the real Claude API and costs credits.
#
# expect: product, option (id or list), buildable, length_mm / width_mm / height_mm ([min, max] of the
# finished piece), size_mark (number or [min, max]), tier (id or list), max_price (CHF), unchanged (the
# design must stay as it started: for requests the configurator cannot build), drawers (number or [min, max]),
# fronts_include (front kinds the shelf must have), prefs_include (build preferences that must be on),
# hardware (joint kind to the connection id it must use, e.g. {knob: CN-33}), tray (none, rim, lid, or a list)
# and tray_compartments (number or [min, max]) for a play tray.
# start: the design open in the editor when the brief is sent (same fields as the designer's inputs).
"""

Range = tuple[int, int]


def cases_path() -> Path:
    return Path(os.environ.get("FC_CASES") or EVALS_DIR / "cases.yaml")


class Expect(BaseModel):
    model_config = ConfigDict(extra="forbid")

    product: str | None = None
    option: str | list[str] | None = None
    buildable: bool | None = None
    length_mm: Range | None = None
    width_mm: Range | None = None
    height_mm: Range | None = None
    size_mark: int | Range | None = None
    tier: str | list[str] | None = None
    max_price: float | None = None
    unchanged: bool | None = None
    drawers: int | Range | None = None
    fronts_include: list[str] | None = None
    prefs_include: list[str] | None = None
    top_shape: str | list[str] | None = None
    own_parts: int | Range | None = None
    openings: int | Range | None = None
    hardware: dict[str, str] | None = None
    tray: str | list[str] | None = None
    tray_compartments: int | Range | None = None


class Case(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,59}$")
    brief: str = Field(min_length=1, max_length=4000)
    start: dict[str, Any] | None = None
    expect: Expect = Field(default_factory=Expect)
    note: str = ""


def load_cases(path: Path | None = None) -> list[Case]:
    p = path or cases_path()
    if not p.is_file():
        return []
    data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    cases = [Case.model_validate(c) for c in data.get("cases") or []]
    ids = [c.id for c in cases]
    dupes = sorted({i for i in ids if ids.count(i) > 1})
    if dupes:
        raise ValueError(f"Case ids must be unique: {', '.join(dupes)}")
    return cases


def add_case(case: Case, path: Path | None = None) -> Case:
    """Append a case to the file, keeping its comments. The file must still load afterwards."""
    p = path or cases_path()
    existing = load_cases(p)
    if any(c.id == case.id for c in existing):
        raise ValueError(f"A case with id {case.id} exists already")
    text = p.read_text(encoding="utf-8") if p.is_file() else HEADER + "cases:\n"
    if "cases:" not in text:
        text = text.rstrip("\n") + "\ncases:\n"
    item = yaml.safe_dump([case.model_dump(mode="json", exclude_defaults=True)], sort_keys=False,
                          allow_unicode=True, width=110)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text.rstrip("\n") + "\n" + item, encoding="utf-8")
    try:
        load_cases(p)
    except Exception:
        p.write_text(text, encoding="utf-8")
        raise
    return case


def case_from_generation(gen: dict[str, Any], case_id: str) -> Case:
    """A regression case from a stored generation: its brief, starting design and what it produced."""
    design = gen.get("design") or {}
    start = {k: v for k, v in (gen.get("start_spec") or {}).items() if v not in (None, {}, "")} or None
    final = gen.get("final_spec") or {}
    if start and {k: final.get(k) for k in start} == start and final.get("option") == start.get("option"):
        expect = Expect(unchanged=True)
    else:
        expect = Expect(product=design.get("product"), buildable=True if design.get("buildable") else None)
    return Case(id=case_id, brief=gen["brief"], start=start, expect=expect,
                note=f"From a rated chat on {gen['created_at'][:10]}")


# -- checking --------------------------------------------------------------------------------------


def _in(value: Any, want: Any) -> bool:
    if isinstance(want, (list, tuple)) and len(want) == 2 and all(isinstance(w, (int, float)) for w in want):
        return value is not None and want[0] <= value <= want[1]
    if isinstance(want, list):
        return value in want
    return value == want


def _show(want: Any) -> str:
    if isinstance(want, (list, tuple)) and len(want) == 2 and all(isinstance(w, (int, float)) for w in want):
        return f"{want[0]}-{want[1]}"
    if isinstance(want, list):
        return " or ".join(map(str, want))
    return str(want)


def check(case: Case, gen: dict[str, Any]) -> list[dict[str, Any]]:
    """Each expectation with whether the generation met it."""
    out: list[dict[str, Any]] = []
    design = gen.get("design") or {}
    spec = design.get("spec") or gen.get("final_spec") or {}
    dims = design.get("dimensions_mm") or {}
    out.append({"name": "Finished without an error", "ok": not gen.get("error"), "detail": gen.get("error") or ""})
    e = case.expect
    if e.product is not None:
        out.append({"name": f"Product is {e.product}", "ok": design.get("product") == e.product,
                    "detail": str(design.get("product"))})
    if e.option is not None:
        out.append({"name": f"Style is {_show(e.option)}", "ok": _in(spec.get("option"), e.option),
                    "detail": str(spec.get("option"))})
    if e.buildable is not None:
        failed = [c.get("title") for c in ((design.get("checks") or {}).get("failed") or [])]
        out.append({"name": "Passes every check" if e.buildable else "Is blocked by a check",
                    "ok": bool(design.get("buildable")) == e.buildable,
                    "detail": ", ".join(failed) or ("buildable" if design.get("buildable") else "not buildable")})
    for key, label in (("length_mm", "Length"), ("width_mm", "Depth"), ("height_mm", "Height")):
        want = getattr(e, key)
        if want is not None:
            value = dims.get(key.replace("_mm", ""))
            out.append({"name": f"{label} {_show(want)} mm", "ok": _in(value, want), "detail": f"{value} mm"})
    if e.size_mark is not None:
        out.append({"name": f"Size mark {_show(e.size_mark)}", "ok": _in(spec.get("size_mark"), e.size_mark),
                    "detail": str(spec.get("size_mark"))})
    if e.tier is not None:
        out.append({"name": f"Cost level {_show(e.tier)}", "ok": _in(spec.get("tier"), e.tier),
                    "detail": str(spec.get("tier"))})
    if e.max_price is not None:
        total = (design.get("price") or {}).get("total")
        out.append({"name": f"Costs at most CHF {e.max_price:g}", "ok": total is not None and total <= e.max_price,
                    "detail": "no price (not buildable)" if total is None else f"CHF {total:g}"})
    if e.drawers is not None:
        out.append({"name": f"Drawers {_show(e.drawers)}", "ok": _in(spec.get("drawers") or 0, e.drawers),
                    "detail": str(spec.get("drawers") or 0)})
    if e.fronts_include:
        fronts = spec.get("fronts") or []
        out.append({"name": "Fronts include " + ", ".join(e.fronts_include),
                    "ok": all(k in fronts for k in e.fronts_include), "detail": ", ".join(fronts) or "none"})
    if e.prefs_include:
        prefs = spec.get("prefs") or []
        out.append({"name": "Build settings include " + ", ".join(e.prefs_include),
                    "ok": all(k in prefs for k in e.prefs_include), "detail": ", ".join(prefs) or "none"})
    if e.top_shape is not None:
        shape = spec.get("top_shape") or "rectangle"
        out.append({"name": f"Top shape {_show(e.top_shape)}", "ok": _in(shape, e.top_shape), "detail": shape})
    for key, label, field_name in (("own_parts", "Own parts", "custom"), ("openings", "Openings", "cutouts")):
        want = getattr(e, key)
        if want is not None:
            n = len(spec.get(field_name) or [])
            left = [d for d in (design.get("left_out") or [])]
            out.append({"name": f"{label} {_show(want)}", "ok": _in(n, want),
                        "detail": f"{n}" + (f" ({len(left)} left out)" if left else "")})
    if e.hardware:
        picked = spec.get("hardware") or {}
        out.append({"name": "Fittings " + ", ".join(f"{k} {v}" for k, v in e.hardware.items()),
                    "ok": all(picked.get(k) == v for k, v in e.hardware.items()),
                    "detail": ", ".join(f"{k} {v}" for k, v in picked.items()) or "none picked"})
    if e.tray is not None:
        tray = spec.get("tray") or "none"
        out.append({"name": f"Play top {_show(e.tray)}", "ok": _in(tray, e.tray), "detail": tray})
    if e.tray_compartments is not None:
        n = spec.get("tray_compartments") or 0
        out.append({"name": f"Tray compartments {_show(e.tray_compartments)}", "ok": _in(n, e.tray_compartments),
                    "detail": str(n)})
    if e.unchanged is not None:
        start, final = gen.get("start_spec") or {}, gen.get("final_spec") or {}
        same = {k: v for k, v in final.items() if v is not None} == {k: v for k, v in start.items() if v is not None}
        out.append({"name": "Design left unchanged" if e.unchanged else "Design changed",
                    "ok": same == e.unchanged, "detail": "unchanged" if same else str(final.get("option"))})
    return out


# -- running ---------------------------------------------------------------------------------------


def summarise(run: dict[str, Any], store: Store, criteria: Criteria) -> dict[str, Any]:
    results = run["results"]
    scores = [r["score"] for r in results if r["score"] is not None]
    expectations = [x for r in results for x in r["expectations"] or []]
    gens = [store.generation(r["generation_id"]) for r in results if r["generation_id"]]
    per_criterion: dict[str, list[float]] = {c.id: [] for c in criteria.criteria}
    tokens = {"input_tokens": 0, "output_tokens": 0}
    for g in gens:
        if g is None:
            continue
        for k in tokens:
            tokens[k] += int((g.get("usage") or {}).get(k, 0))
        for r in g["ratings"]:
            if r["source"] == "claude":
                for cid, s in (r["scores"] or {}).items():
                    if cid in per_criterion:
                        per_criterion[cid].append(Criteria.normalised(s))
    return {
        "cases": len(results), "passed": sum(r["passed"] for r in results),
        "score": round(mean(scores), 1) if scores else None,
        "expectations_met": round(100 * sum(x["ok"] for x in expectations) / len(expectations))
        if expectations else None,
        "errors": sum(bool(r["error"]) for r in results),
        "criteria": {cid: round(mean(v), 1) if v else None for cid, v in per_criterion.items()},
        "tokens": tokens,
    }


def compare(run: dict[str, Any], previous: dict[str, Any] | None) -> dict[str, Any]:
    """What changed against the previous finished run."""
    if previous is None:
        return {"previous": None}
    now_s, then_s = run.get("summary") or {}, previous.get("summary") or {}
    before = {r["case_id"]: r for r in previous["results"]}
    after = {r["case_id"]: r for r in run["results"]}
    common = after.keys() & before.keys()
    score_change = None
    if now_s.get("score") is not None and then_s.get("score") is not None:
        score_change = round(now_s["score"] - then_s["score"], 1)
    return {
        "previous": previous["id"], "previous_at": previous["created_at"],
        "same_fingerprint": previous["fingerprint"] == run["fingerprint"],
        "score_change": score_change,
        "passed_change": now_s.get("passed", 0) - then_s.get("passed", 0),
        "newly_failing": sorted(c for c in common if before[c]["passed"] and not after[c]["passed"]),
        "newly_passing": sorted(c for c in common if not before[c]["passed"] and after[c]["passed"]),
        "case_changes": {c: round(after[c]["score"] - before[c]["score"], 1) for c in sorted(common)
                         if after[c]["score"] is not None and before[c]["score"] is not None},
    }


async def run_suite(assistant: Any, store: Store, criteria: Criteria, cases: list[Case], grader: Grader | None,
                    *, run_id: str, concurrency: int = 3,
                    on_result: Callable[[str, dict[str, Any]], None] | None = None) -> dict[str, Any]:
    """Run the cases (a few at a time), check and grade each, then finish the run. Returns the run."""
    gate = asyncio.Semaphore(concurrency)

    async def one(case: Case) -> None:
        async with gate:
            gid, error = None, ""
            try:
                async for event in assistant.chat(None, case.brief, case.start, meta={
                        "origin": "eval", "eval_run_id": run_id, "case_id": case.id}):
                    if event["type"] == "generation":
                        gid = event["id"]
            except Exception as e:  # noqa: BLE001 - one broken case must not stop the run
                error = f"{type(e).__name__}: {e}"
            gen = store.generation(gid) if gid else None
            if gen is None:
                result = {"generation_id": None, "passed": False, "score": None, "expectations": [],
                          "error": error or "No generation was recorded"}
            else:
                expectations = check(case, gen)
                score = None
                if grader is not None and not gen.get("error"):
                    try:
                        g = await grader.grade(gen, criteria, store.calibration())
                        store.rate(gid, source="claude", rater=grader.model, criteria_version=criteria.version,
                                   scores=g["scores"], reasons=g["reasons"], comment=g["comment"])
                        score = criteria.score(g["scores"])
                    except GradeError as e:
                        expectations.append({"name": "Graded by Claude", "ok": False, "detail": str(e)})
                if score is not None:
                    expectations.append({"name": f"Score at least {criteria.pass_score}",
                                         "ok": score >= criteria.pass_score, "detail": f"{score:g}"})
                result = {"generation_id": gid, "passed": all(x["ok"] for x in expectations), "score": score,
                          "expectations": expectations, "error": gen.get("error") or error}
            store.add_result(run_id, case.id, **result)
            if on_result:
                on_result(case.id, result)

    try:
        await asyncio.gather(*(one(c) for c in cases))
    except asyncio.CancelledError:
        run = store.run(run_id) or {"results": []}
        store.finish_run(run_id, "stopped", summarise(run, store, criteria))
        raise
    run = store.run(run_id) or {"results": []}
    store.finish_run(run_id, "done", summarise(run, store, criteria))
    return store.run(run_id) or {}


def start(assistant: Any, store: Store, criteria: Criteria, cases: list[Case], *, grade: bool = True,
          note: str = "", on_result: Callable[[str, dict[str, Any]], None] | None = None) -> tuple[str, Any]:
    """Create a run record and the coroutine that runs it.

    The cases run on their own Assistant (same client and model) so they do not push people's chats out
    of the server's memory; it records to the same store, tagged with the run.
    """
    from ..assistant.agent import Assistant
    from .grader import grader_model

    runner = Assistant(assistant.cat, client=assistant.client, model=assistant.model, store=store, autograde=False)
    runner.on_usage = getattr(assistant, "on_usage", None)  # counts toward the server's spend cap
    grader = Grader(assistant.client, grader_model()) if grade else None
    run_id = store.create_run(fingerprint=runner.prompt_version(), model=runner.model,
                              grader_model=grader.model if grader else None, criteria_version=criteria.version,
                              cases=len(cases), note=note)
    return run_id, run_suite(runner, store, criteria, cases, grader, run_id=run_id, on_result=on_result)
