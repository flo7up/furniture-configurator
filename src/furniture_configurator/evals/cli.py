"""`fc eval ...`: run the regression suite and read its results from the command line."""
from __future__ import annotations

import argparse
import asyncio
import json
import sys
from typing import Any

from .criteria import EVALS_DIR, load_criteria
from .store import Store

BASELINE = EVALS_DIR / "baseline.json"


def add_parser(sub: Any) -> None:
    ev = sub.add_parser("eval", help="Regression evals for the design assistant")
    cmds = ev.add_subparsers(dest="eval_cmd", required=True)
    cmds.add_parser("status", help="Have prompts or tools changed since the last eval run?")
    cmds.add_parser("cases", help="List the regression cases (evals/cases.yaml)")
    run = cmds.add_parser("run", help="Run the cases against the Claude API (costs credits) and grade them")
    run.add_argument("--case", action="append", default=[], metavar="ID", help="Only this case (repeatable)")
    run.add_argument("--no-grade", action="store_true", help="Check expectations only, without Claude's grade")
    run.add_argument("--note", default="", help="A note stored with the run, e.g. what you changed")
    run.add_argument("--yes", action="store_true", help="Do not ask before spending API credits")
    cmds.add_parser("runs", help="List recent eval runs")
    show = cmds.add_parser("show", help="Show one run case by case, against the run before")
    show.add_argument("run_id", nargs="?", help="Run id (default: the last finished run)")
    cmds.add_parser("baseline", help="Write evals/baseline.json from the last finished run")


def _assistant(store: Store) -> Any:
    from ..api import catalog
    from ..assistant.agent import Assistant

    return Assistant(catalog(), store=store)


def _score(value: Any) -> str:
    return "  -" if value is None else f"{value:5.1f}"


def print_run(run: dict[str, Any], comparison: dict[str, Any] | None = None) -> None:
    s = run.get("summary") or {}
    print(f"Run {run['id']}  {run['created_at']}  {run['status']}  prompts {run['fingerprint']}  model {run['model']}")
    if run.get("note"):
        print(f"  note: {run['note']}")
    print(f"  passed {s.get('passed', 0)}/{s.get('cases', run['cases'])}  score {_score(s.get('score')).strip()}  "
          f"expectations met {s.get('expectations_met')}%  errors {s.get('errors', 0)}  "
          f"tokens {(s.get('tokens') or {}).get('input_tokens', 0)} in / "
          f"{(s.get('tokens') or {}).get('output_tokens', 0)} out")
    changes = (comparison or {}).get("case_changes", {})
    for r in run["results"]:
        mark = "pass" if r["passed"] else "FAIL"
        delta = changes.get(r["case_id"])
        trend = f" ({delta:+.1f})" if delta else ""
        print(f"  {mark}  {_score(r['score'])}{trend:9}  {r['case_id']}")
        for x in r["expectations"] or []:
            if not x["ok"]:
                print(f"          - {x['name']}: {x['detail']}")
        if r["error"]:
            print(f"          - error: {r['error']}")
    if comparison and comparison.get("previous"):
        same = "same prompts and tools" if comparison["same_fingerprint"] else "prompts or tools changed"
        change = comparison["score_change"]
        print(f"  against run {comparison['previous']} ({same}): score "
              f"{'n/a' if change is None else f'{change:+.1f}'}, passed {comparison['passed_change']:+d}")
        if comparison["newly_failing"]:
            print(f"  newly failing: {', '.join(comparison['newly_failing'])}")
        if comparison["newly_passing"]:
            print(f"  newly passing: {', '.join(comparison['newly_passing'])}")


def main(args: argparse.Namespace) -> int:
    from .suite import compare, load_cases

    cmd = args.eval_cmd
    if cmd == "cases":
        for c in load_cases():
            expect = c.expect.model_dump(exclude_none=True)
            print(f"{c.id:28} {c.brief[:70]}")
            print(f"{'':28} expect {json.dumps(expect)}")
        return 0
    store = Store.default()
    if cmd == "status":
        current = _assistant(store).prompt_version()
        last = store.previous_run()
        print(f"Prompts and tools now: {current}")
        if last is None:
            print("No finished eval run yet. Run `fc eval run`.")
            return 1
        print(f"Last finished run:     {last['fingerprint']} ({last['id']}, {last['created_at']})")
        if last["fingerprint"] != current:
            print("Prompts, tools or guidance changed since then: run `fc eval run` to compare.")
            return 1
        print("Up to date.")
        return 0
    if cmd == "runs":
        for r in store.runs():
            s = r.get("summary") or {}
            print(f"{r['id']}  {r['created_at']}  {r['status']:8} {r['fingerprint']:16} "
                  f"passed {s.get('passed', '-')}/{r['cases']}  score {_score(s.get('score')).strip()}  {r['note']}")
        return 0
    if cmd == "show":
        run = store.run(args.run_id) if args.run_id else store.previous_run()
        if run is None:
            print("No such run.", file=sys.stderr)
            return 1
        print_run(run, compare(run, store.previous_run(run["id"])))
        return 0
    if cmd == "baseline":
        run = store.previous_run()
        current = _assistant(store).fingerprint()
        if run is None or run["fingerprint"].split("+")[0] != current:
            print("Run `fc eval run` with the current prompts and tools first.", file=sys.stderr)
            return 1
        s = run["summary"]
        BASELINE.write_text(json.dumps({
            "fingerprint": current, "run": run["id"], "created_at": run["created_at"], "model": run["model"],
            "score": s.get("score"), "passed": s.get("passed"), "cases": s.get("cases"),
            "results": {r["case_id"]: {"passed": r["passed"], "score": r["score"]} for r in run["results"]},
        }, indent=2) + "\n", encoding="utf-8")
        print(f"Wrote {BASELINE} from run {run['id']}.")
        return 0
    if cmd == "run":
        from ..assistant import status
        from .suite import start

        info = status()
        if not info["available"]:
            print(info["reason"], file=sys.stderr)
            return 1
        cases = [c for c in load_cases() if not args.case or c.id in args.case]
        if not cases:
            print("No cases to run.", file=sys.stderr)
            return 1
        if not args.yes:
            answer = input(f"Run {len(cases)} case(s) against the Claude API ({info['model']})? "
                           "This spends API credits. [y/N] ")
            if answer.strip().lower() not in {"y", "yes"}:
                return 1
        def progress(case_id: str, result: dict[str, Any]) -> None:
            print(f"  {'pass' if result['passed'] else 'FAIL'}  {_score(result['score'])}  {case_id}", flush=True)

        rid, coro = start(_assistant(store), store, load_criteria(), cases, grade=not args.no_grade,
                          note=args.note, on_result=progress)
        print(f"Run {rid}: {len(cases)} case(s)...")
        run = asyncio.run(coro)
        print()
        print_run(run, compare(run, store.previous_run(rid)))
        return 0 if all(r["passed"] for r in run["results"]) else 2
    return 1
