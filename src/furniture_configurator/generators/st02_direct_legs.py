"""ST-02 direct-mount legs (PT-B): thick top, four legs on screw-on plates."""
from __future__ import annotations

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber, species_order
from . import CORNERS, Context, DesignError


def generate(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, W, H = spec.length_mm, spec.width_mm, ctx.table_height_mm
    inset = spec.leg_inset_mm

    top_m = resolve_board(cat, ctx.shop, "top", t.roles["top"], species_order("top", ctx.tier, spec.species), L, W)
    tt = top_m.thickness_mm
    mount = t.joints["leg_top"]
    cn_mount = cat.connections[mount.connection]
    plate_len, plate_wid = cn_mount.params.get("plate_size_mm", (0, 0))
    plate_t = cn_mount.params.get("plate_thickness_mm", 0)
    glide = ctx.connection_params("floor").get("glide_height_mm", 0)
    leg_len = H - tt - plate_t - glide

    legs_role = t.roles["legs"]
    legs_m = resolve_timber(
        cat, ctx.shop, "legs", legs_role, species_order("legs", ctx.tier, spec.species),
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
            id="top", label="T", role="top", name="Top", material=top_m,
            length_mm=L, width_mm=W, thickness_mm=tt,
            center=(0, 0, H - tt / 2), size=(L, W, tt), grain="x", explode=(0, 0, 240),
        )
    ]
    joints: list[Joint] = []
    floor = t.joints["floor"]
    cn_floor = cat.connections[floor.connection]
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
                hardware=cn_mount.hardware, direction=(1, 0, 0), explode=(sx * 20, sy * 20, 150),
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
                position=(x, y, 0), hardware=cn_floor.hardware, direction=(0, 0, -1),
                explode=(sx * 110, sy * 110, -160),
            )
        )

    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=W, height_mm=H, seat_height_mm=ctx.seat_height_mm,
        materials={"top": top_m, "legs": legs_m},
        measurements=[
            Measurement("table_height", "Table height", H, f"Size mark {spec.size_mark}"),
            Measurement("seat_height", "Matching seat height", ctx.seat_height_mm, "FR-04: same size mark"),
            Measurement("knee_room", "Knee room under the top", H - tt - plate_t, "No apron in the way"),
            Measurement("leg_span_x", "Leg span (length)", L - 2 * inset),
            Measurement("leg_span_y", "Leg span (depth)", W - 2 * inset),
            Measurement("overhang", "Top overhang past legs", inset),
        ],
        notes=[n for n in (cn_mount.kid_notes,) if n],
    )
