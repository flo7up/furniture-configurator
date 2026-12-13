"""ST-01 leg-and-apron frame (PT-A, DK-A, BN-A): four legs, four aprons, top held by slotted angles."""
from __future__ import annotations

import math

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber
from . import CORNERS, Context, DesignError, height_measurements, leg_corner
from .fronts import Bay, Drawer, drawer, drawer_layout, drawer_measurements, drawer_widths, wooden


def bracket_fit(p: dict, s: float, setback: float, at: float, corner: tuple[float, float],
                ends: tuple[tuple[float, float], tuple[float, float]]) -> dict:
    """Where a corner bracket's parts sit (CN-07 style, mm, plan view).

    The bracket's lips sit in the kerfs at `ends` (on the aprons' inside faces); each arm runs flat along its
    apron towards the leg, then the plate crosses the corner. The arms are shortened when needed so the plate
    stays `min_gap_mm` clear of the leg's inside corner: that gap is what lets the nut pull the leg in. The
    hanger bolt stands out of the corner just far enough for the cap nut to tighten without bottoming out.
    """
    reach = p.get("bracket_reach_mm", 50)
    proud = s - setback - at  # how far the leg's inside faces stand past the aprons' inside faces
    room = reach - proud - p.get("min_gap_mm", 5) * math.sqrt(2)
    tab = max(8.0, min(p.get("bracket_tab_mm", 20), room))
    gap = (reach - tab - proud) / math.sqrt(2)
    bolt_out = (gap + p.get("plate_thickness_mm", 2) + p.get("washer_mm", 1.6)
                + p.get("cap_nut_depth_mm", 11) - p.get("nut_clear_mm", 2))
    bolt_in = p.get("bolt_len_mm", 50) - bolt_out
    (ax, ay), (bx, by) = ends
    cx, cy = corner
    # the arm ends where the plate starts: from each kerf `tab` towards the leg, along the apron
    a_in = (ax + math.copysign(tab, cx - ax), ay)
    b_in = (bx, by + math.copysign(tab, cy - by))
    return {
        "leg_corner": [round(cx, 1), round(cy, 1)],
        "tab_ends": [[round(v, 1) for v in a_in], [round(v, 1) for v in b_in]],
        "tab_mm": round(tab, 1),
        "gap_mm": round(gap, 1),
        "bolt_out_mm": round(bolt_out),
        "pilot_depth_mm": math.ceil(bolt_in) + 3,
    }


