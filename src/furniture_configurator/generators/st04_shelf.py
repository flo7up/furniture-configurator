"""ST-04 carcass (shelves SH-A and SH-B, cabinets CB): two sides, fixed top and bottom shelves and two back
rails dowelled and glued, loose shelves on pins, anchored to the wall.

With fronts every compartment can take doors on cup hinges, a drawer or a flap. The shelves above and below a
front are fixed (dowelled) like the top and bottom ones, so each front fits its opening.

With columns, upright dividers stand between the top and the bottom shelf (dowelled into both), each on a foot
that carries its load to the floor, and every column has its own shelves and fronts. Behind doors a
compartment can hold loose shelves (set back so the hinges clear) or a clothes rail.
"""
from __future__ import annotations

import math

from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import resolve_board, resolve_timber
from ..spec import per_column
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
    k = spec.columns or 1
    p = t.params
    clearance = p["bottom_clearance_mm"]
    rh = p["rail_height_mm"]
    min_gap = p["min_gap_mm"]
    play = p.get("loose_clearance_mm", 0)
    floor_p = ctx.connection_params("floor")
    glide = floor_p.get("glide_height_mm", 0)
    glide_in = floor_p.get("panel_edge_inset_mm", 40)
    rows = n - 1
    has_fronts = "fronts" in t.controls
    col_fronts = per_column(spec.fronts if has_fronts else [], rows, k, "open")
    col_inside = per_column(spec.inside if "inside" in t.controls else [], rows, k, "none")
    fronts = col_fronts[0]  # single column: the list as before

    sides_m = resolve_board(cat, ctx.shop, "sides", t.roles["sides"], ctx.species("sides"), H - glide, D)
    ts = sides_m.thickness_mm
    inner = L - 2 * ts
    shelves_m = resolve_board(cat, ctx.shop, "shelves", t.roles["shelves"], ctx.species("shelves"), inner, D)
    tsh = shelves_m.thickness_mm
    foot_h = clearance - glide
    rails_m = resolve_board(cat, ctx.shop, "rails", t.roles["rails"], ctx.species("rails"), inner,
                            math.ceil(max(rh, foot_h)) if k > 1 else rh)
    tr = rails_m.thickness_mm
    if clearance < rh:
        raise DesignError("The bottom rail does not fit under the bottom shelf")
    # columns: dividers as thick as the sides share out the clear width
    wc = (inner - (k - 1) * ts) / k
    min_col = p.get("min_column_mm", 200)
    if k > 1 and wc < min_col:
        most = max(1, int((inner + ts) // (min_col + ts)))
        raise DesignError(
            f"{k} columns would each be {wc:.0f} mm wide inside; a column needs {min_col} mm or more. "
            f"At {L} mm wide at most {most} fit."
        )
    col_x = [(-inner / 2 + j * (wc + ts), -inner / 2 + j * (wc + ts) + wc) for j in range(k)]
    suffix = lambda j: "" if j == 0 else "abcdefgh"[j]  # column 1 keeps the plain ids
    col_name = (lambda j: "") if k == 1 else (
        lambda j: (", left column" if j == 0 else ", right column" if j == k - 1 else ", middle column"))
    carriers = ["side-1"] + [f"divider-{j}" for j in range(1, k)] + ["side-2"]  # uprights, left to right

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
    def is_fixed(i: int, j: int = 0) -> bool:
        if i in (1, n):
            return True
        return col_fronts[j][i - 2] != "open" or col_fronts[j][i - 1] != "open"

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
    # Dividers stand between the top and the bottom shelf and stop at the top back rail's front face.
    div_d = D - tr
    for j in range(1, k):
        x = col_x[j][0] - ts / 2
        where = "" if k == 2 else (", left" if j == 1 else ", right") if k == 3 else f" {j}"
        parts.append(
            Part(
                id=f"divider-{j}", label=f"V{j}", role="sides", name=f"Divider{where}", material=sides_m,
                length_mm=z_t - z_b, width_mm=div_d, thickness_mm=ts,
                center=(x, -tr / 2, (z_t + z_b) / 2), size=(ts, div_d, z_t - z_b), grain="z",
                explode=(0, -60, 0),
            )
        )
    zs = [H - tsh / 2]
    zs += [z_t - sum(gaps[:m]) - (m - 0.5) * tsh for m in range(1, n_mid + 1)]
    zs.append(clearance + tsh / 2)
    shelf_ids: list[str] = []  # column 1's shelves, top to bottom (the top and bottom ones run the full width)
    fixed_ids: list[str] = []
    shelf_at: dict[tuple[int, int], str] = {}  # (shelf number, column) -> part id
    spans: list[dict] = []
    for i, z in enumerate(zs, 1):
        full = i in (1, n)
        for j in range(1 if full else k):
            fixed = is_fixed(i, j)
            where = "top, fixed" if i == 1 else "bottom, fixed" if i == n else "fixed" if fixed else "loose"
            width = inner if full else wc
            length = width if fixed else width - 2 * play
            pid = f"shelf-{i}{suffix(j)}"
            if j == 0:
                shelf_ids.append(pid)
            if fixed:
                fixed_ids.append(pid)
            for jj in (range(k) if full else (j,)):
                shelf_at[(i, jj)] = pid
            xm = 0.0 if full else (col_x[j][0] + col_x[j][1]) / 2
            parts.append(
                Part(
                    id=pid, label=f"B{i}{suffix(j)}", role="shelves",
                    name=f"Shelf {i}{'' if full else col_name(j)} ({where})", material=shelves_m,
                    length_mm=length, width_mm=D, thickness_mm=tsh,
                    center=(xm, 0, z), size=(length, D, tsh), grain="x",
                    explode=(0, 0, 150) if i == 1 else (0, -140, -30) if i == n else (0, -140, 0) if fixed else (0, -230, 0),
                )
            )
            spans.append({"part": pid, "span_mm": wc if k > 1 else inner, "depth_mm": D})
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
    # A foot under every divider carries its load to the floor: a board on edge from the front (set back)
    # to the bottom back rail, dowelled up into the bottom shelf.
    foot_back = p.get("plinth_setback_mm", 30)
    foot_len = D - foot_back - tr
    feet: list[Part] = []
    for j in range(1, k):
        x = col_x[j][0] - ts / 2
        feet.append(
            Part(
                id=f"foot-{j}", label=f"P{j}", role="rails", name="Foot under the divider" if k == 2 else f"Foot under divider {j}",
                material=rails_m, length_mm=foot_len, width_mm=foot_h, thickness_mm=tr,
                center=(x, -D / 2 + foot_back + foot_len / 2, glide + foot_h / 2), size=(tr, foot_len, foot_h),
                grain="y", explode=(0, -60, -120),
            )
        )
    parts.extend(feet)

    joints: list[Joint] = []
    cn_dowel = cat.connections[ctx.joint("fixed_shelf").connection]
    margin = cn_dowel.params.get("edge_margin_mm", 40)
    stagger = p.get("dowel_stagger_mm", 32)  # dowels into the two faces of a divider must not meet
    for sid in fixed_ids:
        i = int(sid.split("-")[1].rstrip("abcdefgh"))
        j = "abcdefgh".index(sid[-1]) if sid[-1].isalpha() else 0
        z = zs[i - 1]
        full = i in (1, n)
        x0, x1 = (-inner / 2, inner / 2) if full else col_x[j]
        left, right = ("side-1", "side-2") if full else (carriers[j], carriers[j + 1])
        for label, sx, x, carrier in (("1", -1, x0, left), ("2", 1, x1, right)):
            # the right-hand face of a divider (a shelf's left end) gets its dowels further back
            shift = stagger if carrier.startswith("divider") and sx < 0 else 0
            depth = div_d if carrier.startswith("divider") else D
            joints.append(
                Joint(
                    id=f"dowel-{sid}-{label}", kind="fixed_shelf", connection=cn_dowel.id,
                    parts=[carrier, sid], position=(x, 0, z),
                    hardware=ctx.hardware("fixed_shelf"), direction=(sx, 0, 0), explode=(sx * 90, 0, 0),
                    params={"dowels_from_front_mm": [margin + shift, D / 2 + shift, depth - margin - (stagger - shift if carrier.startswith("divider") else 0)]},
                )
            )
    if k > 1:
        div_hw = ctx.hardware("divider")
        div_cn = ctx.joint("divider").connection
        for j in range(1, k):
            x = col_x[j][0] - ts / 2
            for end, z, sz, other in (("top", z_t, 1, "shelf-1"), ("bottom", z_b, -1, f"shelf-{n}")):
                joints.append(
                    Joint(
                        id=f"dowel-divider-{j}-{end}", kind="divider", connection=div_cn,
                        parts=[other, f"divider-{j}"], position=(x, -tr / 2, z), hardware=div_hw,
                        direction=(0, 0, sz), explode=(0, -60, sz * 60),
                        params={"dowels_from_front_mm": [margin, div_d / 2, div_d - margin], "from_left_mm": x + inner / 2},
                    )
                )
            joints.append(
                Joint(
                    id=f"dowel-foot-{j}", kind="divider", connection=div_cn,
                    parts=[f"shelf-{n}", f"foot-{j}"], position=(x, feet[j - 1].center[1], clearance), hardware=div_hw,
                    direction=(0, 0, 1), explode=(0, -60, -90),
                    params={"dowels_from_front_mm": [foot_back + margin, foot_back + foot_len / 2, foot_back + foot_len - margin],
                            "from_left_mm": x + inner / 2, "foot": True},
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
                    params={"dowels_from_top_mm": [rh * (m + 0.5) / rail_dowels for m in range(rail_dowels)]},
                )
            )
    cn_pin = cat.connections[ctx.joint("loose_shelf").connection]
    from_front = cn_pin.params.get("from_front_mm", 40)
    pin_heights: list[float] = []

    def pins(sid: str, tag: str, j: int, z: float, y0: float, y1: float) -> None:
        """Four pins under a loose shelf in column j, `from_front` in from its front and back edge."""
        if z not in pin_heights:
            pin_heights.append(z)
        for side, sx, x, carrier in (("1", -1, col_x[j][0], carriers[j]), ("2", 1, col_x[j][1], carriers[j + 1])):
            for m, y in enumerate((y0 + from_front, y1 - from_front), 1):
                joints.append(
                    Joint(
                        id=f"pin-{tag}-{side}{m}", kind="loose_shelf", connection=cn_pin.id,
                        parts=[carrier, sid], position=(x, y, z),
                        hardware=ctx.hardware("loose_shelf"), direction=(-sx, 0, 0), explode=(sx * 120, -230, 0),
                        params={"height_mm": z},
                    )
                )

    for j in range(k):
        for i in range(2, n):
            sid = f"shelf-{i}{suffix(j)}"
            if sid in fixed_ids:
                continue
            # a loose shelf beside a divider stops at the divider's back edge, where its back pins sit
            pins(sid, f"{i}{suffix(j)}", j, zs[i - 1] - tsh / 2, -D / 2, D / 2 - (tr if k > 1 else 0))
    cn_wall = cat.connections[ctx.joint("wall").connection]
    per_unit = cn_wall.params.get("per_unit", 2)
    from_side = p.get("anchor_from_side_mm", 120)
    z_anchor = z_t - rh
    for m in range(per_unit):
        x = -inner / 2 + from_side + (inner - 2 * from_side) * (m / max(1, per_unit - 1))
        joints.append(
            Joint(
                id=f"anchor-{m + 1}", kind="wall", connection=cn_wall.id, parts=["rail-1"],
                position=(x, D / 2, z_anchor), hardware=ctx.hardware("wall"), direction=(0, 1, 0),
                explode=(0, 200, -40), params={"from_left_mm": x + inner / 2},
            )
        )
    for label, sx in (("1", -1), ("2", 1)):
        for m, sy in enumerate((-1, 1), 1):
            joints.append(
                Joint(
                    id=f"glide-{label}{m}", kind="floor", connection=ctx.joint("floor").connection,
                    parts=[f"side-{label}"], position=(sx * (L / 2 - ts / 2), sy * (D / 2 - glide_in), 0),
                    hardware=ctx.hardware("floor"), direction=(0, 0, -1), explode=(sx * 170, 0, -100),
                )
            )
    for f in feet:
        for m, y in enumerate((f.center[1] - foot_len / 2 + glide_in, f.center[1] + foot_len / 2 - glide_in), 1):
            joints.append(
                Joint(
                    id=f"glide-{f.id}-{m}", kind="floor", connection=ctx.joint("floor").connection,
                    parts=[f.id], position=(f.center[0], y, 0),
                    hardware=ctx.hardware("floor"), direction=(0, 0, -1), explode=(0, -60, -200),
                )
            )

    # Fronts, one compartment at a time (compartment c lies between shelf c and shelf c + 1), column by column.
    drawers: list[Drawer] = []
    built: list[Front] = []
    front_info: list[dict] = []
    inside_info: list[dict] = []
    materials = {"sides": sides_m, "shelves": shelves_m, "rails": rails_m}
    flat_fronts = [f for col in col_fronts for f in col]
    any_fronts = any(f != "open" for f in flat_fronts)
    front_m = None
    if any_fronts:
        fp = p["fronts"]
        reveal = fp["reveal_mm"]
        # doors and flaps run their grain along their longer side, so a board must cover the larger size lengthwise
        tall = max(g for col in col_fronts for g, f in zip(gaps, col) if f != "open")  # the tallest front sets the board
        front_m = resolve_board(cat, ctx.shop, "fronts", t.roles["fronts"], ctx.species("fronts"),
                                math.ceil(max(wc, tall)), math.ceil(min(wc, tall)))
        materials["fronts"] = front_m
        box_m = bottom_m = strip_m = None
        if "drawer" in flat_fronts:
            deep = max(g for col in col_fronts for g, f in zip(gaps, col) if f == "drawer")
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
        n_drawers = flat_fronts.count("drawer")
        seq = 0  # drawers are numbered top to bottom, column by column
        for j in range(k):
            x0, x1 = col_x[j]
            for c, kind in enumerate(col_fronts[j], 1):
                if kind == "open":
                    continue
                idx = c + j * rows  # unique per compartment; the compartment number in a single column
                tag = str(idx)
                above, below = shelf_at[(c, j)], shelf_at[(c + 1, j)]
                z0 = zs[c] + tsh / 2
                z1 = zs[c - 1] - tsh / 2
                # the top back rail sits under the top shelf, at the back of compartment 1
                y_back = D / 2 - (tr if c == 1 else 0)
                where = "" if k == 1 else col_name(j).replace(" column", "")
                bay = Bay(
                    index=idx, x0=x0, x1=x1, z0=z0, z1=z1, y_face=-D / 2, y_back=y_back,
                    sides=(carriers[j], carriers[j + 1]), above=above, below=below, front_drop=-reveal, reveal=reveal,
                    carrier="side", room="the compartment is",
                    deeper=_deeper(ctx, front_m.thickness_mm + (tr if c == 1 else 0)),
                    # single doors in the right-hand columns hinge on the right, so pairs open from the middle
                    hinge="right" if k > 1 and j >= (k + 1) // 2 else "left",
                    # hinge plates on the two faces of a divider must not meet: every other column sits lower
                    hinge_shift=p.get("hinge_stagger_mm", 48) if j % 2 else 0,
                )
                if kind == "drawer":
                    assert box_m is not None and bottom_m is not None
                    seq += 1
                    bay.name = f"Drawer {idx if k == 1 else seq}" if n_drawers > 1 else "Drawer"
                    d = drawer(ctx, bay, front_m, box_m, bottom_m, travel, strip_m)
                    drawers.append(d)
                    parts.extend(d.parts)
                    joints.extend(d.joints)
                    front_info.append({"compartment": c, "column": j + 1, "kind": kind,
                                       "parts": [pid for pid in d.mover.parts],
                                       "reveal_mm": reveal, "bottom_z": z0 + reveal, "top_z": z1 - reveal,
                                       "mover": d.mover.id})
                    continue
                if k > 1:
                    bay.name = {"doors": "Door", "flap_down": "Flap", "flap_up": "Flap"}[kind] + where + (
                        f" {c}" if sum(1 for f in col_fronts[j] if f != "open" and f != "drawer") > 1 else "")
                if kind == "doors":
                    f = doors(ctx, bay, front_m, tag)
                elif kind in ("flap_down", "flap_up"):
                    f = flap(ctx, bay, front_m, tag, down=kind == "flap_down")
                else:
                    raise DesignError(f"Unknown front {kind}")
                built.append(f)
                parts.extend(f.parts)
                joints.extend(f.joints)
                front_info.append({"compartment": c, "column": j + 1} | f.info)

    # What the compartments hold: loose shelves behind doors, set back so the hinges clear; a clothes rail.
    rod_cn = None
    offcuts: list[float] = []  # what is left of the tubes bought so far: a second rail may come from it
    for j in range(k):
        x0, x1 = col_x[j]
        for c, what in enumerate(col_inside[j], 1):
            if what == "none":
                continue
            idx = c + j * rows
            z0, z1 = zs[c] + tsh / 2, zs[c - 1] - tsh / 2
            fp = p.get("fronts", {})
            door = col_fronts[j][c - 1] == "doors"
            y0 = -D / 2 + (fp.get("inner_setback_mm", 70) if door else 0)
            if what == "rail":
                rp = p.get("rail", {})
                js = ctx.joint("clothes_rail")
                rod_cn = cat.connections[js.connection]
                cp = rod_cn.params
                room = z1 - z0
                length = wc - 2 * cp.get("socket_play_mm", 1)
                stock = next((v for v in cp["lengths_mm"] if v >= length), None)
                if stock is None:
                    raise DesignError(
                        f"A clothes rail is at most {max(cp['lengths_mm'])} mm long; this column is {wc:.0f} mm wide "
                        "inside. Add a column or make the piece narrower."
                    )
                kerf = 3
                spare = next((o for o in sorted(offcuts) if o >= length + kerf), None)
                if spare is not None:
                    offcuts.remove(spare)
                    offcuts.append(spare - length - kerf)
                else:
                    offcuts.append(stock - length - kerf)
                z = z1 - cp.get("drop_mm", 60)
                # in every other column a little further back: sockets on both faces of a divider must not meet
                y = (y0 + D / 2 - (tr if c == 1 else 0)) / 2 + (cp.get("stagger_mm", 25) if j % 2 else 0)
                joints.append(
                    Joint(
                        id=f"clothes-rail-{idx}", kind="clothes_rail", connection=js.connection,
                        parts=[carriers[j], carriers[j + 1]], position=((x0 + x1) / 2, y, z),
                        hardware=[h.model_copy(update={"component": h.component.format(length=stock),
                                                       "label": h.label.format(length=stock)})
                                  for h in ctx.hardware("clothes_rail")
                                  if spare is None or "{length}" not in h.component],
                        direction=(1, 0, 0), explode=(0, -200, 0),
                        params={"ends": [(x0, y), (x1, y)], "d_mm": cp.get("d_mm", 25), "cut_mm": round(length),
                                "length_mm": stock, "from_offcut": spare is not None,
                                "below_shelf_mm": cp.get("drop_mm", 60),
                                "from_front_mm": round(y + D / 2)},
                    )
                )
                inside_info.append({"compartment": c, "column": j + 1, "kind": "rail", "joint": f"clothes-rail-{idx}",
                                    "width_mm": wc, "hang_mm": room - cp.get("drop_mm", 60), "depth_mm": D - (y0 + D / 2),
                                    "min_hang_mm": rp.get("min_hang_mm", 900), "min_depth_mm": rp.get("min_depth_mm", 500)})
                continue
            m = int(what)
            step = (z1 - z0 - m * tsh) / (m + 1)
            if step < p.get("min_inner_gap_mm", 100):
                raise DesignError(
                    f"{m} shelves behind the doors leave {step:.0f} mm between them; they need "
                    f"{p.get('min_inner_gap_mm', 100)} mm or more. Choose fewer, or make the compartment higher."
                )
            for q in range(1, m + 1):
                z = z1 - q * step - (q - 0.5) * tsh
                # under the top shelf the back rail takes the last bit of depth
                y1 = D / 2 - (tr if (c == 1 and z + tsh / 2 > z_t - rh - 2) or k > 1 else 0)
                pid = f"inner-{idx}-{q}"
                length = wc - 2 * play
                parts.append(
                    Part(
                        id=pid, label=f"I{idx}.{q}", role="shelves",
                        name=f"Shelf behind the door{col_name(j)}" + (f" ({q})" if m > 1 else ""),
                        material=shelves_m, length_mm=length, width_mm=y1 - y0, thickness_mm=tsh,
                        center=((x0 + x1) / 2, (y0 + y1) / 2, z), size=(length, y1 - y0, tsh), grain="x",
                        explode=(0, -260, 0),
                    )
                )
                spans.append({"part": pid, "span_mm": wc, "depth_mm": y1 - y0})
                pins(pid, f"i{idx}-{q}", j, z - tsh / 2, y0, y1)
            inside_info.append({"compartment": c, "column": j + 1, "kind": "shelves", "count": m,
                                "parts": [f"inner-{idx}-{q}" for q in range(1, m + 1)],
                                "setback_mm": y0 + D / 2})

    corners = (len(fixed_ids) + len(rails)) * 2
    flaps_down = [f for f in front_info if f["kind"] == "flap_down"]
    loose_n = sum(1 for pt in parts if pt.role == "shelves" and pt.id not in fixed_ids)
    total_shelves = sum(1 for pt in parts if pt.role == "shelves")
    measurements = [
        *height_measurements(ctx, None, ""),
        Measurement("inner_width", "Clear width between the sides" if k == 1 else f"Clear width of each of the {k} columns", wc if k > 1 else inner),
        Measurement(
            "shelf_gap", "Space between shelves", min(gaps),
            (f"{n} shelves, {n - len(fixed_ids)} of them loose" if has_fronts and k == 1 and total_shelves == n
             else f"{n} shelves, {n_mid} of them loose" if k == 1 and total_shelves == n
             else f"{total_shelves} shelves, {loose_n} of them loose")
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
    rods = [i for i in inside_info if i["kind"] == "rail"]
    if rods:
        r = rods[0]
        measurements.append(
            Measurement("hanging", "Room to hang clothes", round(r["hang_mm"]),
                        f"under the rail, {r['width_mm']:.0f} mm wide and {r['depth_mm']:.0f} mm deep")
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
            "shelf_spans": spans,
            "anchored": True,
            "pin_heights_mm": pin_heights,
            "shelf_gap_mm": min(gaps),
            "columns": k,
            "column_width_mm": wc,
            "layout": {
                "compartments_mm": [round(g) for g in gaps],
                "compartments_set": list(spec.compartments_mm or [0] * (n - 1)),
                "compartments_total_mm": round(sum(gaps)),
                "min_gap_mm": min_gap,
                "columns": k,
                "column_width_mm": round(wc),
                "fronts": col_fronts,
                "inside": col_inside,
            },
            "fixed_shelves": fixed_ids,
            "fronts": front_info,
            "inside": inside_info,
            "drawers": [d.info | {"mover": d.mover.id} for d in drawers],
        },
        movers=[d.mover for d in drawers] + [m for f in built for m in f.movers],
    )
