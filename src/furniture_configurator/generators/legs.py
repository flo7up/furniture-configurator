"""Leg layouts: where the legs of a table, desk, bench or stool stand, and how each one is turned.

The styles' own layout is one leg in each corner (generators.CORNERS). spec.legs lays them out otherwise: a ring
of 3 to 8 legs under a round top, rows along the long edges with legs in the middle, or free positions the design
assistant chooses. Every leg keeps the style's section; it is turned about its own axis so the aprons of a framed
table meet its faces as squarely as the corners allow (half the corner's misfit on each side, see leg_yaw).

The checks need no layout of their own: they read the glides (the tip checks take the convex hull of the feet),
the posts (sway) and the spans between neighbouring legs that the generators note in the analysis.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..assembly import edge_distance
from . import CORNERS, Context, DesignError, leg_corner, top_outline


@dataclass
class Spot:
    label: str  # "1", "2", ... (L1, L2 on the parts)
    x: float  # leg centre, mm from the top's centre
    y: float
    yaw: float  # degrees counter-clockwise seen from above
    where: str  # "front left", "back", ...


def where_words(x: float, y: float, length: float, width: float) -> str:
    """A leg's place in words: front left, back, right end, middle ..."""
    fx = x / (length / 2) if length else 0.0
    fy = y / (width / 2) if width else 0.0
    side = "front" if fy < -0.35 else "back" if fy > 0.35 else ""
    end = "left" if fx < -0.35 else "right" if fx > 0.35 else ""
    if side and end:
        return f"{side} {end}"
    if side:
        return f"{side} middle" if abs(fx) < 0.2 and length > 1.6 * width else side
    if end:
        return f"{end} end"
    return "middle"


def is_default(ctx: Context) -> bool:
    lay = ctx.spec.legs
    return lay is None or lay.is_corners


def corner_spots(ctx: Context, length: float, width: float, inset: float, s: float) -> list[Spot]:
    fx, fy = leg_corner(ctx, length, width, inset)
    return [Spot(label, sx * (fx - s / 2), sy * (fy - s / 2), 0.0, where) for label, sx, sy, where in CORNERS]


def order_ccw(pts: list[tuple[float, float]]) -> list[int]:
    """Indices of the points counter-clockwise around their centre, starting at the front left."""
    cx = sum(x for x, _ in pts) / len(pts)
    cy = sum(y for _, y in pts) / len(pts)
    start = math.radians(-181.0)  # from the left end, round by the front: the front left leg is L1
    return sorted(range(len(pts)), key=lambda i: (math.atan2(pts[i][1] - cy, pts[i][0] - cx) - start) % (2 * math.pi))


def convex_ring(pts: list[tuple[float, float]]) -> bool:
    """Whether the points, counter-clockwise, form a convex ring (straight runs allowed, no leg inside)."""
    n = len(pts)
    for i in range(n):
        (ax, ay), (bx, by), (cx, cy) = pts[i - 1], pts[i], pts[(i + 1) % n]
        if (bx - ax) * (cy - by) - (by - ay) * (cx - bx) < -1e-6:
            return False
    return True


def leg_yaw(prev: tuple[float, float], at: tuple[float, float], nxt: tuple[float, float]) -> tuple[float, float]:
    """Turn of a square leg whose two aprons run to `prev` and `nxt`, and the misfit of each apron end.

    A square leg has faces every 90 degrees. Two aprons meeting at a 90 degree corner (or running straight on)
    each meet a face square; at any other corner the leg is turned half way between them, so both apron ends
    are sawn at the same small angle: 9 degrees for 5 legs in a ring, 15 for 3 or 6 legs.
    Returns (yaw degrees, misfit degrees).
    """
    a1 = math.degrees(math.atan2(prev[1] - at[1], prev[0] - at[0]))
    a2 = math.degrees(math.atan2(nxt[1] - at[1], nxt[0] - at[0]))
    # circular mean of the two directions in "modulo 90" space (a face every 90 degrees)
    t1, t2 = math.radians(a1 * 4), math.radians(a2 * 4)
    mean = math.degrees(math.atan2(math.sin(t1) + math.sin(t2), math.cos(t1) + math.cos(t2))) / 4
    misfit = abs(((a1 - mean + 45) % 90) - 45)
    yaw = ((mean + 45) % 90) - 45
    return yaw, misfit


