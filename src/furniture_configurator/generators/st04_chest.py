"""ST-04 storage bench (BN-C, BN-D): a box of two end panels, front and back walls and a bottom, dowelled and
glued; the seat is the lid.

The lid either lifts off (two strips under it locate it between the end panels) or hangs on a piano hinge with
toy-box lid supports that hold it in any position. A hand hole in each end panel lets air in and carries the
box (SF-16). Dimensions in mm, z up, front is -y.
"""
from __future__ import annotations

import math

from ..assembly import Assembly, Joint, Measurement, Mover, Part
from ..materials import resolve_board, resolve_timber
from . import Context, DesignError, height_measurements
from .fronts import _format, _kg, link, swing


def generate(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, W, H = spec.length_mm, spec.width_mm, ctx.height_mm
    p = t.params
    lid_j = ctx.joint("lid")
    lid_cn = cat.connections[lid_j.connection]
    lp = lid_cn.params
    hinged = lp.get("lid_kind") == "hinged"
    over = p.get("lid_overhang_mm", 12)
    over_back = 0 if hinged else over
    floor_p = ctx.connection_params("floor")
    glide = floor_p.get("glide_height_mm", 0)
    glide_in = floor_p.get("panel_edge_inset_mm", 40)

    lid_m = resolve_board(cat, ctx.shop, "top", ctx.board("top"), ctx.species("top"), L, W)
    tt = lid_m.thickness_mm
    Lb, Wb = L - 2 * over, W - over - over_back  # the box under the lid
    y_box = (over - over_back) / 2  # box centre: shifted back when the lid is flush at the back
    hb = H - tt - glide  # box height: the lid rests on the walls
    ends_m = resolve_board(cat, ctx.shop, "ends", ctx.board("ends"), ctx.species("ends"), math.ceil(hb), math.ceil(Wb))
    te = ends_m.thickness_mm
    inner_l = Lb - 2 * te
    walls_m = resolve_board(cat, ctx.shop, "walls", ctx.board("walls"), ctx.species("walls"),
                            math.ceil(inner_l), math.ceil(hb))
    tw = walls_m.thickness_mm
    inner_w = Wb - 2 * tw
    bottom_m = resolve_board(cat, ctx.shop, "bottom", ctx.board("bottom"), ctx.species("bottom"),
                             math.ceil(inner_l), math.ceil(inner_w))
    tb = bottom_m.thickness_mm
    inner_h = hb - tb
    x_end = Lb / 2 - te / 2
    y_front, y_back = y_box - Wb / 2, y_box + Wb / 2

    surface = t.surface
    parts: list[Part] = [
        Part(
            id="top", label=surface.mark, role="top", name="Lid (the seat)", material=lid_m,
            length_mm=L, width_mm=W, thickness_mm=tt,
            center=(0, 0, H - tt / 2), size=(L, W, tt), grain="x", explode=(0, 0, 260),
        )
    ]
    for label, sx, where in (("1", -1, "left"), ("2", 1, "right")):
        parts.append(
            Part(
                id=f"end-{label}", label=f"E{label}", role="ends", name=f"End panel, {where}", material=ends_m,
                length_mm=hb, width_mm=Wb, thickness_mm=te,
                center=(sx * x_end, y_box, glide + hb / 2), size=(te, Wb, hb), grain="z",
                explode=(sx * 200, 0, 0),
            )
        )
    for label, y, where, sy in (("1", y_front + tw / 2, "front", -1), ("2", y_back - tw / 2, "back", 1)):
        parts.append(
            Part(
                id=f"wall-{label}", label=f"W{label}", role="walls", name=f"Wall, {where}", material=walls_m,
                length_mm=inner_l, width_mm=hb, thickness_mm=tw,
                center=(0, y, glide + hb / 2), size=(inner_l, tw, hb), grain="x", explode=(0, sy * 180, 0),
            )
        )
    parts.append(
        Part(
            id="bottom", label="U", role="bottom", name="Bottom", material=bottom_m,
            length_mm=inner_l, width_mm=inner_w, thickness_mm=tb,
            center=(0, y_box, glide + tb / 2), size=(inner_l, inner_w, tb), grain="x", explode=(0, 0, -120),
        )
    )

    joints: list[Joint] = []
    cn_dowel = cat.connections[ctx.joint("box_corner").connection]
    margin = cn_dowel.params.get("edge_margin_mm", 40)
    n_corner = next((h.qty for h in ctx.hardware("box_corner") if h.component.startswith("dowel")), 3)
    corner_from_top = [margin + (hb - 2 * margin) * k / max(1, n_corner - 1) for k in range(n_corner)]
    for wl, y in (("1", y_front + tw / 2), ("2", y_back - tw / 2)):
        for el, sx in (("1", -1), ("2", 1)):
            joints.append(
                Joint(
                    id=f"dowel-W{wl}-E{el}", kind="box_corner", connection=cn_dowel.id,
                    parts=[f"end-{el}", f"wall-{wl}"], position=(sx * inner_l / 2, y, glide + hb / 2),
                    hardware=ctx.hardware("box_corner"), direction=(sx, 0, 0), explode=(sx * 100, 0, 0),
                    params={"dowels_from_top_mm": corner_from_top},
                )
            )
    spacing = p.get("bottom_dowel_spacing_mm", 200)
    hw_bottom = ctx.hardware("box_bottom")

    def dowels(n: int):
        return [h.model_copy(update={"qty": n}) if h.component.startswith("dowel") else h for h in hw_bottom]

    n_end = max(2, math.ceil(inner_w / spacing))
    n_wall = max(2, math.ceil(inner_l / spacing))
    z_bottom = glide + tb / 2
    for el, sx in (("1", -1), ("2", 1)):
        joints.append(
            Joint(
                id=f"dowel-U-E{el}", kind="box_bottom", connection=cn_dowel.id, parts=[f"end-{el}", "bottom"],
                position=(sx * inner_l / 2, y_box, z_bottom), hardware=dowels(n_end), direction=(sx, 0, 0),
                explode=(sx * 100, 0, -60),
                params={"dowels_from_front_mm": [tw + inner_w * (k + 0.5) / n_end for k in range(n_end)]},
            )
        )
    for wl, y, sy in (("1", y_front + tw, -1), ("2", y_back - tw, 1)):
        joints.append(
            Joint(
                id=f"dowel-U-W{wl}", kind="box_bottom", connection=cn_dowel.id, parts=[f"wall-{wl}", "bottom"],
                position=(0, y, z_bottom), hardware=dowels(n_wall), direction=(0, sy, 0), explode=(0, sy * 100, -60),
                params={"dowels_from_left_mm": [inner_l * (k + 0.5) / n_wall for k in range(n_wall)]},
            )
        )

    # Hand holes: one slot per end panel, high up so air gets in above the toys.
    hh = cat.connections[ctx.joint("hand_hole").connection]
    hp = hh.params
    slot_w, slot_h = hp["width_mm"], hp["height_mm"]
    if slot_w > Wb - 2 * 40:
        raise DesignError(f"The end panels are too narrow for a {slot_w} mm hand hole; choose a deeper bench.")
    band = cat.checks["chest_lid"]["vent_band"] * hb
    from_top = min(hp["from_top_mm"], band - slot_h / 2)
    from_top = max(from_top, hp.get("min_wood_mm", 18) + slot_h / 2)
    vents = []
    for el, sx in (("1", -1), ("2", 1)):
        z = glide + hb - from_top
        joints.append(
            Joint(
                id=f"hand-hole-{el}", kind="hand_hole", connection=hh.id, parts=[f"end-{el}"],
                position=(sx * x_end, y_box, z), hardware=[], direction=(sx, 0, 0), explode=(sx * 200, 0, 0),
                params={"width_mm": slot_w, "height_mm": slot_h, "thickness_mm": te, "from_top_mm": from_top},
            )
        )
        hole = math.pi * (slot_h / 2) ** 2 + (slot_w - slot_h) * slot_h
        vents.append({"part": f"end-{el}", "area_mm2": hole, "x": sx * x_end, "z": z, "width_mm": slot_w,
                      "top_mm": from_top - slot_h / 2, "bottom_mm": from_top + slot_h / 2, "wall_mm": hb})

    # The lid.
    materials = {"top": lid_m, "ends": ends_m, "walls": walls_m, "bottom": bottom_m}
    movers: list[Mover] = []
    lid_kg = _kg(ctx, lid_m, L, W)
    lid_info: dict = {"kind": lp.get("lid_kind", "lift_off"), "mass_kg": lid_kg, "connection": lid_cn.id}
    if hinged:
        cut = Lb - 2 * lp["hinge_margin_mm"]
        length = next((n for n in lp["lengths_mm"] if n >= cut), None)
        if length is None:
            raise DesignError(f"The bench is {L} mm long; the longest piano hinge is {max(lp['lengths_mm'])} mm.")
        hw = [_format(h, length=length) for h in ctx.hardware("lid")]
        joints.append(
            Joint(
                id="lid-hinge", kind="lid", connection=lid_cn.id, parts=["wall-2", "top", "end-1", "end-2"],
                position=(0, y_back, H - tt), hardware=hw, direction=(0, 1, 0), explode=(0, 120, 150),
                params={
                    "hinge_mm": cut, "length_mm": length, "width_mm": lp.get("hinge_width_mm", 32),
                    # one support on the inside of each end panel, folded down under the lid when it is shut
                    # and stretched straight when it is open
                    "links": [_support(sx * (inner_l / 2 - 10), y_back, tw, H - tt, float(lp["opening_deg"]))
                              for sx in (-1, 1)],
                },
            )
        )
        movers.append(
            Mover(
                id="lid", kind="hinge", label="Lid", parts=["top"], joints=[], axis=(-1.0, 0.0, 0.0),
                origin=(0.0, y_back, H - tt), angle_deg=float(lp["opening_deg"]), params={},
            )
        )
        lid_info |= {"holds_any_position": bool(lp.get("holds_any_position", False)), "hinge_cut_mm": cut,
                     "hinge_length_mm": length}
    else:
        cleats_m = resolve_timber(cat, ctx.shop, "cleats", t.roles["cleats"], ctx.species("cleats"),
                                  min_length=math.ceil(inner_w), square=False)
        materials["cleats"] = cleats_m
        play = lp.get("cleat_play_mm", 2)
        cw, ct = cleats_m.width_mm, cleats_m.thickness_mm
        c_len = inner_w - 2 * play
        cleat_ids = []
        for el, sx in (("1", -1), ("2", 1)):
            cx = sx * (inner_l / 2 - play - cw / 2)
            pid = f"cleat-{el}"
            cleat_ids.append(pid)
            parts.append(
                Part(
                    id=pid, label=f"C{el}", role="cleats", name=f"Lid strip, {'left' if sx < 0 else 'right'}",
                    material=cleats_m, length_mm=c_len, width_mm=cw, thickness_mm=ct,
                    center=(cx, y_box, H - tt - ct / 2), size=(cw, c_len, ct), grain="y", explode=(sx * 40, 0, 200),
                )
            )
            n = lp.get("screws_per_cleat", 3)
            joints.append(
                Joint(
                    id=f"lid-cleat-{el}", kind="lid", connection=lid_cn.id, parts=[pid, "top"],
                    position=(cx, y_box, H - tt), hardware=[h.model_copy(update={"qty": n}) for h in ctx.hardware("lid")],
                    direction=(0, 0, 1), explode=(sx * 40, 0, 230),
                    params={"screws_y": [y_box - c_len / 2 + c_len * (k + 0.5) / n for k in range(n)],
                            "from_end_mm": inner_l / 2 - abs(cx) + te + over},
                )
            )
        movers.append(
            Mover(
                id="lid", kind="slide", label="Lid", parts=["top", *cleat_ids],
                joints=[f"lid-cleat-{el}" for el in ("1", "2")], axis=(0.0, 0.0, 1.0),
                travel_mm=float(lp.get("lift_mm", 260)), params={"lift_off": True},
            )
        )
        lid_info |= {"cleats": cleat_ids, "cleat_from_end_mm": over + te + play}

    for el, sx in (("1", -1), ("2", 1)):
        for k, sy in enumerate((-1, 1), 1):
            joints.append(
                Joint(
                    id=f"glide-{el}{k}", kind="floor", connection=ctx.joint("floor").connection, parts=[f"end-{el}"],
                    position=(sx * x_end, y_box + sy * (Wb / 2 - glide_in), 0), hardware=ctx.hardware("floor"),
                    direction=(0, 0, -1), explode=(sx * 200, 0, -100),
                )
            )

    volume = inner_l * inner_w * inner_h / 1e9
    notes = [n for n in (lid_cn.kid_notes, hh.kid_notes) if n]
    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=W, height_mm=H, seat_height_mm=ctx.seat_height_mm,
        materials=materials,
        measurements=[
            *height_measurements(ctx, None, ""),
            Measurement("inside", "Inside height of the box", inner_h,
                        f"{inner_l:.0f} x {inner_w:.0f} mm inside, {volume * 1000:.0f} litres; the lid weighs {lid_kg:.1f} kg"),
        ],
        notes=notes,
        movers=movers,
        analysis={
            # The lid rests on all four walls; across the depth it spans between the front and back walls.
            "top_span_mm": inner_w + tw,
            "top_span_note": "between the front and back walls",
            "chest": {
                "inner_mm": [inner_l, inner_w, inner_h], "volume_m3": volume, "lid": lid_info,
                "vents": vents, "latch": False,
            },
        },
    )


def _support(x: float, y_back: float, tw: float, z_hinge: float, deg: float) -> dict:
    """A toy-box lid support inside an end panel: on the panel near the back wall, on the lid's underside
    further forward; its two arms are as long as the open lid holds them apart."""
    fixed = (x, y_back - tw - 30, z_hinge - 120)
    shut = (x, y_back - tw - 150, z_hinge - 8)
    opened = swing(shut, (0.0, y_back, z_hinge), -1, deg)
    return link("top", "fold", shut, fixed, knee="down", length=math.dist(opened, fixed))
