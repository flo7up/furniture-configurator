"""M2 checks engine: safety, stability and ergonomics checks on an Assembly.

Every threshold and load comes from catalog/checks.yaml, the species table (materials.yaml) and the
size marks' body data (ergonomics.yaml). Results say "checked against project rules"; the models are
simple hand calculations, documented next to each check, not a substitute for testing to a standard.

Status: pass | warn | fail | info. Any fail means the design produces no build outputs.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

from . import wallmount
from .assembly import Assembly, Part
from .catalog import Catalog
from .generators import Context
from .materials import board_thicknesses
from .spec import fitting_name, free_height, thickness_base


@dataclass
class CheckResult:
    rule: str
    title: str
    status: str  # pass | warn | fail | info
    summary: str
    measured: str = ""
    limit: str = ""
    basis: str = ""  # secondary | project
    source: str = ""
    fix: str = ""
    focus: list[str] = field(default_factory=list)  # part ids the 3D view highlights


def ok(results: list[CheckResult]) -> bool:
    return all(r.status != "fail" for r in results)


# ---- shared physics --------------------------------------------------------------------------------


def _g(cat: Catalog) -> float:
    return float(cat.checks.get("gravity_m_s2", 9.81))


def _e(cat: Catalog, p: Part) -> float:
    return float(cat.species(p.material.species).e_mpa)


def _fm(cat: Catalog, p: Part) -> float:
    return float(cat.species(p.material.species).fm_k_mpa)


def weight_n(asm: Assembly, cat: Catalog) -> float:
    return sum(p.volume_m3 * cat.species(p.material.species).density_kg_m3 for p in asm.parts) * _g(cat)


def centre_of_mass(asm: Assembly, cat: Catalog) -> tuple[float, float, float]:
    m = [(p.volume_m3 * cat.species(p.material.species).density_kg_m3, p.center) for p in asm.parts]
    total = sum(w for w, _ in m)
    return tuple(sum(w * c[i] for w, c in m) / total for i in range(3))  # type: ignore[return-value]


def support(asm: Assembly, cat: Catalog) -> tuple[float, float, float, float]:
    """Floor contact rectangle (x_min, x_max, y_min, y_max): the outer edges of the glides."""
    floor = [j for j in asm.joints if j.kind == "floor"]
    r = _glide_r(asm, cat)
    xs = [j.position[0] for j in floor]
    ys = [j.position[1] for j in floor]
    return min(xs) - r, max(xs) + r, min(ys) - r, max(ys) + r


def _glide_r(asm: Assembly, cat: Catalog) -> float:
    floor = [j for j in asm.joints if j.kind == "floor"]
    return max((cat.connections[j.connection].params.get("glide_diameter_mm", 0) for j in floor), default=0) / 2


def hull(points: list[tuple[float, float]]) -> list[tuple[float, float]]:
    """Convex hull, counter-clockwise seen from above (Andrew's monotone chain); points on a side are dropped."""
    pts = sorted({(round(x, 6), round(y, 6)) for x, y in points})
    if len(pts) <= 2:
        return pts

    def cross(o, a, b) -> float:
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    lower: list[tuple[float, float]] = []
    for q in pts:
        while len(lower) >= 2 and cross(lower[-2], lower[-1], q) <= 1e-9:
            lower.pop()
        lower.append(q)
    upper: list[tuple[float, float]] = []
    for q in reversed(pts):
        while len(upper) >= 2 and cross(upper[-2], upper[-1], q) <= 1e-9:
            upper.pop()
        upper.append(q)
    return lower[:-1] + upper[:-1]


def edge_name(nx: float, ny: float) -> str:
    """Words for the side a support edge faces (front is -y)."""
    c = math.cos(math.radians(22.5))
    if nx <= -c:
        return "left end"
    if nx >= c:
        return "right end"
    if ny <= -c:
        return "front edge"
    if ny >= c:
        return "back edge"
    return f"{'front' if ny < 0 else 'back'} {'left' if nx < 0 else 'right'} side"


def support_edges(asm: Assembly, cat: Catalog) -> list[tuple[str, float, float, float]]:
    """The sides of the floor contact: every glide, generated or under an own part, spanned by its convex hull.

    Each side is (name, outward normal x, y, offset): a point p lies over the feet where n . p <= offset.
    With three legs or legs in a ring the sides run at an angle, so the tip checks look in every direction
    the feet leave open, not only along the length and the depth.
    """
    pts = [(j.position[0], j.position[1]) for j in asm.joints if j.kind == "floor"]
    r = _glide_r(asm, cat)
    h = hull(pts)
    if len(h) < 3:  # all feet in a line (or one foot): a strip as wide as a glide
        if not h:
            return []
        (ax, ay), (bx, by) = h[0], h[-1]
        d = math.hypot(bx - ax, by - ay)
        ux, uy = ((bx - ax) / d, (by - ay) / d) if d > 1e-9 else (1.0, 0.0)
        out = []
        for nx, ny in ((ux, uy), (-ux, -uy), (-uy, ux), (uy, -ux)):
            off = max(nx * x + ny * y for x, y in h) + r
            out.append((edge_name(nx, ny), nx, ny, off))
        return out
    out = []
    for i, (ax, ay) in enumerate(h):
        bx, by = h[(i + 1) % len(h)]
        d = math.hypot(bx - ax, by - ay)
        nx, ny = (by - ay) / d, -(bx - ax) / d  # outward for a counter-clockwise hull
        out.append((edge_name(nx, ny), nx, ny, nx * ax + ny * ay + r))
    return out


def load_reach(asm: Assembly, nx: float, ny: float) -> float:
    """How far out along (nx, ny) a load on the piece can act: the top's own outline (round, oval, rounded
    or square), or an own part to lean or sit on that reaches further."""
    a, b = asm.length_mm / 2, asm.width_mm / 2
    top = next((p for p in asm.parts if p.id == "top"), None)
    o = top.outline if top is not None else None
    shape = o.shape if o is not None else "rectangle"
    if shape in ("round", "oval"):
        far = math.hypot(a * nx, b * ny)
    else:
        rad = o.radius(asm.length_mm, asm.width_mm) if o is not None else 0.0
        far = (a - rad) * abs(nx) + (b - rad) * abs(ny) + rad
    for info in asm.analysis.get("custom_loads", []):
        if info.get("carries") in ("lean", "sitting"):
            (x0, x1), (y0, y1), _ = asm.part(info["part"]).bounds()
            far = max(far, max(nx * x + ny * y for x in (x0, x1) for y in (y0, y1)))
    return far


def tip_ratio(asm: Assembly, cat: Catalog, vertical_n: float, inset_mm: float, horizontal_n: float):
    """Worst side of the feet for a vertical load `inset_mm` in from the top's edge plus a sideways push at
    top height.

    For each side of the floor contact (support_edges): restoring = weight x distance of the centre of mass
    inside it (+ the load itself when it acts inside); tipping = load x distance outside it + push x top
    height. The load stands where the top (or an own part to lean on) reaches furthest out past that side.
    Returns (ratio, side name, overhang of the load past the side).
    """
    G = weight_n(asm, cat)
    cog = centre_of_mass(asm, cat)
    worst: tuple[float, str, float] | None = None
    for name, nx, ny, edge in support_edges(asm, cat):
        load = load_reach(asm, nx, ny) - inset_mm
        out = load - edge  # > 0: the load acts outside the support
        d_cg = edge - (nx * cog[0] + ny * cog[1])
        restoring = G * d_cg + (vertical_n * -out if out < 0 else 0.0)
        tipping = (vertical_n * out if out > 0 else 0.0) + horizontal_n * asm.height_mm
        ratio = restoring / tipping if tipping > 0 else math.inf
        # worst side: lowest ratio; with no tipping anywhere, the side the load comes closest to
        if worst is None or ratio < worst[0] or (math.isinf(ratio) and math.isinf(worst[0]) and out > worst[2]):
            worst = (ratio, name, out)
    if worst is None:
        return 0.0, "floor", 0.0
    return worst


def moved_center(p: Part, mover, fraction: float = 1.0) -> tuple[float, float, float]:
    """Where a part's centre is when its mover is open by `fraction` (slides only move; hinges turn)."""
    if mover is None:
        return p.center
    if mover.kind == "slide":
        d = mover.travel_mm * fraction
        return tuple(c + a * d for c, a in zip(p.center, mover.axis))  # type: ignore[return-value]
    angle = math.radians(mover.angle_deg * fraction)
    o, k = mover.origin, mover.axis
    v = [c - oc for c, oc in zip(p.center, o)]
    # Rodrigues' rotation of v about the unit axis k
    kxv = (k[1] * v[2] - k[2] * v[1], k[2] * v[0] - k[0] * v[2], k[0] * v[1] - k[1] * v[0])
    kdv = sum(a * b for a, b in zip(k, v))
    cos, sin = math.cos(angle), math.sin(angle)
    r = [v[i] * cos + kxv[i] * sin + k[i] * kdv * (1 - cos) for i in range(3)]
    return tuple(r[i] + o[i] for i in range(3))  # type: ignore[return-value]


def open_tip_ratio(asm: Assembly, cat: Catalog, load_n: float, load_at: tuple[float, float],
                   extra: list[tuple[float, tuple[float, float, float]]], travel: dict[str, float] | None = None):
    """Tip ratio about the worst support edge with every mover open (slides by `travel`, if given).

    extra: (kg, position) masses such as drawer contents. The load presses straight down at `load_at`.
    Returns (ratio, edge name, load overhang past that edge).
    """
    by_part = {pid: m for m in asm.movers for pid in m.parts}
    masses = []
    for p in asm.parts:
        m = by_part.get(p.id)
        frac = 1.0
        if m is not None and m.kind == "slide" and travel is not None and m.travel_mm:
            frac = travel.get(m.id, m.travel_mm) / m.travel_mm
        masses.append((p.volume_m3 * cat.species(p.material.species).density_kg_m3, moved_center(p, m, frac)))
    masses += extra
    g = _g(cat)
    total = sum(w for w, _ in masses)
    cog = [sum(w * c[i] for w, c in masses) / total for i in range(2)]
    G = total * g
    worst: tuple[float, str, float] | None = None
    for name, nx, ny, edge in support_edges(asm, cat):
        out = nx * load_at[0] + ny * load_at[1] - edge
        d_cg = edge - (nx * cog[0] + ny * cog[1])
        restoring = G * d_cg + (load_n * -out if out < 0 else 0.0)
        tipping = load_n * out if out > 0 else 0.0
        ratio = restoring / tipping if tipping > 0 else math.inf
        if worst is None or ratio < worst[0]:
            worst = (ratio, name, out)
    if worst is None:
        return 0.0, "floor", 0.0
    return worst


def _post_k(cat: Catalog, joints: list[dict]) -> float:
    """Rotational stiffness (N mm / rad) of the joints holding one post square."""
    sway = cat.checks["sway"]
    table = sway["joint_stiffness_knm_per_rad"]
    ref = sway.get("bolt_reference_spacing_mm", 0)
    k = 0.0
    for j in joints:
        kj = table.get(j["connection"], 0.0) * 1e6 * j.get("count", 1)
        if "bolt_spacing_mm" in j and ref:
            kj *= (j["bolt_spacing_mm"] / ref) ** 2
        k += kj
    return k


def sway_mm(asm: Assembly, cat: Catalog) -> float | None:
    """Sideways movement of the top under the project push.

    Posts (legs, end panels): each is a cantilever pinned on the floor and held at the top by joints with
    rotational stiffness k: flexibility Lf^3/(3EI) + Lf^2/k; the posts share the push.
    Frames (shelves): a closed frame of glued corners racks: dx = F H^2 / sum(k).
    """
    F = cat.checks["sway"]["push_n"]
    a = asm.analysis
    if "sway_posts" in a:
        stiffness = 0.0
        for post in a["sway_posts"]:
            p = asm.part(post["part"])
            lf = post["free_length_mm"]
            i = post["across_mm"] * post["bend_mm"] ** 3 / 12
            k = _post_k(cat, post["joints"])
            flex = lf**3 / (3 * _e(cat, p) * i) + (lf**2 / k if k else math.inf)
            stiffness += 1 / flex
        return F / stiffness if stiffness else None
    if "frame" in a:
        k = _post_k(cat, a["frame"]["corners"])
        return F * a["frame"]["height_mm"] ** 2 / k if k else None
    return None


# ---- the checks ------------------------------------------------------------------------------------


def _meta(cat: Catalog, key: str) -> dict:
    c = cat.checks[key]
    return {"basis": c.get("basis", ""), "source": c.get("source", "")}


def _body(ctx: Context):
    mark = ctx.spec.size_mark
    return ctx.cat.size_marks.get(mark) if mark is not None else None


def _ages(ctx: Context, mark: int | None = None) -> str:
    """The age group of a size, as the person knows it ("4-5 years"): the catalog numbers its sizes, people do not."""
    mark = ctx.spec.size_mark if mark is None else mark
    sm = ctx.cat.size_marks.get(mark) if mark is not None else None
    over = ctx.template.height_overrides.get(mark) if mark is not None else None
    if over and over.label:
        return over.label.lower() + "s"
    return sm.age_indication[:1].lower() + sm.age_indication[1:] if sm else "this size"


def knee_need(ctx: Context) -> float | None:
    """Knee room a table or desk needs (FR-01): the size mark's seat height, knee rise and the clearance."""
    body = _body(ctx)
    if ctx.template.height_from != "table" or body is None or body.knee_rise_mm is None or not ctx.seat_height_mm:
        return None  # not a table, or one too low to sit at on a chair (a coffee or side table)
    return ctx.seat_height_mm + body.knee_rise_mm + ctx.cat.checks["knee_room"]["margin_mm"]


def _times(ratio: float) -> str:
    """How far a piece is from tipping, in words: what holds it down against what would tip it."""
    return f"{ratio:.{1 if ratio >= 2 else 2}f} times the tipping force"


def _noun(ctx: Context) -> str:
    return ctx.cat.products[ctx.option.product].noun if ctx.option.product in ctx.cat.products else "table"


def check_lean(asm: Assembly, ctx: Context) -> CheckResult | None:
    cat, c = ctx.cat, ctx.cat.checks["lean"]
    body = _body(ctx)
    if ctx.template.height_from != "table" or body is None or body.body_mass_kg is None:
        return None
    v = c["body_share"] * body.body_mass_kg * _g(cat)
    who = f"A {body.body_mass_kg:g} kg user ({_ages(ctx)}, 95th percentile) leans {v:.0f} N"
    if "height_mm" in ctx.template.limits and not ctx.seat_height_mm and "low_table_n" in c:
        # a side or coffee table: nobody sits at it and leans their weight on the edge; a hand presses down
        v = float(c["low_table_n"])
        who = f"A hand presses {v:.0f} N down"
    h = c["horizontal_share"] * v
    ratio, edge, _ = tip_ratio(asm, cat, v, c["edge_inset_mm"], h)
    passed = ratio >= c["min_ratio"]
    curved = (ctx.spec.top_shape or "rectangle") in ("round", "oval")
    return CheckResult(
        rule=c["rule"], title="Tip-over when leaning", status="pass" if passed else "fail",
        summary=(
            f"{who} on the {edge}, {c['edge_inset_mm']} mm in, with a {h:.0f} N sideways push: "
            + ("the " + _noun(ctx) + " stays down." if passed else "the " + _noun(ctx) + " could tip.")
        ),
        measured=_times(ratio), limit=f"at least {c['min_ratio']} times",
        fix="" if passed else (
            "Spread the legs further: more legs in a ring (5 or 6 under a round top), legs further out (a smaller "
            "leg inset), or a larger or heavier top." if asm.analysis.get("legs") else None) or {
            "ST-02": "Choose a heavier top (the Select or Premium tier), a larger top, or the Frame design.",
            "ST-03": "Set the end panels further out (smaller inset) or choose a larger top.",
        }.get(asm.structure,
              "Under a round or oval top the legs stand well inside the edge: choose a heavier wood (another cost "
              "level), a larger top, or rounded corners instead, which keep the legs at the corners."
              if curved else "Set the legs further out (smaller leg inset) or choose a larger top."),
        focus=[p.id for p in asm.parts if p.kind in ("leg", "panel")] if not passed else [],
        **_meta(cat, "lean"),
    )


def check_sit_on(asm: Assembly, ctx: Context) -> list[CheckResult]:
    cat, c = ctx.cat, ctx.cat.checks["sit_on"]
    if not ctx.spec.sit_on:
        return []
    out: list[CheckResult] = []
    blocked = [j for j in asm.joints if j.connection in c.get("blocked_connections", [])]
    seat = "seat" if ctx.template.height_from == "seat" else "top"
    if blocked:
        cn = cat.connections[blocked[0].connection]
        out.append(
            CheckResult(
                rule="SF-14", title="Joints in a seat", status="fail",
                summary=(
                    f"{cn.connection} ({cn.id}) would be the only joint carrying a seated child; "
                    "it can work loose under that load."
                ),
                fix="Choose the Frame design, or switch off 'children may sit on it'.",
                focus=sorted({p for j in blocked for p in j.parts}),
                **_meta(cat, "sit_on"),
            )
        )
    body = _body(ctx)
    if body is None or body.body_mass_kg is None:
        return out
    v = body.body_mass_kg * _g(cat) * c["dynamic_factor"]
    ratio, edge, _ = tip_ratio(asm, cat, v, c["edge_inset_mm"], 0.0)
    passed = ratio >= c["min_ratio"]
    out.append(
        CheckResult(
            rule=c["rule"], title="Sitting on the edge", status="pass" if passed else "fail",
            summary=(
                f"A {body.body_mass_kg:g} kg child sits down hard ({c['dynamic_factor']:g} x body weight = {v:.0f} N) "
                f"on the {edge} of the {seat}, {c['edge_inset_mm']} mm in: "
                + ("it stays down." if passed else "it could tip.")
            ),
            measured="no tipping (load inside the feet)" if math.isinf(ratio) else _times(ratio),
            limit=f"at least {c['min_ratio']} times",
            fix="" if passed else ("Spread the legs further: more legs in a ring, or legs further out (smaller "
                                   "inset)." if asm.analysis.get("legs") else
                                   "Set the legs or end panels further out (smaller inset)."),
            focus=[p.id for p in asm.parts if p.kind in ("leg", "panel")] if not passed else [],
            **_meta(cat, "sit_on"),
        )
    )
    return out


def check_knee_room(asm: Assembly, ctx: Context) -> CheckResult | None:
    cat, c = ctx.cat, ctx.cat.checks["knee_room"]
    body = _body(ctx)
    knee = asm.measurement("knee_room")
    if (ctx.template.height_from != "table" or body is None or body.knee_rise_mm is None or knee is None
            or not ctx.seat_height_mm):
        return None
    need = ctx.seat_height_mm + body.knee_rise_mm + c["margin_mm"]
    passed = knee >= need
    # drawers deeper than the aprons in the middle of the front set the knee room (generators/st01_frame.py)
    label = next(m.label for m in asm.measurements if m.id == "knee_room")
    drawers = label.endswith("drawers")
    under = "drawers" if drawers else "aprons" if asm.structure == "ST-01" else "top"
    fix = ""
    if not passed and drawers:
        lay = asm.analysis.get("layout", {})
        lo = (lay.get("drawer_height_mm") or [0])[0]
        fix = (f"Make the drawer fronts shallower (from {lo} mm, the aprons' height), or put narrower drawers at "
               "both ends so the middle stays free for knees.")
    elif not passed:
        fix = _knee_fix(ctx)
    return CheckResult(
        rule=c["rule"], title="Knee room", status="pass" if passed else "fail",
        summary=(
            f"Seat {ctx.seat_height_mm} mm + knee {body.knee_rise_mm} mm + {c['margin_mm']} mm clearance "
            f"needs {need} mm under the {under}; there are {knee:.0f} mm."
        ),
        measured=f"{knee:.0f} mm", limit=f"at least {need} mm",
        fix=fix,
        focus=([p.id for p in asm.parts if p.id.endswith("-front")] if drawers
               else [p.id for p in asm.parts if p.kind == "rail"]) if not passed else [],
        **_meta(cat, "knee_room"),
    )


def check_leg_room(asm: Assembly, ctx: Context) -> CheckResult | None:
    """FR-01: parts the design team added under a top must leave the shins and feet of people sitting there free.

    The leg room behind each edge people sit at is a box: the length of that edge, a depth scaled by body height,
    from the floor up to the knee clearance. An own part that reaches into it takes leg room.
    """
    c = ctx.cat.checks["knee_room"]
    own = [p for p in asm.parts if p.custom]
    edges = (c.get("sitting_edges") or {}).get(ctx.option.product)
    body = _body(ctx)
    top = next((p for p in asm.parts if p.kind == "surface"), None)
    if (not own or not edges or top is None or ctx.template.height_from != "table" or body is None
            or not ctx.seat_height_mm or body.knee_rise_mm is None or not body.stature_mm or "leg_depth_share" not in c):
        return None
    need = ctx.seat_height_mm + body.knee_rise_mm + c["margin_mm"]
    depth = round(c["leg_depth_share"] * body.stature_mm[1] / 10) * 10
    (x0, x1), (y0, y1), _ = top.bounds()
    zones = {"front": ((x0, x1), (y0, y0 + depth)), "back": ((x0, x1), (y1 - depth, y1)),
             "left": ((x0, x0 + depth), (y0, y1)), "right": ((x1 - depth, x1), (y0, y1))}
    tol = 1.0
    hits: dict[str, tuple[Part, float]] = {}  # part id -> (part, closest it comes to an edge people sit at)
    for p in own:
        (px0, px1), (py0, py1), (pz0, _) = p.bounds()
        if pz0 >= need - tol:
            continue  # above the knees
        for e in edges:
            (zx0, zx1), (zy0, zy1) = zones[e]
            if min(px1, zx1) - max(px0, zx0) <= tol or min(py1, zy1) - max(py0, zy0) <= tol:
                continue
            gap = max(0.0, {"front": py0 - y0, "back": y1 - py1, "left": px0 - x0, "right": x1 - px1}[e])
            hits[p.id] = (p, min(gap, hits[p.id][1]) if p.id in hits else gap)
    sides = "any side" if len(edges) > 2 else "the " + " or ".join(edges)
    meta = {"basis": c.get("leg_basis", ""), "source": c.get("leg_source", "")}
    if not hits:
        return CheckResult(
            rule=c["rule"], title="Leg room", status="pass",
            summary=(f"Sitting at {sides}, shins and feet need {depth} mm free under the top, up to {need} mm high; "
                     "the parts added under the top leave that free."),
            measured="free", limit=f"{depth} mm deep, {need} mm high", **meta,
        )
    names = [p.name[:1].lower() + p.name[1:] for p, _ in hits.values()]
    listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    least = min(g for _, g in hits.values())
    many = len(names) > 1
    return CheckResult(
        rule=c["rule"], title="Leg room", status="warn",
        summary=(f"Sitting at {sides}, shins and feet need {depth} mm free under the top, up to {need} mm high. "
                 f"The {listed} {'come' if many else 'comes'} within {least:.0f} mm of "
                 f"{'the edge' if len(edges) == 1 else 'an edge'}, so whoever sits there has their legs against "
                 f"{'them' if many else 'it'}."),
        measured=f"{least:.0f} mm from the edge", limit=f"at least {depth} mm",
        fix=(f"Keep parts under the top {depth} mm back from the edges people sit at, or higher than {need} mm. "
             "Or keep them if the piece is used standing or from one side."),
        focus=list(hits), **meta,
    )


def _knee_fix(ctx: Context) -> str:
    """Name the styles of this product that have no aprons under the top."""
    others = [
        o.design.name for o in ctx.cat.options.values()
        if o.product == ctx.option.product and o.id != ctx.option.id and o.design is not None
        and o.design.generator != "ST-01"
    ]
    if not others:
        return "Use a lower apron or a lower seat."
    return f"Choose the {' or '.join(others)} style (no aprons under the top) or use a lower apron."


def check_top_sag(asm: Assembly, ctx: Context) -> CheckResult | None:
    """Point load at mid-span on a strip of the top (one-way beam): sag P L^3 / 48 EI, stress M / W."""
    cat, c = ctx.cat, ctx.cat.checks["top_sag"]
    a = asm.analysis
    body = _body(ctx)
    if "top_span_mm" not in a or body is None or body.body_mass_kg is None:
        return None
    lean = cat.checks["lean"]["body_share"] * body.body_mass_kg * _g(cat)
    sit = body.body_mass_kg * _g(cat) * cat.checks["sit_on"]["dynamic_factor"] if ctx.spec.sit_on else 0.0
    load, case = (sit, "a child sitting") if sit > lean else (lean, "a lean")
    span = a["top_span_mm"]
    top = asm.part("top")
    b = min(c["effective_width_mm"], top.width_mm)
    cut = max((x.width_mm for x in top.outline.cutouts), default=0.0) if top.outline else 0.0
    if cut:
        b = max(b - cut, min(b, 50.0))  # an opening takes its width out of the strip that carries the load
    members = [(top, b, top.thickness_mm)] + [
        (asm.part(pid), asm.part(pid).thickness_mm, asm.part(pid).width_mm) for pid in a.get("top_helpers", [])
    ]
    eis = [(p, _e(cat, p) * w * h**3 / 12, w, h) for p, w, h in members]
    ei = sum(x[1] for x in eis)
    sag = load * span**3 / (48 * ei)
    limit = span / c["max_ratio"]
    moment = load * span / 4
    use = max(moment * (x[1] / ei) * (x[3] / 2) / (x[2] * x[3] ** 3 / 12) / (_fm(cat, x[0]) / c["strength_factor"])
              for x in eis)
    passed = sag <= limit and use <= 1
    surface = ctx.template.surface.label.lower()
    helpers = a.get("top_helpers") or []
    helper = f" with the {asm.part(helpers[0]).name.split(',')[0].lower()} under it" if helpers else ""
    if cut:
        helper += f" (less the {cut:.0f} mm opening)"
    summary = (
        f"{case.capitalize()} ({load:.0f} N) at the middle of the {span:.0f} mm span {a.get('top_span_note', '')}: "
        f"the {top.thickness_mm} mm {top.material.species_name.lower()} {surface}{helper} sags {sag:.1f} mm "
        f"and uses {use * 100:.0f} % of its allowed bending stress."
    )
    measured = f"{sag:.1f} mm, {use * 100:.0f} % stress"
    limit_text = f"at most {limit:.1f} mm (span / {c['max_ratio']}), 100 %"
    # Legs set in a ring leave the top reaching out past the line between two legs (most with three): the load
    # at its edge bends that part of the top as a cantilever from the aprons or the leg line.
    over = float(a.get("top_overhang_mm") or 0.0)
    inset = cat.checks["lean"]["edge_inset_mm"]
    arm = over - inset
    if arm > 0:
        ei_top = _e(cat, top) * b * top.thickness_mm**3 / 12
        c_sag = load * arm**3 / (3 * ei_top)
        c_limit = 2 * arm / c["max_ratio"]  # a cantilever may bend twice what a span of twice its length would
        c_use = load * arm * (top.thickness_mm / 2) / (b * top.thickness_mm**3 / 12) / (_fm(cat, top) / c["strength_factor"])
        c_pass = c_sag <= c_limit and c_use <= 1
        summary += (f" Where the {surface} reaches {over:.0f} mm out past the legs, the same load {inset} mm in from "
                    f"the edge bends it down {c_sag:.1f} mm ({c_use * 100:.0f} % of the allowed stress).")
        if not c_pass or (passed and c_use > use):
            measured = f"{c_sag:.1f} mm, {c_use * 100:.0f} % stress (overhang)"
            limit_text = f"at most {c_limit:.1f} mm (overhang / {c['max_ratio'] // 2}), 100 %"
        passed = passed and c_pass
    return CheckResult(
        rule=c["rule"], title=f"{ctx.template.surface.label} sag and strength", status="pass" if passed else "fail",
        summary=summary, measured=measured, limit=limit_text,
        fix="" if passed else (f"Choose a shorter {surface}, set the supports closer (more legs)"
                               + (_thicker_words(ctx, top, surface) or ", or a thicker board (another tier)") + "."),
        focus=["top"] if not passed else [],
        **_meta(cat, "top_sag"),
    )


def check_sway(asm: Assembly, ctx: Context) -> CheckResult | None:
    cat, c = ctx.cat, ctx.cat.checks["sway"]
    d = sway_mm(asm, cat)
    if d is None:
        return None
    anchored = asm.analysis.get("anchored", False)
    status = "pass" if d <= c["warn_mm"] else "warn" if d <= c["fail_mm"] else "fail"
    if anchored and status != "pass":
        status = "pass"
    fixes = {
        "ST-02": "Choose the Frame design: aprons hold the legs square.",
        "ST-01": "Choose thicker legs.",
        "ST-03": "Set the end panels further in or choose a shorter length.",
        "ST-04": "Fit the wall anchors.",
    }
    if anchored:
        text = f"with the wall anchors fitted the top cannot move; unanchored it would move about {d:.1f} mm."
    else:
        text = f"the {_noun(ctx)} moves about {d:.1f} mm."
    return CheckResult(
        rule=c["rule"], title="Side sway", status=status,
        summary=f"A {c['push_n']} N sideways push at the top: {text}",
        measured=f"{d:.1f} mm", limit=f"up to {c['warn_mm']} mm fine, over {c['fail_mm']} mm fails",
        fix="" if status == "pass" else fixes.get(asm.structure, ""),
        **_meta(cat, "sway"),
    )


def check_shelf_sag(asm: Assembly, ctx: Context) -> CheckResult | None:
    """Uniform book load on a simply supported shelf: sag 5 q L^4 / 384 EI, limit mm per metre of span.

    A wall board also reaches past its outer fixings: that overhang is a cantilever (q a^4 / 8 EI), held to the
    limit over twice its length. A span may carry its own load per metre (what the person puts on a wall shelf).
    """
    cat, c = ctx.cat, ctx.cat.checks["shelf_sag"]
    spans = asm.analysis.get("shelf_spans")
    if not spans:
        return None
    worst = None
    for s in spans:
        p = asm.part(s["part"])
        kg = s.get("load_kg_per_m", c["load_kg_per_m"])
        q = kg * _g(cat) / 1000  # N/mm
        sag, ref, where = wallmount.beam_sag(q, _e(cat, p), s["depth_mm"], p.thickness_mm, s["span_mm"],
                                             s.get("overhang_mm", 0.0))
        limit = c["max_mm_per_m"] * ref / 1000
        if worst is None or sag / limit > worst[0]:
            worst = (sag / limit, sag, limit, s, p, kg, where)
    assert worst is not None
    ratio, sag, limit, s, p, kg, where = worst
    passed = ratio <= 1
    fix = ""
    if not passed and asm.analysis.get("hung"):
        m = asm.analysis["mount"]
        hi = ctx.template.limits["supports"][1]
        fix = (f"Use more fixings ({m['count'] + 1} instead of {m['count']})" if m["count"] < hi
               and "overhang_mm" in s else "Make it narrower")
        fix += _thicker_words(ctx, p, "board").replace(", or", ",")
        fix += ", or put lighter things on it."
    elif not passed:
        span_max = s["span_mm"] * (1 / ratio) ** (1 / 3)
        sides = asm.length_mm - s["span_mm"]
        width = int((span_max + sides) // 10 * 10)
        fix = f"Make the shelf at most {width} mm wide."
        cols = ctx.template.limits.get("columns")
        k = asm.analysis.get("columns", 1)
        if cols and k < cols[1]:
            # a divider shortens the span: the widest piece that works with one more column
            fix = (f"Add a column ({k + 1} instead of {k}): an upright divider shortens the span. "
                   f"Or make it at most {int((span_max * k + sides) // 10 * 10)} mm wide.")
        thicker = _thicker_words(ctx, p, "shelf" if p.role == "shelves" else "board")
        if thicker:
            fix = fix.rstrip(".") + thicker + "."
    what = "books" if "load_kg_per_m" not in s else ctx.cat.shelf_load(ctx.spec.shelf_load or "mixed")["label"].lower()
    stretch = (f"{s['span_mm']:.0f} mm between fixings" if where == "span" and "overhang_mm" in s else
               f"{s['overhang_mm']:.0f} mm past the outer fixing" if where == "overhang" else f"{s['span_mm']:.0f} mm")
    wood = p.material.species_name.lower()
    on = (f"a {wood} board, {p.thickness_mm} mm thick, {stretch}" if "overhang_mm" in s else
          f"a {stretch} {wood} {'board' if p.role == 'boards' else 'shelf'}, {p.thickness_mm} mm thick")
    return CheckResult(
        rule=c["rule"], title="Shelf sag", status="pass" if passed else "fail",
        summary=f"{kg:g} kg of {what} per metre on {on}: it sags {sag:.2f} mm.",
        measured=f"{sag:.2f} mm", limit=f"at most {limit:.2f} mm ({c['max_mm_per_m']} mm per metre)",
        fix=fix, focus=[x["part"] for x in spans] if not passed else [],
        **_meta(cat, "shelf_sag"),
    )


def check_clothes_rail(asm: Assembly, ctx: Context) -> CheckResult | None:
    """FR-10: a clothes rail needs room under it and depth for a hanger (notes), and the loaded tube, a simply
    supported beam under an even load (5 q L^4 / 384 EI), must not sag more than span / max_ratio (fail)."""
    cat = ctx.cat
    rods = [i for i in asm.analysis.get("inside", []) if i["kind"] == "rail"]
    c = cat.checks.get("clothes_rail")
    if not rods or not c:
        return None
    worst = max(rods, key=lambda r: r["width_mm"])
    joint = next(j for j in asm.joints if j.id == worst["joint"])
    d = float(joint.params.get("d_mm", 25))
    wall = float(c["wall_mm"])
    inertia = math.pi * (d**4 - (d - 2 * wall) ** 4) / 64
    q = c["load_kg_per_m"] * _g(cat) / 1000
    span = worst["width_mm"]
    sag = 5 * q * span**4 / (384 * c["e_mpa"] * inertia)
    limit = span / c["max_ratio"]
    low = min(rods, key=lambda r: r["hang_mm"])
    shallow = min(rods, key=lambda r: r["depth_mm"])
    notes, fixes = [], []
    if low["hang_mm"] < low["min_hang_mm"]:
        notes.append(f"there are {low['hang_mm']:.0f} mm under the rail; shirts and jackets want {low['min_hang_mm']} mm")
        fixes.append("Make the compartment with the rail higher (compartment heights) or the piece taller.")
    if shallow["depth_mm"] < shallow["min_depth_mm"]:
        notes.append(f"the compartment is {shallow['depth_mm']:.0f} mm deep; a hanger wants {shallow['min_depth_mm']} mm")
        fixes.append(f"Make the piece at least {shallow['min_depth_mm'] + (asm.width_mm - shallow['depth_mm']):.0f} mm deep.")
    status = "fail" if sag > limit else "warn" if notes else "pass"
    if sag > limit:
        fixes.insert(0, "Add a column, so each rail is shorter.")
    return CheckResult(
        rule=c["rule"], title="Clothes rail", status=status,
        summary=(
            f"{c['load_kg_per_m']} kg of clothes per metre on the {span:.0f} mm rail: the steel tube sags {sag:.1f} mm. "
            + (("But " + " and ".join(notes) + ".") if notes else
               f"{low['hang_mm']:.0f} mm to hang clothes, {shallow['depth_mm']:.0f} mm deep.")
        ),
        measured=f"{sag:.1f} mm sag, {low['hang_mm']:.0f} mm to hang", limit=f"at most {limit:.1f} mm (span / {c['max_ratio']})",
        fix=" ".join(fixes), focus=[pid for pid in joint.parts] if status != "pass" else [],
        **_meta(cat, "clothes_rail"),
    )


def check_bed(asm: Assembly, ctx: Context) -> CheckResult | None:
    """FR-11: a bed's slats, ledger screws, side rails and centre beam under the sleepers.

    Slats: one sleeper sitting, spread by the mattress over `spread_mm` of the bed's length and `sit_width_mm` of
    a slat's span (static: the mattress takes the bump). Rails and beam: a sleeper sitting down hard in the middle
    of the span (point load) on top of the share of everyone lying. Ledger screws: the same sitting load on the
    screws within the spread, as if the glue had failed.
    """
    cat = ctx.cat
    b = asm.analysis.get("bed")
    c = cat.checks.get("bed")
    if not b or not c:
        return None
    g = _g(cat)
    sit = c["sleeper_kg"] * g
    hard = sit * c["dynamic_factor"]
    ml, mw = b["mattress_mm"]
    sleepers = 1 if mw <= c["sleeper_width_mm"] else 2
    lying = (sleepers * c["sleeper_kg"] + c["mattress_kg_per_m2"] * ml * mw / 1e6) * g
    sf = c["strength_factor"]
    rows: list[tuple[float, str, str, str]] = []  # (use, what, fix, part)

    slat = asm.part(b["slat_part"])
    pitch = slat.width_mm + b["slat_gap_mm"]
    n_loaded = max(1.0, c["spread_mm"] / pitch)
    p1 = sit / n_loaded
    span = b["slat_span_mm"]
    a = min(c.get("sit_width_mm", 350), span)
    inertia = slat.width_mm * slat.thickness_mm**3 / 12
    moment = p1 / 2 * (span / 2 - a / 4)
    sag = p1 * span**3 / (48 * _e(cat, slat) * inertia) * (1 - 0.5 * (a / span) ** 2 + 0.125 * (a / span) ** 3)
    stress = moment / (slat.width_mm * slat.thickness_mm**2 / 6)
    use_slat = max(sag / (span / c["slat_ratio"]), stress / (_fm(cat, slat) / sf))
    beam = b.get("beam")
    rows.append((use_slat,
                 (f"a slat ({slat.width_mm} x {slat.thickness_mm} mm {slat.material.species_name.lower()}, "
                  f"{span:.0f} mm span) sags {sag:.1f} mm under someone sitting"),
                 "Choose a cost level with beech slats, or a narrower mattress." if not beam
                 else "Choose a cost level with beech slats.", slat.id))

    screws = max(1.0, c["spread_mm"] / (asm.part("ledger-1").length_mm / max(1, b["ledger_screws"] - 1)))
    allowed = cat.connections[next(j for j in asm.joints if j.id == b["ledger_joint"]).connection].params.get("screw_shear_n", 500)
    share = 0.5 if not beam else 0.1875  # of a slat's load on one ledger (two spans over a beam: 3/16 at each end)
    per_screw = hard * (1.0 if not beam else 0.6) / screws  # sitting right at the edge loads one ledger almost alone
    rows.append((per_screw / allowed, f"a ledger screw carries {per_screw:.0f} N without the glue",
                 "Add screws to the ledger strips.", "ledger-1"))

    rail = asm.part(b["rail_part"])
    lr = b["rail_span_mm"]
    i_rail = rail.thickness_mm * rail.width_mm**3 / 12
    q = lying * share / lr
    sag_r = hard * lr**3 / (48 * _e(cat, rail) * i_rail) + 5 * q * lr**4 / (384 * _e(cat, rail) * i_rail)
    stress_r = (hard * lr / 4 + q * lr**2 / 8) / (rail.thickness_mm * rail.width_mm**2 / 6)
    rows.append((max(sag_r / (lr / c["rail_ratio"]), stress_r / (_fm(cat, rail) / sf)),
                 f"a side rail sags {sag_r:.1f} mm with someone sitting down hard on it", "Choose a shorter bed.", rail.id))
    if beam:
        bp = asm.part(beam["part"])
        ls = beam["span_mm"]
        i_b = bp.thickness_mm * bp.width_mm**3 / 12
        qb = lying * 0.625 / lr
        sag_b = hard * ls**3 / (48 * _e(cat, bp) * i_b) + 5 * qb * ls**4 / (384 * _e(cat, bp) * i_b)
        stress_b = (hard * ls / 4 + qb * ls**2 / 8) / (bp.thickness_mm * bp.width_mm**2 / 6)
        rows.append((max(sag_b / (ls / c["rail_ratio"]), stress_b / (_fm(cat, bp) / sf)),
                     f"the centre beam sags {sag_b:.1f} mm over its {ls:.0f} mm span", "Choose a narrower or shorter bed.", bp.id))
        end = (hard / 2 + qb * ls / 2) / beam["end_screws"]
        rows.append((end / allowed, f"a screw of the beam's steel angles carries {end:.0f} N",
                     "Choose a shorter bed.", bp.id))
    gap_ok = b["slat_gap_mm"] <= b["slat_gap_max_mm"] + 0.5
    worst = max(rows, key=lambda r: r[0])
    passed = worst[0] <= 1 and gap_ok
    return CheckResult(
        rule=c["rule"], title="Bed slats and rails", status="pass" if passed else "fail",
        summary=(
            f"{'Two sleepers' if sleepers == 2 else 'One sleeper'} of {c['sleeper_kg']} kg: " + "; ".join(r[1] for r in rows)
            + f". The slats lie {b['slat_gap_mm']:.0f} mm apart."
        ),
        measured=f"{worst[0] * 100:.0f} % of the limit at the tightest spot", limit="at most 100 %",
        fix="" if passed else (worst[2] if worst[0] > 1 else "Add slats, so the gaps get smaller."),
        focus=[worst[3]] if not passed else [],
        **_meta(cat, "bed"),
    )


def check_storage(asm: Assembly, ctx: Context) -> CheckResult | None:
    cat, c = ctx.cat, ctx.cat.checks["storage"]
    if "shelf_spans" not in asm.analysis or asm.analysis.get("hung"):
        return None  # a piece hung on the wall cannot tip; its fixings are FR-12 and SF-18
    G = weight_n(asm, cat)
    cog = centre_of_mass(asm, cat)
    _, _, y0, _ = support(asm, cat)
    ratio = G * (cog[1] - y0) / (c["pull_n"] * asm.height_mm)
    required = asm.height_mm > c["anchor_above_mm"] or ratio < c["min_ratio"]
    anchors = [j for j in asm.joints if j.kind == "wall"]
    passed = bool(anchors) or not required
    why = []
    if asm.height_mm > c["anchor_above_mm"]:
        why.append(f"it is taller than {c['anchor_above_mm']} mm")
    if ratio < c["min_ratio"]:
        why.append(f"empty, a {c['pull_n']} N pull at the top would tip it (margin {ratio:.2f} x)")
    reason = " and ".join(why) if why else "recommended for any shelf children can reach"
    return CheckResult(
        rule=c["rule"], title="Wall anchor", status="pass" if passed else "fail",
        summary=(
            f"Anchoring is {'required' if required else 'optional'}: {reason}. "
            + (f"{len(anchors)} wall anchors are included and the guide fits them first." if anchors else "")
        ),
        measured=f"{len(anchors)} anchors", limit="anchored" if required else "-",
        fix="" if passed else "Add the wall anchors.", **_meta(cat, "storage"),
    )


def _drawer_case(asm: Assembly, ctx: Context, travel: float | None):
    """Worst drawer for FR-07: every drawer open by `travel` (or its own travel) and filled; returns
    (ratio, edge, drawer info, contents kg, travel used).

    Drawers on the opposite side of the piece (back-to-back under a table) stay shut while one side's are open:
    open they would balance each other, which a child pulling on one side does not wait for."""
    cat, c = ctx.cat, ctx.cat.checks["drawer_tip"]
    movers = {m.id: m for m in asm.movers}
    drawers = asm.analysis.get("drawers", [])
    t_of = {d["mover"]: (min(travel, movers[d["mover"]].params.get("runner_mm", travel)) if travel is not None
                         else movers[d["mover"]].travel_mm) for d in drawers}
    worst = None
    for d in drawers:
        m = movers[d["mover"]]
        open_now = {o["mover"]: t_of[o["mover"]] if sum(a * b for a, b in zip(movers[o["mover"]].axis, m.axis)) > -0.5
                    else 0.0 for o in drawers}
        extra = []
        for o in drawers:
            om = movers[o["mover"]]
            box = [asm.part(pid) for pid in om.parts if asm.part(pid).role == "drawer_bottoms"]
            centre = box[0].center if box else asm.part(o["front"]).center
            kg = o["volume_dm3"] * c["contents_kg_per_dm3"]
            extra.append((kg, tuple(centre[i] + om.axis[i] * open_now[om.id] for i in range(3))))
        t = t_of[m.id]
        at = (d["x"] + m.axis[0] * t, d["front_y"] + m.axis[1] * t)
        ratio, edge, _ = open_tip_ratio(asm, cat, c["vertical_n"], at, extra, open_now)
        if worst is None or ratio < worst[0]:
            worst = (ratio, edge, d, sum(k for k, _ in extra), t)
    return worst


def safe_drawer_travel(asm: Assembly, ctx: Context) -> float | None:
    """Longest travel (10 mm steps) at which FR-07 passes with every drawer open that far; None if any
    travel passes (no stop needed) or none does."""
    c = ctx.cat.checks["drawer_tip"]
    if not asm.analysis.get("drawers") or _anchored(asm):
        return None
    full = max(m.params.get("runner_mm", m.travel_mm) for m in asm.movers if m.kind == "slide")
    if _drawer_case(asm, ctx, float(full))[0] >= c["min_ratio"]:
        return None
    lo, hi = 0.0, float(full)
    if _drawer_case(asm, ctx, lo)[0] < c["min_ratio"]:
        return None
    for _ in range(30):
        mid = (lo + hi) / 2
        if _drawer_case(asm, ctx, mid)[0] >= c["min_ratio"]:
            lo = mid
        else:
            hi = mid
    return math.floor(lo / 10) * 10


def _anchored(asm: Assembly) -> bool:
    return bool(asm.analysis.get("anchored")) and any(j.kind == "wall" for j in asm.joints)


_FIXING_NAMES = {"rod": "rod", "bracket": "bracket", "hanger": "hanger", "plug": "wall plug"}


def _plug_words(w: dict) -> tuple[str, str, str]:
    """("wall plug", " ", "fischer DuoPower 8 x 40 mm") from a plug label such as "Wall plug fischer DuoPower ..."."""
    label = w["plug"]["label"]
    for kind in ("Wall plug", "Cavity anchor"):
        if label.startswith(kind + " "):
            return kind.lower(), " ", label[len(kind) + 1:]
    return "plug", " ", label


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def mount_words(cat: Catalog, m: dict) -> str:
    """"3 hidden rods per board", "a French cleat on 4 plugs", "3 cabinet hangers"."""
    conn = cat.connections[m["connection"]]
    short = (conn.short or conn.connection).lower()
    if m["kind"] in ("rods", "brackets"):
        return f"{m['count']} {short} per board"
    if m["kind"] == "cleat":
        return f"a {conn.short or conn.connection} on {m['count']} plugs"
    return f"{m['count']} {short}"


def _fixing_text(r: dict, w: dict, conn) -> str:
    if r["what"] == "rod":
        return (f"each rod is bent by {r['value']:.1f} N m at the wall; {conn.params['rated_kg']} kg at "
                f"{conn.params['rated_lever_mm']} mm is {r['limit']:.1f} N m")
    if r["what"] == "plug":
        kind, _, name = _plug_words(w)
        return (f"the hardest-pulled {kind} ({name}) takes {r['value']:.0f} N ({r.get('pull_n', 0):.0f} N out of the "
                f"wall, {r.get('shear_n', 0):.0f} N down it); in {w['label'].lower()} it holds {r['limit']:.0f} N")
    return f"each {_FIXING_NAMES[r['what']]} carries {r['value']:.0f} N of {r['limit']:.0f} N"


def _fixing_fix(asm: Assembly, ctx: Context, r: dict, more: bool = True) -> str:
    """What helps: more fixings (not for a child hanging on one spot), a stronger fixing, a lighter load, a smaller
    piece."""
    m = asm.analysis["mount"]
    hi = ctx.template.limits["supports"][1]
    joint = ctx.template.joints.get("mount")
    # only a fixing that holds more (connection params sturdier_than) and suits the wall
    others = [a.connection for a in ([joint] if joint else []) + ctx.template.alternatives.get("mount", [])
              if a.connection != m["connection"] and wallmount.allowed(ctx.cat.connections[a.connection], m["wall"])
              and m["connection"] in ctx.cat.connections[a.connection].params.get("sturdier_than", [])]
    out = []
    if more and m["count"] < hi:
        out.append(f"use {hi if m['auto'] else m['count'] + 1} fixings instead of {m['count']}")
    if others:
        out.append("choose " + " or ".join(fitting_name(ctx.cat.connections[c].short or c) for c in others))
    loads = ctx.cat.walls.get("loads", [])
    lighter = [x for x in loads if x["kg_per_m"] < ctx.cat.shelf_load(m["load"])["kg_per_m"]]
    if lighter and more:
        out.append(f"put lighter things on it ({lighter[0]['label'].lower()})")
    out.append("make it shallower or narrower" if more else "make it shallower")
    return _cap(", ".join(out[:-1]) + " or " + out[-1]) + "." if len(out) > 1 else _cap(out[0]) + "."


def check_wall_fixing(asm: Assembly, ctx: Context) -> CheckResult | None:
    """FR-12: every fixing of a hung piece against its rating and the wall plug's load in that wall."""
    a = asm.analysis
    if not a.get("hung"):
        return None
    cat, c = ctx.cat, ctx.cat.checks["wall_fixing"]
    m = a["mount"]
    rows = wallmount.rows(cat, m, a["hangs"])
    w = cat.wall(m["wall"])
    conn = cat.connections[m["connection"]]
    worst = rows[0]
    passed = worst["ratio"] <= 1
    load = cat.shelf_load(m["load"])
    carried = (f"{load['kg_per_m']} kg of {load['label'].lower()} per metre of shelf"
               + (f", {m['contents_n'] / _g(cat):.0f} kg in all, on a box of {m['box_weight_n'] / _g(cat):.0f} kg"
                  if "contents_n" in m else ""))
    parts_text = "; ".join(_fixing_text(r, w, conn) for r in rows)
    focus = sorted({h["part"] for h in a["hangs"] if h["name"] == worst["hang"]}) if not passed else []
    return CheckResult(
        rule=c["rule"], title="Wall fixings", status="pass" if passed else "fail",
        summary=f"{_cap(mount_words(cat, m))} in {w['label'].lower()}, {carried}: {parts_text}.",
        measured=f"{worst['value']:.1f} {worst['unit']}" if worst["unit"] == "N m" else f"{worst['value']:.0f} N",
        limit=f"at most {worst['limit']:.1f} {worst['unit']}" if worst["unit"] == "N m" else f"at most {worst['limit']:.0f} N",
        fix="" if passed else _fixing_fix(asm, ctx, worst), focus=focus, **_meta(cat, "wall_fixing"),
    )


def check_wall_pull(asm: Assembly, ctx: Context) -> CheckResult | None:
    """SF-18: a child hanging on the lowest front edge within reach, on top of the load (warn only)."""
    a = asm.analysis
    if not a.get("hung"):
        return None
    cat, c = ctx.cat, ctx.cat.checks["wall_pull"]
    reach = ctx.template.params.get("reach_mm", 1400)
    hangs = a["hangs"]
    low = min(hangs, key=lambda h: h["front_z_mm"])
    if low["front_z_mm"] > reach:
        return CheckResult(
            rule=c["rule"], title="Pulling on it", status="pass",
            summary=f"The lowest front edge is {low['front_z_mm']:.0f} mm above the floor, out of a child's reach "
                    f"(project value {reach} mm).",
            measured=f"{low['front_z_mm']:.0f} mm", limit=f"above {reach} mm, or fixings that hold a child",
            **_meta(cat, "wall_pull"),
        )
    rows = wallmount.rows(cat, a["mount"], hangs, extra_n=c["hang_n"], child=low["part"])
    worst = rows[0]
    held = worst["ratio"] <= 1
    w = cat.wall(a["mount"]["wall"])
    conn = cat.connections[a["mount"]["connection"]]
    return CheckResult(
        rule=c["rule"], title="Pulling on it", status="pass" if held else "warn",
        summary=(f"The front edge of {low['name'].lower()} is {low['front_z_mm']:.0f} mm above the floor, within a "
                 f"child's reach. With a child hanging on it ({c['hang_n']} N) on top of the load, "
                 + _fixing_text(worst, w, conn) + "."),
        measured=f"{worst['value']:.1f} {worst['unit']}" if worst["unit"] == "N m" else f"{worst['value']:.0f} N",
        limit=f"at most {worst['limit']:.1f} {worst['unit']}" if worst["unit"] == "N m" else f"at most {worst['limit']:.0f} N",
        fix="" if held else (f"Hang it so its lowest front edge is above {reach} mm, or "
                             + _fixing_fix(asm, ctx, worst, more=False)[0].lower()
                             + _fixing_fix(asm, ctx, worst, more=False)[1:]),
        focus=[] if held else [low["part"]], **_meta(cat, "wall_pull"),
    )


_SIDE_WHERE = {"front": "at the front", "back": "at the back", "left": "at the left end", "right": "at the right end"}


def check_drawer_tip(asm: Assembly, ctx: Context) -> CheckResult | None:
    cat, c = ctx.cat, ctx.cat.checks["drawer_tip"]
    if asm.movers and _anchored(asm):
        n = sum(1 for j in asm.joints if j.kind == "wall")
        kinds = {f["kind"] for f in asm.analysis.get("fronts", [])} or {"drawer"}
        what = " and ".join(w for k, w in (("drawer", "drawers"), ("doors", "doors"), ("flap", "flaps"))
                            if any(x.startswith(k) for x in kinds))
        return CheckResult(
            rule=c["rule"], title="Tip-over with the fronts open", status="pass",
            summary=(f"The {_noun(ctx)} is screwed to the wall with {n} anchors, so open {what} cannot tip it, "
                     "however hard a child pulls or leans."),
            measured="anchored", limit="anchored or stays down", **_meta(cat, "drawer_tip"),
        )
    case = _drawer_case(asm, ctx, None)
    if case is None:
        return None
    ratio, edge, d, kg, travel = case
    passed = ratio >= c["min_ratio"]
    many = len(asm.analysis["drawers"]) > 1
    sides = {x.get("side", "front") for x in asm.analysis["drawers"]}
    what = "every drawer" if many else "the drawer"
    if len(sides) > 1:
        mine = d.get("side", "front")
        across = {"front": "back", "back": "front", "left": "right", "right": "left"}[mine]
        what = f"the drawers {_SIDE_WHERE[mine]}" + (f" ({_SIDE_WHERE[across]} shut)" if across in sides else "")
    safe = None if passed else safe_drawer_travel(asm, ctx)
    if passed:
        fix = ""
    elif safe is not None and safe >= c["min_travel_mm"]:
        fix = f"Let the drawers open at most {safe:.0f} mm (a travel stop, built in the guide), or choose a heavier top."
    else:
        fix = "Choose fewer drawers, a heavier top (another tier) or a deeper top."
    stop = " (travel stop)" if d.get("stop") else ""
    return CheckResult(
        rule=c["rule"], title="Tip-over with a drawer open", status="pass" if passed else "fail",
        summary=(
            f"With {what} open {travel:.0f} mm{stop} and filled ({kg:.1f} kg in all), {c['vertical_n']:.0f} N "
            f"pressing on the front edge of {'the worst drawer' if many else 'the drawer'}: "
            + (f"the {_noun(ctx)} stays down." if passed else f"the {_noun(ctx)} could tip over its {edge}.")
        ),
        measured="no tipping" if math.isinf(ratio) else _times(ratio), limit=f"at least {c['min_ratio']:g} times",
        fix=fix, focus=[] if passed else [p for m in asm.movers for p in m.parts],
        **_meta(cat, "drawer_tip"),
    )


def check_moving_gaps(asm: Assembly, ctx: Context) -> CheckResult | None:
    cat, c = ctx.cat, ctx.cat.checks["moving_gaps"]
    fronts = asm.analysis.get("fronts") or asm.analysis.get("drawers", [])
    gaps = [f["reveal_mm"] for f in fronts]
    if not gaps:
        return None
    lo, hi = c["finger_band_mm"]
    bad = [g for g in gaps if lo <= g <= hi]
    g = max(gaps)
    kinds = {f.get("kind", "drawer").split("_")[0] for f in fronts}
    names = [w for k, w in (("drawer", "drawer front"), ("doors", "door"), ("flap", "flap")) if k in kinds]
    what = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
    return CheckResult(
        rule=c["rule"], title="Gaps around moving parts", status="fail" if bad else "pass",
        summary=(
            f"The gap around each {what} is {g:g} mm, "
            + ("inside" if bad else "well outside") + f" the {lo}-{hi} mm band where fingers get trapped."
        ),
        measured=f"{g:g} mm", limit=f"not {lo}-{hi} mm",
        fix="Change the reveal around the fronts." if bad else "", **_meta(cat, "moving_gaps"),
    )


def check_flap_hold(asm: Assembly, ctx: Context) -> CheckResult | None:
    """SF-03: a flap must not fall on a child by itself (toy-box lid rule for flaps that open up)."""
    cat, c = ctx.cat, ctx.cat.checks["flap_hold"]
    flaps = [f for f in asm.analysis.get("fronts", []) if f["kind"] in ("flap_up", "flap_down")]
    if not flaps:
        return None
    reach = c["reach_mm"]
    fails, warns, lines = [], [], []
    for f in flaps:
        low = f["bottom_z"] < reach
        where = (f"its bottom edge is {f['bottom_z']:.0f} mm up, within a child's reach" if low
                 else f"it starts {f['bottom_z']:.0f} mm up, above a child's reach")
        if f["kind"] == "flap_up":
            if f.get("holds_any_position"):
                lines.append(f"Flap {f['compartment']} opens up and its stay holds it wherever it is let go.")
            elif low:
                fails.append(f)
                lines.append(
                    f"Flap {f['compartment']} opens up, and its stay is not sold as holding it in every position: let "
                    f"go half open, it falls shut on hands or a head. {where.capitalize()} (under {reach} mm, SF-06)."
                )
            else:
                lines.append(f"Flap {f['compartment']} opens up and can fall shut when let go half open, but {where}.")
        else:
            if f.get("braked"):
                lines.append(f"Flap {f['compartment']} opens down on braked stays.")
            elif low:
                warns.append(f)
                lines.append(
                    f"Flap {f['compartment']} drops open by its own weight once the catch lets go; the stays stop it "
                    "level. Open it with a hand on it, and keep small children from swinging on it."
                )
            else:
                lines.append(f"Flap {f['compartment']} drops open by its own weight; {where}.")
    status = "fail" if fails else "warn" if warns else "pass"
    fix = ""
    if fails:
        which = ", ".join(str(f["compartment"]) for f in fails)
        fix = (f"Choose doors or a flap that opens down for compartment {which}, or put it higher than {reach} mm "
               "(a taller shelf or a front higher up).")
    return CheckResult(
        rule=c["rule"], title="Flaps that fall", status=status, summary=" ".join(lines),
        measured=", ".join(f"{f['bottom_z']:.0f} mm" for f in flaps), limit=f"holds in any position below {reach} mm",
        fix=fix, focus=[p for f in fails + warns for p in f["parts"]], **_meta(cat, "flap_hold"),
    )


def check_flap_load(asm: Assembly, ctx: Context) -> CheckResult | None:
    """FR-08: an open flap carries its own weight plus things put on it within the stays' rating."""
    cat, c = ctx.cat, ctx.cat.checks["flap_load"]
    flaps = [f for f in asm.analysis.get("fronts", []) if f["kind"] == "flap_down"]
    if not flaps:
        return None
    worst = max(flaps, key=lambda f: (f["mass_kg"] + c["load_kg"]) / f["rating_kg"])
    total = worst["mass_kg"] + c["load_kg"]
    passed = total <= worst["rating_kg"]
    return CheckResult(
        rule=c["rule"], title="Load on the open flap", status="pass" if passed else "fail",
        summary=(
            f"The flap weighs {worst['mass_kg']:.1f} kg; with {c['load_kg']:g} kg on it the stays carry {total:.1f} kg "
            f"of the {worst['rating_kg']:g} kg they are sold for."
        ),
        measured=f"{total:.1f} kg", limit=f"at most {worst['rating_kg']:g} kg",
        fix="" if passed else "Choose a lighter wood, a narrower shelf or a lower compartment for the flap.",
        focus=[] if passed else worst["parts"], **_meta(cat, "flap_load"),
    )


def check_chest_lid(asm: Assembly, ctx: Context) -> CheckResult | None:
    """SF-16: a box a child can climb into must not trap or hit them: the lid cannot fall, no catch, air gets in."""
    chest = asm.analysis.get("chest")
    if not chest:
        return None
    cat, c = ctx.cat, ctx.cat.checks["chest_lid"]
    inner = chest["inner_mm"]
    if chest["volume_m3"] < c["min_volume_m3"] or min(inner) < c["min_inner_mm"]:
        return CheckResult(
            rule=c["rule"], title="Lid and air in the box", status="pass",
            summary=(
                f"The inside ({' x '.join(f'{v:.0f}' for v in inner)} mm) is too small for a child to climb in, "
                "so the toy-chest rule does not apply."
            ),
            **_meta(cat, "chest_lid"),
        )
    lid = chest["lid"]
    fails: list[str] = []
    lines: list[str] = []
    if lid["kind"] == "lift_off":
        if lid["mass_kg"] > c["lift_off_max_kg"]:
            fails.append("lid")
            lines.append(
                f"The lid lifts off, but at {lid['mass_kg']:.1f} kg it is too heavy for a child inside to push up "
                f"(at most {c['lift_off_max_kg']:g} kg)."
            )
        else:
            lines.append(
                f"The lid lifts off ({lid['mass_kg']:.1f} kg): it has no hinge to fall shut on, and a child inside "
                "can push it up."
            )
    elif lid.get("holds_any_position"):
        lines.append("The hinged lid has supports that hold it wherever it is let go, so it cannot drop on a head or hands.")
    else:
        fails.append("lid")
        lines.append("The hinged lid has no support that holds it in every position: let go half open, it falls shut.")
    lines.append("There is no catch or lock, so the lid never latches by itself.")
    vents = chest["vents"]
    area = sum(v["area_mm2"] for v in vents)
    # openings in opposite end panels: measured across the surfaces they are at least the box length apart
    apart = max((abs(a["x"] - b["x"]) for a in vents for b in vents), default=0.0)
    high = all(v["bottom_mm"] <= c["vent_band"] * v["wall_mm"] for v in vents)
    vent_ok = len(vents) >= c["vent_count"] and area >= c["vent_area_mm2"] and apart >= c["vent_apart_mm"] and high
    if vent_ok:
        lines.append(
            f"{len(vents)} hand holes in the end panels let air in ({area:.0f} mm2 together, {apart:.0f} mm apart, "
            "in the top quarter), and stay open with the back against a wall."
        )
    else:
        fails.append("vents")
        lines.append(
            f"The vents are not enough: {len(vents)} openings, {area:.0f} mm2 together (at least {c['vent_area_mm2']} mm2 "
            f"in {c['vent_count']} openings {c['vent_apart_mm']} mm apart, in the top quarter of the walls)."
        )
    fix: list[str] = []
    if "lid" in fails:
        fix.append("choose the Storage style (the lid lifts off), or fit lid supports that hold the lid in any position"
                   if lid["kind"] != "lift_off" else "choose a shorter or narrower bench so the lid gets lighter")
    if "vents" in fails:
        fix.append("make the bench longer or taller so the hand holes fit")
    fix_text = "; ".join(fix)
    return CheckResult(
        rule=c["rule"], title="Lid and air in the box", status="fail" if fails else "pass", summary=" ".join(lines),
        measured=f"{area:.0f} mm2 vents" + (f", lid {lid['mass_kg']:.1f} kg" if lid["kind"] == "lift_off" else ""),
        limit=f"lid cannot fall, no catch, {c['vent_area_mm2']} mm2 vents",
        fix=fix_text[:1].upper() + fix_text[1:] + "." if fix_text else "",
        focus=["top"] if "lid" in fails else [v["part"] for v in vents] if fails else [],
        **_meta(cat, "chest_lid"),
    )


def height_band(ctx: Context, kind: str = "table", here: float | None = None) -> tuple[float, float]:
    """Half a size step either side of the age group's table (or seat) height: half way to the next age group's
    height below and above; beside the first or last size mark with a height, as wide on both sides. With `here`,
    the same steps either side of that height instead (FR-04, FR-09)."""
    cat, mark = ctx.cat, ctx.spec.size_mark
    k = 1 if kind == "table" else 0
    marks = sorted(m for m, sm in cat.size_marks.items() if sm.table_height_mm is not None)
    heights = {m: cat.heights(m, ctx.template)[k] for m in marks}
    i = marks.index(mark) if mark in marks else -1
    age = heights[mark] if i >= 0 else (here or 0)
    centre = age if here is None else here
    below = heights[marks[i - 1]] if i > 0 else None
    above = heights[marks[i + 1]] if 0 <= i < len(marks) - 1 else None
    if below is None and above is None:
        return centre, centre
    down = (age - below) / 2 if below is not None else (above - age) / 2  # type: ignore[operator]
    up = (above - age) / 2 if above is not None else (age - below) / 2  # type: ignore[operator]
    return centre - down, centre + up


def tray_band(ctx: Context) -> tuple[float, float]:
    """Heights nearer this table's height than a neighbouring size mark's (FR-09)."""
    return height_band(ctx, "table", ctx.table_height_mm)


def check_tray(asm: Assembly, ctx: Context) -> list[CheckResult]:
    """A play tray with a lid (generators/tray.py). FR-09: the play surface and the lid top stay nearer the size
    mark's table height than a neighbouring mark's, and a lid half is light enough for a child to lift off.
    FR-03: the lid carries a lean (or a child sitting) at the middle of its free inner edge, between the supports
    under it (the rim's end strips and the walls of the compartments)."""
    tray = asm.analysis.get("tray") or {}
    lid = tray.get("lid")
    if not lid:
        return []
    cat, c = ctx.cat, ctx.cat.checks["play_tray"]
    out: list[CheckResult] = []
    table = ctx.table_height_mm
    surface, top = tray["surface_mm"], lid["top_mm"]
    drop, wanted = tray["drop_mm"], tray["drop_wanted_mm"]
    tol = c.get("band_tolerance_mm", 0)
    lo, hi = tray_band(ctx)
    lo, hi = lo - tol, hi + tol
    inside = lo - 0.5 <= surface and top <= hi + 0.5
    built = (f"Built {drop} mm below the {table} mm table height for {_ages(ctx)}" if drop
             else f"Built at the {table} mm table height for {_ages(ctx)}")
    if wanted > drop:
        built += f" ({wanted} mm would centre the two surfaces, but the knees need the room)"
    where = (f"{built}, the play surface ({surface:.0f} mm) and the lid top ({top:.0f} mm) "
             + (f"both stay within {lo:.0f}-{hi:.0f} mm, about half a size step either side of its table height."
                if inside else f"do not both stay within {lo:.0f}-{hi:.0f} mm, about half a size step either side: "
                + ("the play surface is nearer the next size down." if surface < lo - 0.5
                   else "the lid top is nearer the next size up.")))
    fix = ""
    if not inside:
        rims = _params_tray(ctx).get("rim_heights_mm", [])
        if wanted > drop:
            fix = ("Shallower aprons or drawers leave knee room to build the table lower; or play with the lid off "
                   "when sitting at it.")
        elif rims and tray["rim_height_mm"] > min(rims):
            fix = f"Choose the {min(rims)} mm rim: with the lid on, both surfaces stay nearer the height for {_ages(ctx)}."
        else:
            fix = "Choose the rim without a lid, or the size for an age group that fits the children better."
    out.append(CheckResult(
        rule=c["rule"], title="Play surface and lid heights", status="pass" if inside else "warn", summary=where,
        measured=f"{surface:.0f} / {top:.0f} mm", limit=f"{lo:.0f}-{hi:.0f} mm", fix=fix,
        focus=[] if inside else list(lid["parts"]), **_meta(cat, "play_tray"),
    ))

    mass, most = lid["mass_kg"], c["lid_max_kg"]
    light = mass <= most
    out.append(CheckResult(
        rule=c["rule"], title="Lid weight", status="pass" if light else "warn",
        summary=(f"Each lid half weighs {mass:.1f} kg: "
                 + ("light enough for a child to lift off and put back alone." if light
                    else f"more than a child lifts off alone ({most:g} kg), so an adult takes the lid off.")),
        measured=f"{mass:.1f} kg", limit=f"at most {most:g} kg",
        fix="" if light else "A shorter or narrower table, or a lighter wood (the Essential tier), makes the halves lighter.",
        focus=[] if light else list(lid["parts"]), **_meta(cat, "play_tray"),
    ))

    body = _body(ctx)
    if body is None or body.body_mass_kg is None:
        return out
    s = cat.checks["top_sag"]
    lean = cat.checks["lean"]["body_share"] * body.body_mass_kg * _g(cat)
    sit = body.body_mass_kg * _g(cat) * cat.checks["sit_on"]["dynamic_factor"] if ctx.spec.sit_on else 0.0
    load, case = (sit, "a child sitting") if sit > lean else (lean, "a lean")
    part = asm.part(lid["parts"][0])
    span, h = lid["span_mm"], part.thickness_mm
    b = min(s["effective_width_mm"], lid["depth_mm"])
    sag = load * span**3 / (48 * _e(cat, part) * b * h**3 / 12)
    use = (load * span / 4) / (b * h**2 / 6) / (_fm(cat, part) / s["strength_factor"])
    limit = span / s["max_ratio"]
    passed = sag <= limit and use <= 1
    walls = len(lid["supports_mm"]) > 2
    out.append(CheckResult(
        rule=s["rule"], title="Lid sag and strength", status="pass" if passed else "fail",
        summary=(f"{case.capitalize()} ({load:.0f} N) at the middle of a lid half's inner edge, {span:.0f} mm between "
                 f"the {'walls and ends' if walls else 'ends of the rim'} under it: the {h:g} mm "
                 f"{part.material.species_name.lower()} lid sags {sag:.1f} mm and uses {use * 100:.0f} % of its "
                 "allowed bending stress."),
        measured=f"{sag:.1f} mm, {use * 100:.0f} % stress", limit=f"at most {limit:.1f} mm (span / {s['max_ratio']}), 100 %",
        fix="" if passed else ("Add compartments (their walls carry the lid nearer the middle), choose a shorter "
                               "table, or play without the lid."),
        focus=[] if passed else list(lid["parts"]), **_meta(cat, "top_sag"),
    ))
    return out


def _params_tray(ctx: Context) -> dict:
    return ctx.template.params.get("tray", {})


def check_edges(asm: Assembly, ctx: Context) -> CheckResult:
    c = ctx.cat.checks["edges"]
    r = ctx.template.edge_radius_mm
    passed = r >= c["min_radius_mm"]
    return CheckResult(
        rule=c["rule"], title="Rounded edges", status="pass" if passed else "fail",
        summary=f"Every edge and corner is rounded to {r:g} mm; the guide shows how.",
        measured=f"{r:g} mm", limit=f"at least {c['min_radius_mm']} mm", **_meta(ctx.cat, "edges"),
    )


def check_holes(asm: Assembly, ctx: Context) -> CheckResult:
    cat, c = ctx.cat, ctx.cat.checks["holes"]
    lo, hi = c["band_mm"]
    used = sorted({j.connection for j in asm.joints})
    open_holes = [(cn, h) for cn in used for h in cat.connections[cn].params.get("holes", []) if h.get("open")]
    bad = [(cn, h) for cn, h in open_holes if lo <= h["d_mm"] <= hi and h["depth_mm"] >= c["max_open_depth_mm"]]
    if bad:
        cn, h = bad[0]
        summary = f"{cat.connections[cn].connection} leaves open {h['d_mm']} mm holes {h['depth_mm']} mm deep."
    elif open_holes:
        ds = ", ".join(sorted({f"{h['d_mm']:g} mm" for _, h in open_holes}))
        summary = f"The only open holes are {ds} across, outside the {lo}-{hi} mm finger band."
    else:
        summary = "All holes are covered by fittings or hidden inside joints."
    return CheckResult(
        rule=c["rule"], title="Finger-safe holes", status="fail" if bad else "pass", summary=summary,
        limit=f"no open {lo}-{hi} mm holes {c['max_open_depth_mm']} mm or deeper",
        fix="Fill or plug the holes." if bad else "", **_meta(cat, "holes"),
    )


def check_screws(asm: Assembly, ctx: Context) -> CheckResult:
    cat, c = ctx.cat, ctx.cat.checks["screws"]
    worst = None
    for j in asm.joints:
        for h in j.hardware:
            if h.length_mm is None or h.into is None:
                continue
            kinds = ("surface",) if h.into == "surface" else ("rail", "panel", "shelf", "front", "drawer")
            receivers = [asm.part(pid) for pid in j.parts if pid in {p.id for p in asm.parts}]
            # a part no thicker than what the screw passes first is the part it passes through
            receivers = [p for p in receivers if p.kind in kinds and p.thickness_mm > (h.through_mm or 0)]
            if not receivers:
                continue
            p = min(receivers, key=lambda p: p.thickness_mm)
            cover = p.thickness_mm - (h.length_mm - (h.through_mm or 0))
            if worst is None or cover < worst[0]:
                worst = (cover, h, p)
    if worst is None:
        return CheckResult(rule=c["rule"], title="Screw tips", status="pass",
                           summary="No screws go into visible parts.", **_meta(cat, "screws"))
    cover, h, p = worst
    passed = cover >= c["min_cover_mm"]
    return CheckResult(
        rule=c["rule"], title="Screw tips", status="pass" if passed else "fail",
        summary=(
            f"The tightest spot: a {h.length_mm:g} mm screw into the {p.thickness_mm} mm {p.name.lower()} "
            f"leaves {cover:g} mm of wood before the far face."
        ),
        measured=f"{cover:g} mm", limit=f"at least {c['min_cover_mm']} mm",
        fix="" if passed else "Use shorter screws.", focus=[p.id] if not passed else [], **_meta(cat, "screws"),
    )


def check_finish(asm: Assembly, ctx: Context) -> CheckResult:
    from .purchase import _hardware_sku

    cat, c = ctx.cat, ctx.cat.checks["finish"]
    found = _hardware_sku(cat.materials.chosen_finish(ctx.spec.finish).component, ctx.shop, cat)
    declared = bool(found) and c["declaration"] in found[1].declared
    name = found[1].name if found else "no finish found"
    return CheckResult(
        rule=c["rule"], title="Finish", status="pass" if declared else "fail",
        summary=f"{name} is {'declared' if declared else 'not declared'} to {c['declaration']}.",
        fix="" if declared else f"Choose a finish declared to {c['declaration']}.", basis="project",
        source="Product page of the finish",
    )


def check_rough(asm: Assembly, ctx: Context) -> CheckResult:
    c = ctx.cat.checks["rough_stock"]
    rough = [p for p in asm.parts if p.stock in c["stock"]]
    return CheckResult(
        rule=c["rule"], title="Smooth timber", status="fail" if rough else "pass",
        summary=("Rough-sawn timber in " + ", ".join(p.label for p in rough)) if rough
        else "Every part is planed or glued board; the guide sands all faces.",
        fix="Use planed timber." if rough else "", focus=[p.id for p in rough], basis="project",
    )


def _role_name(role: str) -> str:
    return role.replace("_", " ")


def thicker_boards(ctx: Context, p: Part) -> list[int]:
    """Thicker boards a person may choose for a part: what the shop sells in its wood and size, within the role's
    choice range (none for a part whose thickness cannot be chosen)."""
    base = ctx.template.roles.get(thickness_base(ctx.template, p.role))
    if base is None or base.thickness_choice_mm is None or ctx.cat.stock_parts[p.stock].category != "Board":
        return []
    sizes = board_thicknesses(ctx.cat, ctx.shop, p.material.species, base.thickness_choice_mm,
                              max(p.length_mm, p.width_mm), min(p.length_mm, p.width_mm))
    return [t for t in sizes if t > p.thickness_mm]


def _thicker_words(ctx: Context, p: Part, noun: str) -> str:
    """", or a thicker top (oak comes 26, 27 or 40 mm thick)": a fix the part pane's Thickness offers."""
    more = thicker_boards(ctx, p)
    if not more:
        return ""
    return f", or a thicker {noun} ({p.material.species_name.lower()} comes {mm_list(more)} mm thick)"


def mm_list(sizes: list[int]) -> str:
    """[26, 27, 40] -> "26, 27 or 40"."""
    words = [str(t) for t in sizes]
    return ", ".join(words[:-1]) + " or " + words[-1] if len(words) > 1 else "".join(words)


def check_thickness(asm: Assembly, ctx: Context) -> CheckResult | None:
    """FR-13: every board thickness the person chose is built as chosen; where the wood is not sold in it (in a
    board that covers the part), the nearest one it is sold in is used and named."""
    # the parts as built (a drawer box is not among the assembly's materials), boards only: a front cut from the
    # aprons' timber keeps the timber's thickness
    chosen = {}
    for r, mm in ctx.spec.thickness.items():
        ps = asm.parts_by_role(r)
        if ps and ctx.cat.stock_parts[ps[0].stock].category == "Board":
            chosen[r] = (mm, max(ps, key=lambda q: q.length_mm * q.width_mm))
    if not chosen:
        return None
    c = ctx.cat.checks["thickness"]
    off = [(role, mm, p) for role, (mm, p) in chosen.items() if p.material.thickness_mm != mm]
    if not off:
        done = ", ".join(f"{_role_name(r)} {mm} mm" for r, (mm, _) in chosen.items())
        return CheckResult(rule=c["rule"], title="Board thickness", status="pass",
                           summary=f"Built as chosen: {done}.", **_meta(ctx.cat, "thickness"))
    parts = []
    for role, mm, p in off:
        m = p.material
        base = ctx.template.roles[thickness_base(ctx.template, role)]
        sold = board_thicknesses(ctx.cat, ctx.shop, m.species, base.thickness_choice_mm or (0, 1000),
                                 max(p.length_mm, p.width_mm), min(p.length_mm, p.width_mm))
        why = ctx.thickness_why.get(role)
        if why:
            parts.append(f"the {_role_name(role)}: {mm} mm chosen, but {why}, so it is {m.thickness_mm} mm")
        else:
            parts.append(f"the {_role_name(role)}: {mm} mm chosen, but {m.species_name.lower()} in this size comes "
                         f"{mm_list(sold)} mm thick here, so it is {m.thickness_mm} mm")
    role, mm, p = off[0]
    return CheckResult(
        rule=c["rule"], title="Board thickness", status="warn",
        summary=f"Not as chosen: {'; '.join(parts)}.", measured=f"{p.material.thickness_mm} mm",
        limit=f"{mm} mm as chosen",
        fix="Choose one of the thicknesses this wood is sold in, or another wood.",
        focus=[q.id for r, _, _ in off for q in asm.parts_by_role(r)], **_meta(ctx.cat, "thickness"),
    )


def check_age(asm: Assembly, ctx: Context) -> CheckResult | None:
    c = ctx.cat.checks["age"]
    mark = ctx.spec.size_mark
    if mark is None:
        return None
    passed = mark >= c["min_size_mark"]
    summary = (
        f"The size for {_ages(ctx)} is within the age range these rules cover." if passed
        else f"The size for {_ages(ctx)} is below the age range these rules cover; "
             "furniture for the youngest children needs rules this project does not have yet."
    )
    return CheckResult(
        rule=c["rule"], title="Age range", status="pass" if passed else "fail", summary=summary,
        limit=f"the size for {_ages(ctx, c['min_size_mark'])} or older", basis="secondary",
        fix="" if passed else f"Choose the size for {_ages(ctx, c['min_size_mark'])} or older.",
    )


def check_own_height(asm: Assembly, ctx: Context) -> CheckResult | None:
    """FR-04: a table or seat sized by age, built at a height of its own, stays nearer its age group's height than a
    neighbouring age group's (half a size step either side)."""
    t, cat, mark, here = ctx.template, ctx.cat, ctx.spec.size_mark, ctx.spec.height_mm
    if not free_height(t) or mark is None or here is None:
        return None
    kind = "seat" if t.height_from == "seat" else "table"
    what = "seat" if kind == "seat" else _noun(ctx)
    k = 0 if kind == "seat" else 1
    age = cat.heights(mark, t)[k]
    lo, hi = height_band(ctx, kind)
    inside = lo - 0.5 <= here <= hi + 0.5
    summary = f"Built {here} mm high instead of {age} mm, the {what} height for {_ages(ctx)}; "
    fix = ""
    if inside:
        summary += f"that stays within {lo:.0f}-{hi:.0f} mm, nearer it than another age group's height."
    else:
        nearer = min(t.size_marks, key=lambda m: abs(cat.heights(m, t)[k] - here))
        if nearer != mark:
            summary += f"that is nearer the height for {_ages(ctx, nearer)} ({cat.heights(nearer, t)[k]} mm)."
            fix = (f"Choose the size for {_ages(ctx, nearer)}, so the {'table' if kind == 'seat' else 'seat'} "
                   f"that goes with it matches too, or a height between {lo:.0f} and {hi:.0f} mm.")
        else:
            summary += f"that is more than half a size step from it ({lo:.0f}-{hi:.0f} mm)."
            fix = f"Choose a height between {lo:.0f} and {hi:.0f} mm."
    return CheckResult(
        rule=cat.checks["own_height"]["rule"], title=f"{what.capitalize()} height for the age",
        status="pass" if inside else "warn", summary=summary, measured=f"{here} mm", limit=f"{lo:.0f}-{hi:.0f} mm",
        fix=fix, **_meta(cat, "own_height"),
    )


def check_pairing(asm: Assembly, ctx: Context) -> CheckResult | None:
    if ctx.spec.size_mark is None or ctx.template.height_from == "free" or not ctx.seat_height_mm:
        return None
    if "height_mm" in ctx.template.controls:
        return CheckResult(rule="FR-04", title="Matching seat", status="info", basis="secondary",
                           summary=f"Use chairs or a bench with a seat about {ctx.seat_height_mm} mm high.")
    if ctx.template.height_from == "seat":
        text = f"Pairs with a table {ctx.table_height_mm} mm high, the height for {_ages(ctx)}."
    else:
        text = f"Use a chair or bench with a {ctx.seat_height_mm} mm seat, the height for {_ages(ctx)}."
    return CheckResult(rule="FR-04", title="Matching seat", status="info", summary=text, basis="secondary")


def _body_or_largest(ctx: Context):
    """The size mark's body data, or the largest size mark's for a piece without one (a shelf)."""
    body = _body(ctx)
    if body is not None and body.body_mass_kg is not None:
        return body
    marks = [m for m in ctx.cat.size_marks.values() if m.body_mass_kg is not None]
    return max(marks, key=lambda m: m.body_mass_kg) if marks else None


def check_custom_loads(asm: Assembly, ctx: Context) -> list[CheckResult]:
    """Own parts that carry something: books or toys (a shelf), a lean (a work surface) or a seated child.

    The part is a beam between the joints that hold it, along a direction its supports lie apart; with all
    supports in one line it is a cantilever. A board held on all sides carries the load the stiffer way, so
    both directions are worked out and the better one counts. Stiffness across the grain is a small share of
    the stiffness along it (custom_parts.yaml e_across_factor), so a board spanning across its grain sags far
    more.
    """
    cat = ctx.cat
    out: list[CheckResult] = []
    for load in asm.analysis.get("custom_loads", []):
        p = asm.part(load["part"])
        sup = load["supports"]
        la, wa, ta = (["x", "y", "z"].index(a) for a in p.axes)
        if ta != 2 or not sup:
            continue  # an upright board: carried in its own plane, nothing to sag
        cands = []
        for axis, other in ((la, wa), (wa, la)):
            pts = sorted(s["at"][axis] for s in sup)
            lo, hi = p.center[axis] - p.size[axis] / 2, p.center[axis] + p.size[axis] / 2
            if pts[-1] - pts[0] >= 10:
                cands.append(_beam(asm, ctx, p, load["carries"], axis, other, "span", pts[-1] - pts[0]))
            else:
                cands.append(_beam(asm, ctx, p, load["carries"], axis, other, "cantilever",
                                   max(pts[0] - lo, hi - pts[-1])))
        cands = [c for c in cands if c is not None]
        if not cands:
            continue
        spans = [c for c in cands if c["kind"] == "span"] or cands
        b = min(spans, key=lambda c: max(c["sag"] / c["limit"] if c["limit"] else math.inf, c["use"]))
        passed = b["sag"] <= b["limit"] and b["use"] <= 1
        grain = "along its grain" if b["axis"] == la else "across its grain"
        L = b["L"]
        where = f"over the {L:.0f} mm between its supports" if b["kind"] == "span" else f"{L:.0f} mm out past its support"
        fix = ""
        if not passed:
            fix = ("Turn it so the grain runs between the supports, " if b["axis"] != la else "") + \
                  "add a support under it, or use a thicker board."
        out.append(CheckResult(
            rule=b["rule"], title=f"{p.name}: sag and strength", status="pass" if passed else "fail",
            summary=(f"{b['what'][0].upper() + b['what'][1:]} on {p.name.lower()} ({p.label}, {p.thickness_mm:g} mm "
                     f"{p.material.species_name.lower()}, spanning {grain}) {where}: it sags {b['sag']:.1f} mm "
                     + (f"({b['limit']:.1f} mm allowed)" if b["sag"] <= b["limit"]
                        else f"(more than the {b['limit']:.1f} mm allowed)")
                     + f" and uses {b['use'] * 100:.0f} % of its allowed bending stress."),
            measured=f"{b['sag']:.1f} mm, {b['use'] * 100:.0f} % stress", limit=f"at most {b['limit']:.1f} mm, 100 %",
            fix=fix, focus=[p.id] if not passed else [], **_meta(cat, b["meta"]),
        ))
    return out


def _beam(asm: Assembly, ctx: Context, p: Any, carries: str, axis: int, other: int, kind: str,
          L: float) -> dict[str, Any] | None:
    """Sag and stress of an own board carrying its load as a beam along `axis` (a span or a cantilever)."""
    cat = ctx.cat
    if L <= 0:
        return None
    la = ["x", "y", "z"].index(p.axes[0])
    across = float(cat.custom_parts.get("e_across_factor", 0.033))
    e = _e(cat, p) * (1.0 if axis == la else across)
    fm = _fm(cat, p) * (1.0 if axis == la else across)
    t = p.thickness_mm
    b_full = p.size[other]
    g = _g(cat)
    if carries == "storage":
        c = cat.checks["shelf_sag"]
        q = c["load_kg_per_m"] * g / 1000  # N/mm along the span
        i = b_full * t**3 / 12
        if kind == "span":
            sag, moment = 5 * q * L**4 / (384 * e * i), q * L**2 / 8
        else:
            sag, moment = q * L**4 / (8 * e * i), q * L**2 / 2
        limit = c["max_mm_per_m"] * (L if kind == "span" else 2 * L) / 1000
        what, meta, b = f"{c['load_kg_per_m']} kg of toys or books per metre", "shelf_sag", b_full
    else:
        body = _body_or_largest(ctx)
        if body is None or body.body_mass_kg is None:
            return None
        c = cat.checks["top_sag"]
        if carries == "sitting":
            P = body.body_mass_kg * g * cat.checks["sit_on"]["dynamic_factor"]
            what = f"a child sitting down ({P:.0f} N)"
        else:
            P = cat.checks["lean"]["body_share"] * body.body_mass_kg * g
            what = f"a lean ({P:.0f} N)"
        b = min(c["effective_width_mm"], b_full)
        i = b * t**3 / 12
        if kind == "span":
            sag, moment = P * L**3 / (48 * e * i), P * L / 4
        else:
            sag, moment = P * L**3 / (3 * e * i), P * L
        limit = (L if kind == "span" else 2 * L) / c["max_ratio"]
        meta = "top_sag"
    stress = moment / (b * t**2 / 6)
    allowed = fm / cat.checks["top_sag"]["strength_factor"]
    return {"axis": axis, "kind": kind, "L": L, "sag": sag, "limit": limit, "what": what, "meta": meta,
            "rule": c["rule"], "use": stress / allowed if allowed else math.inf}


def check_custom_fit(asm: Assembly, ctx: Context) -> CheckResult | None:
    """Own parts and openings that could not be placed after a change: they are left out until fixed."""
    dropped = asm.analysis.get("custom_dropped") or []
    if not dropped:
        return None
    text = "; ".join(f"{d['name']} ({d['kind']} {d['id']}): {d['reason']}" for d in dropped)
    return CheckResult(
        rule="", title="Own parts left out", status="warn",  # no catalog rule: a note about this design
        summary=f"Left out of this design because they no longer fit: {text}.",
        fix="Ask the design team to adjust them, or change the size back.", basis="project",
    )


def check_openings(asm: Assembly, ctx: Context) -> CheckResult | None:
    """SF-17: openings a child's head could pass through but not come back out of."""
    c = ctx.cat.custom_parts.get("head_entrapment")
    cuts = [(p, x) for p in asm.parts if p.outline for x in p.outline.cutouts]
    if not c or not cuts:
        return None
    lo, hi = c["band_mm"]
    reach = ctx.cat.checks["flap_hold"].get("reach_mm", 1000)
    bad = [(p, x) for p, x in cuts if lo <= min(x.length_mm, x.width_mm) <= hi
           and p.center[2] - p.size[2] / 2 <= reach]
    names = ", ".join(f"{x.label or x.id} ({x.length_mm:.0f}{'' if x.shape == 'round' else f' x {x.width_mm:.0f}'} mm)"
                      for _, x in cuts)
    if bad:
        summary = (f"Openings {lo}-{hi} mm across can let a child's head through but not back: {names}. "
                   "Keep the tub or box in it whenever children use the piece, or change its size.")
    else:
        summary = f"The openings ({names}) are outside the {lo}-{hi} mm band where a child's head could get stuck."
    return CheckResult(
        rule=c["rule"], title="Openings and heads", status="warn" if bad else "pass", summary=summary,
        measured=", ".join(f"{min(x.length_mm, x.width_mm):.0f} mm" for _, x in cuts),
        limit=f"not {lo}-{hi} mm unless filled",
        fix=f"Make the opening smaller than {lo} mm or larger than {hi} mm, or keep a tub in it." if bad else "",
        focus=[p.id for p, _ in bad], basis=c.get("basis", ""), source=c.get("source", ""),
    )


def run(asm: Assembly, ctx: Context) -> list[CheckResult]:
    results: list[CheckResult | None] = [
        check_lean(asm, ctx),
        *check_sit_on(asm, ctx),
        check_knee_room(asm, ctx),
        check_leg_room(asm, ctx),
        check_top_sag(asm, ctx),
        check_shelf_sag(asm, ctx),
        check_clothes_rail(asm, ctx),
        check_bed(asm, ctx),
        check_sway(asm, ctx),
        check_storage(asm, ctx),
        check_wall_fixing(asm, ctx),
        check_wall_pull(asm, ctx),
        check_drawer_tip(asm, ctx),
        check_moving_gaps(asm, ctx),
        check_flap_hold(asm, ctx),
        check_flap_load(asm, ctx),
        check_chest_lid(asm, ctx),
        *check_tray(asm, ctx),
        check_edges(asm, ctx),
        check_holes(asm, ctx),
        check_screws(asm, ctx),
        check_finish(asm, ctx),
        check_rough(asm, ctx),
        check_age(asm, ctx),
        check_thickness(asm, ctx),
        check_own_height(asm, ctx),
        check_pairing(asm, ctx),
        *check_custom_loads(asm, ctx),
        check_openings(asm, ctx),
        check_custom_fit(asm, ctx),
    ]
    order = {"fail": 0, "warn": 1, "pass": 2, "info": 3}
    out = [r for r in results if r is not None]
    return sorted(out, key=lambda r: order[r.status])
