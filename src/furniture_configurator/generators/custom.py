"""Own parts: parts the design assistant designs for one piece, and openings sawn through boards.

A generator builds a piece from its catalog template. On top of that the assistant can add parts of its own
(a shelf low between the legs, a stretcher, a raised edge, a desk riser) and saw openings (a cable outlet, a hole
for a toy tub). Both are inputs in the design spec (`custom`, `cutouts`), so they are saved, shared and checked
like every other input.

An own part is a box in the piece's frame (mm, z up, front is -y). Each side of the box is anchored to a face of
another part, to the piece's frame, or to a fixed coordinate (spec.Anchor), so a shelf between the legs follows
the legs when the table gets longer. `from_box` turns a plain box into anchors by looking at what the box
touches. When the piece is built, `apply` places every own part again:

- its wood comes from stock (custom_parts.yaml materials): the board or timber section nearest to the size asked
  for, in the species of the role it takes after; the box is adjusted to the stock thickness or section;
- it must touch every part it is fixed to and run into none, stay within reach of the piece and above the floor;
  a part that stands on the floor gets a glide and counts as a foot for the tip checks;
- an own part goes into the finished piece, so its fixings must be ones that can be made with it in place:
  dowels only where it is pushed home in one direction (onto what it rests on), steel angles where it sits
  between parts (`auto` joints get that choice, see _fixings);
- each joint gets fixings by the connection's rule (dowels every 150 mm, angles in an inside corner), with
  hardware counted from the catalog, so the shopping list, 3D view and build guide follow;
- a part that cannot be placed is left out and named in the analysis (`custom_dropped`), so the person can
  still change the piece's size; the assistant sees why and fixes it.

Openings are checked against the board's outline, the edge distance, each other and the parts under the board.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, replace
from typing import Any

from ..assembly import AXES, Assembly, Cutout, Joint, Outline, Part, edge_distance
from ..materials import Material, MaterialError, resolve_board, resolve_timber, species_order
from ..models import HardwareReq, RoleSpec
from ..spec import Anchor, AxisSpan, CustomJoint, CustomPart, CutoutSpec
from . import Context

Box = list[list[float]]  # [[xmin, xmax], [ymin, ymax], [zmin, zmax]]
KIND_ORDER = {"leg": 0, "surface": 1, "panel": 2, "rail": 3, "shelf": 4, "front": 5, "drawer": 6, "": 7}


class PlaceError(ValueError):
    """An own part or an opening that cannot be placed; the message says why in plain words."""


# ---- geometry helpers ----------------------------------------------------------------------------------


def _box(p: Part) -> Box:
    return [list(b) for b in p.bounds()]


def _size(b: Box) -> list[float]:
    return [hi - lo for lo, hi in b]


def _overlap(a: tuple[float, float] | list[float], b: tuple[float, float] | list[float]) -> float:
    """Length two intervals share (negative: the gap between them)."""
    return min(a[1], b[1]) - max(a[0], b[0])


@dataclass
class Contact:
    """Where two boxes touch: the plane normal to `axis` at `at`, the patch it spans on the other axes, and
    the direction from the partner into the own part."""

    axis: int
    at: float
    sign: int  # +1: the own part lies on the positive side of the plane
    patch: list[tuple[float, float]]  # intervals on the two other axes, in AXES order
    others: tuple[int, int]

    @property
    def normal(self) -> tuple[float, float, float]:
        n = [0.0, 0.0, 0.0]
        n[self.axis] = float(self.sign)
        return n[0], n[1], n[2]

    @property
    def centre(self) -> tuple[float, float, float]:
        c = [0.0, 0.0, 0.0]
        c[self.axis] = self.at
        for k, (lo, hi) in zip(self.others, self.patch):
            c[k] = (lo + hi) / 2
        return c[0], c[1], c[2]


def contact(own: Box, other: Box, tol: float, min_overlap: float) -> Contact | None:
    """The face two boxes share, if they touch over at least `min_overlap` in both directions."""
    for k in range(3):
        o = [i for i in range(3) if i != k]
        if min(_overlap(own[i], other[i]) for i in o) < min_overlap:
            continue
        if abs(own[k][0] - other[k][1]) <= tol:
            return Contact(k, other[k][1], 1, [_shared(own[i], other[i]) for i in o], (o[0], o[1]))
        if abs(own[k][1] - other[k][0]) <= tol:
            return Contact(k, other[k][0], -1, [_shared(own[i], other[i]) for i in o], (o[0], o[1]))
    return None


def _shared(a: list[float], b: list[float]) -> tuple[float, float]:
    return max(a[0], b[0]), min(a[1], b[1])


def gap_text(own: Box, other: Box, name: str) -> str:
    """Why two boxes do not touch, for the assistant: the largest gap and where each one ends."""
    worst = None
    for k in range(3):
        g = -_overlap(own[k], other[k])
        if worst is None or g > worst[0]:
            worst = (g, k)
    assert worst is not None
    g, k = worst
    a = AXES[k]
    if g > 0:
        return (f"it does not reach {name}: {g:.0f} mm apart along {a} (the part spans {own[k][0]:.0f} to "
                f"{own[k][1]:.0f}, {name} {other[k][0]:.0f} to {other[k][1]:.0f})")
    return f"it touches {name} only along an edge or a corner, not over a face (at least the joint's width is needed)"


def _inside_outline(p: Part, point: tuple[float, float, float], margin: float = 0.0) -> bool:
    """Whether a point in the plane of a shaped board lies inside its outline."""
    if p.outline is None:
        return True
    if p.yaw_deg:  # a turned board: the point in the board's own unturned frame
        lx, ly = p.to_local(point[0], point[1])
        point = (p.center[0] + lx, p.center[1] + ly, point[2])
    la, wa, _ = (AXES.index(a) for a in p.axes)
    u, v = point[la] - p.center[la], point[wa] - p.center[wa]
    return edge_distance(p.outline, u, v, p.length_mm, p.width_mm) >= margin - 1e-6


def collides(own: Box, other: Part, limit: float) -> bool:
    """Whether a box runs into a part by more than `limit` in every direction (a shaped board only where it
    has wood)."""
    ob = _box(other)
    if min(_overlap(own[k], ob[k]) for k in range(3)) <= limit:
        return False
    if other.outline is None:
        return True
    region = [_shared(own[k], ob[k]) for k in range(3)]
    for fx in (0.0, 0.5, 1.0):
        for fy in (0.0, 0.5, 1.0):
            for fz in (0.0, 0.5, 1.0):
                pt = tuple(r[0] + f * (r[1] - r[0]) for r, f in zip(region, (fx, fy, fz)))
                if _inside_outline(other, pt, margin=limit):  # type: ignore[arg-type]
                    return True
    return False


# ---- anchors ------------------------------------------------------------------------------------------


def frame_box(asm: Assembly) -> Box:
    """The box around the generated parts: the piece's own frame."""
    bs = [_box(p) for p in asm.parts if not p.custom]
    return [[min(b[k][0] for b in bs), max(b[k][1] for b in bs)] for k in range(3)]


