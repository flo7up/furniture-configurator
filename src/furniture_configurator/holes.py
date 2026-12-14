"""Where each hole of a drill plan is, so the 3D view can draw it on its part.

A spot is one hole (or one saw kerf): the part it goes into, the point where the bit enters (mm, the assembly's
frame: x to the right, y to the back, z up) and the unit direction it goes in. A row of the drill plan (drilling.Drill)
lists its spots; there is one spot per hole the row counts, so the 3D view shows exactly the holes the manual asks
for. Positions come from the joints and the parts they join, the way the 3D view places the fittings
(web/src/three/Joints.tsx); sizes come from the catalog, never from here.
"""
from __future__ import annotations

import math
from collections.abc import Iterable
from typing import Any

from .assembly import Assembly, Joint, Part

Vec = tuple[float, float, float]
Spot = dict[str, Any]


# ---- small vector helpers ---------------------------------------------------------------------------------

def _add(a: Iterable[float], b: Iterable[float], k: float = 1.0) -> Vec:
    a, b = list(a), list(b)
    return (a[0] + k * b[0], a[1] + k * b[1], a[2] + k * b[2])


def _unit(v: Iterable[float]) -> Vec:
    x, y, z = v
    n = math.sqrt(x * x + y * y + z * z) or 1.0
    return (x / n, y / n, z / n)


def _dot(a: Iterable[float], b: Iterable[float]) -> float:
    return sum(x * y for x, y in zip(a, b))


def _sign(v: float) -> float:
    return -1.0 if v < 0 else 1.0


def _num(v: Any, fallback: float) -> float:
    return float(v) if isinstance(v, (int, float)) and math.isfinite(v) else fallback


def spot(part: Part | str, at: Iterable[float], d: Iterable[float], joint: Joint | None = None, *,
         along: Iterable[float] | None = None, len_mm: float | None = None) -> Spot:
    """One hole: in `part` ("" for the wall), entering at `at`, going along `d` (made a unit vector)."""
    out: Spot = {
        "part": part if isinstance(part, str) else part.id,
        "joint": joint.id if joint is not None else "",
        "at": [round(float(x), 2) for x in at],
        "dir": [round(x, 4) for x in _unit(d)],
    }
    if along is not None:
        out["along"] = [round(x, 4) for x in _unit(along)]
        out["len_mm"] = round(float(len_mm or 0), 1)
    return out


def _lo_hi(p: Part, k: int) -> tuple[float, float]:
    return p.center[k] - p.size[k] / 2, p.center[k] + p.size[k] / 2


def _turn(v: Iterable[float], deg: float) -> Vec:
    """A vector turned about the vertical by `deg` (counter-clockwise seen from above)."""
    x, y, z = v
    a = math.radians(deg)
    return (math.cos(a) * x - math.sin(a) * y, math.sin(a) * x + math.cos(a) * y, z)


def _face(p: Part, normal: Iterable[float], at: Iterable[float]) -> Vec:
    """`at` moved onto the part's face whose outward normal is (about) `normal`, in the part's own frame for a
    turned part: the face across the axis `normal` leans on most."""
    n = _turn(normal, -p.yaw_deg)
    rel = _turn(_add(at, p.center, -1), -p.yaw_deg)
    k = max(range(3), key=lambda i: abs(n[i]))
    out = list(rel)
    out[k] = p.size[k] / 2 if n[k] > 0 else -p.size[k] / 2
    return _add(p.center, _turn(out, p.yaw_deg))


def _qty(j: Joint, prefix: str) -> int:
    return sum(h.qty for h in j.hardware if not h.consumable and h.component.startswith(prefix))


def _screws(j: Joint) -> int:
    return sum(h.qty for h in j.hardware if h.length_mm is not None and not h.consumable)


def _spread(n: int, lo: float, hi: float, margin: float) -> list[float]:
    """n points from lo to hi: the first and last `margin` in from the ends, the rest evenly between."""
    if n <= 1:
        return [(lo + hi) / 2]
    m = min(margin, (hi - lo) / 4)
    return [lo + m + (hi - lo - 2 * m) * i / (n - 1) for i in range(n)]


