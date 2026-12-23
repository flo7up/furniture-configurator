"""Drawers on any side of a leg-and-apron frame (ST-01): the front, the back and the two ends.

Each side with drawers (a bank) is laid out in the front's frame of reference: its apron at -y, its drawers
sliding out along -y. The parts and joints are then turned to where that side really is: the back half a turn,
the ends a quarter turn. So every drawer, bearer and fitting is built by the same code whichever side it is on.

Where drawers from two opposite sides would meet, a cross rail between them stops them and carries the
bearers' inner ends. Back-to-back drawers whose openings line up and whose runners have stops of their own share
their bearers instead and need no rail, which leaves each drawer the rail's thickness deeper. Drawers at the
ends of a frame that has drawers on its long sides too reach in only as far as they need (or as deep as the
person sets), and a rail across the frame stops them; the long sides' drawers sit between those rails.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace

from ..assembly import Joint, Mover, Part
from ..materials import Material, resolve_board, resolve_timber
from ..spec import Bank, drawer_banks, drawer_count
from . import Context, DesignError
from .fronts import (
    Bay,
    Drawer,
    drawer,
    drawer_layout,
    drawer_room,
    drawer_widths,
    runner,
    runner_length,
    runner_need,
    wooden,
)

TURN = {"front": 0, "back": 180, "right": 90, "left": -90}  # local -> real, degrees counter-clockwise from above
APRON = {"front": "1", "right": "2", "back": "3", "left": "4"}
WHERE = {"front": "at the front", "back": "at the back", "left": "at the left end", "right": "at the right end"}
OPPOSITE = {"front": "back", "back": "front", "left": "right", "right": "left"}
LONG = ("front", "back")


def turn_xy(x: float, y: float, deg: int) -> tuple[float, float]:
    if deg == 0:
        return x, y
    if deg == 180:
        return -x, -y
    if deg == 90:
        return -y, x
    return y, -x


def turn_part(p: Part, deg: int) -> Part:
    if deg == 0:
        return p
    quarter = deg in (90, -90)
    cx, cy = turn_xy(p.center[0], p.center[1], deg)
    ex, ey = turn_xy(p.explode[0], p.explode[1], deg)
    return replace(
        p, center=(cx, cy, p.center[2]), explode=(ex, ey, p.explode[2]),
        size=(p.size[1], p.size[0], p.size[2]) if quarter else p.size,
        grain={"x": "y", "y": "x"}.get(p.grain, p.grain) if quarter else p.grain,  # type: ignore[arg-type]
    )


def turn_joint(j: Joint, deg: int) -> Joint:
    if deg == 0:
        return j
    params = dict(j.params)
    if "rails" in params:
        params["rails"] = [[*turn_xy(r[0], r[1], deg), r[2]] for r in params["rails"]]
    if "corner" in params:
        params["corner"] = list(turn_xy(params["corner"][0], params["corner"][1], deg))
    if "dx" in params and "dy" in params:
        params["dx"], params["dy"] = turn_xy(params["dx"], params["dy"], deg)
    if deg in (90, -90):
        if params.get("axis") == "x":
            params["axis"] = "y"  # a bar handle runs across the front, which now lies along y
        if j.kind in ("drawer_runner", "drawer_stop"):
            params["along"] = "x"  # runner rails and stop blocks run along x
    params.pop("button_y", None)  # a local coordinate; the stop's position says where it is
    px, py = turn_xy(j.position[0], j.position[1], deg)
    dx, dy = turn_xy(j.direction[0], j.direction[1], deg)
    ex, ey = turn_xy(j.explode[0], j.explode[1], deg)
    return replace(j, position=(px, py, j.position[2]), direction=(dx, dy, j.direction[2]),
                   explode=(ex, ey, j.explode[2]), params=params)


def turn_mover(m: Mover, deg: int) -> Mover:
    if deg == 0:
        return m
    ax, ay = turn_xy(m.axis[0], m.axis[1], deg)
    ox, oy = turn_xy(m.origin[0], m.origin[1], deg)
    return replace(m, axis=(ax, ay, m.axis[2]), origin=(ox, oy, m.origin[2]))


@dataclass
class Frame:
    """The frame the drawers hang in, mm from the top's centre: the legs' outer corners at (+-fx, +-fy)."""

    fx: float
    fy: float
    s: float  # leg section
    setback: float  # aprons' outer faces this far in from the legs' faces
    at: float  # apron thickness
    ah: float  # apron height
    H: float  # height of the top surface
    tt: float  # top thickness
    aprons_m: Material

    def out(self, side: str) -> float:
        """Distance from the centre to the outer face of the side's apron."""
        return (self.fy if side in LONG else self.fx) - self.setback

    def along(self, side: str) -> float:
        """Half the length of the side's apron between the legs."""
        return (self.fx if side in LONG else self.fy) - self.s

    @property
    def z_apron(self) -> float:
        return self.H - self.tt - self.ah / 2