def footprint_ok(ctx: Context, length: float, width: float, x: float, y: float, yaw: float, s: float,
                 margin: float) -> bool:
    """Whether a leg of section `s` at (x, y), turned by `yaw`, stays `margin` inside the top's edge."""
    o = top_outline(ctx)
    a = math.radians(yaw)
    c, sn = math.cos(a), math.sin(a)
    h = s / 2
    return all(edge_distance(o, x + c * u - sn * v, y + sn * u + c * v, length, width) >= margin - 1e-6
               for u in (-h, h) for v in (-h, h))


def _push_out(ctx: Context, length: float, width: float, dx: float, dy: float, yaw: float, s: float,
              inset: float, fits=None) -> tuple[float, float]:
    """Furthest point along (dx, dy) from the centre where the leg still stays `inset` inside the edge (and
    `fits(x, y, yaw)`, such as its mounting plate, still holds)."""
    def ok(x: float, y: float) -> bool:
        return footprint_ok(ctx, length, width, x, y, yaw, s, inset) and (fits is None or fits(x, y, yaw))

    lo, hi = 0.0, 1.0
    if not ok(0.0, 0.0):
        raise DesignError("The top is too small for these legs")
    for _ in range(40):
        mid = (lo + hi) / 2
        if ok(dx * mid, dy * mid):
            lo = mid
        else:
            hi = mid
    return dx * lo, dy * lo


def radial_yaw(x: float, y: float) -> float:
    """A leg with one face square to the centre (and one facing out): legs with no aprons between them, so
    they reach as far out under a curved top as their section allows."""
    if abs(x) < 1e-6 and abs(y) < 1e-6:
        return 0.0
    return ((math.degrees(math.atan2(y, x)) + 45) % 90) - 45


def spots(ctx: Context, length: float, width: float, inset: float, s: float, frame: bool = True,
          fits=None) -> list[Spot]:
    """Every leg's centre and turn for the spec's layout, counter-clockwise from the front left.

    frame: aprons join neighbouring legs, so each leg is turned to meet both of its aprons (leg_yaw); without
    a frame (screw-on legs) each leg faces the centre."""
    lay = ctx.spec.legs
    if lay is None or lay.is_corners:
        return corner_spots(ctx, length, width, inset, s)
    a, b = length / 2, width / 2
    if lay.pattern == "ring":
        n = lay.count or 4
        start = lay.start_deg if lay.start_deg is not None else -90.0 + 180.0 / n
        ang = [math.radians(start + k * 360.0 / n) for k in range(n)]
        ideal = [(a * math.cos(t), b * math.sin(t)) for t in ang]
        pts = ideal
        for _ in range(4 if frame else 1):
            # a frame turns each leg to its neighbours; where they end up depends on the turn, so settle it
            yaws = [leg_yaw(pts[k - 1], pts[k], pts[(k + 1) % n])[0] if frame else radial_yaw(*ideal[k])
                    for k in range(n)]
            pts = [_push_out(ctx, length, width, ideal[k][0], ideal[k][1], yaws[k], s, inset, fits)
                   for k in range(n)]
    elif lay.pattern == "sides":
        fx, fy = leg_corner(ctx, length, width, inset)
        per = (lay.count or 4) // 2
        X, Y = fx - s / 2, fy - s / 2
        xs = [-X + 2 * X * k / (per - 1) for k in range(per)]
        pts = [(x, -Y) for x in xs] + [(x, Y) for x in reversed(xs)]
        for x, y in pts:
            if not footprint_ok(ctx, length, width, x, y, 0.0, s, 0.0):
                raise DesignError(f"A leg at {x:.0f} / {y:.0f} mm would stand out past the top's curved edge; "
                                  "legs along the sides need a rectangular or rounded-corner top")
    else:
        pts = [(float(q[0]), float(q[1])) for q in lay.positions_mm]
    given = {k: yaws[k] for k in range(len(pts))} if lay.pattern == "ring" else {}
    order = order_ccw(pts)
    pts = [pts[i] for i in order]
    n = len(pts)
    out: list[Spot] = []
    on_ring = convex_ring(pts)
    for k, (x, y) in enumerate(pts):
        if order[k] in given:
            yaw = given[order[k]]
        elif lay.pattern == "sides":
            yaw = 0.0
        elif frame and on_ring:
            yaw = leg_yaw(pts[k - 1], (x, y), pts[(k + 1) % n])[0]
        else:
            yaw = radial_yaw(x, y)
        out.append(Spot(str(k + 1), x, y, yaw, where_words(x, y, length, width)))
    _check_spots(ctx, length, width, out, s)
    return out