# ---- dowels ---------------------------------------------------------------------------------------------------

def dowel_points(j: Joint, asm: Assembly) -> list[Vec]:
    """The middle of each dowel of a dowel joint (CN-02), on the line where the two parts meet.

    The generators give the dowels' places measured from the second part's front, top or left; a joint without
    them (a drawer box's corner) spreads its dowels along the longer side of the face the two parts share, the
    first and last 30 mm in from its ends. The 3D view's dowels (Joints.tsx) follow the same rule.
    """
    P = j.position
    pts = j.params.get("points")
    if pts:
        return [(float(q[0]), float(q[1]), float(q[2])) for q in pts if len(q) == 3]
    pb = asm.part(j.parts[1]) if len(j.parts) > 1 else None
    if pb is not None:
        if f := j.params.get("dowels_from_front_mm"):
            y0 = _lo_hi(pb, 1)[0]
            return [(P[0], y0 + v, P[2]) for v in f]
        if f := j.params.get("dowels_from_top_mm"):
            z1 = _lo_hi(pb, 2)[1]
            return [(P[0], P[1], z1 - v) for v in f]
        if f := j.params.get("dowels_from_left_mm"):
            x0 = _lo_hi(pb, 0)[0]
            return [(x0 + v, P[1], P[2]) for v in f]
    n = _qty(j, "dowel") or 1
    if n == 1 or pb is None:
        return [P] * n
    pa = asm.part(j.parts[0])
    d = _unit(j.direction)
    axis = max(range(3), key=lambda k: abs(d[k]))
    best, span = None, 0.0
    for k in range(3):
        if k == axis:
            continue
        a0, a1 = _lo_hi(pa, k)
        b0, b1 = _lo_hi(pb, k)
        lo, hi = max(a0, b0), min(a1, b1)
        if hi - lo > span:
            best, span = (k, lo, hi), hi - lo
    if best is None:
        return [P] * n
    k, lo, hi = best
    out = []
    for v in _spread(n, lo, hi, 30.0):
        q = list(P)
        q[k] = v
        out.append((q[0], q[1], q[2]))
    return out


def material(p: Part, at: Iterable[float], d: Iterable[float]) -> float:
    """How much wood a bit entering `p` at `at` along `d` meets before it comes out again (mm)."""
    rel = _turn(_add(at, p.center, -1), -p.yaw_deg)
    dl = _turn(_unit(d), -p.yaw_deg)
    t = math.inf
    for k in range(3):
        if abs(dl[k]) > 1e-6:
            t = min(t, ((p.size[k] / 2 if dl[k] > 0 else -p.size[k] / 2) - rel[k]) / dl[k])
    return max(0.0, t)


def dowels(asm: Assembly, cat, joints: Iterable[Joint], role: str | None = None) -> list[Spot]:
    """A hole in each of the two parts for every dowel; only the parts of `role` when it is given.

    Each spot carries its depth: the catalog's depth, but never so deep that less than `wall_behind_mm` of wood
    stays behind it (a dowel into an 18 mm board's face); the hole across then goes deeper, so the two holes still
    hold the whole dowel.
    """
    out: list[Spot] = []
    for j in joints:
        cp = cat.connections[j.connection].params
        h = next((x for x in cp.get("holes", []) if x.get("for") == "dowels"), {})
        depth = _num(h.get("depth_mm"), 19)
        need = _num(cp.get("dowel_len_mm"), 35) + _num(cp.get("glue_gap_mm"), 1)
        behind = _num(cp.get("wall_behind_mm"), 6)
        d = _unit(j.direction)
        pair = [asm.part(pid) for pid in j.parts[:2]]
        for c in dowel_points(j, asm):
            holes = []
            for p, q in ((pair[0], pair[1]), (pair[1], pair[0])):
                into = _away(p, q, d)
                at = _face(p, (-into[0], -into[1], -into[2]), c)
                room = math.floor(material(p, at, into) - behind)
                holes.append((p, at, into, room))
            shallow = [min(depth, r) for *_, r in holes]
            for i, (p, at, into, room) in enumerate(holes):
                if role is not None and p.role != role:
                    continue
                other = shallow[1 - i]
                deep = min(max(shallow[i], need - other), room) if other < depth else shallow[i]
                s = spot(p, at, into, j)
                s["depth_mm"] = float(deep)
                out.append(s)
    return out