@dataclass
class Plan:
    """Where every side's drawers go (local frames) and what stops them."""

    openings: dict[str, list[tuple[float, float]]]  # side -> openings along its apron, local x
    reach: dict[str, float]  # side -> how far its drawers may reach in, from the apron's outer face
    bearer_to: dict[str, float]  # side -> how far its bearers run in, from the apron's outer face
    shared: set[str]  # sides whose drawers use the opposite side's bearers
    rails: list[dict]  # cross rails: id, name, axis (x or y), centre, length, ends [(side or rail id, coord)]
    stop_by: dict[str, str]  # side -> rail id its bearers end on ("" = the opposite apron)
    bounds: dict[str, tuple[float, float]]  # side -> where its openings may go, local x


@dataclass
class FrameDrawers:
    parts: list[Part]  # bearers, cross rails and the drawers
    joints: list[Joint]  # bearer and rail ends, the drawers' fittings
    clips: list[Joint]  # slotted angles holding the top on the bearers
    drawers: list[Drawer]
    pieces: dict[str, list[Part]]  # side -> apron pieces around its openings, along the side
    openings: dict[str, list[tuple[float, float]]]  # side -> openings, real coordinates along the side
    dh: float
    bt: float
    hanging: bool
    layout: dict = field(default_factory=dict)

    def piece_at(self, side: str, coord: float) -> str:
        """The apron piece of a side at a coordinate along it (x for the long sides, y for the ends)."""
        pieces = self.pieces.get(side)
        if not pieces:
            return f"apron-{APRON[side]}"
        k = 0 if side in LONG else 1
        return min(pieces, key=lambda p: 0 if abs(coord - p.center[k]) <= p.size[k] / 2 + 0.5
                   else abs(coord - p.center[k])).id

    def corner(self, side: str, sign: float) -> str:
        """The apron piece of a side at its end towards `sign` (-1: left or front end)."""
        pieces = self.pieces.get(side)
        if not pieces:
            return f"apron-{APRON[side]}"
        return pieces[0].id if sign < 0 else pieces[-1].id


def end_fix(ctx: Context, jid: str, member: str, target: str, end: tuple[float, float], away: tuple[float, float],
            face: tuple[float, float], z: float, explode: tuple[float, float, float], ah: float) -> Joint:
    """A bearer's or rail's end on the part it meets (the bearer_end joint): a steel angle on the member's face
    `face` (a point on that face where it meets the target, the angle's corner) or dowels from its end grain.
    `away` points along the member, away from the target."""
    cat = ctx.cat
    js = ctx.joint("bearer_end")
    if "dowel_d_mm" in cat.connections[js.connection].params:
        centre = (end[0], end[1])
        return Joint(
            id=jid, kind="bearer_end", connection=js.connection, parts=[member, target],
            position=(centre[0], centre[1], z), hardware=ctx.hardware("bearer_end"),
            direction=(away[0], away[1], 0), explode=explode, params={"dowels_from_top_mm": [ah / 4, 3 * ah / 4]},
        )
    n = (face[0] - end[0], face[1] - end[1])
    norm = math.hypot(*n) or 1
    n = (round(n[0] / norm), round(n[1] / norm))
    return Joint(
        id=jid, kind="bearer_end", connection=js.connection, parts=[member, target],
        position=(face[0] + 20 * away[0], face[1] + 20 * away[1], z), hardware=ctx.hardware("bearer_end"),
        direction=(n[0], n[1], 0), explode=explode,
        params={"corner": [face[0], face[1]], "dx": away[0] + n[0], "dy": away[1] + n[1]},
    )


def _size_along(ctx: Context, side: str) -> int:
    """The piece's size across which a side's drawers slide: its depth for the long sides, its length for the ends."""
    return int((ctx.spec.width_mm if side in LONG else ctx.spec.length_mm) or 0)


