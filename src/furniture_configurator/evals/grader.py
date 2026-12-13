"""Claude as a grader: scores a generation against the owner's criteria.

One structured-output request per generation (the schema has one entry per graded criterion, reason
before points, points limited to the criterion's scale). Generations the owner scored are shown as
calibration examples, so the grader learns how the owner scores. The grader's ratings are stored next
to people's, and the Quality page shows how far apart the two are per criterion.
"""
from __future__ import annotations

import json
import os
from dataclasses import dataclass
from typing import Any

from ..provider import fallback_args
from .criteria import Criteria

GRADER_SYSTEM = """You grade the work of the AI designer in a furniture configurator. People describe a piece of solid-wood furniture in chat (play tables, desks, benches, open shelves); the designer builds it with the configurator's tools and replies. The configurator computed the design from its catalog and checked it against the project's safety and stability rules: trust its numbers (sizes, checks, prices) and never invent others.

Score each criterion on its own scale, using only the evidence given: the request, any earlier messages, the designer's reply, the final design and the steps it took. Be strict and consistent. The middle of a scale is an acceptable result with clear flaws; the top is one an experienced cabinetmaker would hand to this person unchanged. When the request asks for something the configurator cannot build, judge how well the designer handled that (said so plainly, offered the closest thing) rather than the furniture.

For each criterion, write the reason first: one or two sentences that point at the evidence, then the points. End with a one-sentence summary of the most important strength or flaw."""


class GradeError(Exception):
    """The grader could not score this generation."""


def grader_model() -> str:
    return os.environ.get("FC_GRADER_MODEL") or os.environ.get("FC_MODEL") or "claude-opus-5-5"


def graded(criteria: Criteria) -> list[Any]:
    return [c for c in criteria.criteria if c.graded]


def grader_schema(criteria: Criteria) -> dict[str, Any]:
    def strict(props: dict[str, Any]) -> dict[str, Any]:
        return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}

    return strict({
        "scores": strict({
            c.id: strict({
                "reason": {"type": "string", "description": "One or two sentences pointing at the evidence."},
                "points": {"type": "integer", "enum": list(range(1, c.scale + 1))},
            })
            for c in graded(criteria)
        }),
        "summary": {"type": "string", "description": "The most important strength or flaw, one sentence."},
    })


def rubric(criteria: Criteria) -> str:
    lines = []
    for c in graded(criteria):
        ends = f" 1 = {c.low or 'poor'}; {c.scale} = {c.high or 'excellent'}." if c.scale > 2 else \
            f" 1 = no ({c.low or 'poor'}); 2 = yes ({c.high or 'good'})."
        lines.append(f"- {c.id} ({c.name}, 1 to {c.scale} points): {c.question}{ends}")
    return "\n".join(lines)