def _away(p: Part, q: Part, d: Iterable[float]) -> Vec:
    """The one of d and -d that points from the part `q` into the part `p` (a dowel's hole in p)."""
    d = _unit(d)
    return d if _dot(_add(p.center, q.center, -1), d) >= 0 else (-d[0], -d[1], -d[2])


# ---- screws through fittings -----------------------------------------------------------------------------------

def _angle_screws(asm: Assembly, j: Joint, params: dict) -> list[Spot]:
    """A tabletop angle (CN-11) under the top: one screw up into the top, one into the frame part's face."""
    a, b, w = (params.get("angle_size_mm") or [32, 32, 40])[:3]
    frame, top = asm.part(j.parts[0]), asm.part(j.parts[1])
    d = _unit((j.direction[0], j.direction[1], 0.0))
    side = (d[1], -d[0], 0.0)  # the angle's width runs across d, along the frame part's face
    P = j.position
    up = _add(_add(P, d, a * 0.3), side, w * 0.25)
    into_frame = _add(_add(P, (0, 0, 1), -b * 0.55), side, -w * 0.25)
    return [spot(top, _face(top, (0, 0, -1), up), (0, 0, 1), j),
            spot(frame, into_frame, (-d[0], -d[1], 0.0), j)]


def _bearer_angle_screws(asm: Assembly, j: Joint, params: dict) -> list[Spot]:
    """An anchor angle (CN-09) in the inside corner of a bearer and an apron: screws into both faces."""
    a, _b, w = (params.get("angle_size_mm") or [32, 32, 40])[:3]
    corner = j.params.get("corner") or [j.position[0], j.position[1]]
    dx, dy = _num(j.params.get("dx"), 1), _num(j.params.get("dy"), 1)
    bearer, apron = asm.part(j.parts[0]), asm.part(j.parts[1])
    z = j.position[2]
    n = max(1, _screws(j))
    per = [n - n // 2, n // 2]  # bearer flange, apron flange
    out: list[Spot] = []
    for k in range(per[0]):
        f = (k + 1) / (per[0] + 1)
        at = (corner[0], corner[1] + dy * a * f, z + (w * 0.22 if k % 2 == 0 else -w * 0.22))
        out.append(spot(bearer, at, (-dx, 0, 0), j))
    for k in range(per[1]):
        f = (k + 1) / (per[1] + 1)
        at = (corner[0] + dx * a * f, corner[1], z + (w * 0.22 if k % 2 == 0 else -w * 0.22))
        out.append(spot(apron, at, (0, -dy, 0), j))
    return out


def _plate_screws(asm: Assembly, j: Joint, params: dict) -> list[Spot]:
    """A leg's mounting plate (CN-08): screws at its corners up into the top's underside."""
    pl, pw = (params.get("plate_size_mm") or [140, 80])[:2]
    top = asm.part(j.parts[1])
    yaw = math.radians(_num(j.params.get("yaw_deg"), 0.0))
    c, s = math.cos(yaw), math.sin(yaw)
    out = []
    n = max(1, _screws(j))
    corners = [(-1, -1), (1, -1), (1, 1), (-1, 1)]
    for i in range(n):
        sx, sy = corners[i % 4]
        u, v = sx * pl * 0.38, sy * pw * 0.32
        at = (j.position[0] + c * u - s * v, j.position[1] + s * u + c * v, j.position[2])
        out.append(spot(top, _face(top, (0, 0, -1), at), (0, 0, 1), j))
    return out


def _bracket_screws(asm: Assembly, j: Joint, params: dict) -> list[Spot]:
    """A corner bracket (CN-07): its screws through each arm into the apron the arm lies on."""
    ends = j.params.get("ends") or []
    tabs = j.params.get("tab_ends") or ends
    if len(ends) != 2:
        return []
    h = _num(params.get("bracket_height_mm"), 35)
    (ax, ay), (bx, by) = ends
    (tx, _ty), (_ux, uy) = tabs
    in_y = -_sign(ay)
    in_x = -_sign(bx)
    z = j.position[2]
    n = max(1, _screws(j))
    per = max(1, n // 2)
    out = []
    for k in range(1, per + 1):
        f = k / (per + 1)
        dz = (1 if k % 2 else -1) * h * 0.22
        out.append(spot(asm.part(j.parts[1]), (ax + (tx - ax) * f, ay, z + dz), (0, -in_y, 0), j))
        out.append(spot(asm.part(j.parts[2]), (bx, by + (uy - by) * f, z + dz), (-in_x, 0, 0), j))
    return out


def _cleat_screws(asm: Assembly, j: Joint, params: dict) -> list[Spot]:
    """A French cleat's box strip (CN-48): screws through the top rail from the front into the strip."""
    rail, strip = asm.part(j.parts[0]), asm.part(j.parts[1])
    n = max(1, int(_num(j.params.get("screws"), _screws(j))))
    x0, x1 = _lo_hi(strip, 0)
    face_y = _lo_hi(rail, 1)[0]
    return [spot(rail, (x, face_y, strip.center[2]), (0, 1, 0), j) for x in _spread(n, x0, x1, 40.0)]


def _shelf_bracket_screws(asm: Assembly, j: Joint, params: dict) -> list[Spot]:
    """A wall shelf bracket (CN-47): two screws up through its arm into the board's underside."""
    board = asm.part(j.parts[0])
    b = j.params.get("bracket") or {}
    depth = _num(b.get("depth_mm"), 150)
    end = _num(params.get("hole_from_end_mm"), 25)
    y1 = _lo_hi(board, 1)[1]
    z0 = _lo_hi(board, 2)[0]
    return [spot(board, (j.position[0], y1 - y, z0), (0, 0, 1), j) for y in (end, depth - end)]


def screws(asm: Assembly, cat, joints: Iterable[Joint], parts: Iterable[Part] | None = None) -> list[Spot]:
    """The pilot holes of these joints' wood screws, one per screw, kept to `parts` when they are given."""
    keep = {p.id for p in parts} if parts is not None else None
    out: list[Spot] = []
    for j in joints:
        params = cat.connections[j.connection].params
        if j.connection == "CN-11":
            found = _angle_screws(asm, j, params)
        elif j.connection == "CN-09":
            found = _bearer_angle_screws(asm, j, params)
        elif j.connection == "CN-08":
            found = _plate_screws(asm, j, params)
        elif j.connection == "CN-07":
            found = _bracket_screws(asm, j, params)
        elif j.connection == "CN-48":
            found = _cleat_screws(asm, j, params)
        elif j.connection == "CN-47":
            found = _shelf_bracket_screws(asm, j, params)
        else:
            found = []
        out += [s for s in found if keep is None or s["part"] in keep]
    return out


# ---- corner brackets (CN-07) and mounting plates (CN-08) -------------------------------------------------------

def kerfs(asm: Assembly, cat, brackets: Iterable[Joint]) -> list[Spot]:
    """The two saw kerfs a corner bracket's lips hook into: on each apron's inside face, the apron's full height."""
    out: list[Spot] = []
    for j in brackets:
        ends = j.params.get("ends") or []
        for i, e in enumerate(ends[:2]):
            apron = asm.part(j.parts[1 + i])
            z0, z1 = _lo_hi(apron, 2)
            if i == 0:  # the long apron runs along x; its kerf goes into the apron from the inside face
                d = (0.0, _sign(e[1]), 0.0)
            else:
                d = (_sign(e[0]), 0.0, 0.0)
            out.append(spot(apron, (e[0], e[1], (z0 + z1) / 2), d, j, along=(0, 0, 1), len_mm=z1 - z0))
    return out


def hanger_pilots(asm: Assembly, joints: Iterable[Joint]) -> list[Spot]:
    """The hanger bolt's pilot hole in each leg: at 45 degrees into the inside corner for a corner bracket (CN-07),
    straight down the top end's middle for a mounting plate (CN-08)."""
    out: list[Spot] = []
    for j in joints:
        leg = asm.part(j.parts[0])
        if j.connection == "CN-07":
            corner = j.params.get("leg_corner") or [j.position[0], j.position[1]]
            out.append(spot(leg, (corner[0], corner[1], j.position[2]), (j.direction[0], j.direction[1], 0.0), j))
        else:
            out.append(spot(leg, (leg.center[0], leg.center[1], _lo_hi(leg, 2)[1]), (0, 0, -1), j))
    return out


# ---- connector bolts (CN-05) -----------------------------------------------------------------------------------

def bolts(asm: Assembly, cat, joints: Iterable[Joint], which: str) -> list[Spot]:
    """Connector bolts: `panel` the bore through the end panel, `rail` on into the rail's end, `cross` the cross
    dowel's bore in the rail's inside face."""
    out: list[Spot] = []
    for j in joints:
        params = cat.connections[j.connection].params
        panel, rail = asm.part(j.parts[0]), asm.part(j.parts[1])
        d = _unit(j.direction)
        P = j.position
        zs = j.params.get("bolts_z") or [P[2]] * max(1, _qty(j, "connector-bolt"))
        by = _num(j.params.get("bolt_y"), P[1])
        across = (d[1], -d[0], 0.0)
        # the rail's inside face: the side that faces the middle of the piece
        k = max(range(3), key=lambda i: abs(across[i]))
        inside = -_sign(rail.center[k]) if abs(rail.center[k]) > 1e-6 else 1.0
        normal = [0.0, 0.0, 0.0]
        normal[k] = inside
        for z in zs:
            c = (P[0], by, z) if abs(d[0]) >= abs(d[1]) else (P[0], P[1], z)
            if which == "panel":
                out.append(spot(panel, _face(panel, (-d[0], -d[1], 0.0), c), d, j))
            elif which == "rail":
                out.append(spot(rail, c, d, j))
            else:
                at = _face(rail, normal, _add(c, d, _num(params.get("cross_from_end_mm"), 55)))
                out.append(spot(rail, at, (-normal[0], -normal[1], -normal[2]), j))
    return out


# ---- fronts: handles, hinge cups --------------------------------------------------------------------------------

def handles(asm: Assembly, cat, knobs: Iterable[Joint]) -> list[Spot]:
    """A handle's holes in its front: one screw hole for a knob, two for a bar or a pull, or the finger hole."""
    out: list[Spot] = []
    for j in knobs:
        p = cat.connections[j.connection].params
        front = asm.part(j.parts[0])
        d = _unit(j.direction)  # out of the front
        into = (-d[0], -d[1], -d[2])
        shape = p.get("shape", "knob")
        if shape in ("bar", "pull"):
            ax = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}.get(str(j.params.get("axis", "x")), (1, 0, 0))
            gap = _num(j.params.get("spacing_mm"), _num(p.get("spacing_mm"), 96))
            for s in (-1, 1):
                out.append(spot(front, _add(j.position, ax, s * gap / 2), into, j))
        else:
            out.append(spot(front, j.position, into, j))
    return out


def cups(asm: Assembly, joints: Iterable[Joint]) -> list[Spot]:
    """Hinge cups in the back of a door (CN-26, CN-39) or a flap (CN-28: one per hinge in params.hinges)."""
    out: list[Spot] = []
    for j in joints:
        front = asm.part(j.parts[-1])
        if j.connection == "CN-28":
            for h in j.params.get("hinges") or []:
                at = _face(front, (0, 1, 0), h)
                out.append(spot(front, at, (0, -1, 0), j))
        else:
            out.append(spot(front, _face(front, (0, 1, 0), j.position), (0, -1, 0), j))
    return out


def hand_holes(asm: Assembly, joints: Iterable[Joint]) -> list[Spot]:
    """The two Forstner holes at the ends of a hand hole's slot, drilled from the outside face."""
    out: list[Spot] = []
    for j in joints:
        panel = asm.part(j.parts[0])
        d = _unit(j.direction)  # out of the panel
        w = _num(j.params.get("width_mm"), 120)
        h = _num(j.params.get("height_mm"), 35)
        along = (d[1], -d[0], 0.0)
        for s in (-1, 1):
            c = _add(j.position, along, s * (w - h) / 2)
            out.append(spot(panel, _face(panel, d, c), (-d[0], -d[1], -d[2]), j))
    return out


def pins(asm: Assembly, joints: Iterable[Joint]) -> list[Spot]:
    """A shelf pin's hole in the side panel's inside face (CN-20)."""
    out: list[Spot] = []
    for j in joints:
        d = _unit(j.direction)  # out of the side, into the cabinet
        out.append(spot(asm.part(j.parts[0]), j.position, (-d[0], -d[1], -d[2]), j))
    return out


# ---- beds: ledgers and slats ------------------------------------------------------------------------------------

def ledger_screws(asm: Assembly, joints: Iterable[Joint], which: str) -> list[Spot]:
    """A ledger strip's screws: `clearance` the holes through the ledger, `pilot` the holes behind in the rail."""
    out: list[Spot] = []
    for j in joints:
        ledger, rail = asm.part(j.parts[0]), asm.part(j.parts[1])
        d = _unit(j.direction)  # from the ledger into the rail
        x0 = _lo_hi(ledger, 0)[0]
        for f in j.params.get("screws_from_end_mm") or []:
            c = (x0 + f, j.position[1], ledger.center[2])
            if which == "clearance":
                out.append(spot(ledger, _face(ledger, (-d[0], -d[1], -d[2]), c), d, j))
            else:
                out.append(spot(rail, _face(rail, (-d[0], -d[1], -d[2]), c), d, j))
    return out


def slat_screws(asm: Assembly, joints: Iterable[Joint]) -> list[Spot]:
    """A slat's two clearance holes, one over the middle of each ledger."""
    out: list[Spot] = []
    for j in joints:
        parts = [asm.part(pid) for pid in j.parts]
        ledgers = [p for p in parts if p.role == "ledgers"]
        for s in (p for p in parts if p.role == "slats"):
            for g in ledgers:
                out.append(spot(s, (s.center[0], g.center[1], _lo_hi(s, 2)[1]), (0, 0, -1), j))
    return out


# ---- wall pieces -------------------------------------------------------------------------------------------------

def rods(asm: Assembly, joints: Iterable[Joint]) -> list[Spot]:
    """A hidden shelf rod's hole in the board's back edge (CN-46), along the depth."""
    out: list[Spot] = []
    for j in joints:
        board = asm.part(j.parts[0])
        y1 = _lo_hi(board, 1)[1]
        out.append(spot(board, (j.position[0], y1, board.center[2]), (0, -1, 0), j))
    return out


def hanger_bores(asm: Assembly, joints: Iterable[Joint], rail: Part) -> list[Spot]:
    """A cabinet hanger's round bore in the back face of the top rail (CN-49)."""
    y1 = _lo_hi(rail, 1)[1]
    return [spot(rail, (j.position[0], y1, j.position[2]), (0, -1, 0), j) for j in joints]


def wall(asm: Assembly, joints: Iterable[Joint]) -> list[Spot]:
    """Plug holes in the wall behind the piece: part "" (the wall), at the back face's plane."""
    y = asm.width_mm / 2
    x0 = -asm.length_mm / 2
    out: list[Spot] = []
    for j in joints:
        for h in j.params.get("wall_holes") or []:
            out.append(spot("", (x0 + h[0], y, h[1]), (0, 1, 0), j))
    return out