def plan(ctx: Context, fr: Frame, has: dict[str, Bank], bt: float, ft: float, need: int, wood: bool) -> Plan:
    """Where each side's drawers go and how far they reach, in each side's own frame (see the module doc)."""
    dp = ctx.template.params["drawers"]
    end = dp["min_end_mm"]
    rt = fr.at  # cross rails are apron stock on edge
    long = [s for s in LONG if s in has]
    ends = [s for s in ("left", "right") if s in has]
    zoned = bool(long and ends)
    reach: dict[str, float] = {}
    bearer_to: dict[str, float] = {}
    stop_by: dict[str, str] = {}
    rails: list[dict] = []
    shared: set[str] = set()
    least = math.ceil(ft + need)  # the shortest drawer that takes a runner

    def too_short(side: str, depth: float) -> None:
        if depth < ft + need:
            raise DesignError(
                f"The drawers {WHERE[side]} would reach in {depth:.0f} mm; with the "
                f"{'wooden strips' if wood else 'shortest runner'} a drawer needs {ft + need:.0f} mm. "
                f"Make them reach in at least {least} mm" + (", or choose wooden runners." if not wood else ".")
            )

    # Ends of a frame with drawers on its long sides too: a rail across stops the end drawers.
    x_lo, x_hi = -fr.along("front") + end, fr.along("front") - end  # where the long sides' openings may go
    if zoned:
        for side in ends:
            b = has[side]
            r = float(b.depth_mm) if b.depth_mm else float(least)
            too_short(side, r)
            sgn = -1 if side == "left" else 1
            far = sgn * (fr.out(side) - r - rt)  # the rail's face towards the middle
            if sgn * far <= 0:
                raise DesignError(f"The drawers {WHERE[side]} reach in {r:.0f} mm, past the middle of the frame. "
                                  "Choose a shorter depth.")
            reach[side] = bearer_to[side] = r
            rid = f"rail-{side[0]}"
            stop_by[side] = rid
            rails.append({
                "id": rid, "name": f"Rail behind the {side} end drawers", "axis": "y",
                "centre": (sgn * (fr.out(side) - r - rt / 2), 0.0), "length": 2 * (fr.out("front") - fr.at),
                "ends": [("front", sgn * (fr.out(side) - r - rt / 2)), ("back", sgn * (fr.out(side) - r - rt / 2))],
            })
            if side == "left":
                x_lo = max(x_lo, far + bt)
            else:
                x_hi = min(x_hi, far - bt)
    bounds: dict[str, tuple[float, float]] = {}
    for side in has:
        if side == "front":
            bounds[side] = (x_lo, x_hi)
        elif side == "back":
            bounds[side] = (-x_hi, -x_lo)
        else:
            g = fr.along(side) - end
            bounds[side] = (-g, g)

    openings: dict[str, list[tuple[float, float]]] = {}
    knee = dp.get("knee_zone_mm", 0) + 2 * bt
    for side, b in has.items():
        lo, hi = bounds[side]
        openings[side] = drawer_layout(
            ctx, 2 * fr.along(side), b.count, 2 * bt, b.width_mm, local_align(side, b.align or "center"),
            keep_free=knee if side in LONG else 0,
            bounds=None if (side == "front" and len(has) == 1) else (lo, hi),
            where="between the end drawers' rails" if zoned and side in LONG else "between the legs",
            what="" if len(has) == 1 else f"the drawers {WHERE[side]}",
        )

    # Sides that face each other: they share the room between them.
    pairs = [("front", "back")] + ([] if zoned else [("left", "right")])
    for a, b2 in pairs:
        out = fr.out(a)
        if a in has and b2 in has:
            ga = sorted(_real(a, o) for o in openings[a])
            gb = sorted(_real(b2, o) for o in openings[b2])
            share = not wood and len(ga) == len(gb) and all(
                abs(p[0] - q[0]) < 0.5 and abs(p[1] - q[1]) < 0.5 for p, q in zip(ga, gb))
            da, db = has[a].depth_mm, has[b2].depth_mm
            gap = 0 if share else rt
            # how far a's drawers reach in: as set, or what b's leave, or half
            cut = float(da) if da else (2 * out - gap - db) if db else out - gap / 2
            reach[a], reach[b2] = cut, 2 * out - gap - cut
            if db and reach[b2] > db:
                reach[b2] = float(db)
            for side in (a, b2):
                if reach[side] < ft + need:
                    _meet(ctx, side, a, b2, reach, ft, need, gap, wood)
            if share:
                shared.add(b2)
                bearer_to[a] = 2 * out - fr.at  # to the opposite apron, past the meeting line
                bearer_to[b2] = bearer_to[a]
                stop_by[a] = ""
            else:
                rid = "rail-mid" if a == "front" else "rail-ends"
                stop_by[a] = stop_by[b2] = rid
                bearer_to[a], bearer_to[b2] = cut, 2 * out - gap - cut
                at = -out + cut + rt / 2  # the rail's centre, a's frame = real coordinate along a's axis
                if a == "front":
                    by_id = {r["id"]: r for r in rails}
                    x0 = by_id["rail-l"]["centre"][0] + rt / 2 if "rail-l" in by_id else -(fr.out("left") - fr.at)
                    x1 = by_id["rail-r"]["centre"][0] - rt / 2 if "rail-r" in by_id else fr.out("right") - fr.at
                    rails.append({"id": rid, "name": "Middle rail between the front and back drawers", "axis": "x",
                                  "centre": ((x0 + x1) / 2, at), "length": x1 - x0,
                                  "ends": [("rail-l" if "rail-l" in by_id else "left", at),
                                           ("rail-r" if "rail-r" in by_id else "right", at)]})
                else:
                    y = fr.out("front") - fr.at
                    rails.append({"id": rid, "name": "Middle rail between the end drawers", "axis": "y",
                                  "centre": (at, 0.0), "length": 2 * y, "ends": [("front", at), ("back", at)]})
        else:
            for side in (a, b2):
                if side in has and side not in reach:
                    full = 2 * out - fr.at  # to the inside face of the opposite apron
                    d = has[side].depth_mm
                    if d is not None:
                        too_short(side, d)
                    reach[side] = min(float(d), full) if d else full
                    bearer_to[side] = full
                    stop_by[side] = ""
    return Plan(openings=openings, reach=reach, bearer_to=bearer_to, shared=shared, rails=rails, stop_by=stop_by,
                bounds=bounds)