def generate(ctx: Context) -> Assembly:
    from . import legs, st01_ring

    if not legs.is_default(ctx):
        return st01_ring.generate(ctx)
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, W, H = spec.length_mm, spec.width_mm, ctx.height_mm
    inset = spec.leg_inset_mm
    setback = t.apron_setback_mm

    top_m = resolve_board(cat, ctx.shop, "top", t.roles["top"], ctx.species("top"), L, W)
    tt = top_m.thickness_mm
    glide = ctx.connection_params("floor").get("glide_height_mm", 0)
    leg_len = H - tt - glide

    legs_role = t.roles["legs"]
    legs_m = resolve_timber(
        cat, ctx.shop, "legs", legs_role, ctx.species("legs"),
        min_length=leg_len, square=True, preferred=spec.leg_section_mm or legs_role.preferred_section_mm,
    )
    s = legs_m.width_mm
    # outer corner of the legs: `inset` in from the edges, further in under a rounded, round or oval top
    fx, fy = leg_corner(ctx, L, W, inset)
    long_len = 2 * fx - 2 * s
    short_len = 2 * fy - 2 * s
    if short_len <= 0:
        raise DesignError("The top is too small for these legs and this inset")
    aprons_m = resolve_timber(
        cat, ctx.shop, "aprons", t.roles["aprons"], ctx.species("aprons"),
        min_length=max(long_len, short_len), square=False, max_thickness=s - setback,
    )
    ah, at = aprons_m.width_mm, aprons_m.thickness_mm

    parts: list[Part] = [
        Part(
            id="top", label=t.surface.mark, role="top", name=t.surface.label, material=top_m,
            length_mm=L, width_mm=W, thickness_mm=tt,
            center=(0, 0, H - tt / 2), size=(L, W, tt), grain="x", explode=(0, 0, 260),
        )
    ]
    leg_xy = {}
    for label, sx, sy, where in CORNERS:
        x = sx * (fx - s / 2)
        y = sy * (fy - s / 2)
        leg_xy[label] = (x, y, sx, sy)
        parts.append(
            Part(
                id=f"leg-{label}", label=f"L{label}", role="legs", name=f"Leg, {where}", material=legs_m,
                length_mm=leg_len, width_mm=s, thickness_mm=s,
                center=(x, y, glide + leg_len / 2), size=(s, s, leg_len), grain="z",
                explode=(sx * 150, sy * 150, -40),
            )
        )
    z_apron = H - tt - ah / 2
    y_long = fy - setback - at / 2
    x_short = fx - setback - at / 2
    n_drawers = spec.drawers or 0
    dp = t.params.get("drawers", {})
    # Drawers as deep as the aprons have fronts and bearers of apron stock. Deeper ones hang below the aprons:
    # their fronts and bearers are cut from the drawer-box board, so the bearers carry the runners all the way down.
    dh = spec.drawer_height_mm or ah
    if n_drawers and dh < ah:
        raise DesignError(f"Drawer fronts are at least as high as the aprons ({ah} mm); {dh} mm is set.")
    hanging = n_drawers > 0 and dh > ah
    box_m = None
    if n_drawers:
        y_front0, y_back0 = -(fy - setback), fy - setback - at
        box_m = resolve_board(
            cat, ctx.shop, "drawer_box", t.roles["drawer_box"], ctx.species("drawer_box"),
            runner_room(ctx, y_back0 - y_front0 - at), math.ceil(dh),
        )
    bt = box_m.thickness_mm if hanging and box_m else at  # bearer thickness
    openings = (
        drawer_layout(ctx, long_len, n_drawers, 2 * bt, spec.drawer_width_mm, spec.drawer_align or "center",
                      keep_free=dp.get("knee_zone_mm", 0) + 2 * bt)
        if n_drawers else []
    )
    aprons = [
        ("2", "Apron, right (short)", (x_short, 0), (at, short_len), "y", (170, 0, 30)),
        ("3", "Apron, back (long)", (0, y_long), (long_len, at), "x", (0, 170, 30)),
        ("4", "Apron, left (short)", (-x_short, 0), (at, short_len), "y", (-170, 0, 30)),
    ]
    if not openings:
        aprons.insert(0, ("1", "Apron, front (long)", (0, -y_long), (long_len, at), "x", (0, -170, 30)))
    for label, name, (x, y), (dx, dy), grain, ex in aprons:
        parts.append(
            Part(
                id=f"apron-{label}", label=f"A{label}", role="aprons", name=name, material=aprons_m,
                length_mm=long_len if grain == "x" else short_len, width_mm=ah, thickness_mm=at,
                center=(x, y, z_apron), size=(dx, dy, ah), grain=grain, explode=ex,
            )
        )
    # With drawers the front apron is cut into segments around the openings; the drawer fronts come from
    # the same apron stock, so the grain runs on across the front.
    front_ids = ["apron-1"]
    if openings:
        edges = [-long_len / 2] + [x for o in openings for x in o] + [long_len / 2]
        segs = list(zip(edges[::2], edges[1::2]))
        front_ids = []
        for k, (a, b) in enumerate(segs):
            where = "left" if k == 0 else "right" if k == len(segs) - 1 else "middle"
            sid = f"apron-1{'abcdefgh'[k]}"
            front_ids.append(sid)
            parts.append(
                Part(
                    id=sid, label=f"A1{'abcdefgh'[k]}", role="aprons", name=f"Apron, front {where}",
                    material=aprons_m, length_mm=b - a, width_mm=ah, thickness_mm=at,
                    center=((a + b) / 2, -y_long, z_apron), size=(b - a, at, ah), grain="x", explode=(0, -170, 30),
                )
            )

    joints: list[Joint] = []
    frame = ctx.joint("leg_frame")
    cn_frame = cat.connections[frame.connection]
    reach = cn_frame.params.get("bracket_reach_mm", 50)
    dowelled = "dowel_d_mm" in cn_frame.params  # glued dowels instead of a corner bracket
    dowels_at = [ah / 4, 3 * ah / 4]  # from the aprons' top edge
    for label, sx, sy, _ in CORNERS:
        long_id = (front_ids[0] if sx < 0 else front_ids[-1]) if sy < 0 else "apron-3"
        short_id = "apron-2" if sx > 0 else "apron-4"
        if dowelled:
            for which, apron, pos, d in (
                ("long", long_id, (sx * (fx - s), sy * y_long), (sx, 0, 0)),
                ("short", short_id, (sx * x_short, sy * (fy - s)), (0, sy, 0)),
            ):
                joints.append(
                    Joint(
                        id=f"dowels-{label}-{which}", kind="leg_frame", connection=frame.connection,
                        parts=[f"leg-{label}", apron], position=(pos[0], pos[1], z_apron),
                        hardware=ctx.hardware("leg_frame"), direction=d,
                        explode=(sx * 95, sy * 95, 30), params={"dowels_from_top_mm": dowels_at},
                    )
                )
            continue
        a = (sx * (fx - s - reach), sy * (fy - setback - at))
        b = (sx * (fx - setback - at), sy * (fy - s - reach))
        joints.append(
            Joint(
                id=f"bracket-{label}", kind="leg_frame", connection=frame.connection,
                parts=[f"leg-{label}", long_id, short_id],
                position=((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, z_apron),
                hardware=ctx.hardware("leg_frame"), direction=(sx / math.sqrt(2), sy / math.sqrt(2), 0),
                explode=(sx * 95, sy * 95, 30),
                params={"kerf_from_leg_mm": reach, "ends": [a, b],
                        **bracket_fit(cn_frame.params, s, setback, at, (sx * (fx - s), sy * (fy - s)), (a, b))},
            )
        )

    drawers: list[Drawer] = []
    if openings:
        y_front = -(fy - setback)  # front face of the front aprons
        y_back_in = fy - setback - at  # inside face of the back apron
        bearer_len = y_back_in - (y_front + at)
        ends = ctx.joint("bearer_end")
        assert box_m is not None
        front_m, bearer_m = aprons_m, aprons_m
        if hanging:
            front_m = resolve_board(cat, ctx.shop, "fronts", t.roles["drawer_box"], ctx.species("fronts"),
                                    math.ceil(max(b - a for a, b in openings)), math.ceil(dh))
            bearer_m = box_m
        bottom_m = resolve_board(
            cat, ctx.shop, "drawer_bottoms", t.roles["drawer_bottoms"], ctx.species("drawer_bottoms"),
            100, 100,
        )
        travel = spec.drawer_travel_mm if spec.drawer_travel_mm is not None else ctx.auto.get("drawer_travel_mm")
        strip_m = None
        if "runners" in t.roles and wooden(ctx.connection_params("drawer_runner")):
            strip_m = resolve_timber(
                cat, ctx.shop, "runners", t.roles["runners"], ctx.species("runners"),
                min_length=math.ceil(bearer_len), square=False,
            )
        z_bear = H - tt - dh / 2
        for i, (x0, x1) in enumerate(openings, start=1):
            bearer_ids = []
            for side, bx, sgn in (("left", x0 - bt / 2, -1), ("right", x1 + bt / 2, 1)):
                bid = f"bearer-{i}{side[0]}"
                bearer_ids.append(bid)
                seg = front_ids[i - 1] if sgn < 0 else front_ids[i]
                parts.append(
                    Part(
                        id=bid, label=f"B{i}{side[0].upper()}", role="bearers",
                        name=f"Bearer, drawer {i} {side}" if n_drawers > 1 else f"Bearer, {side}",
                        material=bearer_m, length_mm=bearer_len, width_mm=dh, thickness_mm=bt,
                        center=(bx, y_front + at + bearer_len / 2, z_bear), size=(bt, bearer_len, dh), grain="y",
                        explode=(sgn * 60, 0, -120),
                    )
                )
                face = bx + sgn * bt / 2  # outer face, away from the drawer
                for end, y, other in (("front", y_front + at, seg), ("back", y_back_in, "apron-3")):
                    dy = 1 if end == "front" else -1
                    if "dowel_d_mm" in cat.connections[ends.connection].params:
                        # dowels from the bearer's end grain into the apron's inside face
                        at_, d, params = (bx, y, z_apron), (0, dy, 0), {"dowels_from_top_mm": [ah / 4, 3 * ah / 4]}
                    else:
                        at_, d = (face, y + 20 * dy, z_apron), (sgn, 0, 0)
                        params = {"corner": [face, y], "dx": sgn, "dy": dy}
                    joints.append(
                        Joint(
                            id=f"{bid}-{end}", kind="bearer_end", connection=ends.connection, parts=[bid, other],
                            position=at_, hardware=ctx.hardware("bearer_end"), direction=d,
                            explode=(sgn * 60, 0, -120), params=params,
                        )
                    )
            bay = Bay(
                index=i, x0=x0, x1=x1, z0=H - tt - dh, z1=H - tt, y_face=y_front, y_back=y_back_in,
                sides=(bearer_ids[0], bearer_ids[1]), above="top",
                front_drop=t.params["drawers"]["reveal_mm"], reveal=t.params["drawers"]["reveal_mm"],
            )
            d = drawer(ctx, bay, front_m, box_m, bottom_m, travel, strip_m)
            drawers.append(d)
            parts.extend(d.parts)
            joints.extend(d.joints)

    fix = ctx.joint("top_fixing")
    cn_fix = cat.connections[fix.connection]
    spacing = cn_fix.params.get("max_spacing_mm", 300)
    for p in parts:
        if p.role not in ("aprons", "bearers"):
            continue
        if p.role == "aprons" and p.id in front_ids and len(front_ids) > 1 and p.length_mm < spacing:
            continue  # short front segments: the corner bracket and the bearer behind hold them
        n = max(2, math.ceil(p.length_mm / spacing))
        along_x = p.grain == "x"
        inward = -1 if (p.center[1] if along_x else p.center[0]) > 0 else 1
        if p.role == "bearers":
            inward = 1 if p.id.endswith("l") else -1
            inward = -inward  # slotted angles go on the outer face; the runner takes the inner one
        for k in range(n):
            u = -p.length_mm / 2 + p.length_mm * (k + 0.5) / n
            face = (p.center[1] if along_x else p.center[0]) + inward * p.thickness_mm / 2
            pos = (u, face, H - tt) if along_x else (face, u, H - tt)
            direction = (0, inward, 0) if along_x else (inward, 0, 0)
            joints.append(
                Joint(
                    id=f"clip-{p.label}-{k + 1}", kind="top_fixing", connection=fix.connection,
                    parts=[p.id, "top"], position=pos, hardware=ctx.hardware("top_fixing"), direction=direction,
                    explode=(p.explode[0], p.explode[1], p.explode[2] + 110),
                )
            )

    floor = ctx.joint("floor")
    for label, (x, y, sx, sy) in leg_xy.items():
        joints.append(
            Joint(
                id=f"glide-{label}", kind="floor", connection=floor.connection, parts=[f"leg-{label}"],
                position=(x, y, 0), hardware=ctx.hardware("floor"), direction=(0, 0, -1),
                explode=(sx * 150, sy * 150, -110),
            )
        )

    # Knee room: under the aprons, or under the drawers where they reach into the middle of the front, where
    # knees go when sitting at it (params.drawers.knee_zone_mm wide).
    knee = H - tt - ah
    knee_note = "Knee room under the aprons"
    if drawers:
        reveal = t.params["drawers"]["reveal_mm"]
        zone = dp.get("knee_zone_mm", 0) / 2
        in_zone = any(a - bt < zone and b + bt > -zone for a, b in openings)
        knee = H - tt - (dh if in_zone else ah) - reveal
        if hanging and in_zone:
            knee_note = "Knee room under the drawers"
    top_note = "between the legs, over the front apron"
    top_span, helpers = 2 * fx - s, [front_ids[0]] if not drawers else []
    if drawers:
        top_span = max(b - a for a, b in openings) + 2 * at
        top_note = "over the drawer opening, between the bearers"
    asm = Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=W, height_mm=H, seat_height_mm=ctx.seat_height_mm,
        materials={"top": top_m, "legs": legs_m, "aprons": aprons_m},
        measurements=[
            *height_measurements(ctx, knee, knee_note),
            Measurement("leg_span_x", "Leg span (length)", 2 * fx - s, "Leg centre to leg centre"),
            Measurement("leg_span_y", "Leg span (depth)", 2 * fy - s, "Leg centre to leg centre"),
            Measurement("overhang", f"{t.surface.label} overhang past legs", inset,
                        "at the corners" if (fx, fy) != (L / 2 - inset, W / 2 - inset) else ""),
            *drawer_measurements(drawers),
        ],
        notes=[n for n in (cn_frame.kid_notes, cn_fix.kid_notes) if n],
        analysis={
            # Legs sway below the aprons; above it the aprons clamp them.
            "sway_posts": [
                {"part": f"leg-{c[0]}", "free_length_mm": leg_len - ah, "bend_mm": s, "across_mm": s,
                 "joints": [{"connection": frame.connection, "count": 1}]}
                for c in CORNERS
            ],
            # A load at the front edge sits over the front apron, which carries it with the top between
            # the legs (one-way beam, top strip plus apron, not glued so not composite).
            "top_span_mm": top_span,
            "top_span_note": top_note,
            "top_helpers": helpers,
            "drawers": [d.info | {"mover": d.mover.id} for d in drawers],
            "layout": _layout(ctx, long_len, 2 * bt, ah, dh, drawers) if n_drawers else {},
        },
        movers=[d.mover for d in drawers],
    )
    return asm


def _layout(ctx: Context, span: float, min_middle: float, ah: float, dh: float, drawers: list[Drawer]) -> dict:
    """What the designer's drawer controls may offer for this piece: the front widths the drawers can have
    side by side, the heights (from the aprons down to the catalog's limit) and what they came out as."""
    t = ctx.template
    n = ctx.spec.drawers or 0
    lo, hi = drawer_widths(ctx, span, n, min_middle)
    lim_h = t.limits.get("drawer_height_mm", (ah, ah))
    reveal = t.params["drawers"]["reveal_mm"]
    return {
        "drawer_width_mm": [lo, hi],
        "drawer_height_mm": [math.ceil(ah), max(math.ceil(ah), lim_h[1])],
        "front_width_mm": round(drawers[0].info["front_w"]) if drawers else None,
        "front_height_mm": round(dh),
        "drawer_align": ctx.spec.drawer_align or "center",
        "reveal_mm": reveal,
    }


def runner_room(ctx: Context, behind_front: float) -> int:
    """Board length the drawer sides need: the runner that fits behind the front (front thickness included)."""
    from .fronts import runner_length

    return runner_length(ctx, behind_front)
