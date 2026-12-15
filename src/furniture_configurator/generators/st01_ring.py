"""ST-01 leg-and-apron frame with the legs laid out freely (spec.legs): a ring of 3 to 8 legs, rows along the long
sides, or legs where the design assistant puts them.

The legs stand at the corners of a convex ring (generators/legs.py). An apron runs between each pair of
neighbouring legs, so the frame is a polygon: a triangle under a three-legged stool, a pentagon under a round
play table. Each leg is turned so both of its aprons meet a face at the same small angle; the apron ends are sawn
to that angle and glued with dowels drilled square into the leg face. Corner brackets only fit square corners,
so a laid-out frame is always glued (the result says so when the style's own joint was the bracket).

Drawers and the play tray hang on the four-legged frame's front apron and rim; they are refused here (spec.py).
"""
from __future__ import annotations

import math

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber
from . import Context, DesignError, height_measurements
from . import legs as layout


def _dowel_joint(ctx: Context):
    """The style's glued-dowel frame joint: the one it uses, or the alternative it offers."""
    t = ctx.template
    for js in [ctx.joint("leg_frame"), *t.alternatives.get("leg_frame", [])]:
        if "dowel_d_mm" in ctx.cat.connections[js.connection].params:
            return js
    raise DesignError(f"The {t.name} style has no glued frame joint, which legs set at an angle need")


def _span_in_square(q0: tuple[float, float], v: tuple[float, float], c: tuple[float, float], yaw: float,
                    h: float) -> tuple[float, float, int, int] | None:
    """Where the line q0 + t v runs through a square of half size h at c turned by yaw: (t_in, t_out) and the
    local axis (0: x, 1: y) of the face it enters and leaves by."""
    a = math.radians(-yaw)
    ca, sa = math.cos(a), math.sin(a)
    px, py = q0[0] - c[0], q0[1] - c[1]
    lq = (ca * px - sa * py, sa * px + ca * py)
    lv = (ca * v[0] - sa * v[1], sa * v[0] + ca * v[1])
    t_in, t_out, ax_in, ax_out = -math.inf, math.inf, 0, 0
    for k in range(2):
        if abs(lv[k]) < 1e-12:
            if abs(lq[k]) > h:
                return None
            continue
        t1, t2 = (-h - lq[k]) / lv[k], (h - lq[k]) / lv[k]
        lo, hi = min(t1, t2), max(t1, t2)
        if lo > t_in:
            t_in, ax_in = lo, k
        if hi < t_out:
            t_out, ax_out = hi, k
    if t_in > t_out:
        return None
    return t_in, t_out, ax_in, ax_out


def _misfit(u: tuple[float, float], yaw: float, axis: int) -> float:
    """Plan angle between the apron's direction and the normal of the leg face it meets (0: square)."""
    a = math.radians(yaw + (90 if axis == 1 else 0))
    cosang = abs(u[0] * math.cos(a) + u[1] * math.sin(a))
    return math.degrees(math.acos(min(1.0, cosang)))


