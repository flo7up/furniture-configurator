"""How a design comes out with each of a few changes, without the whole result of each.

The web designer's handles use it: while someone pulls the length of a shelf, the handle's way shows where the
piece passes its checks and where it does not. Every change is built and checked like any other design, so
nothing here knows a rule.
"""
from __future__ import annotations

from typing import Any

from .catalog import Catalog
from .design import build
from .spec import DesignSpec

MAX_PROBES = 24  # changes in one request: each is a design built and checked


def probe(spec: DesignSpec, patches: list[dict[str, Any]], cat: Catalog) -> list[dict[str, Any]]:
    """For each change on its own: `verdict` pass, warn, fail (a check fails) or error (it cannot be built), and the
    total price where it passes."""
    base = spec.model_dump()
    return [_one({**base, **patch}, cat) for patch in patches]


def _one(data: dict[str, Any], cat: Catalog) -> dict[str, Any]:
    try:
        r = build(DesignSpec.model_validate(data), cat, tiers=False)
    except ValueError:  # not a valid design at all (pydantic's errors are ValueErrors too)
        return {"verdict": "error", "total": None}
    if r.assembly is None:
        return {"verdict": "error", "total": None}
    statuses = {c.status for c in r.checks}
    verdict = "fail" if "fail" in statuses or not r.ok else "warn" if "warn" in statuses else "pass"
    return {"verdict": verdict, "total": r.purchase.totals["total"] if r.ok and r.purchase else None}
