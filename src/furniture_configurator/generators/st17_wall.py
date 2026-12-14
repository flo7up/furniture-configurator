"""ST-17 wall-hung pieces (wall shelves WS): nothing stands on the floor, everything hangs on wall plugs.

WS-A, boards: one board or a column of single boards, each on its own hidden rods (CN-46) or steel brackets
(CN-47). WS-B, box: two sides, fixed shelves and two back rails dowelled and glued like the open shelf, hung from
its top back rail on a French cleat (CN-48) or recessed cabinet hangers (CN-49), with one plug through the bottom
rail so it cannot be lifted off.

The wall is the plane y = +depth / 2 (the back edges); parts sit at their real height above the floor. The plugs
and screws come from the wall type (walls.yaml). Unless the person sets how many fixings carry it, the fewest
that pass the wall-fixing check (FR-12) and the sag check (FR-06) are used.
"""
from __future__ import annotations

import math

from .. import wallmount
from ..assembly import Assembly, Joint, Measurement, Part
from ..materials import Material, MaterialError, resolve_board, resolve_timber
from . import Context, DesignError
from .st04_shelf import compartment_gaps

JOINT = "mount"


def _density(ctx: Context, m: Material) -> float:
    return float(ctx.cat.species(m.species).density_kg_m3)


def _weight_n(ctx: Context, parts: list[Part]) -> float:
    g = ctx.cat.checks.get("gravity_m_s2", 9.81)
    return sum(p.volume_m3 * _density(ctx, p.material) for p in parts) * g


def _load(ctx: Context) -> dict:
    return ctx.cat.shelf_load(ctx.spec.shelf_load or "mixed")


def _counts(ctx: Context, lo_auto: int = 2) -> list[int]:
    """Fixing counts to try: the one the person set, else every count the style allows from the fewest."""
    lo, hi = ctx.template.limits.get("supports", (2, 6))
    if ctx.spec.supports is not None:
        return [ctx.spec.supports]
    return list(range(max(lo, lo_auto), hi + 1))


def _top_check(ctx: Context, top: float) -> None:
    most = ctx.cat.walls.get("max_top_mm")
    if most and top > most:
        raise DesignError(f"The top would be {top:.0f} mm above the floor; keep it at most {most} mm: hang it lower "
                          "or make it less high.")


def generate(ctx: Context) -> Assembly:
    conn = ctx.connection(JOINT)
    wall_id = ctx.spec.wall or "concrete"
    if not wallmount.allowed(conn, wall_id):
        w = ctx.cat.wall(wall_id)
        raise DesignError(f"{conn.short or conn.connection} do not hold in {w['label'].lower()}; choose another fixing.")
    if "boards" in ctx.template.roles:
        return _boards(ctx)
    return _box(ctx)


def _mount_info(ctx: Context, kind: str, count: int, **extra) -> dict:
    w = ctx.cat.wall(ctx.spec.wall or "concrete")
    return {
        "connection": ctx.joint(JOINT).connection, "kind": kind, "count": count, "wall": w["id"],
        "wall_label": w["label"], "plug": w["plug"]["label"], "plug_load_n": w["load_n"],
        "load": ctx.spec.shelf_load or "mixed", "auto": ctx.spec.supports is None, **extra,
    }


def _wall_holes(ctx: Context, joints: list[Joint]) -> list[dict]:
    """Every hole in the wall, for the drilling plan: x from the piece's left end, z above the floor."""
    out = []
    for j in joints:
        for x, z, what in j.params.get("wall_holes", []):
            out.append({"x_mm": round(x, 1), "z_mm": round(z, 1), "what": what, "joint": j.id})
    return sorted(out, key=lambda h: (-h["z_mm"], h["x_mm"]))


