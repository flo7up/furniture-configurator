"""ST-02 direct-mount legs (PT-B): thick top, legs on screw-on plates: one in each corner, or wherever the
leg layout puts them (generators/legs.py), since nothing but the plate joins a leg to the top."""
from __future__ import annotations

import math

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber
from . import Context, DesignError, fits_top, height_measurements, leg_corner
from . import legs as layout


def generate(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, W, H = spec.length_mm, spec.width_mm, ctx.height_mm
    inset = spec.leg_inset_mm

    top_m = resolve_board(cat, ctx.shop, "top", ctx.board("top"), ctx.species("top"), L, W)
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

    def plate_yaw(cx: float, cy: float, yaw: float) -> float:
        # In the corners the plate's long side runs along the top's length; in a layout it runs along the
        # edge nearest the leg (square to the line from the centre), so it stays under the top.
        if layout.is_default(ctx) or math.hypot(cx, cy) < 1:
            return yaw
        along = math.degrees(math.atan2(cy, cx)) + 90
        return min((yaw, yaw + 90), key=lambda a: abs(((a - along + 90) % 180) - 90))

    def plate_corners(cx: float, cy: float, yaw: float) -> list[tuple[float, float]]:
        a = math.radians(plate_yaw(cx, cy, yaw))
        c, sn = math.cos(a), math.sin(a)
        return [(cx + c * u - sn * v, cy + sn * u + c * v)
                for u in (-plate_len / 2, plate_len / 2) for v in (-plate_wid / 2, plate_wid / 2)]

    def plate_fits(cx: float, cy: float, yaw: float = 0.0) -> bool:
        return fits_top(ctx, L, W, plate_corners(cx, cy, yaw))

    default = layout.is_default(ctx)
    if default and not plate_fits(fx - s / 2, fy - s / 2):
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
    spots = layout.spots(ctx, L, W, inset, s, frame=False, fits=plate_fits)
    if not default:
        for sp in spots:
            if not plate_fits(sp.x, sp.y, sp.yaw):
                raise DesignError(
                    f"The {plate_len} x {plate_wid} mm mounting plate of leg {sp.label} would stick out past the "
                    "top's edge: move that leg further in (a larger leg inset)."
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
    for sp in spots:
        label, x, y = sp.label, sp.x, sp.y
        r = math.hypot(x, y) or 1.0
        ex, ey = (110 * x / r * math.sqrt(2), 110 * y / r * math.sqrt(2)) if not default else (
            math.copysign(110, x), math.copysign(110, y))
        parts.append(
            Part(
                id=f"leg-{label}", label=f"L{label}", role="legs", name=f"Leg, {sp.where}", material=legs_m,
                length_mm=leg_len, width_mm=s, thickness_mm=s,
                center=(x, y, glide + leg_len / 2), size=(s, s, leg_len), grain="z",
                explode=(ex, ey, -90), yaw_deg=sp.yaw,
            )
        )
        joints.append(
            Joint(
                id=f"plate-{label}", kind="leg_top", connection=mount.connection,
                parts=[f"leg-{label}", "top"], position=(x, y, H - tt - plate_t / 2),
                hardware=ctx.hardware("leg_top"),
                direction=(math.cos(math.radians(plate_yaw(x, y, sp.yaw))),
                           math.sin(math.radians(plate_yaw(x, y, sp.yaw))), 0),
                explode=(ex * 0.18, ey * 0.18, 150),
                params={
                    "plate_size_mm": [plate_len, plate_wid],
                    "plate_thickness_mm": plate_t,
                    "from_long_edge_mm": W / 2 - abs(y),
                    "from_short_edge_mm": L / 2 - abs(x),
                    "from_center_mm": [abs(x), abs(y)],
                    "at_mm": [round(x, 1), round(y, 1)],
                    "yaw_deg": round(plate_yaw(x, y, sp.yaw), 1),
                },
            )
        )
        joints.append(
            Joint(
                id=f"glide-{label}", kind="floor", connection=floor.connection, parts=[f"leg-{label}"],
                position=(x, y, 0), hardware=ctx.hardware("floor"), direction=(0, 0, -1),
                explode=(ex, ey, -160),
            )
        )
    span = layout.longest_side(spots) if not default else 2 * fx - s
    over = layout.overhang(ctx, L, W, spots, s / 2) if not default else None

    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=W, height_mm=H, seat_height_mm=ctx.seat_height_mm,
        materials={"top": top_m, "legs": legs_m},
        measurements=[
            *height_measurements(ctx, H - tt - plate_t, "Knee room under the top"),
            *([
                Measurement("leg_span_x", "Leg span (length)", 2 * fx - s, "Leg centre to leg centre"),
                Measurement("leg_span_y", "Leg span (depth)", 2 * fy - s, "Leg centre to leg centre"),
                Measurement("overhang", f"{t.surface.label} overhang past legs", inset,
                            "at the corners" if (fx, fy) != (L / 2 - inset, W / 2 - inset) else ""),
            ] if default else [
                Measurement("leg_span", "Longest span between legs", span,
                            f"{len(spots)} legs {layout_note(ctx)}, leg centre to leg centre"),
                Measurement("overhang", f"{t.surface.label} overhang past legs", round(over or 0.0),
                            "at the widest place, from the leg faces"),
            ]),
        ],
        notes=[n for n in (cn_mount.kid_notes,) if n],
        analysis={
            "sway_posts": [
                {"part": f"leg-{sp.label}", "free_length_mm": leg_len, "bend_mm": s, "across_mm": s,
                 "joints": [{"connection": mount.connection, "count": 1}]}
                for sp in spots
            ],
            # Only the plates carry the top: it spans between leg centres.
            "top_span_mm": span,
            "top_span_note": "between the leg centres",
            "top_helpers": [],
            **({"top_overhang_mm": over, "legs": layout.summary(spots)} if not default else {}),
        },
    )


def layout_note(ctx: Context) -> str:
    lay = ctx.spec.legs
    if lay is None:
        return ""
    return {"ring": "in a ring", "sides": "along the long sides", "free": "placed freely"}.get(lay.pattern, "")