def local_align(side: str, align: str) -> str:
    """The person says left and right as the piece is seen from the front, and on an end left means towards the
    front: in the side's own frame that is the other way round at the back and the left end."""
    if side in ("back", "left") and align in ("left", "right"):
        return "right" if align == "left" else "left"
    return align


def _real(side: str, opening: tuple[float, float]) -> tuple[float, float]:
    """An opening's ends as real coordinates along the side (x for the long sides, y for the ends)."""
    deg = TURN[side]
    a = turn_xy(opening[0], 0, deg)
    b = turn_xy(opening[1], 0, deg)
    k = 0 if side in LONG else 1
    return (min(a[k], b[k]), max(a[k], b[k]))


def _meet(ctx: Context, side: str, a: str, b: str, reach: dict, ft: float, need: int, gap: float, wood: bool) -> None:
    """Drawers from two opposite sides leave one of them too short: say by how much and what would fit."""
    short = math.ceil(ft + need - reach[side])
    size = _size_along(ctx, a)
    what = "deeper" if a in LONG else "longer"
    dim = "deep" if a in LONG else "long"
    set_ = [s for s in (a, b) if (ctx.spec.drawer_depth_mm if s == "front" else next(
        (x.depth_mm for x in ctx.spec.drawer_banks if x.side == s), None))]
    fixes = []
    if set_:
        fixes.append(f"let the drawers {WHERE[set_[0]]} reach in less")
    if not wood:
        fixes.append("wooden strip runners (cut to any length)")
    fixes.append(f"a {what} top (at least {size + 2 * short} mm {dim})" if not set_ else f"a {what} top")
    fixes.append(f"drawers {WHERE[a]} or {WHERE[b]} only")
    raise DesignError(
        f"Drawers {WHERE[a]} and {WHERE[b]} meet inside the frame: the drawers {WHERE[side]} would reach in "
        f"{reach[side]:.0f} mm, and {'a drawer on the shortest runner' if not wood else 'the shortest drawer'} "
        f"needs {ft + need:.0f} mm" + (" (a rail between them takes " + f"{gap:.0f} mm)" if gap else "") + ". "
        + "Choose " + ", ".join(fixes[:-1]) + " or " + fixes[-1] + "."
    )