# --------------------------------------------------------------------------------------------- WS-A: boards
def _boards(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, D = spec.length_mm, spec.width_mm
    n = spec.shelves or 1
    z0 = spec.mount_height_mm or 900
    p = t.params
    conn = ctx.connection(JOINT)
    cp = conn.params
    rods = "rod_d_mm" in cp
    role = ctx.board("boards")
    lo, hi = role.thickness_mm or (18, 28)
    if cp.get("min_board_mm"):
        lo = max(lo, cp["min_board_mm"])
        if spec.thickness.get("boards", lo) < cp["min_board_mm"]:
            ctx.thickness_why["boards"] = f"{conn.short.lower()} need a board at least {cp['min_board_mm']} mm thick"
        if lo > hi:
            raise DesignError(f"{conn.short} need a board at least {lo} mm thick; this style takes up to {hi} mm.")
        role = role.model_copy(update={"thickness_mm": (lo, hi)})
    try:
        m = resolve_board(cat, ctx.shop, "boards", role, ctx.species("boards"), L, D)
    except MaterialError as e:
        hint = f" {conn.short} need {lo} mm or more." if cp.get("min_board_mm") else ""
        raise DesignError(f"{e}{hint}") from e
    tb = m.thickness_mm
    H = spec.height_mm or tb
    if n == 1:
        H = tb
        gaps: list[float] = []
    else:
        if H - n * tb < (n - 1) * p.get("min_gap_mm", 150):
            most = max(1, int((H - tb) // (p.get("min_gap_mm", 150) + tb)) + 1)
            raise DesignError(f"{n} boards leave less than {p.get('min_gap_mm', 150)} mm between them in a column "
                              f"{H} mm high; at most {most} fit, or make the column higher.")
        gaps = compartment_gaps(spec.compartments_mm, n - 1, H - n * tb, p.get("min_gap_mm", 150))
    _top_check(ctx, z0 + H)

    bracket = None
    if not rods:
        bracket = wallmount.bracket_size(conn, D)
        if bracket is None:
            sizes = cp["sizes"]
            raise DesignError(
                f"No bracket suits a board {D} mm deep (arms of {sizes[0]['depth_mm']}-{sizes[-1]['depth_mm']} mm "
                f"reach {cp.get('min_reach', 0.66):.0%} of it at least); choose a depth of "
                f"{sizes[0]['depth_mm']}-{math.floor(sizes[-1]['depth_mm'] / cp.get('min_reach', 0.66))} mm.")
        need = bracket["height_mm"] + 10
        if gaps and min(gaps) < need:
            raise DesignError(f"The {bracket['depth_mm']} x {bracket['height_mm']} mm brackets hang "
                              f"{bracket['height_mm']} mm below each board: leave at least {need} mm between the "
                              "boards (a higher column or fewer boards), or choose hidden rods.")
        if z0 - bracket["height_mm"] < 0:
            raise DesignError(f"The brackets reach {bracket['height_mm']} mm below the lowest board: hang it at "
                              f"least {bracket['height_mm']} mm above the floor.")

    parts: list[Part] = []
    z_top = z0 + H
    zs = []  # board centres, top first
    z = z_top
    for i in range(n):
        zs.append(z - tb / 2)
        z -= tb + (gaps[i] if i < len(gaps) else 0)
    for i, zc in enumerate(zs, 1):
        where = " (top)" if i == 1 and n > 1 else " (bottom)" if i == n and n > 1 else ""
        parts.append(Part(
            id=f"board-{i}", label=f"W{i}", role="boards", name=f"Board {i}{where}" if n > 1 else "Board",
            material=m, length_mm=L, width_mm=D, thickness_mm=tb, center=(0, 0, zc), size=(L, D, tb), grain="x",
            explode=(0, -120, 40 * (n - i)),
        ))

    g = cat.checks.get("gravity_m_s2", 9.81)
    load = _load(ctx)
    q = load["kg_per_m"] * g / 1000  # N/mm
    e = float(cat.species(m.species).e_mpa)
    share = p.get("overhang_share", 0.4)
    end_min = cp.get("end_min_mm", 60)
    sag_lim = cat.checks["shelf_sag"]["max_mm_per_m"] / 1000

    def hangs_for(count: int) -> tuple[list[dict], float, float]:
        s, o = wallmount.spacing(L, count, share, end_min)
        trib = max(o + s / 2, s if count > 2 else 0) / L
        out = []
        for part in parts:
            w = _weight_n(ctx, [part]) + q * L
            out.append(wallmount.hang_dict(wallmount.Hang(
                name=part.name, part=part.id, weight_n=w, lever_mm=D / 2, front_mm=D,
                front_z_mm=part.center[2] + tb / 2, share=trib, count=count)))
        return out, s, o

    mount_extra = {"overhang_share": share}
    if bracket:
        mount_extra["bracket"] = bracket
    kind = "rods" if rods else "brackets"
    chosen = None
    for count in _counts(ctx):
        hangs, s, o = hangs_for(count)
        info = _mount_info(ctx, kind, count, **mount_extra)
        worst = max((r["ratio"] for r in wallmount.rows(cat, info, hangs)), default=0)
        sag, ref, _ = wallmount.beam_sag(q, e, D, tb, s, o)
        chosen = (count, hangs, s, o, info)
        if worst <= 1 and sag <= sag_lim * ref:
            break
    assert chosen is not None
    count, hangs, s, o, info = chosen
    xs = [-L / 2 + o + k * s for k in range(count)]

    w = cat.wall(info["wall"])
    joints: list[Joint] = []
    rod_cut = min(cp.get("rod_len_mm", 200), D - cp.get("front_wood_mm", 20)) if rods else 0
    if rods and rod_cut < 0.5 * cp.get("rod_len_mm", 200):
        raise DesignError(f"A board {D} mm deep leaves too little of the rod in it; make it at least "
                          f"{math.ceil(0.5 * cp['rod_len_mm'] + cp.get('front_wood_mm', 20))} mm deep.")
    screws = cp.get("wall_screws", 2)
    end = cp.get("hole_from_end_mm", 25)
    for part in parts:
        i = part.id.split("-")[1]
        zb = part.center[2] - tb / 2
        for k, x in enumerate(xs, 1):
            if rods:
                hw = ctx.hardware(JOINT)
                holes = [(x + L / 2, part.center[2], "rod")]
                params = {"rod_mm": rod_cut, "hole_depth_mm": rod_cut + cp.get("hole_extra_mm", 2),
                          "from_left_mm": x + L / 2}
                pos, direction = (x, D / 2, part.center[2]), (0.0, -1.0, 0.0)
            else:
                assert bracket is not None
                hw = [h.model_copy(update={"component": h.component.format(depth=bracket["depth_mm"]),
                                           "label": h.label.format(depth=bracket["depth_mm"],
                                                                   height=bracket["height_mm"])})
                      for h in ctx.hardware(JOINT)]
                hw += wallmount.fixing_hardware(cat, w, cp.get("fixture_mm", 2), screws)
                holes = [(x + L / 2, zb - end, "plug"), (x + L / 2, zb - bracket["height_mm"] + end, "plug")][:screws]
                params = {"bracket": bracket, "from_left_mm": x + L / 2}
                pos, direction = (x, D / 2, zb), (0.0, 0.0, -1.0)
            joints.append(Joint(
                id=f"{'rod' if rods else 'bracket'}-{i}-{k}", kind=JOINT, connection=conn.id, parts=[part.id],
                position=pos, hardware=hw, direction=direction, explode=(0, 60, 0),
                params=params | {"wall_holes": holes},
            ))

    bottom = parts[-1]
    spans = [{"part": pt.id, "span_mm": s, "depth_mm": D, "overhang_mm": o, "load_kg_per_m": load["kg_per_m"]}
             for pt in parts]
    measurements = [
        Measurement("mount_height", "Lowest board above the floor", z0,
                    f"its underside; the brackets reach down to {z0 - bracket['height_mm']:.0f} mm" if bracket else
                    "its underside"),
        Measurement("top_height", "Top board above the floor", z_top),
    ]
    if n > 1:
        measurements.append(Measurement(
            "shelf_gap", "Space between boards", min(gaps),
            "" if max(gaps) - min(gaps) < 1 else
            "between boards " + ", ".join(f"{gp:.0f}" for gp in gaps) + " mm, top to bottom"))
    measurements.append(Measurement(
        "fixings", "Fixings per board", count,
        f"{count} {'rods' if rods else 'brackets'} {s:.0f} mm apart, {o:.0f} mm in from each end"
        + (" (the fewest that pass)" if info["auto"] else "")))
    notes = [conn.kid_notes] if conn.kid_notes else []
    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=D, height_mm=H, seat_height_mm=0,  # the piece's own height; mount_height_mm lifts it
        materials={"boards": m}, measurements=measurements, notes=notes,
        analysis={
            "hung": True,
            "mount": info,
            "hangs": hangs,
            "shelf_spans": spans,
            "wall_holes": _wall_holes(ctx, joints),
            "mount_height_mm": z0,
            "piece_height_mm": H,
            "lowest_part": bottom.id,
            "layout": {"compartments_mm": [round(gp) for gp in gaps],
                       "compartments_set": list(spec.compartments_mm or [0] * max(0, n - 1)),
                       "compartments_total_mm": round(sum(gaps)), "min_gap_mm": p.get("min_gap_mm", 150)},
        },
    )


# ------------------------------------------------------------------------------------------------ WS-B: box
def _box(ctx: Context) -> Assembly:
    spec, t, cat = ctx.spec, ctx.template, ctx.cat
    L, D, H = spec.length_mm, spec.width_mm, spec.height_mm
    n = spec.shelves or 2
    z0 = spec.mount_height_mm or 1200
    p = t.params
    rh = p.get("rail_height_mm", 100)
    min_gap = p.get("min_gap_mm", 150)
    conn = ctx.connection(JOINT)
    cp = conn.params
    cleat = "bevel_deg" in cp
    _top_check(ctx, z0 + H)

    sides_m = resolve_board(cat, ctx.shop, "sides", ctx.board("sides"), ctx.species("sides"), H, D)
    ts = sides_m.thickness_mm
    inner = L - 2 * ts
    shelves_m = resolve_board(cat, ctx.shop, "shelves", ctx.board("shelves"), ctx.species("shelves"), inner, D)
    tsh = shelves_m.thickness_mm
    rails_m = resolve_board(cat, ctx.shop, "rails", ctx.board("rails"), ctx.species("rails"), inner, rh)
    tr = rails_m.thickness_mm
    if not cleat and tr < cp.get("min_rail_mm", 0):
        raise DesignError(f"{conn.short} need a back rail at least {cp['min_rail_mm']} mm thick.")
    strip_m = None
    tc = wc = 0.0
    if cleat:
        role = t.roles["wall_strips"]
        try:
            strip_m = resolve_timber(cat, ctx.shop, "wall_strips", role, ctx.species("wall_strips"),
                                     min_length=math.ceil(inner), square=False, preferred=(role.height_mm or (40, 60))[0])
        except MaterialError as e:
            raise DesignError(f"{ctx.shop.shop} has no strip {inner:.0f} mm long for the French cleat; make the box "
                              "narrower or choose cabinet hangers.") from e
        wc, tc = strip_m.width_mm, strip_m.thickness_mm
        if 2 * wc > rh:
            raise DesignError("The two cleat strips do not fit behind the top rail.")

    z_t = z0 + H - tsh  # underside of the top shelf
    z_b = z0 + tsh  # top face of the bottom shelf
    total = z_t - z_b - (n - 2) * tsh
    if total / (n - 1) < min_gap:
        most = max(2, int((H - 2 * tsh - min_gap) // (min_gap + tsh)) + 2)
        raise DesignError(f"{n} shelves leave less than {min_gap} mm between them; at {H} mm high at most {most} "
                          "fit.")
    gaps = compartment_gaps(spec.compartments_mm, n - 1, total, min_gap)
    if gaps[0] < rh + 30 or gaps[-1] < rh + 30:
        raise DesignError(f"The top and bottom compartments hold the back rails ({rh} mm high): give each at least "
                          f"{rh + 30} mm.")

    parts: list[Part] = []
    for label, sx, where in (("1", -1, "left"), ("2", 1, "right")):
        parts.append(Part(
            id=f"side-{label}", label=f"S{label}", role="sides", name=f"Side, {where}", material=sides_m,
            length_mm=H, width_mm=D, thickness_mm=ts, center=(sx * (L / 2 - ts / 2), 0, z0 + H / 2),
            size=(ts, D, H), grain="z", explode=(sx * 170, 0, 0)))
    zs = [z0 + H - tsh / 2]
    zs += [z_t - sum(gaps[:k]) - (k - 0.5) * tsh for k in range(1, n - 1)]
    zs.append(z0 + tsh / 2)
    shelf_ids = []
    for i, z in enumerate(zs, 1):
        where = "top" if i == 1 else "bottom" if i == n else "fixed"
        pid = f"shelf-{i}"
        shelf_ids.append(pid)
        parts.append(Part(
            id=pid, label=f"B{i}", role="shelves", name=f"Shelf {i} ({where})", material=shelves_m,
            length_mm=inner, width_mm=D, thickness_mm=tsh, center=(0, 0, z), size=(inner, D, tsh), grain="x",
            explode=(0, 0, 150) if i == 1 else (0, -140, -30) if i == n else (0, -140, 0)))
    y_top_rail = D / 2 - tc - tr / 2
    y_rail = D / 2 - tr / 2
    rails = (("1", "top", y_top_rail, z_t - rh / 2), ("2", "bottom", y_rail, z_b + rh / 2))
    for label, where, y, z in rails:
        parts.append(Part(
            id=f"rail-{label}", label=f"R{label}", role="rails", name=f"Back rail, {where}", material=rails_m,
            length_mm=inner, width_mm=rh, thickness_mm=tr, center=(0, y, z), size=(inner, tr, rh), grain="x",
            explode=(0, 160, 0)))
    strips: list[Part] = []
    clear = cp.get("side_clearance_mm", 3)
    if cleat and strip_m is not None:
        strips = [
            Part(id="strip-box", label="C1", role="wall_strips",
                 name=f"Bevelled strip in the box ({cp['bevel_deg']}° bevel down, towards the wall)",
                 material=strip_m, length_mm=inner, width_mm=wc, thickness_mm=tc,
                 center=(0, D / 2 - tc / 2, z_t - wc / 2), size=(inner, tc, wc), grain="x", explode=(0, 110, 0)),
            Part(id="strip-wall", label="C2", role="wall_strips",
                 name=f"Bevelled strip on the wall ({cp['bevel_deg']}° bevel up, away from the wall)",
                 material=strip_m, length_mm=inner - 2 * clear, width_mm=wc, thickness_mm=tc,
                 center=(0, D / 2 - tc / 2, z_t - 1.5 * wc), size=(inner - 2 * clear, tc, wc), grain="x",
                 explode=(0, 260, -40)),
        ]
        parts.extend(strips)

    joints: list[Joint] = []
    cn_dowel = cat.connections[ctx.joint("fixed_shelf").connection]
    margin = cn_dowel.params.get("edge_margin_mm", 40)
    for sid, z in zip(shelf_ids, zs):
        for label, sx in (("1", -1), ("2", 1)):
            joints.append(Joint(
                id=f"dowel-{sid}-{label}", kind="fixed_shelf", connection=cn_dowel.id, parts=[f"side-{label}", sid],
                position=(sx * inner / 2, 0, z), hardware=ctx.hardware("fixed_shelf"), direction=(sx, 0, 0),
                explode=(sx * 90, 0, 0), params={"dowels_from_front_mm": [margin, D / 2, D - margin]}))
    rail_dowels = next((h.qty for h in ctx.hardware("rail") if h.component.startswith("dowel")), 2)
    for label, _, y, z in rails:
        for side, sx in (("1", -1), ("2", 1)):
            joints.append(Joint(
                id=f"dowel-rail-{label}-{side}", kind="rail", connection=ctx.joint("rail").connection,
                parts=[f"side-{side}", f"rail-{label}"], position=(sx * inner / 2, y, z), hardware=ctx.hardware("rail"),
                direction=(sx, 0, 0), explode=(sx * 90, 120, 0),
                params={"dowels_from_top_mm": [rh * (k + 0.5) / rail_dowels for k in range(rail_dowels)]}))

    # weight and contents: every shelf surface, the top included, carries the load along the clear width
    g = cat.checks.get("gravity_m_s2", 9.81)
    load = _load(ctx)
    contents = load["kg_per_m"] * g / 1000 * inner * n
    weight = _weight_n(ctx, parts) + contents
    w = cat.wall(spec.wall or "concrete")
    if cleat:
        z_fix = z_t - 1.5 * wc
        wall_len = inner - 2 * clear
        end = cp.get("end_distance_mm", 50)
        n_min = max(2, math.ceil((wall_len - 2 * end) / cp.get("wall_screw_spacing_mm", 300)) + 1)
    else:
        z_fix = z_t - cp.get("from_top_mm", 30)  # below the top edge of the top rail
        wall_len = inner - 2 * cp.get("from_side_mm", 60)
        end = 0
        n_min = 2
    pivot = z_fix - z0

    def hangs_for(count: int) -> list[dict]:
        return [wallmount.hang_dict(wallmount.Hang(
            name="The box", part=f"shelf-{n}", weight_n=weight, lever_mm=D / 2, front_mm=D, front_z_mm=z0,
            share=1 / count, count=count, pivot_mm=pivot))]

    kind = "cleat" if cleat else "hangers"
    chosen = None
    counts = _counts(ctx, n_min)
    for count in counts:
        hangs = hangs_for(count)
        info = _mount_info(ctx, kind, count, box_weight_n=round(weight - contents, 1), contents_n=round(contents, 1))
        chosen = (count, hangs, info)
        if max(r["ratio"] for r in wallmount.rows(cat, info, hangs)) <= 1:
            break
    assert chosen is not None
    count, hangs, info = chosen
    xs = [-wall_len / 2 + end + k * (wall_len - 2 * end) / max(1, count - 1) for k in range(count)]

    if cleat:
        box_hw = ctx.hardware(JOINT)
        spacing = cp.get("box_screw_spacing_mm", 150)
        n_box = max(2, math.ceil((inner - 2 * cp.get("end_distance_mm", 50)) / spacing) + 1)
        box_hw = [h.model_copy(update={"qty": n_box}) if not h.consumable else h for h in box_hw]
        joints.append(Joint(
            id="cleat-box", kind=JOINT, connection=conn.id, parts=["rail-1", "strip-box"],
            position=(0, D / 2 - tc, z_t - wc / 2), hardware=box_hw, direction=(0, 1, 0), explode=(0, 110, 0),
            params={"screws": n_box, "strip": "box"}))
        for k, x in enumerate(xs, 1):
            joints.append(Joint(
                id=f"cleat-plug-{k}", kind=JOINT, connection=conn.id, parts=["strip-wall"],
                position=(x, D / 2, z_fix), hardware=wallmount.fixing_hardware(cat, w, tc, 1), direction=(0, 1, 0),
                explode=(0, 260, -40), params={"strip": "wall", "wall_holes": [(x + L / 2, z_fix, "plug")]}))
    else:
        for k, x in enumerate(xs, 1):
            hw = ctx.hardware(JOINT) + wallmount.fixing_hardware(cat, w, cp.get("fixture_mm", 0), 1)[:1]
            joints.append(Joint(
                id=f"hanger-{k}", kind=JOINT, connection=conn.id, parts=["rail-1"], position=(x, D / 2, z_fix),
                hardware=hw, direction=(0, 1, 0), explode=(0, 120, 0),
                params={"bore_d_mm": cp.get("bore_d_mm", 30), "bore_depth_mm": cp.get("bore_depth_mm", 11.5),
                        "wall_holes": [(x + L / 2, z_fix, "hook")], "from_left_mm": x + inner / 2}))
    z_lock = z_b + rh / 2
    for k in range(cp.get("lock_screws", 1)):
        x = 0.0 if cp.get("lock_screws", 1) == 1 else -inner / 4 + k * inner / 2
        joints.append(Joint(
            id=f"lock-{k + 1}", kind=JOINT, connection=conn.id, parts=["rail-2"], position=(x, D / 2, z_lock),
            hardware=wallmount.fixing_hardware(cat, w, tr, 1), direction=(0, 1, 0), explode=(0, 160, 0),
            params={"lock": True, "wall_holes": [(x + L / 2, z_lock, "lock")]}))

    spans = [{"part": sid, "span_mm": inner, "depth_mm": D, "load_kg_per_m": load["kg_per_m"]} for sid in shelf_ids]
    measurements = [
        Measurement("height", "Height", H),
        Measurement("mount_height", "Bottom edge above the floor", z0),
        Measurement("top_height", "Top above the floor", z0 + H),
        Measurement("inner_width", "Clear width between the sides", inner),
        Measurement("shelf_gap", "Space between shelves", min(gaps),
                    f"{n} fixed shelves" + ("" if max(gaps) - min(gaps) < 1 else
                                            "; compartments " + ", ".join(f"{gp:.0f}" for gp in gaps)
                                            + " mm, top to bottom")),
        Measurement("fixings", "Wall plugs" if cleat else "Cabinet hangers", count,
                    (f"in the wall strip, {(wall_len - 2 * end) / max(1, count - 1):.0f} mm apart" if cleat else
                     f"in the top rail, {(wall_len) / max(1, count - 1):.0f} mm apart")
                    + ", and one through the bottom rail" + (" (the fewest that pass)" if info["auto"] else "")),
    ]
    notes = [conn.kid_notes] if conn.kid_notes else []
    materials = {"sides": sides_m, "shelves": shelves_m, "rails": rails_m}
    if strip_m is not None:
        materials["wall_strips"] = strip_m
    return Assembly(
        option=ctx.option.id, structure=t.generator, parts=parts, joints=joints,
        length_mm=L, width_mm=D, height_mm=H, seat_height_mm=0,
        materials=materials, measurements=measurements, notes=notes,
        analysis={
            "hung": True,
            "mount": info,
            "hangs": hangs,
            "shelf_spans": spans,
            "wall_holes": _wall_holes(ctx, joints),
            "mount_height_mm": z0,
            "piece_height_mm": H,
            "lowest_part": f"shelf-{n}",
            "fixed_shelves": shelf_ids,
            "shelf_gap_mm": min(gaps),
            "layout": {"compartments_mm": [round(gp) for gp in gaps],
                       "compartments_set": list(spec.compartments_mm or [0] * (n - 1)),
                       "compartments_total_mm": round(sum(gaps)), "min_gap_mm": min_gap},
        },
    )