def _check_spots(ctx: Context, length: float, width: float, legs: list[Spot], s: float) -> None:
    for p in legs:
        if not footprint_ok(ctx, length, width, p.x, p.y, p.yaw, s, 0.0):
            raise DesignError(f"Leg {p.label} at {p.x:.0f} / {p.y:.0f} mm stands out past the top's edge")
    for i, p in enumerate(legs):
        for q in legs[i + 1:]:
            if math.hypot(p.x - q.x, p.y - q.y) < s * math.sqrt(2) + 40:
                raise DesignError(f"Legs {p.label} and {q.label} stand too close together "
                                  f"({math.hypot(p.x - q.x, p.y - q.y):.0f} mm between centres)")


def ring_sides(legs: list[Spot]) -> list[tuple[Spot, Spot]]:
    """Neighbouring legs around the ring: the sides an apron (or the top's edge) spans."""
    return [(legs[k], legs[(k + 1) % len(legs)]) for k in range(len(legs))]


def longest_side(legs: list[Spot]) -> float:
    """Largest distance between neighbouring legs on the outside of the layout (leg centre to leg centre)."""
    from ..checks import hull

    h = hull([(p.x, p.y) for p in legs])
    if len(h) < 2:
        return 0.0
    return max(math.hypot(h[k][0] - h[k - 1][0], h[k][1] - h[k - 1][1]) for k in range(len(h)))


def overhang(ctx: Context, length: float, width: float, legs: list[Spot], out_mm: float) -> float:
    """How far the top reaches past the line between neighbouring legs (`out_mm`: how far out of the leg
    centres that line lies, e.g. the aprons' outer face), at the worst place."""
    from ..checks import hull

    h = hull([(p.x, p.y) for p in legs])
    if len(h) < 3:
        return 0.0
    o = top_outline(ctx)
    shape = o.shape if o is not None else "rectangle"
    a, b = length / 2, width / 2
    worst = 0.0
    for k in range(len(h)):
        (ax, ay), (bx, by) = h[k - 1], h[k]
        d = math.hypot(bx - ax, by - ay)
        nx, ny = (by - ay) / d, -(bx - ax) / d
        if shape in ("round", "oval"):
            far = math.hypot(a * nx, b * ny)
        else:
            r = o.radius(length, width) if o is not None else 0.0
            far = (a - r) * abs(nx) + (b - r) * abs(ny) + r
        worst = max(worst, far - (nx * ax + ny * ay) - out_mm)
    return worst


def summary(legs: list[Spot]) -> list[dict]:
    """The layout for the analysis, the design panel and the assistant: each leg's centre and turn."""
    return [{"leg": f"leg-{p.label}", "label": f"L{p.label}", "x_mm": round(p.x, 1), "y_mm": round(p.y, 1),
             "yaw_deg": round(p.yaw, 1), "where": p.where} for p in legs]
