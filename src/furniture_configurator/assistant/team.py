"""The design team: a reviewer that fixes failing checks, and three specialists working in parallel.

Each team member is one structured-output request (JSON schema), so the result is always parseable.
The specialists only advise and pin notes to parts; the reviewer may change the design, and only
through the same validated path the lead designer uses (DesignSession.apply).
"""
from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

from ..provider import fallback_args
from .tools import (
    DesignSession,
    SpecChanges,
    ToolError,
    details,
    options_overview,
    spec_fields,
    strict_object,
    summary,
)

REVIEW_ROUNDS = 3
TEAM_EFFORT = "low"
NOTES_EACH = 1  # notes a specialist leaves on the piece: three specialists, three notes, not a dozen


@dataclass(frozen=True)
class Agent:
    id: str
    name: str
    color: str
    role: str


DESIGNER = Agent("designer", "Designer", "#3f6b4f", "Turns your words into a design")
REVIEWER = Agent("reviewer", "Reviewer", "#b5536a", "Runs every check and fixes what fails")
STRUCTURE = Agent("structure", "Structure", "#2f7f86", "Stiffness, stability and safety in use")
MATERIALS = Agent("materials", "Materials & price", "#b07a2a", "Wood choice, cost levels and offcuts")
GUIDE = Agent("guide", "Build guide", "#6b5aa6", "Steps, tools and the tricky moments")
AGENTS = [DESIGNER, REVIEWER, STRUCTURE, MATERIALS, GUIDE]

COMMON = (
    "You are part of a small team that designs simple, modern solid-wood furniture for people who build it "
    "themselves at home. The configurator has already computed the design from its catalog (parts, sizes, "
    "hardware, prices from Swiss DIY stores in CHF) and checked it against the project's safety and stability "
    "rules; trust those numbers and never invent others. Write for a home builder, not an engineer: plain "
    "words, short sentences, sizes in cm or mm. Say 'checked against the project's rules', never that "
    "something complies with a standard. Answer in the language the brief is written in."
)

SPECIALISTS: dict[str, tuple[Agent, str, list[str]]] = {
    STRUCTURE.id: (
        STRUCTURE,
        ("Your focus: stiffness, stability and safety in use, as an experienced cabinetmaker sees it. Interpret "
        "the check results and measurements for this person's use: where the piece is strongest, its weak "
        "spots, and what to watch when building or using it (wobble, tipping, sharp edges, loads)."),
        ["parts", "checks"],
    ),
    MATERIALS.id: (
        MATERIALS,
        ("Your focus: wood and cost. Compare the cost levels for this use (hardness, look, weight, price), say "
        "which one is worth it and why, where the money goes in the shopping list, and how to use offcuts."),
        ["parts", "shopping"],
    ),
    GUIDE.id: (
        GUIDE,
        ("Your focus: the build. From the manual, name the tools needed, the tricky moments (drilling square, "
        "glue-up, finishing), a realistic time for a first-timer, and one tip that saves a mistake."),
        ["parts", "steps"],
    ),
}

ADVICE_SCHEMA = strict_object({
    "summary": {"type": "string", "description": "One sentence, the most useful thing to know."},
    "notes": {
        "type": "array",
        "description": ("Exactly one note: the one thing in your field this person should know before building, "
                        "pinned to the part id from the parts list it is about."),
        "items": strict_object({
            "part": {"type": "string", "description": "A part id from the parts list."},
            "text": {"type": "string", "description": "Under 25 words."},
        }),
    },
    "suggestions": {
        "type": "array",
        "description": "At most two concrete changes (with sizes) that would clearly help; empty if none.",
        "items": {"type": "string"},
    },
})


def reviewer_schema(session: DesignSession) -> dict[str, Any]:
    return strict_object({
        "changes": strict_object(spec_fields(session.cat)),
        "explanation": {"type": "string", "description": "What you changed and why, one or two sentences."},
    })


REVIEWER_TASK = (
    "You are the reviewer. The design below fails one or more checks. Propose the smallest change to the "
    "design's inputs that makes every check pass while keeping the person's brief. Each failed check names a "
    "fix; stay inside the allowed ranges given. In `changes`, set only the fields you change and leave the "
    "others null (top_shape keep, corner_radius_mm 0). If no change inside the ranges can fix it, leave every field null and explain the trade-off."
)


class TeamError(Exception):
    """A team member could not answer (refusal, cut-off or unreadable output)."""


def add_usage(totals: dict[str, int] | None, message: Any) -> None:
    """Add a response's token counts to `totals` (input, output, cache reads and writes)."""
    usage = getattr(message, "usage", None)
    if totals is None or usage is None:
        return
    for key in ("input_tokens", "output_tokens", "cache_read_input_tokens", "cache_creation_input_tokens"):
        totals[key] = totals.get(key, 0) + int(getattr(usage, key, 0) or 0)


def final_text(message: Any) -> str:
    """Text the model produced, after the last fallback switch point (if any)."""
    blocks = list(message.content)
    start = max((i for i, b in enumerate(blocks) if b.type == "fallback"), default=-1) + 1
    return "".join(b.text for b in blocks[start:] if b.type == "text")