def build(ctx: Context, fr: Frame) -> FrameDrawers | None:
    """Every drawer under the top, on whichever sides the spec puts them, with their bearers, rails and apron pieces."""
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    banks = drawer_banks(spec)
    if not banks:
        return None
    has = {b.side: b for b in banks}
    dp = t.params["drawers"]
    reveal = dp["reveal_mm"]
    dh = spec.drawer_height_mm or fr.ah
    if dh < fr.ah:
        raise DesignError(f"Drawer fronts are at least as high as the aprons ({fr.ah} mm); {dh} mm is set.")
    hanging = dh > fr.ah
    wood = wooden(runner(ctx)[1])
    need = runner_need(ctx)

    # Drawers as deep as the aprons have fronts and bearers of apron stock. Deeper ones hang below the aprons:
    # their fronts and bearers are cut from the drawer-box board, so the bearers carry the runners all the way down.
    # The board must be long enough for the longest drawer side: plan with the shortest, then with what came out.
    def box(length: int) -> Material:
        return resolve_board(cat, ctx.shop, "drawer_box", ctx.board("drawer_box"), ctx.species("drawer_box"),
                             length, math.ceil(dh))

    box_m = box(need)
    for _ in range(3):
        bt = box_m.thickness_mm if hanging else fr.at
        ft = box_m.thickness_mm if hanging else fr.at
        p = plan(ctx, fr, has, bt, ft, need, wood)
        longest = max(runner_length(ctx, r - ft) for r in p.reach.values())
        again = box(longest)
        settled = again.thickness_mm == box_m.thickness_mm
        box_m = again
        if settled:
            break
    bt = box_m.thickness_mm if hanging else fr.at

    front_m, bearer_m = fr.aprons_m, fr.aprons_m
    if hanging:
        widest = max(b - a for o in p.openings.values() for a, b in o)
        front_m = resolve_board(cat, ctx.shop, "fronts", ctx.board("fronts", "drawer_box"), ctx.species("fronts"),
                                math.ceil(widest), math.ceil(dh))
        bearer_m = box_m
    ft = front_m.thickness_mm
    bottom_m = resolve_board(cat, ctx.shop, "drawer_bottoms", ctx.board("drawer_bottoms"), ctx.species("drawer_bottoms"),
                             100, 100)
    travel = spec.drawer_travel_mm if spec.drawer_travel_mm is not None else ctx.auto.get("drawer_travel_mm")
    strip_m = None
    if "runners" in t.roles and wood:
        strip_m = resolve_timber(cat, ctx.shop, "runners", t.roles["runners"], ctx.species("runners"),
                                 min_length=math.ceil(max(p.bearer_to.values()) - fr.at), square=False)

    # Apron pieces around the openings, along each side from its left (or front) end. The drawer fronts come from
    # the same apron stock, so the grain runs on across the side.
    pieces: dict[str, list[Part]] = {}
    for side, ops in p.openings.items():
        deg = TURN[side]
        half = fr.along(side)
        edges = [-half] + [x for o in ops for x in o] + [half]
        segs = list(zip(edges[::2], edges[1::2]))
        y = -(fr.out(side) - fr.at / 2)
        made = [turn_part(Part(
            id="", label="", role="aprons", name="", material=fr.aprons_m, length_mm=b - a, width_mm=fr.ah,
            thickness_mm=fr.at, center=((a + b) / 2, y, fr.z_apron), size=(b - a, fr.at, fr.ah), grain="x",
            explode=(0, -170, 30)), deg) for a, b in segs]
        k = 0 if side in LONG else 1
        made.sort(key=lambda q: q.center[k])
        ends = ("left", "right") if side in LONG else ("front", "back")
        for i, q in enumerate(made):
            where = ends[0] if i == 0 else ends[1] if i == len(made) - 1 else "middle"
            q.id = f"apron-{APRON[side]}{'abcdefgh'[i]}"
            q.label = f"A{APRON[side]}{'abcdefgh'[i]}"
            q.name = f"Apron, {side} {where}"
        pieces[side] = made

    fd = FrameDrawers(parts=[], joints=[], clips=[], drawers=[], pieces=pieces,
                      openings={s: [_real(s, o) for o in ops] for s, ops in p.openings.items()},
                      dh=dh, bt=bt, hanging=hanging)
    z_bear = fr.H - fr.tt - dh / 2
    z0 = fr.H - fr.tt - dh
    many_sides = len(has) > 1
    total = drawer_count(spec)
    fix = ctx.joint("top_fixing")
    spacing = cat.connections[fix.connection].params.get("max_spacing_mm", 300)
    by_coord: dict[tuple[str, int], str] = {}  # (axis, real coordinate) -> bearer id, for back-to-back sharing
    k = 0
    for side in ("front", "back", "left", "right"):
        if side not in has:
            continue
        deg = TURN[side]
        out = fr.out(side)
        y_face = -out
        y_in = y_face + fr.at
        y_stop = -out + p.bearer_to[side]
        rail = p.stop_by.get(side, "")
        axis_k = 0 if side in LONG else 1
        for x0, x1 in p.openings[side]:
            k += 1
            local_parts: list[Part] = []
            local_joints: list[Joint] = []
            local_clips: list[Joint] = []
            bearer_ids = []
            for which, bx, sgn in (("left", x0 - bt / 2, -1), ("right", x1 + bt / 2, 1)):
                coord = round(turn_xy(bx, 0, deg)[axis_k])
                if side in p.shared:
                    bid = by_coord.get(("x" if side in LONG else "y", coord))
                    if bid is None:
                        raise DesignError("Back-to-back drawers lost their shared bearer")  # plan() lines them up
                    bearer_ids.append(bid)
                    continue
                bid = f"bearer-{k}{which[0]}"
                bearer_ids.append(bid)
                by_coord[("x" if side in LONG else "y", coord)] = bid
                length = y_stop - y_in
                label = f"B{k}{which[0].upper()}"
                local_parts.append(Part(
                    id=bid, label=label, role="bearers",
                    name=(f"Bearer, drawer {k} {which}" if total > 1 else f"Bearer, {which}"),
                    material=bearer_m, length_mm=length, width_mm=dh, thickness_mm=bt,
                    center=(bx, y_in + length / 2, z_bear), size=(bt, length, dh), grain="y",
                    explode=(sgn * 60, 0, -120),
                ))
                face = bx + sgn * bt / 2  # outer face, away from the drawer
                real_x = turn_xy(bx, 0, deg)[axis_k]
                front_piece = fd.piece_at(side, real_x)
                back_piece = rail or fd.piece_at(OPPOSITE[side], real_x)
                for end, y, other, dy in (("front", y_in, front_piece, 1), ("back", y_stop, back_piece, -1)):
                    local_joints.append(end_fix(ctx, f"{bid}-{end}", bid, other, (bx, y), (0, dy), (face, y),
                                                fr.z_apron, (sgn * 60, 0, -120), fr.ah))
                # slotted angles on the outer face hold the top; the runner takes the inner one
                n = max(2, math.ceil(length / spacing))
                for c in range(n):
                    u = y_in + length * (c + 0.5) / n
                    local_clips.append(Joint(
                        id=f"clip-{label}-{c + 1}", kind="top_fixing", connection=fix.connection,
                        parts=[bid, "top"], position=(face, u, fr.H - fr.tt), hardware=ctx.hardware("top_fixing"),
                        direction=(sgn, 0, 0), explode=(sgn * 60, 0, -10),
                    ))
            name = f"Drawer {k}" + (f", {side}" if many_sides else "")
            bay = Bay(
                index=k, x0=x0, x1=x1, z0=z0, z1=fr.H - fr.tt, y_face=y_face, y_back=-out + p.reach[side],
                sides=(bearer_ids[0], bearer_ids[1]), above="top", front_drop=reveal, reveal=reveal,
                name=name if many_sides else "",
            )
            d = drawer(ctx, bay, front_m, box_m, bottom_m, travel, strip_m)
            front_at = turn_xy((x0 + x1) / 2, y_face, deg)
            d.info |= {"side": side, "x": front_at[0], "front_y": front_at[1], "opening_mm": x1 - x0,
                       "reach_mm": ft + d.runner_mm}
            d.parts = [turn_part(q, deg) for q in d.parts]
            d.joints = [turn_joint(j, deg) for j in d.joints]
            d.mover = turn_mover(d.mover, deg)
            fd.parts += [turn_part(q, deg) for q in local_parts] + d.parts
            fd.joints += [turn_joint(j, deg) for j in local_joints] + d.joints
            fd.clips += [turn_joint(j, deg) for j in local_clips]
            fd.drawers.append(d)

    # Cross rails: apron stock on edge, their ends on the aprons (or the end rails) like the bearers'.
    for r in p.rails:
        cx, cy = r["centre"]
        length = r["length"]
        along_x = r["axis"] == "x"
        fd.parts.append(Part(
            id=r["id"], label="R" + {"rail-l": "L", "rail-r": "R", "rail-mid": "M", "rail-ends": "E"}[r["id"]],
            role="bearers", name=r["name"], material=fr.aprons_m, length_mm=length, width_mm=fr.ah,
            thickness_mm=fr.at, center=(cx, cy, fr.z_apron),
            size=(length, fr.at, fr.ah) if along_x else (fr.at, length, fr.ah), grain="x" if along_x else "y",
            explode=(0, 0, -150),
        ))
        for i, (target, coord) in enumerate(r["ends"]):
            sgn = -1 if i == 0 else 1
            if along_x:
                end = (cx + sgn * length / 2, cy)
                away = (-sgn, 0)
                face = (end[0], cy - fr.at / 2)
                tid = target if target.startswith("rail-") else fd.piece_at(target, coord)
            else:
                end = (cx, cy + sgn * length / 2)
                away = (0, -sgn)
                face = (cx - fr.at / 2 * (1 if cx >= 0 else -1), end[1])
                tid = fd.piece_at(target, coord)
            fd.joints.append(end_fix(ctx, f"{r['id']}-{'ab'[i]}", r["id"], tid, end, away, face, fr.z_apron,
                                     (0, 0, -150), fr.ah))

    fd.layout = _layout(ctx, fr, has, p, fd, bt, ft, need)
    return fd