def generate(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, W, H = spec.length_mm, spec.width_mm, ctx.height_mm
    inset = spec.leg_inset_mm
    setback = t.apron_setback_mm

    top_m = resolve_board(cat, ctx.shop, "top", ctx.board("top"), ctx.species("top"), L, W)
    tt = top_m.thickness_mm
    glide = ctx.connection_params("floor").get("glide_height_mm", 0)
    leg_len = H - tt - glide
    legs_role = t.roles["legs"]
    legs_m = resolve_timber(
        cat, ctx.shop, "legs", legs_role, ctx.species("legs"),
        min_length=leg_len, square=True, preferred=spec.leg_section_mm or legs_role.preferred_section_mm,
    )
    s = legs_m.width_mm
    spots = layout.spots(ctx, L, W, inset, s, frame=True)
    if not layout.convex_ring([(p.x, p.y) for p in spots]):
        raise DesignError(
            "In a frame every leg stands on the outside, with an apron to each neighbour: a leg inside the ring "
            "has nothing to hold it. Move it out to the ring, or choose the screw-on-leg style for legs anywhere."
        )
    sides = layout.ring_sides(spots)
    longest = max(math.hypot(b.x - a.x, b.y - a.y) for a, b in sides)
    aprons_m = resolve_timber(
        cat, ctx.shop, "aprons", t.roles["aprons"], ctx.species("aprons"),
        min_length=math.ceil(longest), square=False, max_thickness=s - setback,
    )
    ah, at = aprons_m.width_mm, aprons_m.thickness_mm
    z_apron = H - tt - ah / 2
    out = s / 2 - setback - at / 2  # apron centre line, out from the line through the leg centres

    dowel_js = _dowel_joint(ctx)
    dowel_cn = cat.connections[dowel_js.connection]
    hw = [h.model_copy(update={"qty": dowel_js.qty.get(h.component, h.qty)}) for h in dowel_cn.hardware]
    hole = (dowel_cn.params.get("holes") or [{}])[0]
    depth = float(hole.get("depth_mm", 19))
    d = float(dowel_cn.params.get("dowel_d_mm", 8))
    # a dowel drilled square into the leg face runs into the sawn apron end at the misfit angle; it must stay
    # inside the apron's thickness with 1 mm to spare
    max_misfit = math.degrees(math.asin(max(0.0, min(1.0, (at / 2 - 1 - d / 2) / depth))))

    parts: list[Part] = [
        Part(
            id="top", label=t.surface.mark, role="top", name=t.surface.label, material=top_m,
            length_mm=L, width_mm=W, thickness_mm=tt,
            center=(0, 0, H - tt / 2), size=(L, W, tt), grain="x", explode=(0, 0, 260),
        )
    ]
    for sp in spots:
        r = math.hypot(sp.x, sp.y) or 1.0
        parts.append(
            Part(
                id=f"leg-{sp.label}", label=f"L{sp.label}", role="legs", name=f"Leg, {sp.where}", material=legs_m,
                length_mm=leg_len, width_mm=s, thickness_mm=s,
                center=(sp.x, sp.y, glide + leg_len / 2), size=(s, s, leg_len), grain="z",
                explode=(210 * sp.x / r, 210 * sp.y / r, -40), yaw_deg=sp.yaw,
            )
        )

    joints: list[Joint] = []
    fix = ctx.joint("top_fixing")
    cn_fix = cat.connections[fix.connection]
    spacing = cn_fix.params.get("max_spacing_mm", 300)
    apron_info = []
    worst_misfit = 0.0
    for k, (a, b) in enumerate(sides, start=1):
        dx, dy = b.x - a.x, b.y - a.y
        dist = math.hypot(dx, dy)
        u = (dx / dist, dy / dist)
        n = (u[1], -u[0])  # outward: the legs run counter-clockwise
        q0 = (a.x + out * n[0], a.y + out * n[1])
        sa = _span_in_square(q0, u, (a.x, a.y), a.yaw, s / 2)
        sb = _span_in_square(q0, u, (b.x, b.y), b.yaw, s / 2)
        if sa is None or sb is None:
            raise DesignError(f"The apron between legs {a.label} and {b.label} misses a leg; set the legs further apart")
        t0, t1 = sa[1], sb[0]
        length = t1 - t0
        if length < 80:
            raise DesignError(f"Legs {a.label} and {b.label} stand too close for an apron between them "
                              f"({length:.0f} mm)")
        cuts = (_misfit(u, a.yaw, sa[3]), _misfit(u, b.yaw, sb[2]))
        worst_misfit = max(worst_misfit, *cuts)
        if max(cuts) > max_misfit + 0.05:
            raise DesignError(
                f"The apron between legs {a.label} and {b.label} meets them at {max(cuts):.0f} degrees: dowels "
                f"drilled square into the leg would break out of the {at} mm apron (at most {max_misfit:.0f} "
                "degrees). Fewer legs in the ring, a round top, or legs set so the corners are nearer square "
                "keep that angle small."
            )
        cut_len = length + at / 2 * (math.tan(math.radians(cuts[0])) + math.tan(math.radians(cuts[1])))
        mid = q0[0] + u[0] * (t0 + t1) / 2, q0[1] + u[1] * (t0 + t1) / 2
        yaw = math.degrees(math.atan2(u[1], u[0]))
        aid = f"apron-{k}"
        where = layout.where_words(mid[0], mid[1], L, W)
        parts.append(
            Part(
                id=aid, label=f"A{k}", role="aprons", name=f"Apron, {where} ({a.label}-{b.label})",
                material=aprons_m, length_mm=round(cut_len, 1), width_mm=ah, thickness_mm=at,
                center=(mid[0], mid[1], z_apron), size=(length, at, ah), grain="x",
                explode=(170 * n[0], 170 * n[1], 30), yaw_deg=yaw, end_cuts_deg=(round(cuts[0], 1), round(cuts[1], 1)),
            )
        )
        apron_info.append({"apron": aid, "legs": [f"leg-{a.label}", f"leg-{b.label}"], "length_mm": round(length, 1),
                           "cut_length_mm": round(cut_len, 1), "end_cuts_deg": [round(c, 1) for c in cuts],
                           "leg_centres_mm": round(dist, 1)})
        for end, sp, tt_end, sign, cut in (("a", a, t0, -1, cuts[0]), ("b", b, t1, 1, cuts[1])):
            pos = (q0[0] + u[0] * tt_end, q0[1] + u[1] * tt_end, z_apron)
            joints.append(
                Joint(
                    id=f"dowels-{sp.label}-{k}", kind="leg_frame", connection=dowel_js.connection,
                    parts=[f"leg-{sp.label}", aid], position=pos, hardware=hw,
                    direction=(sign * u[0], sign * u[1], 0.0), explode=(95 * n[0], 95 * n[1], 30),
                    params={"dowels_from_top_mm": [ah / 4, 3 * ah / 4], "end_cut_deg": round(cut, 1)},
                )
            )
        # slotted angles on the apron's inside face, under the top
        m = max(2, math.ceil(length / spacing))
        for j in range(m):
            along = -length / 2 + length * (j + 0.5) / m
            px = mid[0] + u[0] * along - n[0] * at / 2
            py = mid[1] + u[1] * along - n[1] * at / 2
            joints.append(
                Joint(
                    id=f"clip-A{k}-{j + 1}", kind="top_fixing", connection=fix.connection, parts=[aid, "top"],
                    position=(px, py, H - tt), hardware=ctx.hardware("top_fixing"), direction=(-n[0], -n[1], 0.0),
                    explode=(170 * n[0], 170 * n[1], 140),
                )
            )

    floor = ctx.joint("floor")
    for sp in spots:
        r = math.hypot(sp.x, sp.y) or 1.0
        joints.append(
            Joint(
                id=f"glide-{sp.label}", kind="floor", connection=floor.connection, parts=[f"leg-{sp.label}"],
                position=(sp.x, sp.y, 0), hardware=ctx.hardware("floor"), direction=(0, 0, -1),
                explode=(210 * sp.x / r, 210 * sp.y / r, -110),
            )
        )

    span_side = max(apron_info, key=lambda i: i["leg_centres_mm"])
    over = layout.overhang(ctx, L, W, spots, out + at / 2)
    notes = [n for n in (dowel_cn.kid_notes, cn_fix.kid_notes) if n]
    if ctx.joint("leg_frame").connection != dowel_js.connection:
        notes.append(f"The legs stand at an angle, so the frame is glued with {dowel_cn.connection.lower()}: corner "
                     "brackets only fit square corners.")
    knee = H - tt - ah
    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=W, height_mm=H, seat_height_mm=ctx.seat_height_mm,
        materials={"top": top_m, "legs": legs_m, "aprons": aprons_m},
        measurements=[
            *height_measurements(ctx, knee, "Knee room under the aprons"),
            Measurement("leg_span", "Longest span between legs", span_side["leg_centres_mm"],
                        f"{len(spots)} legs {_pattern_words(ctx)}, leg centre to leg centre"),
            Measurement("overhang", f"{t.surface.label} overhang past the aprons", round(over),
                        "at the widest place" + (f"; apron ends sawn up to {worst_misfit:.0f} degrees off square"
                                                 if worst_misfit > 0.5 else "")),
        ],
        notes=notes,
        analysis={
            "sway_posts": [
                {"part": f"leg-{sp.label}", "free_length_mm": leg_len - ah, "bend_mm": s, "across_mm": s,
                 "joints": [{"connection": dowel_js.connection, "count": 2}]}
                for sp in spots
            ],
            "top_span_mm": span_side["leg_centres_mm"],
            "top_span_note": "between two neighbouring legs, over their apron",
            "top_helpers": [span_side["apron"]],
            "top_overhang_mm": over,
            "legs": layout.summary(spots),
            "ring": apron_info,
        },
    )


def _pattern_words(ctx: Context) -> str:
    lay = ctx.spec.legs
    return {"ring": "in a ring", "sides": "along the long sides", "free": "placed freely"}.get(
        lay.pattern if lay else "", "")