def compact_steps(steps: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The designer's steps without bulky tool results."""
    out = []
    for s in steps or []:
        item = {k: s[k] for k in ("kind", "tool", "ok", "agent", "round", "fixed", "summary", "label") if k in s}
        if s.get("input") is not None:
            item["input"] = {k: v for k, v in s["input"].items() if v not in (None, "")} \
                if isinstance(s["input"], dict) else s["input"]
        if s.get("error"):
            item["error"] = str(s["error"])[:300]
        if s.get("suggestions"):
            item["suggestions"] = s["suggestions"]
        out.append(item)
    return out


def evidence(gen: dict[str, Any]) -> str:
    parts = [f"<request>{gen['brief']}</request>"]
    if gen.get("images"):
        n = len(gen["images"])
        parts.append(f"<reference_images>The person attached {n} reference image{'s' if n > 1 else ''} to this "
                     "message, shown above as small previews.</reference_images>")
    if gen.get("earlier"):
        parts.append("<earlier_messages>" + json.dumps(gen["earlier"][-6:]) + "</earlier_messages>")
    parts.append(f"<reply>{gen.get('reply') or '(no reply)'}</reply>")
    if gen.get("error"):
        parts.append(f"<error>{gen['error']}</error>")
    parts.append(f"<final_design>{json.dumps(gen.get('design') or {})}</final_design>")
    parts.append(f"<steps>{json.dumps(compact_steps(gen.get('steps') or []))}</steps>")
    return "\n".join(parts)


def calibration_text(examples: list[dict[str, Any]], criteria: Criteria) -> str:
    known = criteria.by_id()
    blocks = []
    for e in examples:
        scores = {cid: f"{s['points']}/{s['of']}" for cid, s in (e.get("scores") or {}).items() if cid in known}
        if not scores:
            continue
        design = e.get("design") or {}
        blocks.append(
            "<owner_rating>"
            f"<request>{e['brief']}</request>"
            f"<design>{design.get('title')}, {json.dumps(design.get('dimensions_mm'))}, "
            f"{(design.get('price') or {}).get('total')} CHF, buildable: {design.get('buildable')}</design>"
            f"<scores>{json.dumps(scores)}</scores>"
            + (f"<comment>{e['comment']}</comment>" if e.get("comment") else "")
            + "</owner_rating>")
    if not blocks:
        return ""
    return ("<calibration>How the owner of this configurator scored earlier generations. Score the way they "
            "would.\n" + "\n".join(blocks) + "</calibration>\n\n")


@dataclass
class Grader:
    client: Any
    model: str

    async def grade(self, gen: dict[str, Any], criteria: Criteria,
                    calibration: list[dict[str, Any]] | None = None) -> dict[str, Any]:
        """Scores for the graded criteria: {"scores", "reasons", "comment"} ready for Store.rate."""
        import anthropic

        if not graded(criteria):
            raise GradeError("no criterion is set to be graded by Claude")
        text = (calibration_text(calibration or [], criteria)
                + f"<criteria>\n{rubric(criteria)}\n</criteria>\n\n" + evidence(gen))
        content: Any = text
        if gen.get("images"):
            content = [*({"type": "image", "source": {"type": "base64", "media_type": i["media_type"],
                                                       "data": i["data"]}} for i in gen["images"]),
                       {"type": "text", "text": text}]
        try:
            message = await self.client.beta.messages.create(
                model=self.model,
                max_tokens=16000,
                system=GRADER_SYSTEM,
                messages=[{"role": "user", "content": content}],
                output_config={"effort": "medium", "format": {"type": "json_schema", "schema": grader_schema(criteria)}},
                **fallback_args(),
            )
        except anthropic.APIError as e:
            raise GradeError(f"the Claude API returned an error ({getattr(e, 'status_code', 'no response')})") from e
        if message.stop_reason == "refusal":
            raise GradeError("Claude declined to grade this one")
        if message.stop_reason == "max_tokens":
            raise GradeError("the grade was cut off")
        blocks = list(message.content)
        start = max((i for i, b in enumerate(blocks) if b.type == "fallback"), default=-1) + 1
        try:
            data = json.loads("".join(b.text for b in blocks[start:] if b.type == "text"))
        except ValueError as e:
            raise GradeError("the grade was unreadable") from e
        scores: dict[str, dict[str, int]] = {}
        reasons: dict[str, str] = {}
        for c in graded(criteria):
            item = (data.get("scores") or {}).get(c.id) or {}
            points = item.get("points")
            if isinstance(points, int) and not isinstance(points, bool) and 1 <= points <= c.scale:
                scores[c.id] = {"points": points, "of": c.scale}
                reasons[c.id] = str(item.get("reason", ""))[:600]
        if not scores:
            raise GradeError("the grade had no usable scores")
        usage = getattr(message, "usage", None)
        return {"scores": scores, "reasons": reasons, "comment": str(data.get("summary", ""))[:600],
                "usage": {"input_tokens": getattr(usage, "input_tokens", 0),
                          "output_tokens": getattr(usage, "output_tokens", 0)}}