def _layout(ctx: Context, fr: Frame, has: dict[str, Bank], p: Plan, fd: FrameDrawers, bt: float, ft: float,
            need: int) -> dict:
    """What the designer's drawer controls may offer: per side, the front widths that fit, how far the drawers
    reach in, and what they came out as; the heights (from the aprons down to the catalog's limit)."""
    t = ctx.template
    lim_h = t.limits.get("drawer_height_mm", (fr.ah, fr.ah))
    sides = {}
    for side, b in has.items():
        mine = [d for d in fd.drawers if d.info["side"] == side]
        lo, hi = drawer_widths(ctx, 2 * fr.along(side), b.count, 2 * bt, p.bounds[side])
        least = math.ceil(ft + need)
        opposite = OPPOSITE[side] in has and not (side not in LONG and any(s in has for s in LONG))
        most = 2 * fr.out(side) - fr.at  # to the inside face of the opposite apron
        if opposite:  # up to the opposite drawers' shortest, past a rail between them
            most = 2 * fr.out(side) - least - (0 if side in p.shared or OPPOSITE[side] in p.shared else fr.at)
        elif side not in LONG and any(s in has for s in LONG):
            most = fr.out(side) - 2 * fr.at  # the rail behind them stays short of the middle
        sides[side] = {
            "count": b.count,
            "drawer_width_mm": [lo, hi],
            "front_width_mm": round(mine[0].info["front_w"]) if mine else None,
            "drawer_align": b.align or "center",
            "room_mm": max(0, round(drawer_room(ctx, 2 * fr.along(side), b.count, 2 * bt, mine[0].info["front_w"],
                                                p.bounds[side]))) if mine else 0,  # beside the row
            "depth_mm": round(p.reach[side]),  # the room the drawers take; the box is a runner's length
            "depth_range_mm": [least, max(least, math.floor(most))],
        }
    first = sides.get("front") or next(iter(sides.values()))
    return {
        "drawer_width_mm": first["drawer_width_mm"],
        "drawer_height_mm": [math.ceil(fr.ah), max(math.ceil(fr.ah), lim_h[1])],
        "front_width_mm": first["front_width_mm"],
        "front_height_mm": round(fd.dh),
        "drawer_align": ctx.spec.drawer_align or "center",
        "reveal_mm": t.params["drawers"]["reveal_mm"],
        "sides": sides,
        "rails": [r["id"] for r in p.rails],
        "shared_bearers": sorted(p.shared),
    }
