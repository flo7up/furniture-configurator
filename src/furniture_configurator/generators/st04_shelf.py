"""ST-04 shelf (SH-A open, SH-B with fronts): two sides, fixed top and bottom shelves and two back rails
dowelled and glued, loose shelves on pins, anchored to the wall.

With fronts (SH-B) every compartment can take doors on cup hinges, a drawer or a flap. The shelves above and
below a front are fixed (dowelled) like the top and bottom ones, so each front fits its opening.
"""
from __future__ import annotations

import math

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber
from . import Context, DesignError, height_measurements
from .fronts import Bay, Drawer, Front, doors, drawer, drawer_measurements, flap, wooden


def _deeper(ctx: Context, lost: float) -> str:
    """The fix when the drawer runners do not fit: the shelf depth these runners need (`lost` mm go to the
    front and a back rail), or the runners that need the least."""
    p = ctx.connection_params("drawer_runner")
    need = (min(p["lengths_mm"]) if "lengths_mm" in p else p["min_length_mm"]) + p.get("depth_extra_mm", 0)
    return (f"Choose a shelf at least {math.ceil(need + lost)} mm deep for these runners, other runners, or wooden "
            "runners (build preference: wood only).")


def compartment_gaps(heights: list[int] | None, n: int, total: float, min_gap: float) -> list[float]:
    """Clear height of each of n compartments, top to bottom: the heights asked for (0 = an equal share of
    what is left), all of them `total` mm together."""
    asked = list(heights or [])
    asked = ([0] * max(0, n - len(asked)) + asked)[-n:]
    fixed = sum(h for h in asked if h > 0)
    free = asked.count(0)
    if free == 0:
        if abs(fixed - total) > 1:
            raise DesignError(
                f"The compartments add up to {fixed:.0f} mm, but there are {total:.0f} mm between the top and the "
                "bottom shelf. Leave one compartment to share out the rest (0), or change a height."
            )
        return [float(h) for h in asked]
    share = (total - fixed) / free
    if share < min_gap:
        room = total - free * min_gap
        raise DesignError(
            f"The compartments with a set height take {fixed:.0f} mm and leave {share:.0f} mm for each of the others; "
            f"a compartment needs {min_gap} mm or more. Together the set ones may take up to {room:.0f} mm."
        )
    return [float(h) if h > 0 else share for h in asked]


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
    fronts = list(spec.fronts or []) if "fronts" in t.controls else []
    fronts = (["open"] * (n - 1 - len(fronts)) + fronts)[-(n - 1):]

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
    n_mid = n - 2
    gap = (z_t - z_b - n_mid * tsh) / (n_mid + 1)
    if gap < min_gap:
        most = max(2, int((z_t - z_b - min_gap) // (min_gap + tsh)) + 2)
        raise DesignError(
            f"{n} shelves leave only {gap:.0f} mm between them. At {H} mm high at most {most} fit "
            f"with {min_gap} mm or more between shelves."
        )
    gaps = compartment_gaps(spec.compartments_mm, n - 1, z_t - z_b - n_mid * tsh, min_gap)

    # Shelf i (from the top) sits between compartment i-1 above it and compartment i below it.
    def is_fixed(i: int) -> bool:
        if i in (1, n):
            return True
        return fronts[i - 2] != "open" or fronts[i - 1] != "open"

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
    zs = [H - tsh / 2]
    zs += [z_t - sum(gaps[:k]) - (k - 0.5) * tsh for k in range(1, n_mid + 1)]
    zs.append(clearance + tsh / 2)
    shelf_ids = []
    fixed_ids = []
    for i, z in enumerate(zs, 1):
        fixed = is_fixed(i)
        where = "top, fixed" if i == 1 else "bottom, fixed" if i == n else "fixed" if fixed else "loose"
        length = inner if fixed else inner - 2 * play
        pid = f"shelf-{i}"
        shelf_ids.append(pid)
        if fixed:
            fixed_ids.append(pid)
        parts.append(
            Part(
                id=pid, label=f"B{i}", role="shelves", name=f"Shelf {i} ({where})", material=shelves_m,
                length_mm=length, width_mm=D, thickness_mm=tsh,
                center=(0, 0, z), size=(length, D, tsh), grain="x",
                explode=(0, 0, 150) if i == 1 else (0, -140, -30) if i == n else (0, -140, 0) if fixed else (0, -230, 0),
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
    for sid in fixed_ids:
        z = zs[shelf_ids.index(sid)]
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
        if sid in fixed_ids:
            continue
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

    # Fronts, one compartment at a time (compartment c lies between shelf c and shelf c + 1).
    drawers: list[Drawer] = []
    built: list[Front] = []
    front_info: list[dict] = []
    materials = {"sides": sides_m, "shelves": shelves_m, "rails": rails_m}
    if any(f != "open" for f in fronts):
        fp = p["fronts"]
        reveal = fp["reveal_mm"]
        # doors and flaps run their grain along their longer side, so a board must cover the larger size lengthwise
        tall = max(g for g, f in zip(gaps, fronts) if f != "open")  # the tallest front sets the board
        front_m = resolve_board(cat, ctx.shop, "fronts", t.roles["fronts"], ctx.species("fronts"),
                                math.ceil(max(inner, tall)), math.ceil(min(inner, tall)))
        materials["fronts"] = front_m
        box_m = bottom_m = strip_m = None
        if "drawer" in fronts:
            deep = max(g for g, f in zip(gaps, fronts) if f == "drawer")
            box_m = resolve_board(cat, ctx.shop, "drawer_box", t.roles["drawer_box"], ctx.species("drawer_box"),
                                  D, math.ceil(deep))
            bottom_m = resolve_board(cat, ctx.shop, "drawer_bottoms", t.roles["drawer_bottoms"],
                                     ctx.species("drawer_bottoms"), 100, 100)
            materials |= {"drawer_box": box_m, "drawer_bottoms": bottom_m}
            if "runners" in t.roles and wooden(ctx.connection_params("drawer_runner")):
                strip_m = resolve_timber(cat, ctx.shop, "runners", t.roles["runners"], ctx.species("runners"),
                                         min_length=math.ceil(D), square=False)
                materials["runners"] = strip_m
        travel = spec.drawer_travel_mm if spec.drawer_travel_mm is not None else ctx.auto.get("drawer_travel_mm")
        n_drawers = fronts.count("drawer")
        for c, kind in enumerate(fronts, 1):
            if kind == "open":
                continue
            above, below = shelf_ids[c - 1], shelf_ids[c]
            z0 = zs[c] + tsh / 2
            z1 = zs[c - 1] - tsh / 2
            # the top back rail sits under the top shelf, at the back of compartment 1
            y_back = D / 2 - (tr if c == 1 else 0)
            bay = Bay(
                index=c, x0=-inner / 2, x1=inner / 2, z0=z0, z1=z1, y_face=-D / 2, y_back=y_back,
                sides=("side-1", "side-2"), above=above, below=below, front_drop=-reveal, reveal=reveal,
                carrier="side", room="the compartment is",
                deeper=_deeper(ctx, front_m.thickness_mm + (tr if c == 1 else 0)),
            )
            if kind == "drawer":
                assert box_m is not None and bottom_m is not None
                bay.name = f"Drawer {c}" if n_drawers > 1 else "Drawer"
                d = drawer(ctx, bay, front_m, box_m, bottom_m, travel, strip_m)
                drawers.append(d)
                parts.extend(d.parts)
                joints.extend(d.joints)
                front_info.append({"compartment": c, "kind": kind, "parts": [pid for pid in d.mover.parts],
                                   "reveal_mm": reveal, "bottom_z": z0 + reveal, "top_z": z1 - reveal,
                                   "mover": d.mover.id})
                continue
            if kind == "doors":
                f = doors(ctx, bay, front_m, str(c))
            elif kind in ("flap_down", "flap_up"):
                f = flap(ctx, bay, front_m, str(c), down=kind == "flap_down")
            else:
                raise DesignError(f"Unknown front {kind}")
            built.append(f)
            parts.extend(f.parts)
            joints.extend(f.joints)
            front_info.append({"compartment": c} | f.info)

    corners = (len(fixed_ids) + len(rails)) * 2
    flaps_down = [f for f in front_info if f["kind"] == "flap_down"]
    measurements = [
        *height_measurements(ctx, None, ""),
        Measurement("inner_width", "Clear width between the sides", inner),
        Measurement(
            "shelf_gap", "Space between shelves", min(gaps),
            (f"{n} shelves, {n - len(fixed_ids)} of them loose" if fronts else f"{n} shelves, {n_mid} of them loose")
            + ("" if max(gaps) - min(gaps) < 1 else
               "; compartments " + ", ".join(f"{g:.0f}" for g in gaps) + " mm, top to bottom"),
        ),
        Measurement("bottom_clearance", "Bottom shelf above the floor", clearance),
        *drawer_measurements(drawers),
    ]
    if flaps_down:
        f = flaps_down[0]
        measurements.append(
            Measurement("flap_desk", "Open flap, top surface", round(f["surface_z"]),
                        f"{f['width_mm']:.0f} x {f['height_mm']:.0f} mm to write or play on")
        )
    notes = [n for n in (cn_dowel.kid_notes, cn_pin.kid_notes, cn_wall.kid_notes) if n]
    for kind in dict.fromkeys(f["kind"] for f in front_info):
        joint = {"doors": "door_hinge", "flap_down": "flap_down", "flap_up": "flap_up"}.get(kind)
        if joint:
            kid = cat.connections[ctx.joint(joint).connection].kid_notes
            if kid and kid not in notes:
                notes.append(kid)

    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=D, height_mm=H, seat_height_mm=0,
        materials=materials,
        measurements=measurements,
        notes=notes,
        analysis={
            # Sideways the frame racks: the glued corners of the fixed shelves and rails resist it.
            "frame": {"height_mm": H, "corners": [{"connection": cn_dowel.id, "count": corners}]},
            "shelf_spans": [{"part": sid, "span_mm": inner, "depth_mm": D} for sid in shelf_ids],
            "anchored": True,
            "pin_heights_mm": pin_heights,
            "shelf_gap_mm": min(gaps),
            "layout": {
                "compartments_mm": [round(g) for g in gaps],
                "compartments_set": list(spec.compartments_mm or [0] * (n - 1)),
                "compartments_total_mm": round(sum(gaps)),
                "min_gap_mm": min_gap,
            },
            "fixed_shelves": fixed_ids,
            "fronts": front_info,
            "drawers": [d.info | {"mover": d.mover.id} for d in drawers],
        },
        movers=[d.mover for d in drawers] + [m for f in built for m in f.movers],
    )