def _face(box: Box, k: int, face: str) -> float:
    lo, hi = box[k]
    return lo if face == "min" else hi if face == "max" else (lo + hi) / 2


def resolve_anchor(a: Anchor, k: int, boxes: dict[str, Box], frame: Box) -> tuple[float, str | None]:
    """The coordinate an anchor stands for, and a note when the part it followed is gone."""
    if a.ref is None:
        return a.offset, None
    if a.ref == "*":
        return _face(frame, k, a.face) + a.offset, None
    box = boxes.get(a.ref)
    if box is None:
        if a.at is not None:
            return a.at, f"{a.ref} is gone, so it stays where it was"
        raise PlaceError(f"it follows {a.ref}, which this design no longer has")
    return _face(box, k, a.face) + a.offset, None


def resolve_span(s: AxisSpan, k: int, boxes: dict[str, Box], frame: Box) -> tuple[list[float], list[str]]:
    notes: list[str] = []

    def r(a: Anchor) -> float:
        v, note = resolve_anchor(a, k, boxes, frame)
        if note:
            notes.append(note)
        return v

    if s.min is not None and s.max is not None:
        return [r(s.min), r(s.max)], notes
    assert s.size is not None
    if s.min is not None:
        lo = r(s.min)
        return [lo, lo + s.size], notes
    if s.max is not None:
        hi = r(s.max)
        return [hi - s.size, hi], notes
    assert s.mid is not None
    c = r(s.mid)
    return [c - s.size / 2, c + s.size / 2], notes


def _resize(s: AxisSpan, size: float, keep: str = "min") -> AxisSpan:
    """The same span with a new size: keep its anchored side (or the middle)."""
    if s.size is not None:
        return s.model_copy(update={"size": size})
    side = keep if getattr(s, keep) is not None else ("min" if s.min is not None else "max")
    return AxisSpan(**{side: getattr(s, side), "size": size})


# ---- wood ---------------------------------------------------------------------------------------------


def _species(ctx: Context, cp: CustomPart, like: str) -> list[str]:
    if cp.species:
        return [cp.species]
    r = ctx.template.roles.get(like)
    if r is not None:
        return ctx.species(like)
    return species_order(like, ctx.tier, ctx.spec.species)


def _stocked(ctx: Context, stock: list[str], species: list[str]) -> list[Any]:
    return [s for s in ctx.shop.items if s.stock in stock and s.species in species and s.size_mm]


def choose_board(ctx: Context, cp: CustomPart, length: float, width: float, thick: float) -> Material:
    """The board for an own part: the first species (the part's own, else the role it takes after) with a
    stocked board that covers it; among those the thickness nearest to the one asked for, where boards within
    a few millimetres count alike and the cheaper one wins."""
    cfg = ctx.cat.custom_parts["materials"]["board"]
    like = cp.like or cfg.get("like", "top")
    species = _species(ctx, cp, like)
    lo, hi = cfg.get("thickness_mm", (0, 1000))
    near = float(cfg.get("thickness_tolerance_mm", 3))
    for sp in species:
        fits = [s for s in _stocked(ctx, cfg["stock"], [sp])
                if lo <= s.size_mm[2] <= hi and s.size_mm[0] >= length and s.size_mm[1] >= width]
        if not fits:
            continue
        best = min(fits, key=lambda s: (max(0.0, abs(s.size_mm[2] - thick) - near), s.price or 1e9))
        t = best.size_mm[2]
        return resolve_board(ctx.cat, ctx.shop, "custom", RoleSpec(stock=[best.stock], thickness_mm=(t, t)),
                             [sp], math.ceil(length), math.ceil(width))
    names = " or ".join(ctx.cat.species_name(s).lower() for s in species)
    raise PlaceError(f"no {names} board in stock covers {length:.0f} x {width:.0f} mm "
                     "(make it smaller or split it into two parts)")


def choose_timber(ctx: Context, cp: CustomPart, length: float, big: float, small: float) -> Material:
    cfg = ctx.cat.custom_parts["materials"]["timber"]
    square = abs(big - small) < 0.25 * big
    like = cp.like or cfg.get("like_square" if square else "like_flat", "aprons")
    species = _species(ctx, cp, like)
    sections = sorted(
        {(s.size_mm[1], s.size_mm[2]) for s in _stocked(ctx, cfg["stock"], species) if s.size_mm[0] >= length},
        key=lambda wt: abs(max(wt) - big) + abs(min(wt) - small),
    )
    if not sections:
        names = " or ".join(ctx.cat.species_name(s).lower() for s in species)
        raise PlaceError(f"no {names} timber in stock is {length:.0f} mm long")
    w, t = sections[0]
    return resolve_timber(ctx.cat, ctx.shop, "custom", RoleSpec(stock=cfg["stock"], height_mm=(w, w),
                                                                  thickness_mm=(t, t)),
                          species, math.ceil(length), square=False)


# ---- placing one own part ------------------------------------------------------------------------------


@dataclass
class Placed:
    part: Part
    joints: list[Joint]
    notes: list[str] = field(default_factory=list)
    floor: list[Joint] = field(default_factory=list)


def _part_axes(cp: CustomPart, size: list[float]) -> tuple[int, int, int]:
    """(grain, width, thickness) axis indices for a box."""
    order = sorted(range(3), key=lambda k: size[k])
    if cp.grain is not None:
        g = AXES.index(cp.grain)
    else:
        g = order[2]
    rest = [k for k in order if k != g]  # thinnest first
    return g, rest[1], rest[0]


