"""ST-02 direct-mount legs (PT-B): thick top, four legs on screw-on plates."""
from __future__ import annotations

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber
from . import CORNERS, Context, DesignError, fits_top, height_measurements, leg_corner


def generate(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, W, H = spec.length_mm, spec.width_mm, ctx.height_mm
    inset = spec.leg_inset_mm

    top_m = resolve_board(cat, ctx.shop, "top", t.roles["top"], ctx.species("top"), L, W)
    tt = top_m.thickness_mm
    mount = ctx.joint("leg_top")
    cn_mount = cat.connections[mount.connection]
    plate_len, plate_wid = cn_mount.params.get("plate_size_mm", (0, 0))
    plate_t = cn_mount.params.get("plate_thickness_mm", 0)
    glide = ctx.connection_params("floor").get("glide_height_mm", 0)
    leg_len = H - tt - plate_t - glide

    legs_role = t.roles["legs"]
    legs_m = resolve_timber(
        cat, ctx.shop, "legs", legs_role, ctx.species("legs"),
        min_length=leg_len, square=True, preferred=spec.leg_section_mm or legs_role.preferred_section_mm,
    )
    s = legs_m.width_mm
    fx, fy = leg_corner(ctx, L, W, inset)

    def plate_fits(cx: float, cy: float) -> bool:
        # The plate is centred on the leg with its long side along the top's length.
        return fits_top(ctx, L, W, [(cx + dx * plate_len / 2, cy + dy * plate_wid / 2)
                                    for dx in (-1, 1) for dy in (-1, 1)])

    if not plate_fits(fx - s / 2, fy - s / 2):
        need = inset
        while need < min(L, W) / 2 - s:
            need += 1
            gx, gy = leg_corner(ctx, L, W, need)
            if plate_fits(gx - s / 2, gy - s / 2):
                break
        raise DesignError(
            f"The {plate_len} x {plate_wid} mm mounting plates would stick out past the top's edge. "
            f"Set the leg inset to at least {need} mm."
        )

    parts: list[Part] = [
        Part(
            id="top", label=t.surface.mark, role="top", name=t.surface.label, material=top_m,
            length_mm=L, width_mm=W, thickness_mm=tt,
            center=(0, 0, H - tt / 2), size=(L, W, tt), grain="x", explode=(0, 0, 240),
        )
    ]
    joints: list[Joint] = []
    floor = ctx.joint("floor")
    for label, sx, sy, where in CORNERS:
        x = sx * (fx - s / 2)
        y = sy * (fy - s / 2)
        parts.append(
            Part(
                id=f"leg-{label}", label=f"L{label}", role="legs", name=f"Leg, {where}", material=legs_m,
                length_mm=leg_len, width_mm=s, thickness_mm=s,
                center=(x, y, glide + leg_len / 2), size=(s, s, leg_len), grain="z",
                explode=(sx * 110, sy * 110, -90),
            )
        )
        joints.append(
            Joint(
                id=f"plate-{label}", kind="leg_top", connection=mount.connection,
                parts=[f"leg-{label}", "top"], position=(x, y, H - tt - plate_t / 2),
                hardware=ctx.hardware("leg_top"), direction=(1, 0, 0), explode=(sx * 20, sy * 20, 150),
                params={
                    "plate_size_mm": [plate_len, plate_wid],
                    "plate_thickness_mm": plate_t,
                    "from_long_edge_mm": W / 2 - abs(y),
                    "from_short_edge_mm": L / 2 - abs(x),
                    "from_center_mm": [abs(x), abs(y)],
                },
            )
        )
        joints.append(
            Joint(
                id=f"glide-{label}", kind="floor", connection=floor.connection, parts=[f"leg-{label}"],
                position=(x, y, 0), hardware=ctx.hardware("floor"), direction=(0, 0, -1),
                explode=(sx * 110, sy * 110, -160),
            )
        )

    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=W, height_mm=H, seat_height_mm=ctx.seat_height_mm,
        materials={"top": top_m, "legs": legs_m},
        measurements=[
            *height_measurements(ctx, H - tt - plate_t, "Knee room under the top"),
            Measurement("leg_span_x", "Leg span (length)", 2 * fx - s, "Leg centre to leg centre"),
            Measurement("leg_span_y", "Leg span (depth)", 2 * fy - s, "Leg centre to leg centre"),
            Measurement("overhang", f"{t.surface.label} overhang past legs", inset,
                        "at the corners" if (fx, fy) != (L / 2 - inset, W / 2 - inset) else ""),
        ],
        notes=[n for n in (cn_mount.kid_notes,) if n],
        analysis={
            "sway_posts": [
                {"part": f"leg-{c[0]}", "free_length_mm": leg_len, "bend_mm": s, "across_mm": s,
                 "joints": [{"connection": mount.connection, "count": 1}]}
                for c in CORNERS
            ],
            # Only the plates carry the top: it spans between leg centres.
            "top_span_mm": 2 * fx - s,
            "top_span_note": "between the leg centres",
            "top_helpers": [],
        },
    )
