"""Ways out of a design that fails a check or cannot be built: single changes that make it pass.

A failed check names its fix in words. This module turns "what would fix it" into changes the person can
apply with one tap: it tries one input at a time (a size, a count, a switch), takes for each the value
nearest to the current one at which the whole design passes, and returns the few smallest changes. Nothing
here knows a rule: every candidate is built and checked like any other design, so a fix is offered only
if it really passes.
"""
from __future__ import annotations

from typing import Any

from .catalog import Catalog
from .design import DesignResult, build
from .preferences import offered
from .spec import DesignSpec, drawer_count, label, option_and_template, with_defaults

MM_STEP = 10
MAX_FIXES = 3
# sizes and counts a fix may change, and how much a step of each matters to the person (lower: offered first)
SIZES = ("length_mm", "width_mm", "height_mm", "leg_inset_mm")
COUNTS = ("columns", "shelves", "drawers")
WEIGHT = {"drawer_travel_mm": 0.2, "leg_inset_mm": 0.5, "columns": 0.6, "shelves": 0.8, "drawers": 1.0}
# fittings a fix may swap for one of the style's alternatives (each try is a build, so only the few that decide
# whether a piece fits: wooden strips cut to any length where drawers from two sides meet in the middle)
FITTINGS = ("drawer_runner",)
FITTING_COST = 0.15


def _passes(spec: DesignSpec, cat: Catalog) -> DesignResult | None:
    try:
        r = build(spec, cat, tiers=False)
    except ValueError:
        return None
    return r if r.ok else None


def _nearest(spec: DesignSpec, cat: Catalog, key: str, start: int, lo: int, hi: int, sign: int,
             step: int = MM_STEP) -> tuple[int, DesignResult] | None:
    """The value of `key` nearest to `start`, going up (sign 1) or down (-1) in steps, at which the design
    passes. Doubles the distance until it passes, then closes in; so it assumes that once a direction helps,
    going further still helps, which holds for the sizes a check reacts to."""
    end = hi if sign > 0 else lo
    reach = (end - start) * sign // step
    if reach <= 0:
        return None

    def at(n: int) -> tuple[int, DesignResult | None]:
        value = start + sign * n * step
        return value, _passes(spec.model_copy(update={key: value}), cat)

    n, bad = 1, 0
    found: tuple[int, DesignResult] | None = None
    while True:
        n = min(n, reach)
        value, r = at(n)
        if r is not None:
            found = (value, r)
            break
        if n == reach:
            return None
        bad, n = n, n * 2
    good = n
    while good - bad > 1:
        mid = (good + bad) // 2
        value, r = at(mid)
        if r is not None:
            good, found = mid, (value, r)
        else:
            bad = mid
    return found


def _say(key: str, value: Any, before: Any, t: Any) -> str:
    name = label(t, key)
    if key == "drawer_travel_mm":
        return f"Let the drawers open {value} mm"
    if key == "sit_on":
        return "Not for sitting on"
    if key in COUNTS:
        if key == "drawers" and value == 0:
            return "No drawers"
        many = name.lower()
        return f"{value} {many[:-1] if value == 1 and many.endswith('s') else many} instead of {before}"
    return f"{name} {value} mm instead of {before}"


def suggest(spec: DesignSpec, cat: Catalog, limit: int = MAX_FIXES) -> list[dict[str, Any]]:
    """Up to `limit` single changes that make a failing design pass every check, smallest change first.
    Each is {label, patch, total, currency}; empty when the design passes or no single change fixes it."""
    try:
        base = build(spec, cat, tiers=False)
    except ValueError:
        return []
    if base.ok or base.assembly is None and not base.errors:
        return []
    try:
        _, t = option_and_template(spec, cat)
        full = with_defaults(spec, cat)
    except (ValueError, KeyError):
        return []
    found: list[tuple[float, dict[str, Any]]] = []

    def add(key: str, value: Any, before: Any, r: DesignResult, cost: float) -> None:
        found.append((cost * WEIGHT.get(key, 1.0), {
            "label": _say(key, value, before, t), "patch": {key: value},
            "total": r.purchase.totals["total"] if r.purchase else None,
            "currency": r.purchase.currency if r.purchase else "CHF",
        }))

    # a drawer that opens less far: the travel stop the failed check asks for
    travel = base.assembly and max((m.travel_mm for m in base.assembly.movers if m.kind == "slide"), default=0)
    if drawer_count(spec) and travel:
        start = int(travel // MM_STEP * MM_STEP)
        floor = int(cat.checks.get("drawer_tip", {}).get("min_travel_mm", 100))
        hit = _nearest(spec, cat, "drawer_travel_mm", start, floor, start, -1)
        if hit:
            add("drawer_travel_mm", hit[0], start, hit[1], (start - hit[0]) / max(start, 1))
    for key in SIZES:
        lim = t.limits.get(key)
        now = getattr(full, key, None)
        if not lim or now is None or key not in t.controls:
            continue
        if spec.top_shape == "round" and key in ("length_mm", "width_mm"):
            continue  # a round top has one size; changing one of the two would not be round
        start = int(round(now / MM_STEP) * MM_STEP)
        span = max(lim[1] - lim[0], 1)
        best = None
        for sign in (-1, 1):
            hit = _nearest(spec, cat, key, start, int(lim[0]), int(lim[1]), sign)
            if hit and (best is None or abs(hit[0] - start) < abs(best[0] - start)):
                best = hit
        if best:
            add(key, best[0], int(now), best[1], abs(best[0] - start) / span)
    for key in COUNTS:
        lim = t.limits.get(key)
        now = getattr(full, key, None)
        if not lim or now is None:
            continue
        span = max(lim[1] - lim[0], 1)
        for value in sorted(range(int(lim[0]), int(lim[1]) + 1), key=lambda v: abs(v - now)):
            if value == now:
                continue
            r = _passes(spec.model_copy(update={key: value}), cat)
            if r is not None:
                add(key, value, now, r, abs(value - now) / span)
                break
    for joint in FITTINGS:
        options = offered(t, joint) if joint in t.joints else []
        now = spec.hardware.get(joint) or (options[0].connection if options else None)
        for js in options:
            if js.connection == now:
                continue
            r = _passes(spec.model_copy(update={"hardware": {**spec.hardware, joint: js.connection}}), cat)
            if r is not None:
                found.append((FITTING_COST, {
                    "label": f"{cat.connections[js.connection].short} instead of "
                             f"{cat.connections[now].short.lower() if now else 'the fitting'}",
                    "patch": {"hardware": {**spec.hardware, joint: js.connection}},
                    "total": r.purchase.totals["total"] if r.purchase else None,
                    "currency": r.purchase.currency if r.purchase else "CHF",
                }))
                break
    if spec.sit_on:
        r = _passes(spec.model_copy(update={"sit_on": False}), cat)
        if r is not None:
            add("sit_on", False, True, r, 0.5)
    found.sort(key=lambda f: f[0])
    return [f for _, f in found[:limit]]