def place(ctx: Context, asm: Assembly, cp: CustomPart, index: int, frame: Box) -> Placed:
    cfg = ctx.cat.custom_parts
    tol = float(cfg["contact"]["tolerance_mm"])
    boxes = {p.id: _box(p) for p in asm.parts}
    notes: list[str] = []
    spans = [cp.x, cp.y, cp.z]
    box: Box = []
    for k, s in enumerate(spans):
        b, n = resolve_span(s, k, boxes, frame)
        box.append(b)
        notes += n
    size = _size(box)
    if min(size) < cfg["limits"]["min_size_mm"]:
        raise PlaceError(f"it would be only {min(size):.0f} mm along {AXES[size.index(min(size))]} here")

    g, wa, ta = _part_axes(cp, size)
    if cp.material == "board":
        m = choose_board(ctx, cp, size[g], size[wa], size[ta])
        if abs(m.thickness_mm - size[ta]) > 0.5:
            spans[ta] = _resize(spans[ta], float(m.thickness_mm), "min")
            box[ta], _ = resolve_span(spans[ta], ta, boxes, frame)
            notes.append(f"{size[ta]:.0f} mm thick is not stocked; it is {m.thickness_mm} mm")
    else:
        big, small = (wa, ta) if size[wa] >= size[ta] else (ta, wa)
        m = choose_timber(ctx, cp, size[g], size[big], size[small])
        w, t = max(m.section), min(m.section)
        for k, want in ((big, w), (small, t)):
            if abs(size[k] - want) > 0.5:
                spans[k] = _resize(spans[k], float(want), "min")
                box[k], _ = resolve_span(spans[k], k, boxes, frame)
        if abs(size[big] - w) > 0.5 or abs(size[small] - t) > 0.5:
            notes.append(f"{size[big]:.0f} x {size[small]:.0f} mm is not stocked; it is {w} x {t} mm")
    size = _size(box)
    g, wa, ta = _part_axes(cp.model_copy(update={"grain": AXES[g]}), size)

    # stands on the floor: sit on a glide like the legs, and count as a foot
    floor_spec = ctx.template.joints.get("floor")
    glide = ctx.connection_params("floor").get("glide_height_mm", 0) if floor_spec else 0
    on_floor = box[2][0] <= glide + tol
    if box[2][0] < -tol:
        raise PlaceError(f"it reaches {-box[2][0]:.0f} mm below the floor")
    if on_floor and floor_spec:
        box[2][0] = float(glide)
        size = _size(box)

    reach = float(cfg["limits"]["reach_mm"])
    for k in range(3):
        lo, hi = frame[k]
        if box[k][0] < lo - reach - tol or box[k][1] > hi + reach + tol:
            raise PlaceError(f"it sticks out more than {reach:.0f} mm past the piece along {AXES[k]}")

    centre = tuple((lo + hi) / 2 for lo, hi in box)
    fc = [(lo + hi) / 2 for lo, hi in frame]
    away = [centre[k] - fc[k] for k in range(3)]
    norm = math.hypot(*away) or 1.0
    explode = tuple(round(150 * a / norm, 1) for a in away) if math.hypot(*away) > 1 else (0.0, 0.0, 150.0)
    kind = _kind(cp, ta, g)
    outline = None
    if cp.shape != "rectangle":
        outline = Outline(shape=cp.shape, corner_radius_mm=float(cp.corner_radius_mm or 0))
    part = Part(
        id=f"x-{cp.id}", label=f"X{index}", role="custom", name=cp.name, material=m,
        length_mm=round(size[g], 1), width_mm=round(size[wa], 1), thickness_mm=round(size[ta], 1),
        center=centre, size=tuple(size), grain=AXES[g], explode=explode,  # type: ignore[arg-type]
        kind=kind, outline=outline, custom=True,
    )
    if outline is not None and cp.shape == "round" and abs(part.length_mm - part.width_mm) > 1:
        raise PlaceError(f"a round board needs the same length and width ({part.length_mm:.0f} x {part.width_mm:.0f} mm)")

    limit = float(cfg["contact"]["max_overlap_mm"])
    for other in asm.parts:
        if collides(box, other, limit):
            raise PlaceError(f"it runs into {other.name.lower()} ({other.id})")
    for mv in asm.movers:
        if mv.kind != "slide" or not mv.travel_mm:
            continue
        swept = _swept(asm, mv)
        if swept and min(_overlap(box[k], swept[k]) for k in range(3)) > limit:
            raise PlaceError(f"it is in the way of {mv.label.lower()} when it opens")

    fixings = _fixings(ctx, asm, part, box, cp.joints, tol)
    joints = [j for k, cj in enumerate(fixings) for j in _joints(ctx, asm, part, box, cj, k, tol)]
    floor: list[Joint] = []
    if on_floor and floor_spec:
        floor = _glides(ctx, part, box)
    return Placed(part, joints, notes, floor)


def _kind(cp: CustomPart, thick_axis: int, grain_axis: int) -> str:
    if cp.material == "timber":
        return "leg" if grain_axis == 2 else "rail"
    if thick_axis == 2:
        return "shelf" if cp.carries == "storage" else "surface" if cp.carries in ("lean", "sitting") else "shelf"
    return "panel"


def _swept(asm: Assembly, mv: Any) -> Box | None:
    parts = [p for p in asm.parts if p.id in mv.parts]
    if not parts:
        return None
    bs = [_box(p) for p in parts]
    box = [[min(b[k][0] for b in bs), max(b[k][1] for b in bs)] for k in range(3)]
    for k in range(3):
        d = mv.axis[k] * mv.travel_mm
        if d < 0:
            box[k][0] += d
        else:
            box[k][1] += d
    return box


def _glides(ctx: Context, part: Part, box: Box) -> list[Joint]:
    floor = ctx.joint("floor")
    spots = [((box[0][0] + box[0][1]) / 2, (box[1][0] + box[1][1]) / 2)]
    long_axis = 0 if box[0][1] - box[0][0] >= box[1][1] - box[1][0] else 1
    span = box[long_axis][1] - box[long_axis][0]
    if span > 300:  # a panel standing on its edge: a glide near each end
        inset = ctx.connection_params("floor").get("panel_edge_inset_mm", 40)
        c = list(spots[0])
        spots = []
        for end in (box[long_axis][0] + inset, box[long_axis][1] - inset):
            c[long_axis] = end
            spots.append((c[0], c[1]))
    return [
        Joint(id=f"glide-{part.id}-{k + 1}", kind="floor", connection=floor.connection, parts=[part.id],
              position=(x, y, 0.0), hardware=ctx.hardware("floor"), direction=(0, 0, -1),
              explode=(part.explode[0], part.explode[1], part.explode[2] - 60))
        for k, (x, y) in enumerate(spots)
    ]


