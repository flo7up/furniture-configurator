"""Moving fronts shared by the generators: drawers on runners, doors on cup hinges, flaps.

A generator describes each opening as a Bay: a rectangle in the front plane, the free depth behind it
and the parts around it the hardware screws to. `drawer()`, `doors()` and `flap()` turn a bay into the
front's parts, its joints and the Movers the 3D view animates. Every size comes from the bay, the
template's `params.drawers` / `params.fronts` and the connection's params in the catalog.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..assembly import Joint, Measurement, Mover, Part
from ..materials import Material
from ..models import HardwareReq
from ..spec import drawer_count
from . import Context, DesignError


@dataclass
class Bay:
    """An opening for one drawer. mm, z up, front is -y."""

    index: int  # 1-based, left to right
    x0: float  # opening edges: the faces the runners screw to
    x1: float
    z0: float  # floor of the opening (for a table: the aprons' bottom edge)
    z1: float  # what is above (for a table: the underside of the top)
    y_face: float  # front face of the drawer front, closed
    y_back: float  # first obstacle behind the drawer (back apron, back panel)
    sides: tuple[str, str]  # part ids the runners screw to
    above: str  # part id the travel stop block is glued under
    front_drop: float = 0.0  # the front hangs this far below z0 (keeps a gap at the top without ripping)
    reveal: float = 3.0  # gap left and right of the front, and above it
    explode: tuple[float, float, float] = (0.0, -1.0, 0.0)  # direction the drawer comes out
    below: str = ""  # part id under the opening (a shelf), for flaps hinged at the bottom
    name: str = ""  # "Drawer 2"; empty: the generator's default
    carrier: str = "bearer"  # what the fixed runner strips are glued to, in part names
    deeper: str = "Choose a deeper top."  # the fix when the runners do not fit behind the front
    room: str = "the aprons give"  # what limits the height, in messages
    hinge: str = "left"  # which side a single door hangs on
    hinge_shift: float = 0.0  # hinges this much further from the door's ends (plates on both faces of a divider)


@dataclass
class Front:
    """A door pair, a door or a flap built in a bay."""

    parts: list[Part]
    joints: list[Joint]
    movers: list[Mover]
    info: dict = field(default_factory=dict)


@dataclass
class Drawer:
    parts: list[Part]
    joints: list[Joint]
    mover: Mover
    runner_mm: int
    travel_mm: float
    inside_mm: tuple[float, float, float]  # width, depth, height inside the box
    info: dict = field(default_factory=dict)


def runner(ctx: Context) -> tuple[str, dict]:
    js = ctx.joint("drawer_runner")
    return js.connection, ctx.cat.connections[js.connection].params


def wooden(rp: dict) -> bool:
    """Wooden strip runners (CN-25 style) come in any length; bought runners in the catalog's lengths."""
    return "lengths_mm" not in rp


