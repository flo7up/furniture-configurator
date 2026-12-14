"""ST-03 slab (DK-B, BN-B): two solid end panels, a rail bolted between them, the top on slotted angles."""
from __future__ import annotations

import math

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board
from . import Context, DesignError, half_width_at, height_measurements


def generate(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, W, H = spec.length_mm, spec.width_mm, ctx.height_mm
    inset = spec.leg_inset_mm  # top edge to the end panel's outer face
    p = t.params
    side_inset = p["end_side_inset_mm"]
    rh = p["rail_height_mm"]
    rail_back = p.get("rail_position", "back") == "back"
    rail_setback = p.get("rail_setback_mm", 0)

    top_m = resolve_board(cat, ctx.shop, "top", ctx.board("top"), ctx.species("top"), L, W)
    tt = top_m.thickness_mm
    floor_p = ctx.connection_params("floor")
    glide = floor_p.get("glide_height_mm", 0)
    glide_in = floor_p.get("panel_edge_inset_mm", 40)
    end_h = H - tt - glide
    # Under a rounded, round or oval top the panels get narrower where the curve comes in at their outer face.
    end_d = 2 * (half_width_at(ctx, L, W, L / 2 - inset) - side_inset)
    if end_d < 2 * glide_in + 100:
        raise DesignError(
            f"The end panels would be only {max(0, round(end_d))} mm deep under this "
            f"{(spec.top_shape or 'rectangle')} {t.surface.label.lower()}. Set them further in (a larger inset)."
        )
    if end_h <= rh:
        raise DesignError(f"The {t.surface.label.lower()} is too low for a {rh} mm rail under it")
    ends_m = resolve_board(cat, ctx.shop, "ends", ctx.board("ends"), ctx.species("ends"), end_h, end_d)
    te = ends_m.thickness_mm
    rail_len = L - 2 * inset - 2 * te
    if rail_len <= 0:
        raise DesignError("The end panels are set in too far for this length")
    rail_m = resolve_board(cat, ctx.shop, "rail", ctx.board("rail"), ctx.species("rail"), rail_len, rh)
    tr = rail_m.thickness_mm
    cn_bolt = cat.connections[ctx.joint("rail_end").connection]
    min_rail = cn_bolt.params.get("min_rail_thickness_mm", 0)
    if tr < min_rail:
        raise DesignError(f"The rail must be at least {min_rail} mm thick for the connector bolts")

    x_end = L / 2 - inset - te / 2
    y_rail = (end_d / 2 - rail_setback - tr / 2) if rail_back else 0.0
    z_rail = H - tt - rh / 2
    surface = t.surface
    parts: list[Part] = [
        Part(
            id="top", label=surface.mark, role="top", name=surface.label, material=top_m,
            length_mm=L, width_mm=W, thickness_mm=tt,
            center=(0, 0, H - tt / 2), size=(L, W, tt), grain="x", explode=(0, 0, 240),
        )
    ]
    for label, sx, where in (("1", -1, "left"), ("2", 1, "right")):
        parts.append(
            Part(
                id=f"end-{label}", label=f"E{label}", role="ends", name=f"End panel, {where}", material=ends_m,
                length_mm=end_h, width_mm=end_d, thickness_mm=te,
                center=(sx * x_end, 0, glide + end_h / 2), size=(te, end_d, end_h), grain="z",
                explode=(sx * 190, 0, -20),
            )
        )
    rail_name = "Rail, back" if rail_back else "Stretcher, centre"
    parts.append(
        Part(
            id="rail", label="R", role="rail", name=rail_name, material=rail_m,
            length_mm=rail_len, width_mm=rh, thickness_mm=tr,
            center=(0, y_rail, z_rail), size=(rail_len, tr, rh), grain="x",
            explode=(0, 170 if rail_back else 0, 70 if rail_back else 110),
        )
    )

    joints: list[Joint] = []
    margin = cn_bolt.params.get("bolt_edge_margin_mm", 30)
    spacing = max(0.0, rh - 2 * margin)
    for label, sx in (("1", -1), ("2", 1)):
        x_face = sx * (x_end - te / 2)
        joints.append(
            Joint(
                id=f"bolt-{label}", kind="rail_end", connection=cn_bolt.id, parts=[f"end-{label}", "rail"],
                position=(x_face, y_rail, z_rail), hardware=ctx.hardware("rail_end"), direction=(-sx, 0, 0),
                explode=(sx * 120, 0, 40),
                params={
                    "bolt_spacing_mm": spacing,
                    "bolts_z": [z_rail - spacing / 2, z_rail + spacing / 2],
                    "from_top_edge_mm": [rh / 2 - spacing / 2, rh / 2 + spacing / 2],
                    "bolt_y": y_rail,
                },
            )
        )

    fix = ctx.joint("top_fixing")
    cn_fix = cat.connections[fix.connection]
    max_spacing = cn_fix.params.get("max_spacing_mm", 300)
    n_end = max(2, math.ceil(end_d / max_spacing))
    for label, sx in (("1", -1), ("2", 1)):
        x_face = sx * (x_end - te / 2)
        for k in range(n_end):
            y = -end_d / 2 + end_d * (k + 0.5) / n_end
            joints.append(
                Joint(
                    id=f"angle-E{label}-{k + 1}", kind="top_fixing", connection=fix.connection,
                    parts=[f"end-{label}", "top"], position=(x_face, y, H - tt),
                    hardware=ctx.hardware("top_fixing"), direction=(-sx, 0, 0), explode=(sx * 190, 0, 90),
                    params={"from_front_mm": y + end_d / 2},
                )
            )
    n_rail = max(2, math.ceil(rail_len / max_spacing))
    face = y_rail - tr / 2  # angles on the rail's front face
    for k in range(n_rail):
        x = -rail_len / 2 + rail_len * (k + 0.5) / n_rail
        joints.append(
            Joint(
                id=f"angle-R-{k + 1}", kind="top_fixing", connection=fix.connection,
                parts=["rail", "top"], position=(x, face, H - tt),
                hardware=ctx.hardware("top_fixing"), direction=(0, -1, 0),
                explode=(0, (170 if rail_back else 0), 180),
                params={"from_left_mm": x + rail_len / 2},
            )
        )

    floor = ctx.joint("floor")
    for label, sx in (("1", -1), ("2", 1)):
        for k, sy in enumerate((-1, 1), 1):
            joints.append(
                Joint(
                    id=f"glide-{label}{k}", kind="floor", connection=floor.connection, parts=[f"end-{label}"],
                    position=(sx * x_end, sy * (end_d / 2 - glide_in), 0), hardware=ctx.hardware("floor"),
                    direction=(0, 0, -1), explode=(sx * 190, 0, -120),
                )
            )

    span = L - 2 * inset - te
    knee = H - tt if rail_back else None
    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=W, height_mm=H, seat_height_mm=ctx.seat_height_mm,
        materials={"top": top_m, "ends": ends_m, "rail": rail_m},
        measurements=[
            *height_measurements(ctx, knee, "Knee room under the top (rail at the back)"),
            Measurement("inner_width", "Clear width between the end panels", rail_len),
            Measurement("leg_span_x", "End panel span", span, "Panel centre to panel centre"),
            Measurement("overhang", f"{surface.label} overhang past end panels", inset),
        ],
        notes=[n for n in (cn_bolt.kid_notes, cn_fix.kid_notes) if n],
        analysis={
            # Sideways (along the length) the end panels bend about their thin side; the bolted rail and
            # the slotted angles under the top hold them square.
            "sway_posts": [
                {"part": f"end-{lb}", "free_length_mm": H - tt - glide - rh / 2, "bend_mm": te, "across_mm": end_d,
                 "joints": [{"connection": cn_bolt.id, "count": 1, "bolt_spacing_mm": spacing},
                            {"connection": fix.connection, "count": n_end}]}
                for lb in ("1", "2")
            ],
            "top_span_mm": span,
            "top_span_note": "between the end panels",
            # A centre stretcher sits right under the seat and carries it; a back rail does not help
            # a load at the front edge.
            "top_helpers": [] if rail_back else ["rail"],
        },
    )