# ---- joints -------------------------------------------------------------------------------------------


def _hardware(ctx: Context, connection: str, n: int) -> list[HardwareReq]:
    rule = ctx.cat.custom_parts["connections"][connection]
    hw = ctx.cat.connections[connection].hardware
    unit = next((h for h in hw if h.component == rule.get("unit")), None)
    factor = n / unit.qty if unit else float(n)
    return [h.model_copy(update={"qty": 1 if h.consumable else max(1, round(h.qty * factor))}) for h in hw]


def _count(rule: dict, length: float) -> int:
    if rule.get("per_joint"):
        return int(rule["per_joint"])
    n = math.ceil(length / float(rule.get("spacing_mm", 200)))
    return max(int(rule.get("min", 1)), min(int(rule.get("max", 8)), n))


def _points(c: Contact, along: int, n: int, inset: float, min_gap: float = 0.0) -> list[list[float]]:
    """Up to n fixing points spread evenly along one axis of the contact patch, `inset` from its ends and at
    least `min_gap` apart (fewer where the patch is short; at least one, in the middle)."""
    lo, hi = c.patch[c.others.index(along)]
    lo, hi = (lo + inset, hi - inset) if hi - lo > 2 * inset else ((lo + hi) / 2, (lo + hi) / 2)
    if min_gap > 0:
        n = max(1, min(n, 1 + int((hi - lo) // min_gap)))
    centre = list(c.centre)
    pts = []
    for i in range(n):
        p = list(centre)
        p[along] = lo + (hi - lo) * i / (n - 1) if n > 1 else (lo + hi) / 2
        pts.append([round(v, 1) for v in p])
    return pts


def _diagonal(c: Contact, along: int, inset: float, min_gap: float) -> list[list[float]] | None:
    """Two fixing points on the diagonal of a small, squarish patch (the end of a square rail), `inset` from its
    edges; None when even the diagonal leaves them closer than `min_gap`."""
    other = next(i for i in c.others if i != along)
    (alo, ahi), (blo, bhi) = c.patch[c.others.index(along)], c.patch[c.others.index(other)]
    if ahi - alo <= 2 * inset or bhi - blo <= 2 * inset:
        return None
    a, b = (alo + inset, ahi - inset), (blo + inset, bhi - inset)
    if math.hypot(a[1] - a[0], b[1] - b[0]) < min_gap:
        return None
    pts = []
    for i in (0, 1):
        q = list(c.centre)
        q[along], q[other] = a[i], b[i]
        pts.append([round(v, 1) for v in q])
    return pts


def _fixings(ctx: Context, asm: Assembly, part: Part, box: Box, joints: list[CustomJoint],
             tol: float) -> list[CustomJoint]:
    """How each joint is made. An own part goes into the finished piece, so it needs fixings that can be made with
    it in place: dowels only where it is pushed home in one direction (lowered onto the parts it rests on, or
    pushed onto the one face it meets), steel angles in the inside corners where it sits between parts. Joints
    left to `auto` get that choice; a part whose dowels would have to go in from two sides is refused."""
    parts = {p.id: p for p in asm.parts}
    min_overlap = float(ctx.cat.custom_parts["contact"]["min_overlap_mm"])
    found: dict[str, Contact] = {}
    for cj in joints:
        q = parts.get(cj.to)
        c = contact(box, _box(q), tol, min_overlap) if q is not None else None
        if c is not None:
            found[cj.to] = c
    auto = [cj for cj in joints if cj.connection == "auto"]
    if auto:
        rests = {cj.to for cj in auto if cj.to in found and found[cj.to].axis == 2 and found[cj.to].sign == 1}
        faces = {(found[cj.to].axis, found[cj.to].sign) for cj in auto if cj.to in found}
        angle = ctx.cat.connections["CN-09"].params.get("angle_size_mm", [32, 32, 40])
        chosen: dict[str, str] = {}
        for cj in auto:
            c = found.get(cj.to)
            if c is None:
                chosen[cj.to] = "CN-02"  # does not touch: _joints says how far apart they are
            elif rests:
                if cj.to in rests:
                    chosen[cj.to] = "CN-02"  # lowered onto dowels in what carries it; the rest it only butts against
            elif len(faces) == 1:
                chosen[cj.to] = "CN-02"
            elif _corner(c, box, _box(parts[cj.to]), angle) is not None:
                chosen[cj.to] = "CN-09"
        if not chosen:  # held between parts with no hidden corner for an angle: _joints says where
            chosen = {cj.to: "CN-09" for cj in auto}
        joints = [cj if cj.connection != "auto" else cj.model_copy(update={"connection": chosen[cj.to]})
                  for cj in joints if cj.connection != "auto" or cj.to in chosen]
    dowelled = [(cj.to, found[cj.to]) for cj in joints if cj.connection == "CN-02" and cj.to in found]
    if len({(c.axis, c.sign) for _, c in dowelled}) > 1:
        listed = [f"{parts[t].name.lower()} ({t})" for t, _ in dowelled]
        names = ", ".join(listed[:-1]) + " and " + listed[-1]
        raise PlaceError(f"it goes into the finished piece, so its dowels can only be pushed home from one side; "
                         f"dowels into {names} would go in from different sides. Leave the connection on auto, or "
                         "use steel angles (CN-09) where it sits between parts")
    return joints


def _joints(ctx: Context, asm: Assembly, part: Part, box: Box, cj: CustomJoint, k: int, tol: float) -> list[Joint]:
    cfg = ctx.cat.custom_parts
    partner = next((p for p in asm.parts if p.id == cj.to), None)
    if partner is None:
        raise PlaceError(f"it is fixed to {cj.to}, which this design does not have")
    pbox = _box(partner)
    c = contact(box, pbox, tol, float(cfg["contact"]["min_overlap_mm"]))
    if c is None:
        raise PlaceError(gap_text(box, pbox, f"{partner.name.lower()} ({partner.id})"))
    if not _inside_outline(partner, c.centre) or not _inside_outline(part, c.centre):
        raise PlaceError(f"where it meets {partner.name.lower()} ({partner.id}) the curved edge leaves no wood")
    rule = cfg["connections"][cj.connection]
    conn = ctx.cat.connections[cj.connection]
    along = max(c.others, key=lambda i: c.patch[c.others.index(i)][1] - c.patch[c.others.index(i)][0])
    length = c.patch[c.others.index(along)][1] - c.patch[c.others.index(along)][0]
    n = _count(rule, length)
    params: dict[str, Any] = {"custom": True, "normal": list(c.normal)}
    position = c.centre
    direction = c.normal
    p = conn.params
    if cj.connection == "CN-02":
        dl = float(p.get("dowel_len_mm", 35))
        own_t, other_t = size_along(box, c.axis), size_along(pbox, c.axis)
        cover = max(float(ctx.cat.checks["screws"]["min_cover_mm"]), float(rule.get("min_cover_mm", 0)))
        into_own = min(dl / 2 + 0.5, own_t - cover)
        into_other = dl + 1 - into_own
        if into_other > other_t - cover:
            into_other = other_t - cover
            into_own = dl + 1 - into_other
        if into_own < 10 or into_other < 10 or into_own > own_t - cover:
            raise PlaceError(f"{dl:.0f} mm dowels would show through: {part.name.lower()} is {own_t:.0f} mm and "
                             f"{partner.name.lower()} {other_t:.0f} mm thick here (use steel angles, CN-09)")
        gap = float(rule.get("min_gap_mm", 0))
        pts = _points(c, along, n, float(p.get("edge_margin_mm", 40)) / 2, gap)
        least = min(n, int(rule.get("min", 1)))
        if len(pts) < least:  # a narrow rail end: dowels closer to its edges
            pts = _points(c, along, n, float(rule.get("min_edge_mm", 12)), gap)
        if len(pts) < least:  # a square rail end: two dowels on the diagonal
            pts = _diagonal(c, along, float(rule.get("min_edge_mm", 12)), gap) or pts
        n = len(pts)
        params.update({"points": pts, "depth_mm": {part.id: round(into_own), partner.id: round(into_other)}})
    elif cj.connection in ("CN-09", "CN-11"):
        corner = _corner(c, box, pbox, p.get("angle_size_mm", [32, 32, 40]))
        if corner is None:
            raise PlaceError(f"there is no hidden inside corner for a steel angle where it meets "
                             f"{partner.name.lower()} ({partner.id}); use dowels (CN-02)")
        line, a_dir, b_dir, pos = corner
        pts = _points(c, line, n, 30.0, float(rule.get("min_gap_mm", 0)))
        n = len(pts)
        for q in pts:
            for i in range(3):
                if i != line:
                    q[i] = round(pos[i], 1)
        params.update({"points": pts, "flange_a": a_dir, "flange_b": b_dir})
        position = tuple(sum(q[i] for q in pts) / len(pts) for i in range(3))  # type: ignore[assignment]
        direction = tuple(a_dir)  # type: ignore[assignment]
    elif cj.connection == "CN-20":
        if c.axis == 2:
            raise PlaceError("shelf pins carry a board between two upright panels, not one lying on another part")
        hd = float(p.get("hole_depth_mm", 12))
        if size_along(pbox, c.axis) < hd + 3:
            raise PlaceError(f"{partner.name.lower()} is too thin for {hd:.0f} mm deep shelf-pin holes")
        depth_axis = 1 if c.axis == 0 else 0
        inset = float(p.get("from_front_mm", 40))
        pts = _points(c, depth_axis, n, inset)
        r = float(p.get("hole_d_mm", 5)) / 2
        for q in pts:
            q[2] = round(box[2][0] - r, 1)
        params.update({"points": pts})
        direction = c.normal  # out of the panel, into the shelf's space
    return [Joint(
        id=f"x-{part.id[2:]}-{k + 1}", kind="custom", connection=cj.connection, parts=[part.id, partner.id],
        position=tuple(round(v, 1) for v in position),  # type: ignore[arg-type]
        hardware=_hardware(ctx, cj.connection, n), direction=direction,  # type: ignore[arg-type]
        explode=part.explode, params=params,
    )]


def size_along(box: Box, k: int) -> float:
    return box[k][1] - box[k][0]


def _corner(c: Contact, own: Box, other: Box, angle: list[float]):
    """An inside corner for a steel angle where the parts meet, hidden from above.

    Two kinds of corner: the partner's contact face beside one of the own part's side faces, or the own part's
    contact face beside one of the partner's side faces. No flange may lie on a face that looks up (a play
    surface). Returns (axis the corner line runs along, flange a direction, flange b direction, a point on the
    line), preferring a corner underneath, then at the back.
    """
    a, b = float(angle[0]), float(angle[1])
    best = None
    n = c.axis
    for m_axis in c.others:
        line = next(i for i in c.others if i != m_axis)
        for ms in (-1, 1):
            m = [0, 0, 0]
            m[m_axis] = ms
            nv = [0, 0, 0]
            nv[n] = c.sign
            for family in ("partner_face", "own_face"):
                if family == "partner_face":
                    # flange on the partner's face (normal n) runs out along m past the own part's side
                    if nv[2] == 1 or m[2] == 1:
                        continue
                    side = own[m_axis][1] if ms > 0 else own[m_axis][0]
                    room = (other[m_axis][1] - side) if ms > 0 else (side - other[m_axis][0])
                    if room < a or size_along(own, n) < b:
                        continue
                    flange_a, flange_b = m, nv  # a: on the partner's face; b: up the own part's side
                else:
                    # flange on the own part's contact face (normal -n) runs out past the partner's side
                    if -nv[2] == 1 or m[2] == 1:
                        continue
                    side = other[m_axis][1] if ms > 0 else other[m_axis][0]
                    room = (own[m_axis][1] - side) if ms > 0 else (side - own[m_axis][0])
                    if room < a or size_along(other, n) < b:
                        continue
                    flange_a, flange_b = m, [-x for x in nv]
                pos = [0.0, 0.0, 0.0]
                pos[n] = c.at
                pos[m_axis] = side
                rank = (0 if m[2] == -1 else 1 if m[1] == 1 else 2 if m[0] else 3, family != "partner_face")
                if best is None or rank < best[0]:
                    best = (rank, (line, [float(x) for x in flange_a], [float(x) for x in flange_b], pos))
    return best[1] if best else None


# ---- turned parts and copies -----------------------------------------------------------------------------


def turn_xy(x: float, y: float, cx: float, cy: float, deg: float) -> tuple[float, float]:
    """(x, y) turned by `deg` (counter-clockwise seen from above) about (cx, cy)."""
    a = math.radians(deg)
    c, sn = math.cos(a), math.sin(a)
    dx, dy = x - cx, y - cy
    return cx + c * dx - sn * dy, cy + sn * dx + c * dy


def turn_vec(v: Any, deg: float) -> tuple[float, float, float]:
    x, y = turn_xy(float(v[0]), float(v[1]), 0.0, 0.0, deg)
    return round(x, 6), round(y, 6), float(v[2])


def turned(asm: Assembly, cx: float, cy: float, deg: float) -> Assembly:
    """The parts and movers of `asm` turned by `deg` about the vertical line through (cx, cy).

    An own part set at an angle is placed in its own frame: everything around it is turned the other way, so
    the part lies square to the axes and the usual box logic finds what it touches, runs into and is fixed to.
    A part square to the turned part (a multiple of 90 degrees between them) stays an exact box; one at another
    angle counts by the box that holds it, which errs on the safe side (a near miss is reported as a collision).
    """
    parts = []
    for p in asm.parts:
        x, y = turn_xy(p.center[0], p.center[1], cx, cy, deg)
        parts.append(replace(p, center=(x, y, p.center[2]), yaw_deg=p.yaw_deg + deg))
    movers = []
    for m in asm.movers:
        ox, oy = turn_xy(m.origin[0], m.origin[1], cx, cy, deg)
        movers.append(replace(m, axis=turn_vec(m.axis, deg), origin=(ox, oy, m.origin[2])))
    return replace(asm, parts=parts, movers=movers, joints=list(asm.joints), analysis=dict(asm.analysis))


def _turn_back(got: Placed, cx: float, cy: float, deg: float) -> Placed:
    """A part placed in its own frame (see turned), turned back into the piece's frame."""
    p = got.part
    x, y = turn_xy(p.center[0], p.center[1], cx, cy, deg)
    part = replace(p, center=(x, y, p.center[2]), yaw_deg=deg, explode=turn_vec(p.explode, deg))

    def joint(j: Joint) -> Joint:
        jx, jy = turn_xy(j.position[0], j.position[1], cx, cy, deg)
        params = dict(j.params)
        for key in ("normal", "flange_a", "flange_b"):
            if key in params and params[key] is not None:
                params[key] = list(turn_vec(params[key], deg))
        if "points" in params:
            params["points"] = [[round(v, 1) for v in (*turn_xy(q[0], q[1], cx, cy, deg), q[2])]
                                for q in params["points"]]
        return replace(j, position=(round(jx, 1), round(jy, 1), j.position[2]),
                       direction=turn_vec(j.direction, deg), explode=turn_vec(j.explode, deg), params=params)

    return Placed(part, [joint(j) for j in got.joints], got.notes, [joint(j) for j in got.floor])


def fixed_span(lo: float, hi: float) -> AxisSpan:
    return AxisSpan(min=Anchor(offset=round(lo, 1)), max=Anchor(offset=round(hi, 1)))


def place_instance(ctx: Context, asm: Assembly, cp: CustomPart, k: int, index: int, frame: Box) -> Placed:
    """Place copy `k` of an own part (0: the part itself): moved along a row or turned round a ring, and
    turned by the part's own yaw_deg. Copies find what they are fixed to by what they touch."""
    rep = cp.repeat
    turn = cp.yaw_deg
    if k == 0 and not turn:
        return place(ctx, asm, cp, index, frame)
    boxes = {p.id: _box(p) for p in asm.parts}
    base = [resolve_span(sp, i, boxes, frame)[0] for i, sp in enumerate((cp.x, cp.y, cp.z))]
    cx, cy = (base[0][0] + base[0][1]) / 2, (base[1][0] + base[1][1]) / 2
    dz = 0.0
    if rep is not None and k:
        if rep.kind == "ring":
            step = 360.0 / rep.count * k
            cx, cy = turn_xy(cx, cy, rep.center_mm[0], rep.center_mm[1], step)
            turn += step
        else:
            cx, cy, dz = cx + rep.step_mm[0] * k, cy + rep.step_mm[1] * k, rep.step_mm[2] * k
    hx, hy = (base[0][1] - base[0][0]) / 2, (base[1][1] - base[1][0]) / 2
    box = [[cx - hx, cx + hx], [cy - hy, cy + hy], [base[2][0] + dz, base[2][1] + dz]]
    local = turned(asm, cx, cy, -turn) if turn else asm
    pid = cp.id if k == 0 else f"{cp.id}-{k + 1}"
    joints = cp.joints
    if k:
        # a copy is fixed to whatever it touches in its own place (not the parts the first one touches)
        cfg = ctx.cat.custom_parts["contact"]
        tol, least = float(cfg["tolerance_mm"]), float(cfg["min_overlap_mm"])
        conn = cp.joints[0].connection if cp.joints and len({j.connection for j in cp.joints}) == 1 else "auto"
        mine = {f"x-{cp.id}", *(f"x-{cp.id}-{n + 1}" for n in range(1, rep.count if rep else 1))}
        joints = [CustomJoint(to=p.id, connection=conn) for p in local.parts
                  if p.id not in mine and contact(box, _box(p), tol, least) is not None]
    cp_here = cp.model_copy(update={
        "id": pid, "name": cp.name if k == 0 else f"{cp.name} {k + 1}", "joints": joints,
        "x": fixed_span(*box[0]), "y": fixed_span(*box[1]), "z": fixed_span(*box[2]), "yaw_deg": 0.0, "repeat": None,
    })
    if not turn:
        return place(ctx, asm, cp_here, index, frame)
    got = place(ctx, local, cp_here, index, frame_box(local))
    return _turn_back(got, cx, cy, turn)


# ---- the whole pass ------------------------------------------------------------------------------------


def apply(ctx: Context, asm: Assembly) -> None:
    """Place the spec's own parts and openings on a generated assembly; leave out (and name) what does not fit."""
    spec = ctx.spec
    asm.analysis.setdefault("custom_dropped", [])
    if not spec.custom and not spec.cutouts:
        return
    frame = frame_box(asm)
    placed_info: list[dict[str, Any]] = []
    index = 0
    for cp in spec.custom:
        for k in range(cp.repeat.count if cp.repeat else 1):
            index += 1
            pid = cp.id if k == 0 else f"{cp.id}-{k + 1}"
            name = cp.name if k == 0 else f"{cp.name} {k + 1}"
            try:
                got = place_instance(ctx, asm, cp, k, index, frame)
            except (PlaceError, MaterialError) as e:
                asm.analysis["custom_dropped"].append({"id": pid, "kind": "part", "name": name, "reason": str(e)})
                continue
            asm.parts.append(got.part)
            asm.joints.extend(got.joints)
            asm.joints.extend(got.floor)
            for mv in asm.movers:  # a part fixed to a drawer or a door moves with it
                if any(j.parts[1] in mv.parts for j in got.joints):
                    mv.parts.append(got.part.id)
                    mv.joints.extend(j.id for j in got.joints)
            placed_info.append({"id": pid, "part": got.part.id, "notes": got.notes, "carries": cp.carries,
                                **({"copy_of": cp.id} if k else {})})
    asm.analysis["custom_parts"] = placed_info
    _loads(ctx, asm)
    for cs in spec.cutouts:
        try:
            _cut(ctx, asm, cs)
        except PlaceError as e:
            asm.analysis["custom_dropped"].append({"id": cs.id, "kind": "opening", "name": cs.label or cs.id,
                                                   "reason": str(e)})


def _loads(ctx: Context, asm: Assembly) -> None:
    """Load-carrying own parts for the checks, and how far out a load can now act (tip checks)."""
    loads = []
    ext = [-asm.length_mm / 2, asm.length_mm / 2, -asm.width_mm / 2, asm.width_mm / 2]
    grown = False
    for info in asm.analysis.get("custom_parts", []):
        if info["carries"] == "nothing":
            continue
        p = asm.part(info["part"])
        loads.append({"part": p.id, "carries": info["carries"], "supports": _supports(asm, p)})
        if info["carries"] in ("lean", "sitting"):
            (x0, x1), (y0, y1), _ = p.bounds()
            new = [min(ext[0], x0), max(ext[1], x1), min(ext[2], y0), max(ext[3], y1)]
            grown = grown or new != ext
            ext = new
    asm.analysis["custom_loads"] = loads
    if grown:
        asm.analysis["load_extents"] = ext


def _supports(asm: Assembly, p: Part) -> list[dict[str, Any]]:
    """Where a part is held: the centre and patch of each joint that fixes it to something else. For a turned
    part the points are given in its own unturned frame around its centre, as the beam checks read them."""
    out = []
    for j in asm.joints:
        if j.kind != "custom" or j.parts[0] != p.id:
            continue
        at = list(j.position)
        if p.yaw_deg:
            lx, ly = p.to_local(at[0], at[1])
            at = [p.center[0] + lx, p.center[1] + ly, at[2]]
        out.append({"at": at, "normal": j.params.get("normal"), "to": j.parts[1]})
    return out


def _cut(ctx: Context, asm: Assembly, cs: CutoutSpec) -> None:
    cfg = ctx.cat.custom_parts["cutouts"]
    p = next((x for x in asm.parts if x.id == cs.part), None)
    if p is None:
        raise PlaceError(f"there is no part {cs.part} to cut it into")
    if ctx.cat.stock_parts[p.stock].category not in ("Board", "Sheet"):
        raise PlaceError(f"openings go through boards; {p.name.lower()} is timber")
    if any(p.id in m.parts for m in asm.movers):
        raise PlaceError(f"{p.name.lower()} moves (a drawer, door or flap); openings go into fixed boards")
    w = cs.width_mm if (cs.shape == "rect" and cs.width_mm) else cs.length_mm
    lo = float(cfg["min_size_mm"])
    if min(cs.length_mm, w) < lo:
        raise PlaceError(f"openings start at {lo:.0f} mm; drill a hole for anything smaller")
    r = max(float(cs.corner_radius_mm or 0), float(cfg["corner_radius_mm"])) if cs.shape == "rect" else cs.length_mm / 2
    cut = Cutout(id=cs.id, shape=cs.shape, u=cs.u, v=cs.v, length_mm=cs.length_mm, width_mm=w,
                 corner_radius_mm=min(r, cs.length_mm / 2, w / 2), label=cs.label)
    margin = float(cfg["min_edge_mm"])
    outline = p.outline or Outline()
    for pu, pv in _rim(cut):
        if edge_distance(outline, pu, pv, p.length_mm, p.width_mm) < margin - 1e-6:
            raise PlaceError(f"it comes closer than {margin:.0f} mm to the edge of {p.name.lower()} "
                             f"({p.length_mm:.0f} x {p.width_mm:.0f} mm, opening centred {cs.u:.0f}/{cs.v:.0f} mm "
                             "from its centre)")
    for other in outline.cutouts:
        du = abs(cut.u - other.u) - (cut.length_mm + other.length_mm) / 2
        dv = abs(cut.v - other.v) - (cut.width_mm + other.width_mm) / 2
        if max(du, dv) < margin:
            raise PlaceError(f"it comes closer than {margin:.0f} mm to the opening {other.label or other.id}")
    la, wa, ta = (AXES.index(a) for a in p.axes)
    pb = _box(p)
    # The opening is its inner rectangle grown by the corner radius (a round one: a point grown by its radius),
    # so "does it reach X" is "is X closer to the inner rectangle than the radius".
    rad = cut.radius
    inner = ((p.center[la] + cut.u - (cut.length_mm / 2 - rad), p.center[la] + cut.u + (cut.length_mm / 2 - rad)),
             (p.center[wa] + cut.v - (cut.width_mm / 2 - rad), p.center[wa] + cut.v + (cut.width_mm / 2 - rad)))

    def reach(lo_l: float, hi_l: float, lo_w: float, hi_w: float) -> float:
        dl = max(0.0, lo_l - inner[0][1], inner[0][0] - hi_l)
        dw = max(0.0, lo_w - inner[1][1], inner[1][0] - hi_w)
        return math.hypot(dl, dw)

    tol = float(ctx.cat.custom_parts["contact"]["tolerance_mm"])
    for q in asm.parts:
        if q.id == p.id:
            continue
        qb = _box(q)
        touching = abs(qb[ta][1] - pb[ta][0]) <= tol or abs(qb[ta][0] - pb[ta][1]) <= tol
        if touching and reach(qb[la][0], qb[la][1], qb[wa][0], qb[wa][1]) < rad - 1e-6:
            raise PlaceError(f"it would cut into {q.name.lower()} ({q.id}), which is fixed against "
                             f"{p.name.lower()} there")
    for j in asm.joints:
        at_l, at_w = j.position[la], j.position[wa]
        if p.id in j.parts and reach(at_l, at_l, at_w, at_w) < rad + 15:
            raise PlaceError(f"a fitting ({ctx.cat.connections[j.connection].connection.lower()}) sits there")
    if p.outline is None:
        p.outline = Outline(cutouts=[cut])
    else:
        p.outline.cutouts.append(cut)


def _rim(c: Cutout) -> list[tuple[float, float]]:
    """Points on an opening's edge to test against the board's outline."""
    if c.shape == "round":
        r = c.length_mm / 2
        return [(c.u + r * math.cos(t), c.v + r * math.sin(t)) for t in (k * math.pi / 8 for k in range(16))]
    r = c.radius
    hu, hv = c.length_mm / 2 - r, c.width_mm / 2 - r
    pts = []
    for su in (-1, 1):
        for sv in (-1, 1):
            pts += [(c.u + su * (hu + r * math.cos(t)), c.v + sv * (hv + r * math.sin(t)))
                    for t in (0.0, math.pi / 4, math.pi / 2)]
    return pts


# ---- from a plain box to anchors (for the design assistant) ---------------------------------------------


def from_box(asm: Assembly, data: dict[str, Any], tol: float = 1.0, min_overlap: float = 15.0) -> CustomPart:
    """Turn a part given as a plain box into anchors that follow the parts it touches.

    data: id, name, material, box_mm {x: [min, max], y: [...], z: [...]}, optional grain, like, species, shape,
    corner_radius_mm, carries and joints [{to, connection}]. Without joints, every part the box touches over a
    face is joined with `connection` (default auto: chosen when the piece is built, see _fixings). A side that
    lies on a face of a touching part follows that face; a side that touches nothing keeps its distance from the
    nearest face of a part it is joined to.
    """
    raw = data["box_mm"]
    box: Box = [[float(min(raw[a])), float(max(raw[a]))] for a in AXES]
    own_id = f"x-{data['id']}"
    parts = [p for p in asm.parts if p.id != own_id]
    joints = [dict(j) for j in data.get("joints") or []]
    if not joints:
        default = data.get("connection") or "auto"
        for p in parts:
            if contact(box, _box(p), tol, min_overlap) is not None:
                joints.append({"to": p.id, "connection": default})
    partners = {j["to"] for j in joints}
    frame = frame_box(asm)
    size = _size(box)
    material = data.get("material", "board")
    order = sorted(range(3), key=lambda k: size[k])
    # the sizes stock decides: a board's thickness, a timber's section
    fixed = {order[0]} if material == "board" else {order[0], order[1]}
    if data.get("grain") and material == "timber":
        g = AXES.index(data["grain"])
        fixed = {k for k in range(3) if k != g}

    def candidates(k: int, value: float) -> list[tuple[tuple, Anchor]]:
        out = []
        for p in parts:
            pb = _box(p)
            for face in ("min", "max"):
                coord = pb[k][0] if face == "min" else pb[k][1]
                if abs(coord - value) <= tol:
                    near = min(_overlap(box[i], pb[i]) for i in range(3) if i != k) >= 0
                    rank = (p.id not in partners, not near, p.custom, KIND_ORDER.get(p.kind, 7))
                    out.append((rank, Anchor(ref=p.id, face=face, offset=round(value - coord, 1), at=value)))
        out.sort(key=lambda x: x[0])
        return out

    spans: dict[str, AxisSpan] = {}
    for k, a in enumerate(AXES):
        lo, hi = box[k]
        c_lo, c_hi = candidates(k, lo), candidates(k, hi)
        if k not in fixed and c_lo and c_hi:
            spans[a] = AxisSpan(min=c_lo[0][1], max=c_hi[0][1])
            continue
        if c_lo or c_hi:
            # keep the side on a partner's face; else the lower side (a part resting on another)
            pick = None
            if c_lo and (not c_hi or c_lo[0][0] <= c_hi[0][0]):
                pick = ("min", c_lo[0][1])
            else:
                pick = ("max", c_hi[0][1])
            spans[a] = AxisSpan(**{pick[0]: pick[1], "size": round(hi - lo, 1)})
            continue
        spans[a] = AxisSpan(**_nearest(k, lo, hi, [p for p in parts if p.id in partners] or parts, frame))
    return CustomPart(
        id=data["id"], name=data["name"], material=material, like=data.get("like"), species=data.get("species"),
        grain=data.get("grain"), x=spans["x"], y=spans["y"], z=spans["z"], shape=data.get("shape") or "rectangle",
        corner_radius_mm=data.get("corner_radius_mm"), carries=data.get("carries") or "nothing",
        joints=[CustomJoint(to=j["to"], connection=j["connection"]) for j in joints],
    )


def _nearest(k: int, lo: float, hi: float, refs: list[Part], frame: Box) -> dict[str, Any]:
    """A free side: keep the distance to the nearest face (or middle) of a part it is joined to."""
    best = None
    mid = (lo + hi) / 2
    for p in refs:
        pb = _box(p)
        sides = [("min", lo, "min", pb[k][0]), ("max", hi, "max", pb[k][1])]
        if k != 2:  # a height keeps to the floor or a face, not to the middle of a leg
            sides.append(("mid", mid, "center", (pb[k][0] + pb[k][1]) / 2))
        for side, value, face, coord in sides:
            d = abs(value - coord)
            rank = (round(d, 1), side != "mid")
            if best is None or rank < best[0]:
                best = (rank, side, Anchor(ref=p.id, face=face, offset=round(value - coord, 1), at=value))
    if best is None:
        return {"mid": Anchor(ref="*", face="center", offset=round(mid - (frame[k][0] + frame[k][1]) / 2, 1)),
                "size": round(hi - lo, 1)}
    return {best[1]: best[2], "size": round(hi - lo, 1)}