def runner_length(ctx: Context, free_depth: float, deeper: str = "Choose a deeper top.") -> int:
    """Longest runner whose length plus the catalog's extra depth fits behind the front.

    Wooden strips are cut to the box depth: the free depth less the extra, rounded down to the step.
    """
    _, p = runner(ctx)
    if wooden(p):
        n = int((free_depth - p.get("depth_extra_mm", 0)) // p["depth_step_mm"] * p["depth_step_mm"])
        if n < p["min_length_mm"]:
            raise DesignError(
                f"There is {free_depth:.0f} mm behind the drawer front; a drawer on wooden runners needs "
                f"{p['min_length_mm'] + p.get('depth_extra_mm', 0)} mm. {deeper}"
            )
        return n
    fits = [n for n in p["lengths_mm"] if n + p.get("depth_extra_mm", 0) <= free_depth]
    if not fits:
        need = min(p["lengths_mm"]) + p.get("depth_extra_mm", 0)
        raise DesignError(
            f"There is {free_depth:.0f} mm behind the drawer front; the shortest drawer runner needs {need} mm. "
            + deeper
        )
    return max(fits)


def runner_need(ctx: Context) -> int:
    """Free depth behind a drawer front that the shortest runner needs (wooden strips: the shortest box)."""
    _, p = runner(ctx)
    if wooden(p):
        return int(p["min_length_mm"] + p.get("depth_extra_mm", 0))
    return int(min(p["lengths_mm"]) + p.get("depth_extra_mm", 0))


def _format(h: HardwareReq, **values) -> HardwareReq:
    return h.model_copy(update={"component": h.component.format(**values), "label": h.label.format(**values)})


def drawer(ctx: Context, bay: Bay, front_m: Material, box_m: Material, bottom_m: Material,
           travel_limit: float | None, strip_m: Material | None = None) -> Drawer:
    """One drawer in a bay. `strip_m` is the strip stock when the runner connection is wooden strips."""
    dp = ctx.template.params["drawers"]
    cn_runner, rp = runner(ctx)
    i = bay.index
    wood = wooden(rp)
    if wood:
        assert strip_m is not None
        sh, sth = strip_m.width_mm, strip_m.thickness_mm  # strip on edge: height, projection
        sp = sth + rp["clearance_mm"]
    else:
        sp = rp["side_space_mm"]
    ft = front_m.thickness_mm
    ts = box_m.thickness_mm
    tb = bottom_m.thickness_mm

    # Front: inset between the opening edges, its top a reveal below what is above.
    fx0, fx1 = bay.x0 + bay.reveal, bay.x1 - bay.reveal
    fz0, fz1 = bay.z0 - bay.front_drop, bay.z1 - bay.reveal
    fw, fh = fx1 - fx0, fz1 - fz0
    y_inner = bay.y_face + ft  # back face of the front

    length = runner_length(ctx, bay.y_back - y_inner, bay.deeper)
    bd = float(length)  # box depth = runner length
    bw = bay.x1 - bay.x0 - 2 * sp
    zb = bay.z0 + rp.get("bottom_space_mm", 0)  # underside of the bottom
    zt = bay.z1 - dp["top_space_mm"]
    hs = zt - zb - tb
    # wooden runners: the drawer's strip rides on top of the bearer's strip, both on edge from the floor
    min_side = 2 * sh - (zb + tb - bay.z0) if wood else rp["min_side_mm"]
    if hs < min_side:
        need = min_side + tb + rp.get("bottom_space_mm", 0) + dp["top_space_mm"]
        raise DesignError(
            f"Drawers need {need:.0f} mm of height for the runners; {bay.room} {bay.z1 - bay.z0:.0f} mm."
        )
    if bw - 2 * ts < 100:
        raise DesignError(f"Drawer {i} would be only {bw - 2 * ts:.0f} mm wide inside. Choose fewer drawers.")

    if wood:
        # no end stop on wooden strips: the travel stop always sets how far the drawer opens
        travel = math.floor(length * rp["max_travel_ratio"])
        stop = True
        if travel_limit is not None:
            travel = min(travel, travel_limit)
    else:
        if rp.get("travel", "full") == "full":
            travel = float(length)
        elif rp["travel"] == "partial":  # opens by the length less the listing's extension loss
            travel = float(length - rp["extension_loss_mm"][length])
        else:
            travel = float(length) * float(rp["travel"])
        stop = travel_limit is not None and travel_limit < travel
        if stop:
            travel = float(travel_limit)
    travel = float(travel)
    stop_p = ctx.connection_params("drawer_stop")
    hb = hs - (stop_p.get("back_drop_mm", 0) if stop else 0)

    xm = (bay.x0 + bay.x1) / 2
    ex = bay.explode
    pid = f"drawer-{i}"
    many = drawer_count(ctx.spec) > 1
    name = bay.name or (f"Drawer {i}" if many else "Drawer")
    out = lambda k: (ex[0] * k, ex[1] * k, ex[2] * k)
    parts = [
        Part(
            id=f"{pid}-front", label=f"F{i}", role="fronts", name=f"{name} front", material=front_m,
            length_mm=fw, width_mm=fh, thickness_mm=ft,
            center=((fx0 + fx1) / 2, bay.y_face + ft / 2, (fz0 + fz1) / 2), size=(fw, ft, fh), grain="x",
            explode=out(330),
        ),
        Part(
            id=f"{pid}-side-l", label=f"F{i}L", role="drawer_box", name=f"{name} side, left", material=box_m,
            length_mm=bd, width_mm=hs, thickness_mm=ts,
            center=(bay.x0 + sp + ts / 2, y_inner + bd / 2, zb + tb + hs / 2), size=(ts, bd, hs), grain="y",
            explode=(-70 + ex[0] * 230, ex[1] * 230, ex[2] * 230),
        ),
        Part(
            id=f"{pid}-side-r", label=f"F{i}R", role="drawer_box", name=f"{name} side, right", material=box_m,
            length_mm=bd, width_mm=hs, thickness_mm=ts,
            center=(bay.x1 - sp - ts / 2, y_inner + bd / 2, zb + tb + hs / 2), size=(ts, bd, hs), grain="y",
            explode=(70 + ex[0] * 230, ex[1] * 230, ex[2] * 230),
        ),
        Part(
            id=f"{pid}-back", label=f"F{i}B", role="drawer_box", name=f"{name} back", material=box_m,
            length_mm=bw - 2 * ts, width_mm=hb, thickness_mm=ts,
            center=(xm, y_inner + bd - ts / 2, zb + tb + hb / 2), size=(bw - 2 * ts, ts, hb), grain="x",
            explode=out(140),
        ),
        Part(
            id=f"{pid}-bottom", label=f"F{i}U", role="drawer_bottoms", name=f"{name} bottom", material=bottom_m,
            length_mm=bw, width_mm=bd, thickness_mm=tb,
            center=(xm, y_inner + bd / 2, zb + tb / 2), size=(bw, bd, tb), grain="x",
            explode=(ex[0] * 190, ex[1] * 190, ex[2] * 190 - 60),
        ),
    ]
    ids = [p.id for p in parts]
    front, side_l, side_r, back, bottom = ids
    parts += _dividers(ctx, bay, name, pid, bottom_m, x_in=bay.x0 + sp + ts, iw=bw - 2 * ts, y_in=y_inner,
                       depth=bd - ts, z_floor=zb + tb, height=min(hs - _dv(ctx).get("clearance_mm", 10), hb))

    fixed: list[Part] = []  # parts that stay in the piece (the bearers' strips)
    if wood:
        assert strip_m is not None
        rail_len = bay.y_back - y_inner
        for side, sgn, x_bear, x_box in (
            ("left", -1, bay.x0 + sth / 2, bay.x0 + sp - sth / 2),
            ("right", 1, bay.x1 - sth / 2, bay.x1 - sp + sth / 2),
        ):
            k = "l" if sgn < 0 else "r"
            fixed.append(
                Part(
                    id=f"{pid}-rail-{k}", label=f"B{i}{k.upper()}S", role="runners",
                    name=f"Runner strip on the {side} {bay.carrier}" + (f", {name.lower()}" if many else ""),
                    material=strip_m, length_mm=rail_len, width_mm=sh, thickness_mm=sth,
                    center=(x_bear, y_inner + rail_len / 2, bay.z0 + sh / 2), size=(sth, rail_len, sh), grain="y",
                    explode=(sgn * 30, 0, -120),
                )
            )
            parts.append(
                Part(
                    id=f"{pid}-strip-{k}", label=f"F{i}{k.upper()}S", role="runners",
                    name=f"{name} runner strip, {side}", material=strip_m, length_mm=bd, width_mm=sh, thickness_mm=sth,
                    center=(x_box, y_inner + bd / 2, bay.z0 + 1.5 * sh), size=(sth, bd, sh), grain="y",
                    explode=(sgn * 110 + ex[0] * 230, ex[1] * 230, ex[2] * 230),
                )
            )

    joints: list[Joint] = []
    # Runners: one pair per drawer, drawn along both sides (wooden strips are parts and need no glyph).
    hw = [_format(h, length=length) for h in ctx.hardware("drawer_runner")]
    zr = zb + tb + hs / 2
    # a bottom-mounted runner (rollers) runs along the bottom edge of the drawer side; others in the middle
    zrun = zb + rp.get("height_mm", 0) / 2 if rp.get("mount") == "bottom" else zr
    strip_ids = [p.id for p in fixed] + [p.id for p in parts if p.role == "runners"]
    joints.append(
        Joint(
            id=f"{pid}-runners", kind="drawer_runner", connection=cn_runner,
            parts=[bay.sides[0], bay.sides[1], side_l, side_r, *strip_ids],
            position=(xm, y_inner + bd / 2, zrun if not wood else bay.z0 + sh), hardware=hw, direction=(0, -1, 0),
            explode=(0, 0, -40),
            params=(
                {"strips": strip_ids, "length_mm": length, "height_mm": sh, "width_mm": sp}
                if wood else {
                    "rails": [[bay.x0 + sp / 2, y_inner + bd / 2, zrun], [bay.x1 - sp / 2, y_inner + bd / 2, zrun]],
                    "length_mm": length, "height_mm": rp["height_mm"], "width_mm": sp,
                }
            ),
        )
    )
    # Box corners: dowels and glue, the sides into the front's back face and onto the back's ends.
    for side, sx in ((side_l, bay.x0 + sp + ts / 2), (side_r, bay.x1 - sp - ts / 2)):
        joints.append(
            Joint(
                id=f"{side}-front", kind="drawer_box", connection=ctx.joint("drawer_box").connection,
                parts=[side, front], position=(sx, y_inner, zr), hardware=ctx.hardware("drawer_box"),
                direction=(0, -1, 0), explode=out(280),
            )
        )
        joints.append(
            Joint(
                id=f"{side}-back", kind="drawer_box", connection=ctx.joint("drawer_box").connection,
                parts=[side, back], position=(sx, y_inner + bd - ts / 2, zb + tb + hb / 2),
                hardware=ctx.hardware("drawer_box"), direction=(1 if sx < xm else -1, 0, 0), explode=out(190),
            )
        )
    joints.append(
        Joint(
            id=f"{pid}-bottom-fix", kind="drawer_bottom", connection=ctx.joint("drawer_bottom").connection,
            parts=[bottom, side_l, side_r, back], position=(xm, y_inner + bd / 2, zb),
            hardware=[h.model_copy(update={"through_mm": tb}) if h.length_mm else h for h in ctx.hardware("drawer_bottom")],
            direction=(0, 0, 1), explode=out(190),
        )
    )
    knob_p = ctx.connection_params("knob")
    two = fw > knob_p.get("max_drawer_width_for_one_mm", 1e9)
    knob_x = [fx0 + fw / 4, fx1 - fw / 4] if two else [(fx0 + fx1) / 2]
    for k, kx in enumerate(knob_x):
        kid = f"{pid}-knob" + (f"-{k + 1}" if two else "")
        joints.append(
            _knob(ctx, kid, front, (kx, bay.y_face, (fz0 + fz1) / 2), out(380), axis="x",
                  room=(fw / 2 if two else fw, fh), front_name=f"{name} front", thickness=ft)
        )
    moving_joints = [j.id for j in joints if j.kind in ("drawer_box", "drawer_bottom", "knob")]
    if stop:
        block = stop_p.get("block_mm", [40, 20, 12])
        button = stop_p.get("button_mm", [60, 20, 12])
        y_button = y_inner + bd - ts - button[2]  # front face of the turn button on the inside of the back
        joints.append(
            Joint(
                id=f"{pid}-stop", kind="drawer_stop", connection=ctx.joint("drawer_stop").connection,
                parts=[bay.above, back], position=(xm, y_button - travel - block[1] / 2, bay.z1 - block[2] / 2),
                hardware=ctx.hardware("drawer_stop"), direction=(0, 0, -1), explode=(0, 0, 60),
                params={"block_mm": block, "travel_mm": travel, "button_y": y_button},
            )
        )
    mover = Mover(
        id=pid, kind="slide", label=name, parts=[p.id for p in parts], joints=moving_joints, axis=(0.0, -1.0, 0.0),
        travel_mm=travel, params={"runner_mm": length, "stop": stop},
    )
    inside = (bw - 2 * ts, bd - ts, hs)
    return Drawer(
        parts=parts + fixed, joints=joints, mover=mover, runner_mm=length, travel_mm=travel, inside_mm=inside,
        info={"front": front, "front_y": bay.y_face, "front_top_z": fz1, "x": xm, "stop": stop,
              "front_w": fw, "front_h": fh, "dividers": [p.id for p in parts if "-div-" in p.id],
              "reveal_mm": bay.reveal, "volume_dm3": math.prod(inside) / 1e6,
              "runner": "wood" if wood else "partial" if rp.get("travel") == "partial" else "bought"},
    )


def _dv(ctx: Context) -> dict:
    return ctx.cat.drawer_options.get("divider", {})


def _dividers(
    ctx: Context, bay: Bay, name: str, pid: str, m: Material, *, x_in: float, iw: float, y_in: float,
    depth: float, z_floor: float, height: float,
) -> list[Part]:
    """Loose dividers standing on the drawer bottom, cut from the bottom plywood (drawers.yaml inserts): `along`
    of them run front to back and split the width, `across` run side to side and split the depth. Where they
    cross, each has a slot halfway through its height, so they lock together without glue."""
    ins = ctx.cat.drawer_options.get("inserts", {}).get(ctx.spec.drawer_insert or "none", {})
    along, across = ins.get("along", 0), ins.get("across", 0)
    if not along and not across:
        return []
    least = _dv(ctx).get("min_compartment_mm", 50)
    t = m.thickness_mm
    for count, room, what in ((along, iw, "wide"), (across, depth, "deep")):
        if count and (room - count * t) / (count + 1) < least:
            raise DesignError(
                f"{name} is {room:.0f} mm {what} inside: too small for {count + 1} compartments of {least} mm or more "
                "across that way. Choose fewer dividers or a bigger drawer."
            )
    if height < 30:
        raise DesignError(f"{name} is too shallow inside for dividers; choose no insert or a taller drawer.")
    z = z_floor + height / 2
    out: list[Part] = []
    ex = bay.explode
    k = 0
    for j in range(1, along + 1):
        k += 1
        x = x_in + j * (iw - along * t) / (along + 1) + (j - 0.5) * t
        out.append(Part(
            id=f"{pid}-div-{k}", label=f"F{bay.index}D{k}", role="drawer_bottoms", name=f"{name} divider {k}",
            material=m, length_mm=depth, width_mm=height, thickness_mm=t,
            center=(x, y_in + depth / 2, z), size=(t, depth, height), grain="y",
            explode=(ex[0] * 300, ex[1] * 300, ex[2] * 300 + 120),
        ))
    for j in range(1, across + 1):
        k += 1
        y = y_in + j * (depth - across * t) / (across + 1) + (j - 0.5) * t
        out.append(Part(
            id=f"{pid}-div-{k}", label=f"F{bay.index}D{k}", role="drawer_bottoms", name=f"{name} divider {k}",
            material=m, length_mm=iw, width_mm=height, thickness_mm=t,
            center=(x_in + iw / 2, y, z), size=(iw, t, height), grain="x",
            explode=(ex[0] * 300, ex[1] * 300, ex[2] * 300 + 160),
        ))
    return out


def _knob(
    ctx: Context, jid: str, part: str, at: tuple[float, float, float], explode: tuple[float, float, float], *,
    axis: str, room: tuple[float, float], front_name: str, thickness: float,
) -> Joint:
    """The handle of a front, in the style the design uses: a knob, a bar on two screws, a leather pull or a
    finger hole (the connection's params.shape). A bar runs along `axis` ("x" across, "z" up and down).
    `room` is the front's free length along that axis and across it, centred on `at`: the handle and its
    margin must fit, or the design says which handle would."""
    conn = ctx.connection("knob")
    kp = conn.params
    shape = kp.get("shape", "knob")
    long = shape in ("bar", "pull")
    along = kp.get("length_mm", 0) if long else kp.get("diameter_mm", 40)
    across = kp.get("bar_mm", 20) if long else kp.get("diameter_mm", 40)
    margin = kp.get("margin_mm", 0)
    if along + 2 * margin > room[0] + 0.5 or across + 2 * margin > room[1] + 0.5:
        size = f"{along:g} mm long" if long else f"{along:g} mm across"
        raise DesignError(
            f"The {(conn.short or conn.connection).lower()} is {size} and needs {margin:g} mm of wood around it, "
            f"but the {front_name.lower()} has room for {min(room[0], room[1]) if not long else room[0]:.0f} mm. "
            "Pick a smaller handle, such as a knob or a finger hole."
        )
    params = {"shape": shape, "finish": kp.get("finish", "wood"), "axis": axis, "thickness_mm": thickness,
              "diameter_mm": kp.get("diameter_mm", 40), "projection_mm": kp.get("projection_mm", 28)}
    if long:
        params |= {"length_mm": kp["length_mm"], "spacing_mm": kp["spacing_mm"], "bar_mm": kp.get("bar_mm", 12)}
    return Joint(
        id=jid, kind="knob", connection=conn.id, parts=[part], position=at,
        hardware=ctx.hardware("knob"), direction=(0, -1, 0), explode=explode, params=params,
    )


def _kg(ctx: Context, m: Material, w: float, h: float) -> float:
    return w * h * m.thickness_mm / 1e9 * ctx.cat.species(m.species).density_kg_m3


def doors(ctx: Context, bay: Bay, front_m: Material, tag: str) -> Front:
    """One door hinged on the left, or two meeting in the middle, inset in the bay on cup hinges.

    `tag` makes the ids unique (the compartment number); the hinge count follows the door's height.
    """
    fp = ctx.template.params["fronts"]
    js = ctx.joint("door_hinge")
    cp = ctx.cat.connections[js.connection].params
    r, ft = bay.reveal, front_m.thickness_mm
    lo, hi = cp.get("door_thickness_mm", (0, 1e9))
    if not lo <= ft <= hi:
        raise DesignError(f"These cup hinges take doors {lo}-{hi} mm thick; the fronts are {ft:g} mm. "
                          f"Choose fronts {hi:g} mm thick or thinner.")
    span = bay.x1 - bay.x0
    two = span - 2 * r > fp["max_door_width_mm"]
    w = (span - 3 * r) / 2 if two else span - 2 * r
    h = bay.z1 - bay.z0 - 2 * r
    count = next((n for top, n in cp["hinges_by_height"] if h <= top), None)
    if count is None:
        tallest = cp["hinges_by_height"][-1][0]
        raise DesignError(f"A door {h:.0f} mm high is taller than cup hinges carry ({tallest} mm). Add a shelf to split it.")
    z0 = bay.z0 + r
    end = min(cp["from_end_mm"] + bay.hinge_shift, h / 4)
    zs = [z0 + end + k * (h - 2 * end) / (count - 1) for k in range(count)]
    label = bay.name or f"Door {tag}"
    left, right = ("l", bay.x0 + r, 1, bay.sides[0]), ("r", bay.x1 - r, -1, bay.sides[1])
    leaves = [left, right] if two else [right if bay.hinge == "right" else left]
    parts: list[Part] = []
    joints: list[Joint] = []
    movers: list[Mover] = []
    for k, x_h, sgn, side in leaves:
        pid = f"door-{tag}" + (k if two else "")
        name = f"{label}, {'left' if sgn > 0 else 'right'}" if two else label
        x_free = x_h + sgn * w
        upright = h >= w  # the grain runs along the door's longer side
        parts.append(
            Part(
                id=pid, label=f"D{tag}" + (k.upper() if two else ""), role="fronts", name=name, material=front_m,
                length_mm=h if upright else w, width_mm=w if upright else h, thickness_mm=ft,
                center=((x_h + x_free) / 2, bay.y_face + ft / 2, z0 + h / 2), size=(w, ft, h),
                grain="z" if upright else "x",
                explode=(sgn * -40, -330, 0),
            )
        )
        for i, z in enumerate(zs, 1):
            joints.append(
                Joint(
                    id=f"{pid}-hinge-{i}", kind="door_hinge", connection=js.connection, parts=[side, pid],
                    position=(x_h + sgn * cp["cup_from_edge_mm"], bay.y_face + ft, z),
                    hardware=ctx.hardware("door_hinge"), direction=(0, 1, 0), explode=(sgn * -20, -250, 0),
                    params={"side_x": bay.x0 if sgn > 0 else bay.x1, "plate_y": bay.y_face + cp["plate_from_front_mm"],
                            "cup_d_mm": cp["cup_d_mm"], "hinge_edge_x": x_h},
                )
            )
        knob = _knob(ctx, f"{pid}-knob", pid, (x_free - sgn * fp["knob_from_edge_mm"], bay.y_face, z0 + h / 2),
                     (sgn * -40, -380, 0), axis="z", room=(h, 2 * fp["knob_from_edge_mm"]), front_name=name,
                     thickness=ft)
        joints.append(knob)
        movers.append(
            Mover(
                id=pid, kind="hinge", label=name, parts=[pid], joints=[knob.id],
                axis=(0.0, 0.0, -1.0) if sgn > 0 else (0.0, 0.0, 1.0), origin=(x_h, bay.y_face, 0.0),
                angle_deg=float(cp["opening_deg"]), params={"hinges": count},
            )
        )
    return Front(
        parts=parts, joints=joints, movers=movers,
        info={"kind": "doors", "parts": [p.id for p in parts], "reveal_mm": r, "bottom_z": z0, "top_z": z0 + h,
              "hinges": count, "leaves": len(leaves), "width_mm": w, "height_mm": h,
              "mass_kg": _kg(ctx, front_m, w, h), "hinge_z": zs},
    )


def swing(point: tuple[float, float, float], origin: tuple[float, float, float], axis_x: float,
          deg: float) -> tuple[float, float, float]:
    """Where a point on a front hinged along x (through `origin`) is once the front has turned `deg`
    degrees about +x (axis_x 1) or -x (axis_x -1), right-hand rule."""
    a = math.radians(deg) * axis_x
    dy, dz = point[1] - origin[1], point[2] - origin[2]
    return (point[0], origin[1] + dy * math.cos(a) - dz * math.sin(a), origin[2] + dy * math.sin(a) + dz * math.cos(a))


def link(part: str, kind: str, moving: tuple[float, float, float], fixed: tuple[float, float, float],
         knee: str = "up", length: float | None = None) -> dict:
    """A stay or lid support for the 3D view: `fixed` is screwed to the cabinet, `moving` to the front
    (where it is when shut) and follows it as it opens. fold: two arms of `length` together that
    straighten when open, the knee bending `knee` (up or down); strut: a spring stay that slides out."""
    out = {"part": part, "kind": kind, "moving": [round(v, 1) for v in moving], "fixed": [round(v, 1) for v in fixed],
           "knee": knee}
    if length is not None:
        out["length_mm"] = round(length, 1)
    return out


def flap(ctx: Context, bay: Bay, front_m: Material, tag: str, down: bool) -> Front:
    """A flap inset in the bay: hinged at the bottom on a piano hinge with two stays (down), or at the
    top on cup hinges with spring stays (up)."""
    fp = ctx.template.params["fronts"]
    kind = "flap_down" if down else "flap_up"
    js = ctx.joint(kind)
    cp = ctx.cat.connections[js.connection].params
    r, ft = bay.reveal, front_m.thickness_mm
    fx0, fx1, fz0, fz1 = bay.x0 + r, bay.x1 - r, bay.z0 + r, bay.z1 - r
    w, h = fx1 - fx0, fz1 - fz0
    xm = (fx0 + fx1) / 2
    kg = _kg(ctx, front_m, w, h)
    pid = f"flap-{tag}"
    name = bay.name or f"Flap {tag}"
    upright = h > w  # the grain runs along the flap's longer side, as on doors
    part = Part(
        id=pid, label=f"L{tag}", role="fronts", name=name, material=front_m,
        length_mm=h if upright else w, width_mm=w if upright else h, thickness_mm=ft,
        center=(xm, bay.y_face + ft / 2, (fz0 + fz1) / 2), size=(w, ft, h), grain="z" if upright else "x",
        explode=(0, -330, 0),
    )
    y_in = bay.y_face + ft
    if down:
        cut = w - 2 * cp["hinge_margin_mm"]
        length = next((n for n in cp["lengths_mm"] if n >= cut), None)
        if length is None:
            raise DesignError(f"The flap is {w:.0f} mm wide; the longest piano hinge is {max(cp['lengths_mm'])} mm.")
        stay = cp["stay_mm"]
        deg = float(cp["opening_deg"])
        hinge = (0.0, bay.y_face, fz0)
        # a folding stay on each side: on the flap 0.3 of its length above the hinge, on the side panel
        # where it is stretched straight, rising 30 degrees towards the back, when the flap is open
        on_flap = 0.3 * stay
        stays = []
        for x in (bay.x0 + 4, bay.x1 - 4):
            shut = (x, y_in, fz0 + on_flap)
            _, oy, oz = swing(shut, hinge, 1, deg)
            stays.append(link(pid, "fold", shut, (x, oy + stay * math.cos(math.radians(30)), oz + stay / 2),
                              knee="up", length=stay))
        main = Joint(
            id=f"{pid}-hinge", kind=kind, connection=js.connection,
            parts=[bay.below, pid, *bay.sides, bay.above], position=(xm, bay.y_face, fz0),
            hardware=[_format(hw, length=length) for hw in ctx.hardware(kind)], direction=(0, 0, 1),
            explode=(0, -250, -40),
            params={
                "hinge_mm": cut, "length_mm": length, "width_mm": cp.get("hinge_width_mm", 32),
                # stays fold up against the sides when the flap is shut and stretch straight when it is open
                "links": stays,
                "catch": [xm, y_in + 9, bay.z1 - 8.5],
            },
        )
        knob = _knob(ctx, f"{pid}-knob", pid, (xm, bay.y_face, fz1 - fp["knob_from_edge_mm"]), (0, -380, 0),
                     axis="x", room=(w, 2 * fp["knob_from_edge_mm"]), front_name=name, thickness=ft)
        mover = Mover(
            id=pid, kind="hinge", label=name, parts=[pid], joints=[knob.id], axis=(1.0, 0.0, 0.0),
            origin=(0.0, bay.y_face, fz0), angle_deg=float(cp["opening_deg"]), params={},
        )
        info = {"surface_z": fz0 + ft, "hinge_cut_mm": cut, "hinge_length_mm": length,
                "rating_kg": cp["stay_load_kg"], "braked": bool(cp.get("braked", False))}
    else:
        rule = next((s for s in cp["stays"] if w <= s["max_width_mm"] and h <= s["max_height_mm"] and kg <= s["max_kg"]), None)
        if rule is None:
            big = cp["stays"][-1]
            fixes = ["doors for this compartment", "a narrower shelf"]
            if h > big["max_height_mm"] or kg > big["max_kg"]:
                fixes.append("more shelves, so the compartment gets lower")
            if w <= big["max_width_mm"] and kg <= big["max_kg"]:
                fixes.remove("a narrower shelf")
            raise DesignError(
                f"A flap that opens up can be at most {big['max_width_mm']} mm wide, {big['max_height_mm']} mm high "
                f"and {big['max_kg']:g} kg with the stays the shop sells; this one is {w:.0f} x {h:.0f} mm, {kg:.1f} kg. "
                "Choose " + (f"{', '.join(fixes[:-1])} or {fixes[-1]}." if len(fixes) > 1 else f"{fixes[0]}.")
            )
        hw = [x.model_copy(update={"qty": rule["count"]}) if x.component == cp["stay_component"] else x
              for x in ctx.hardware(kind)]
        end = cp["hinge_from_end_mm"]
        main = Joint(
            id=f"{pid}-hinge", kind=kind, connection=js.connection, parts=[bay.above, pid, *bay.sides],
            position=(xm, y_in, fz1), hardware=hw, direction=(0, 1, 0), explode=(0, -250, 40),
            params={
                "hinges": [[x, y_in, fz1 - cp["cup_from_edge_mm"]] for x in (fx0 + end, fx1 - end)],
                "above_z": bay.z1, "cup_d_mm": cp["cup_d_mm"],
                # a spring stay: on the flap below the hinge, on the side panel lower down and further back
                "links": [link(pid, "strut", (x, y_in, fz1 - min(100.0, 0.5 * h)),
                               (x, min(y_in + 130, bay.y_back - 10), fz1 - min(170.0, 0.85 * h)))
                          for x in ([bay.x0 + 4, bay.x1 - 4] if rule["count"] > 1 else [bay.x0 + 4])],
            },
        )
        knob = _knob(ctx, f"{pid}-knob", pid, (xm, bay.y_face, fz0 + fp["knob_from_edge_mm"]), (0, -380, 0),
                     axis="x", room=(w, 2 * fp["knob_from_edge_mm"]), front_name=name, thickness=ft)
        mover = Mover(
            id=pid, kind="hinge", label=name, parts=[pid], joints=[knob.id], axis=(-1.0, 0.0, 0.0),
            origin=(0.0, bay.y_face, fz1), angle_deg=float(cp["opening_deg"]), params={},
        )
        info = {"stays": rule["count"], "holds_any_position": bool(cp.get("holds_any_position", False))}
    return Front(
        parts=[part], joints=[main, knob], movers=[mover],
        info={"kind": kind, "parts": [pid], "reveal_mm": r, "bottom_z": fz0, "top_z": fz1, "width_mm": w,
              "height_mm": h, "mass_kg": kg, "connection": js.connection, "joint": main.id} | info,
    )


def drawer_widths(ctx: Context, span: float, n: int, min_middle: float,
                  bounds: tuple[float, float] | None = None) -> tuple[int, int]:
    """Narrowest and widest drawer front (mm) that n drawers side by side can have in a front `span` mm long
    between the legs: the catalog's opening widths, less the room the front apron needs at the ends and
    between the openings. `bounds` (from, to) is where the openings may go when something else (the rail of
    drawers at an end) leaves less than the span. (0, 0) when they do not fit at all."""
    dp = ctx.template.params["drawers"]
    mid = max(dp["min_middle_mm"], min_middle)
    room = (bounds[1] - bounds[0] if bounds else span - 2 * dp["min_end_mm"]) - (n - 1) * mid
    widest = min(dp["max_width_mm"], math.floor(room / n)) - 2 * dp["reveal_mm"]
    narrowest = dp["min_width_mm"] - 2 * dp["reveal_mm"]
    return (narrowest, widest) if widest >= narrowest else (0, 0)


def drawer_room(
    ctx: Context, span: float, n: int, min_middle: float, width: float, bounds: tuple[float, float] | None = None,
) -> float:
    """How far a row of `n` drawers with fronts `width` mm wide can go from one end of its front to the other: the
    length `drawer_layout` leaves beside the row."""
    dp = ctx.template.params["drawers"]
    front = bounds[1] - bounds[0] if bounds else span - 2 * dp["min_end_mm"]
    return front - n * (width + 2 * dp["reveal_mm"]) - (n - 1) * max(dp["min_middle_mm"], min_middle)


def drawer_layout(
    ctx: Context, span: float, n: int, min_middle: float, width: float | None = None, align: str = "center",
    keep_free: float = 0, bounds: tuple[float, float] | None = None, where: str = "between the legs",
    what: str = "",
) -> list[tuple[float, float]]:
    """Openings (x0, x1) for n drawers in a front `span` mm long between the legs.

    `width` is the width of each drawer front (unset: as wide as fits, up to the catalog's widest opening);
    `align` puts the drawers in the middle, at the left or right leg, or half at each end ("sides"). At both
    ends with no width set, the fronts are as wide as leaves `keep_free` mm in the middle (knee room), but
    never narrower than the narrowest front. `bounds` (from, to) narrows where the openings may go (`where`
    says what is around them, `what` names the drawers in messages).
    """
    dp = ctx.template.params["drawers"]
    mid = max(dp["min_middle_mm"], min_middle)
    end = dp["min_end_mm"]
    reveal = dp["reveal_mm"]
    lo, hi = drawer_widths(ctx, span, n, min_middle, bounds)
    left, right = bounds if bounds else (-span / 2 + end, span / 2 - end)
    if hi == 0:
        need = (2 * end if not bounds else 0) + (n - 1) * mid + n * dp["min_width_mm"]
        have = right - left + (2 * end if not bounds else 0)
        many = what.capitalize() or f"{n} drawers"
        raise DesignError(
            f"{many} need {need:.0f} mm of front {where}; there are {max(0, have):.0f} mm. "
            "Choose fewer drawers or a longer top."
        )
    if width is not None and not lo <= width <= hi:
        many = what.capitalize() if what else f"{n} drawers" if n > 1 else "One drawer"
        raise DesignError(
            f"{many} {width:.0f} mm wide do not fit: {where} there is room for fronts of {lo}-{hi} mm "
            f"each. Choose a width in that range{', fewer drawers' if n > 1 else ''} or a longer top."
        )
    k = (n + 1) // 2  # at both ends, the extra one of an odd count goes left
    if width is None and align == "sides" and keep_free > 0:
        # the widest opening whose group at each end stops short of the free middle
        fit = min((-keep_free / 2 - left - (g - 1) * mid) / g for g in (k, n - k) if g)
        width = min(hi, max(lo, math.floor(fit - 2 * reveal)))
    w = (width if width is not None else hi) + 2 * reveal  # opening: front plus a reveal each side
    if align == "sides":
        xs = [left + i * (w + mid) for i in range(k)] + [right - w - i * (w + mid) for i in range(n - k)][::-1]
    else:
        total = n * w + (n - 1) * mid
        x = {"left": left, "right": right - total}.get(align, (left + right) / 2 - total / 2)
        xs = [x + i * (w + mid) for i in range(n)]
    return [(x, x + w) for x in xs]


SIDE_WORDS = {"front": "at the front", "back": "at the back", "left": "at the left end", "right": "at the right end"}


def drawer_measurements(drawers: list[Drawer]) -> list[Measurement]:
    if not drawers:
        return []
    d = drawers[0]
    w, depth, h = d.inside_mm
    runner = {"wood": "beech strips, glued and screwed", "partial": "rollers, partial extension, self-closing"}
    # drawers on several sides of a frame may differ: each size once, with where those drawers are
    sizes: dict[str, list[str]] = {}
    for x in drawers:
        size = f"{x.inside_mm[0]:.0f} x {x.inside_mm[1]:.0f} mm"
        where = SIDE_WORDS.get(x.info.get("side", ""), "")
        if where not in sizes.setdefault(size, []):
            sizes[size].append(where)
    if len(sizes) > 1:
        plan = "; ".join(f"{size} {' and '.join(w for w in wheres if w)}".strip() for size, wheres in sizes.items())
    else:
        plan = f"{w:.0f} x {depth:.0f} mm"
    out = [
        Measurement("drawer_inside", "Inside each drawer", round(h), f"{plan}, {h:.0f} mm high"),
        Measurement("drawer_runner", "Drawer runners", d.runner_mm,
                    runner.get(d.info.get("runner", ""), "full extension, soft close")),
        Measurement(
            "drawer_travel", "Drawer opens", round(d.travel_mm),
            "travel stop fitted" if d.info["stop"] else "as far as the runners go",
        ),
    ]
    return out
