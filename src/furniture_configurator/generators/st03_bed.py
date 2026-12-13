"""ST-03 panel bed (BD-A): a head and a foot panel, two side rails bolted between them, slats on ledger strips.

The length and width of the spec are the mattress; the frame is a little larger inside. The bed's length runs
along x (head at -x), its width along y. From a set mattress width a centre beam carries the slats in the
middle; it hangs on steel angles between the panels and stands on a foot.
"""
from __future__ import annotations

import math

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber
from . import Context, DesignError


def generate(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    p = t.params
    ML, MW, H = spec.length_mm, spec.width_mm, ctx.height_mm  # mattress, top edge of the side rails
    play = p.get("mattress_play_mm", 10)
    Lr, Wi = ML + play, MW + play  # inside the frame: between the panels, between the rails
    rh = p["rail_height_mm"]
    recess = p.get("mattress_recess_mm", 60)
    glide_p = ctx.connection_params("floor")
    glide = glide_p.get("glide_height_mm", 0)
    if H - rh < 40:
        raise DesignError(f"The side rails are {rh} mm high; the frame must be at least {rh + 40} mm high.")

    rails_m = resolve_board(cat, ctx.shop, "rails", t.roles["rails"], ctx.species("rails"), Lr, rh)
    tr = rails_m.thickness_mm
    cn_bolt = cat.connections[ctx.joint("rail_end").connection]
    if tr < cn_bolt.params.get("min_rail_thickness_mm", 0):
        raise DesignError(f"The side rails must be at least {cn_bolt.params['min_rail_thickness_mm']} mm thick")
    panel_w = Wi + 2 * tr
    head_top = max(p.get("headboard_top_mm", 800), H + 250) if spec.headboard else H
    foot_h, head_h = H - glide, head_top - glide
    ends_m = resolve_board(cat, ctx.shop, "ends", t.roles["ends"], ctx.species("ends"),
                           math.ceil(panel_w), math.ceil(head_h))
    te = ends_m.thickness_mm

    # the ledgers stop short of the panels: the cross dowels of the bolts go into the rails' inside faces there
    led_gap = p.get("ledger_end_gap_mm", 70)
    led_len = Lr - 2 * led_gap
    ledger_m = resolve_timber(cat, ctx.shop, "ledgers", t.roles["ledgers"], ctx.species("ledgers"),
                              min_length=math.ceil(led_len), square=False)
    lh, lt = ledger_m.width_mm, ledger_m.thickness_mm
    slat_len = Wi - 2 * p.get("slat_end_play_mm", 3)
    slats_m = resolve_timber(cat, ctx.shop, "slats", t.roles["slats"], ctx.species("slats"),
                             min_length=math.ceil(slat_len), square=False)
    sw, st = slats_m.width_mm, slats_m.thickness_mm
    z_slat_top = H - recess
    z_ledger_top = z_slat_top - st
    if z_ledger_top - lh < H - rh - 0.5:
        raise DesignError("The ledger strips would hang below the side rails; choose a smaller mattress recess.")

    x_panel = Lr / 2 + te / 2
    y_rail = Wi / 2 + tr / 2
    z_rail = H - rh / 2
    parts: list[Part] = [
        Part(
            id="end-1", label="E1", role="ends", name="Head panel", material=ends_m,
            length_mm=panel_w, width_mm=head_h, thickness_mm=te,
            center=(-x_panel, 0, glide + head_h / 2), size=(te, panel_w, head_h), grain="y", explode=(-260, 0, 0),
        ),
        Part(
            id="end-2", label="E2", role="ends", name="Foot panel", material=ends_m,
            length_mm=panel_w, width_mm=foot_h, thickness_mm=te,
            center=(x_panel, 0, glide + foot_h / 2), size=(te, panel_w, foot_h), grain="y", explode=(260, 0, 0),
        ),
    ]
    for label, sy, where in (("1", -1, "front"), ("2", 1, "back")):
        parts.append(
            Part(
                id=f"rail-{label}", label=f"R{label}", role="rails", name=f"Side rail, {where}", material=rails_m,
                length_mm=Lr, width_mm=rh, thickness_mm=tr,
                center=(0, sy * y_rail, z_rail), size=(Lr, tr, rh), grain="x", explode=(0, sy * 220, 0),
            )
        )
        parts.append(
            Part(
                id=f"ledger-{label}", label=f"G{label}", role="ledgers", name=f"Ledger strip, {where}",
                material=ledger_m, length_mm=led_len, width_mm=lh, thickness_mm=lt,
                center=(0, sy * (Wi / 2 - lt / 2), z_ledger_top - lh / 2), size=(led_len, lt, lh), grain="x",
                explode=(0, sy * 120, -30),
            )
        )

    # slats: as many as keep the gaps (also at the head and the foot) within the limit
    gap_max = p.get("slat_gap_max_mm", 45)
    n = max(2, math.ceil((led_len + gap_max) / (sw + gap_max)))  # the first and the last lie at the ledgers' ends
    gap = (led_len - n * sw) / (n - 1)
    slat_x = [-led_len / 2 + sw / 2 + k * (sw + gap) for k in range(n)]
    for k, x in enumerate(slat_x, 1):
        parts.append(
            Part(
                id=f"slat-{k}", label=f"S{k}", role="slats", name=f"Slat {k}" + (" (head)" if k == 1 else ""),
                material=slats_m, length_mm=slat_len, width_mm=sw, thickness_mm=st,
                center=(x, 0, z_slat_top - st / 2), size=(sw, slat_len, st), grain="y", explode=(0, 0, 200),
            )
        )

    joints: list[Joint] = []
    margin = cn_bolt.params.get("bolt_edge_margin_mm", 30)
    spacing = max(0.0, rh - 2 * margin)
    for el, sx in (("1", -1), ("2", 1)):
        for rl, sy in (("1", -1), ("2", 1)):
            joints.append(
                Joint(
                    id=f"bolt-{el}{rl}", kind="rail_end", connection=cn_bolt.id, parts=[f"end-{el}", f"rail-{rl}"],
                    position=(sx * Lr / 2, sy * y_rail, z_rail), hardware=ctx.hardware("rail_end"),
                    direction=(-sx, 0, 0), explode=(sx * 130, sy * 220, 0),
                    params={
                        "bolt_spacing_mm": spacing,
                        "bolts_z": [z_rail - spacing / 2, z_rail + spacing / 2],
                        "from_top_edge_mm": [rh / 2 - spacing / 2, rh / 2 + spacing / 2],
                        "bolt_y": sy * y_rail,
                        "from_panel_edge_mm": tr / 2,
                        "from_floor_mm": [z_rail - spacing / 2, z_rail + spacing / 2],
                    },
                )
            )

    led = ctx.joint("ledger")
    cn_led = cat.connections[led.connection]
    lp = cn_led.params
    end_d = lp.get("end_distance_mm", 50)
    n_screws = max(2, math.ceil((led_len - 2 * end_d) / lp.get("max_spacing_mm", 150)) + 1)
    screw_x = [-led_len / 2 + end_d + k * (led_len - 2 * end_d) / (n_screws - 1) for k in range(n_screws)]
    screw = next(h for h in ctx.hardware("ledger") if not h.consumable)
    glue = [h for h in ctx.hardware("ledger") if h.consumable]
    for label, sy in (("1", -1), ("2", 1)):
        joints.append(
            Joint(
                id=f"ledger-screws-{label}", kind="ledger", connection=led.connection,
                parts=[f"ledger-{label}", f"rail-{label}"],
                position=(0, sy * (Wi / 2 - lt), z_ledger_top - lh / 2),
                hardware=[screw.model_copy(update={"qty": n_screws}), *glue],
                direction=(0, sy, 0), explode=(0, sy * 120, -30),
                params={"screws_from_end_mm": [round(x + led_len / 2) for x in screw_x], "count": n_screws,
                        "top_below_rail_mm": round(H - z_ledger_top), "from_rail_end_mm": led_gap, "hidden": True},
            )
        )
    slat_j = ctx.joint("slat")
    slat_screw = next(h for h in ctx.hardware("slat") if not h.consumable)
    joints.append(
        Joint(
            id="slat-screws", kind="slat", connection=slat_j.connection,
            parts=[f"slat-{k}" for k in range(1, n + 1)] + ["ledger-1", "ledger-2"],
            position=(0, 0, z_slat_top), hardware=[slat_screw.model_copy(update={"qty": 2 * n, "into": None})],
            direction=(0, 0, -1), explode=(0, 0, 200),
            params={"count": 2 * n, "gap_mm": round(gap, 1), "pitch_mm": round(sw + gap, 1),
                    "from_slat_end_mm": round(lt / 2 - p.get("slat_end_play_mm", 3)) or 7, "hidden": True},
        )
    )

    floor = ctx.joint("floor")
    g_in = p.get("panel_glide_inset_mm", 60)
    glide_y = [-(panel_w / 2 - g_in), panel_w / 2 - g_in] + ([0.0] if panel_w > 1200 else [])
    for el, sx in (("1", -1), ("2", 1)):
        for k, y in enumerate(sorted(glide_y), 1):
            joints.append(
                Joint(
                    id=f"glide-{el}{k}", kind="floor", connection=floor.connection, parts=[f"end-{el}"],
                    position=(sx * x_panel, y, 0), hardware=ctx.hardware("floor"), direction=(0, 0, -1),
                    explode=(sx * 260, 0, -120),
                )
            )

    # a centre beam under a wide mattress: on steel angles between the panels, on a foot in the middle
    materials = {"ends": ends_m, "rails": rails_m, "ledgers": ledger_m, "slats": slats_m}
    beam = None
    if MW >= p.get("beam_from_width_mm", 1000):
        beam_m = resolve_timber(cat, ctx.shop, "beam", t.roles["beam"], ctx.species("beam"),
                                min_length=math.ceil(Lr), square=True)
        s = beam_m.width_mm
        materials["beam"] = beam_m
        z_beam = z_ledger_top - s / 2
        parts.append(
            Part(
                id="beam", label="B", role="beam", name="Centre beam", material=beam_m,
                length_mm=Lr, width_mm=s, thickness_mm=s,
                center=(0, 0, z_beam), size=(Lr, s, s), grain="x", explode=(0, 0, -110),
            )
        )
        cn_angle = ctx.joint("beam_end")
        angle_hw = ctx.hardware("beam_end")
        for el, sx in (("1", -1), ("2", 1)):
            for side, sy in (("a", -1), ("b", 1)):
                # one flange on the panel's face beside the beam, the other along the beam's side
                pt = [sx * Lr / 2, sy * s / 2, z_beam]
                joints.append(
                    Joint(
                        id=f"beam-angle-{el}{side}", kind="beam_end", connection=cn_angle.connection,
                        parts=["beam", f"end-{el}"], position=tuple(pt), hardware=angle_hw,
                        direction=(0, sy, 0), explode=(sx * 130, 0, -110),
                        params={"points": [pt], "flange_a": [0.0, float(sy), 0.0], "flange_b": [-float(sx), 0.0, 0.0],
                                "beam_top_from_floor_mm": round(z_ledger_top)},
                    )
                )
        # feet under the beam, so no span of it is longer than the catalog allows
        n_feet = max(0, math.ceil(Lr / p.get("beam_span_max_mm", 800)) - 1)
        foot_len = z_ledger_top - s - glide
        for k in range(1, n_feet + 1):
            x = -Lr / 2 + k * Lr / (n_feet + 1)
            fid = f"beam-foot-{k}"
            parts.append(
                Part(
                    id=fid, label=f"BF{k}", role="beam", name=f"Foot {k} under the centre beam", material=beam_m,
                    length_mm=foot_len, width_mm=s, thickness_mm=s,
                    center=(x, 0, glide + foot_len / 2), size=(s, s, foot_len), grain="z", explode=(0, 0, -230),
                )
            )
            for side, sx in (("a", -1), ("b", 1)):
                # one flange under the beam beside the foot, the other down the foot's side
                pt = [x + sx * s / 2, 0.0, z_ledger_top - s]
                joints.append(
                    Joint(
                        id=f"beam-foot-angle-{k}{side}", kind="beam_end", connection=cn_angle.connection,
                        parts=[fid, "beam"], position=tuple(pt), hardware=angle_hw,
                        direction=(sx, 0, 0), explode=(0, 0, -170),
                        params={"points": [pt], "flange_a": [float(sx), 0.0, 0.0], "flange_b": [0.0, 0.0, -1.0],
                                "foot": True},
                    )
                )
            joints.append(
                Joint(
                    id=f"glide-beam-{k}", kind="floor", connection=floor.connection, parts=[fid],
                    position=(x, 0, 0), hardware=ctx.hardware("floor"), direction=(0, 0, -1), explode=(0, 0, -300),
                )
            )
        beam = {"part": "beam", "section_mm": s, "span_mm": Lr / (n_feet + 1), "feet": n_feet,
                "end_screws": 2 * 2}  # two angles an end, two screws of each in the panel

    mattress_h = p.get("mattress_height_mm", 180)
    bed = {
        "mattress_mm": [ML, MW], "inside_mm": [Lr, Wi], "slats": n, "slat_gap_mm": gap, "slat_gap_max_mm": gap_max,
        "slat_span_mm": (Wi - 2 * lt) / 2 if beam else Wi - 2 * lt, "slat_part": "slat-1",
        "rail_part": "rail-1", "rail_span_mm": Lr, "ledger_screws": n_screws, "ledger_joint": "ledger-screws-1",
        "beam": beam, "slat_top_mm": z_slat_top, "headboard_mm": head_top - H,
    }
    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=round(Lr + 2 * te), width_mm=round(panel_w), height_mm=round(head_top), seat_height_mm=0,
        materials=materials,
        measurements=[
            Measurement("height", "Frame height (top of the side rails)", H),
            Measurement("slat_top", "Top of the slats", z_slat_top, "the mattress lies on them"),
            Measurement("lying_height", "Lying height", z_slat_top + mattress_h, f"with a {mattress_h} mm mattress"),
            Measurement("inner_length", "Inside the frame, length", Lr, f"mattress {ML} mm"),
            Measurement("inner_width", "Inside the frame, width", Wi, f"mattress {MW} mm"),
            Measurement("under_rails", "Clear under the side rails", H - rh),
            Measurement("slat_gap", f"Gap between the {n} slats", gap, "FR-11"),
        ],
        notes=[x for x in (cn_bolt.kid_notes, cn_led.kid_notes) if x],
        analysis={
            "bed": bed,
            "layout": {"mattress": {"center": [0, 0, z_slat_top + mattress_h / 2], "size": [ML, MW, mattress_h]}},
        },
    )