@dataclass
class Team:
    client: Any
    model: str
    usage: dict[str, int] | None = None  # token counts are added here when given

    async def ask(self, system: str, content: str, schema: dict[str, Any]) -> dict[str, Any]:
        """One structured-output request at low effort. Fallbacks re-run a declined request server-side."""
        import anthropic

        try:
            message = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=system,
                messages=[{"role": "user", "content": content}],
                output_config={"effort": TEAM_EFFORT, "format": {"type": "json_schema", "schema": schema}},
                **fallback_args(),
            )
        except anthropic.APIError as e:
            raise TeamError("could not be reached") from e
        add_usage(self.usage, message)
        if message.stop_reason == "refusal":
            raise TeamError("declined this one")
        if message.stop_reason == "max_tokens":
            raise TeamError("ran out of room")
        try:
            data = json.loads(final_text(message))
        except ValueError as e:
            raise TeamError("gave an unreadable answer") from e
        if not isinstance(data, dict):
            raise TeamError("gave an unreadable answer")
        return data

    # -- reviewer --------------------------------------------------------------------------------

    async def review(self, session: DesignSession, brief: str, emit: Any) -> list[dict[str, Any]]:
        """Fix failing checks in up to REVIEW_ROUNDS rounds. Returns one record per round."""
        rounds: list[dict[str, Any]] = []
        for n in range(1, REVIEW_ROUNDS + 1):
            current = summary(session.current())
            failed = current["checks"]["failed"]
            if not failed and current["buildable"]:
                break
            issues = [f["title"] for f in failed] or current["errors"]
            emit({"type": "activity", "agent": REVIEWER.id, "status": "working",
                  "label": f"Round {n}: fixing {', '.join(issues[:2])}"})
            content = (
                f"<brief>{brief}</brief>\n<design>{json.dumps(current)}</design>\n"
                f"<allowed>{json.dumps(options_overview(session.cat, current['spec']['option']))}</allowed>"
            )
            try:
                answer = await self.ask(f"{COMMON}\n\n{REVIEWER_TASK}", content, reviewer_schema(session))
                changes = SpecChanges.model_validate(answer.get("changes") or {})
            except (TeamError, ValueError) as e:
                rounds.append({"round": n, "issues": issues, "fixed": False, "explanation": f"The reviewer {e}."})
                emit({"type": "review", **rounds[-1]})
                break
            explanation = str(answer.get("explanation", ""))[:400]
            if not changes.model_dump(exclude_none=True):
                rounds.append({"round": n, "issues": issues, "fixed": False, "explanation": explanation})
                emit({"type": "review", **rounds[-1]})
                break
            try:
                result = session.apply(changes, by=REVIEWER.id, note=f"Review round {n}")
            except ToolError as e:
                result = {"applied": False, "errors": [str(e)]}
            after = summary(session.current())
            fixed = bool(result.get("applied")) and not after["checks"]["failed"] and after["buildable"]
            rounds.append({"round": n, "issues": issues, "fixed": fixed, "explanation": explanation,
                           "changes": changes.model_dump(exclude_none=True),
                           **({} if result.get("applied") else {"rejected": result.get("errors", [])})})
            emit({"type": "review", **rounds[-1]})
        return rounds

    # -- specialists -----------------------------------------------------------------------------

    async def advise(self, session: DesignSession, brief: str, agent_id: str, emit: Any) -> dict[str, Any]:
        agent, focus, sections = SPECIALISTS[agent_id]
        design = session.current()
        emit({"type": "activity", "agent": agent.id, "status": "working", "label": "Looking at the design"})
        parts = {p["id"] for p in design.get("parts", [])}
        content = f"<brief>{brief}</brief>\n<design>{json.dumps(summary(design))}</design>\n" + "\n".join(
            f"<{s}>{json.dumps(details(design, s))}</{s}>" for s in sections
        )
        try:
            answer = await self.ask(f"{COMMON}\n\n{focus}", content, ADVICE_SCHEMA)
        except TeamError as e:
            emit({"type": "activity", "agent": agent.id, "status": "error", "label": f"Skipped: {e}"})
            return {"agent": agent.name, "skipped": str(e)}
        notes = [
            {"part": str(n.get("part")), "text": str(n.get("text", ""))[:240]}
            for n in answer.get("notes") or [] if isinstance(n, dict) and n.get("part") in parts
        ][:NOTES_EACH]
        advice = {
            "agent": agent.name,
            "summary": str(answer.get("summary", ""))[:300],
            "notes": notes,
            "suggestions": [str(s)[:300] for s in answer.get("suggestions") or []][:2],
        }
        emit({"type": "notes", "agent": agent.id, **{k: advice[k] for k in ("summary", "notes", "suggestions")}})
        emit({"type": "activity", "agent": agent.id, "status": "done", "label": advice["summary"] or "Done"})
        return advice

    async def run(self, session: DesignSession, brief: str, emit: Any) -> dict[str, Any]:
        """The whole review: reviewer rounds first, then the specialists in parallel on the result."""
        emit({"type": "team", "agents": [a.id for a in (REVIEWER, *(s[0] for s in SPECIALISTS.values()))]})
        rounds = await self.review(session, brief, emit)
        final = summary(session.current())
        passed = final["checks"]["passed"]
        if not final["checks"]["failed"] and final["buildable"]:
            emit({"type": "activity", "agent": REVIEWER.id, "status": "done",
                  "label": f"All {passed} checks pass" + (f" after {len(rounds)} round(s)" if rounds else "")})
        else:
            emit({"type": "activity", "agent": REVIEWER.id, "status": "error",
                  "label": "Some checks still fail: the designer has to decide"})
        advice: list[dict[str, Any]] = []
        if session.current().get("parts"):
            advice = list(await asyncio.gather(*(self.advise(session, brief, a, emit) for a in SPECIALISTS)))
        return {"review_rounds": rounds, "specialists": advice, "design": final}
