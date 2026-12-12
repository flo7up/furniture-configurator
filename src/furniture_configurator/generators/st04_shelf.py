"""ST-04 open shelf (SH-A): two sides, fixed top and bottom shelves and two back rails dowelled and glued,
loose shelves on pins, anchored to the wall."""
from __future__ import annotations

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board
from . import Context, DesignError, height_measurements


def generate(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, D, H = spec.length_mm, spec.width_mm, ctx.height_mm
    n = spec.shelves or 2
    p = t.params
    clearance = p["bottom_clearance_mm"]
    rh = p["rail_height_mm"]
    min_gap = p["min_gap_mm"]
    play = p.get("loose_clearance_mm", 0)
    floor_p = ctx.connection_params("floor")
    glide = floor_p.get("glide_height_mm", 0)
    glide_in = floor_p.get("panel_edge_inset_mm", 40)

    sides_m = resolve_board(cat, ctx.shop, "sides", t.roles["sides"], ctx.species("sides"), H - glide, D)
    ts = sides_m.thickness_mm
    inner = L - 2 * ts
    shelves_m = resolve_board(cat, ctx.shop, "shelves", t.roles["shelves"], ctx.species("shelves"), inner, D)
    tsh = shelves_m.thickness_mm
    rails_m = resolve_board(cat, ctx.shop, "rails", t.roles["rails"], ctx.species("rails"), inner, rh)
    tr = rails_m.thickness_mm
    if clearance < rh:
        raise DesignError("The bottom rail does not fit under the bottom shelf")

    z_b = clearance + tsh  # top face of the bottom shelf
    z_t = H - tsh  # underside of the top shelf
    n_loose = n - 2
    gap = (z_t - z_b - n_loose * tsh) / (n_loose + 1)
    if gap < min_gap:
        most = max(2, int((z_t - z_b - min_gap) // (min_gap + tsh)) + 2)
        raise DesignError(
            f"{n} shelves leave only {gap:.0f} mm between them. At {H} mm high at most {most} fit "
            f"with {min_gap} mm or more between shelves."
        )

    parts: list[Part] = []
    for label, sx, where in (("1", -1, "left"), ("2", 1, "right")):
        parts.append(
            Part(
                id=f"side-{label}", label=f"S{label}", role="sides", name=f"Side, {where}", material=sides_m,
                length_mm=H - glide, width_mm=D, thickness_mm=ts,
                center=(sx * (L / 2 - ts / 2), 0, glide + (H - glide) / 2), size=(ts, D, H - glide), grain="z",
                explode=(sx * 170, 0, 0),
            )
        )
    # Shelves numbered from the top: B1 fixed top, B2.. loose, Bn fixed bottom.
    zs = [H - tsh / 2]
    zs += [z_t - k * gap - (k - 0.5) * tsh for k in range(1, n_loose + 1)]
    zs.append(clearance + tsh / 2)
    shelf_ids = []
    for i, z in enumerate(zs, 1):
        fixed = i in (1, len(zs))
        where = "top, fixed" if i == 1 else "bottom, fixed" if i == len(zs) else "loose"
        length = inner if fixed else inner - 2 * play
        pid = f"shelf-{i}"
        shelf_ids.append(pid)
        parts.append(
            Part(
                id=pid, label=f"B{i}", role="shelves", name=f"Shelf {i} ({where})", material=shelves_m,
                length_mm=length, width_mm=D, thickness_mm=tsh,
                center=(0, 0, z), size=(length, D, tsh), grain="x",
                explode=(0, 0, 150) if i == 1 else (0, -140, -30) if i == len(zs) else (0, -230, 0),
            )
        )
    y_rail = D / 2 - tr / 2
    rails = (("1", "top", z_t - rh / 2), ("2", "bottom", clearance - rh / 2))
    for label, where, z in rails:
        parts.append(
            Part(
                id=f"rail-{label}", label=f"R{label}", role="rails", name=f"Back rail, {where}", material=rails_m,
                length_mm=inner, width_mm=rh, thickness_mm=tr,
                center=(0, y_rail, z), size=(inner, tr, rh), grain="x", explode=(0, 160, 0),
            )
        )

    joints: list[Joint] = []
    cn_dowel = cat.connections[ctx.joint("fixed_shelf").connection]
    margin = cn_dowel.params.get("edge_margin_mm", 40)
    for sid in (shelf_ids[0], shelf_ids[-1]):
        z = next(q.center[2] for q in parts if q.id == sid)
        for label, sx in (("1", -1), ("2", 1)):
            joints.append(
                Joint(
                    id=f"dowel-{sid}-{label}", kind="fixed_shelf", connection=cn_dowel.id,
                    parts=[f"side-{label}", sid], position=(sx * inner / 2, 0, z),
                    hardware=ctx.hardware("fixed_shelf"), direction=(sx, 0, 0), explode=(sx * 90, 0, 0),
                    params={"dowels_from_front_mm": [margin, D / 2, D - margin]},
                )
            )
    rail_dowels = next((h.qty for h in ctx.hardware("rail") if h.component.startswith("dowel")), 2)
    for label, _, z in rails:
        for side, sx in (("1", -1), ("2", 1)):
            joints.append(
                Joint(
                    id=f"dowel-rail-{label}-{side}", kind="rail", connection=ctx.joint("rail").connection,
                    parts=[f"side-{side}", f"rail-{label}"], position=(sx * inner / 2, y_rail, z),
                    hardware=ctx.hardware("rail"), direction=(sx, 0, 0), explode=(sx * 90, 120, 0),
                    params={"dowels_from_top_mm": [rh * (k + 0.5) / rail_dowels for k in range(rail_dowels)]},
                )
            )
    cn_pin = cat.connections[ctx.joint("loose_shelf").connection]
    from_front = cn_pin.params.get("from_front_mm", 40)
    pin_heights = []
    for i, sid in enumerate(shelf_ids[1:-1], 2):
        z = zs[i - 1] - tsh / 2  # pins sit under the shelf
        pin_heights.append(z)
        for side, sx in (("1", -1), ("2", 1)):
            for k, y in enumerate((-D / 2 + from_front, D / 2 - from_front), 1):
                joints.append(
                    Joint(
                        id=f"pin-{i}-{side}{k}", kind="loose_shelf", connection=cn_pin.id,
                        parts=[f"side-{side}", sid], position=(sx * inner / 2, y, z),
                        hardware=ctx.hardware("loose_shelf"), direction=(-sx, 0, 0), explode=(sx * 120, -230, 0),
                        params={"height_mm": z},
                    )
                )
    cn_wall = cat.connections[ctx.joint("wall").connection]
    per_unit = cn_wall.params.get("per_unit", 2)
    from_side = p.get("anchor_from_side_mm", 120)
    z_anchor = z_t - rh
    for k in range(per_unit):
        x = -inner / 2 + from_side + (inner - 2 * from_side) * (k / max(1, per_unit - 1))
        joints.append(
            Joint(
                id=f"anchor-{k + 1}", kind="wall", connection=cn_wall.id, parts=["rail-1"],
                position=(x, D / 2, z_anchor), hardware=ctx.hardware("wall"), direction=(0, 1, 0),
                explode=(0, 200, -40), params={"from_left_mm": x + inner / 2},
            )
        )
    for label, sx in (("1", -1), ("2", 1)):
        for k, sy in enumerate((-1, 1), 1):
            joints.append(
                Joint(
                    id=f"glide-{label}{k}", kind="floor", connection=ctx.joint("floor").connection,
                    parts=[f"side-{label}"], position=(sx * (L / 2 - ts / 2), sy * (D / 2 - glide_in), 0),
                    hardware=ctx.hardware("floor"), direction=(0, 0, -1), explode=(sx * 170, 0, -100),
                )
            )

    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=D, height_mm=H, seat_height_mm=0,
        materials={"sides": sides_m, "shelves": shelves_m, "rails": rails_m},
        measurements=[
            *height_measurements(ctx, None, ""),
            Measurement("inner_width", "Clear width between the sides", inner),
            Measurement("shelf_gap", "Space between shelves", gap, f"{n} shelves, {n_loose} of them loose"),
            Measurement("bottom_clearance", "Bottom shelf above the floor", clearance),
        ],
        notes=[n for n in (cn_dowel.kid_notes, cn_pin.kid_notes, cn_wall.kid_notes) if n],
        analysis={
            # Sideways the frame racks: the glued corners of the fixed shelves and rails resist it.
            "frame": {"height_mm": H, "corners": [{"connection": cn_dowel.id, "count": 8}]},
            "shelf_spans": [{"part": sid, "span_mm": inner, "depth_mm": D} for sid in shelf_ids],
            "anchored": True,
            "pin_heights_mm": pin_heights,
            "shelf_gap_mm": gap,
        },
    )
