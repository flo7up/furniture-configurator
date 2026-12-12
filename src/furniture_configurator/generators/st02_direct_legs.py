"""ST-02 direct-mount legs (PT-B): thick top, four legs on screw-on plates."""
from __future__ import annotations

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber
from . import CORNERS, Context, DesignError, height_measurements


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
    # The plate is centred on the leg with its long side along the top's length.
    if inset + s / 2 < plate_len / 2 or inset + s / 2 < plate_wid / 2:
        need = int(max(plate_len, plate_wid) / 2 - s / 2 + 0.999)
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
        x = sx * (L / 2 - inset - s / 2)
        y = sy * (W / 2 - inset - s / 2)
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
            Measurement("leg_span_x", "Leg span (length)", L - 2 * inset - s, "Leg centre to leg centre"),
            Measurement("leg_span_y", "Leg span (depth)", W - 2 * inset - s, "Leg centre to leg centre"),
            Measurement("overhang", f"{t.surface.label} overhang past legs", inset),
        ],
        notes=[n for n in (cn_mount.kid_notes,) if n],
        analysis={
            "sway_posts": [
                {"part": f"leg-{c[0]}", "free_length_mm": leg_len, "bend_mm": s, "across_mm": s,
                 "joints": [{"connection": mount.connection, "count": 1}]}
                for c in CORNERS
            ],
            # Only the plates carry the top: it spans between leg centres.
            "top_span_mm": L - 2 * inset - s,
            "top_span_note": "between the leg centres",
            "top_helpers": [],
        },
    )
