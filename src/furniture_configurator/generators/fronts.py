"""Moving fronts shared by the generators: drawers on runners (doors and flaps follow the same pattern).

A generator describes each opening as a Bay: a rectangle in the front plane, the free depth behind it
and the parts on either side the runners screw to. `drawer()` turns a bay into the drawer's parts,
its joints and a Mover the 3D view animates. Every size comes from the bay, the template's
`params.drawers` and the runner connection's params in the catalog.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ..assembly import Joint, Measurement, Mover, Part
from ..materials import Material
from ..models import HardwareReq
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


def runner_length(ctx: Context, free_depth: float) -> int:
    """Longest runner whose length plus the catalog's extra depth fits behind the front.

    Wooden strips are cut to the box depth: the free depth less the extra, rounded down to the step.
    """
    _, p = runner(ctx)
    if wooden(p):
        n = int((free_depth - p.get("depth_extra_mm", 0)) // p["depth_step_mm"] * p["depth_step_mm"])
        if n < p["min_length_mm"]:
            raise DesignError(
                f"There is {free_depth:.0f} mm behind the drawer front; a drawer on wooden runners needs "
                f"{p['min_length_mm'] + p.get('depth_extra_mm', 0)} mm. Choose a deeper top."
            )
        return n
    fits = [n for n in p["lengths_mm"] if n + p.get("depth_extra_mm", 0) <= free_depth]
    if not fits:
        need = min(p["lengths_mm"]) + p.get("depth_extra_mm", 0)
        raise DesignError(
            f"There is {free_depth:.0f} mm behind the drawer front; the shortest drawer runner needs {need} mm. "
            "Choose a deeper top."
        )
    return max(fits)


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

    length = runner_length(ctx, bay.y_back - y_inner)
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
            f"Drawers need {need:.0f} mm of height under the top for the runners; the aprons give {bay.z1 - bay.z0:.0f} mm."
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
        travel = float(length) if rp.get("travel", "full") == "full" else float(length) * float(rp["travel"])
        stop = travel_limit is not None and travel_limit < travel
        if stop:
            travel = float(travel_limit)
    travel = float(travel)
    stop_p = ctx.connection_params("drawer_stop")
    hb = hs - (stop_p.get("back_drop_mm", 0) if stop else 0)

    xm = (bay.x0 + bay.x1) / 2
    ex = bay.explode
    pid = f"drawer-{i}"
    name = f"Drawer {i}" if ctx.spec.drawers and ctx.spec.drawers > 1 else "Drawer"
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
                    name=f"Runner strip on the {side} bearer" + (f", drawer {i}" if ctx.spec.drawers and ctx.spec.drawers > 1 else ""),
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
    strip_ids = [p.id for p in fixed] + [p.id for p in parts if p.role == "runners"]
    joints.append(
        Joint(
            id=f"{pid}-runners", kind="drawer_runner", connection=cn_runner,
            parts=[bay.sides[0], bay.sides[1], side_l, side_r, *strip_ids],
            position=(xm, y_inner + bd / 2, zr if not wood else bay.z0 + sh), hardware=hw, direction=(0, -1, 0),
            explode=(0, 0, -40),
            params=(
                {"strips": strip_ids, "length_mm": length, "height_mm": sh, "width_mm": sp}
                if wood else {
                    "rails": [[bay.x0 + sp / 2, y_inner + bd / 2, zr], [bay.x1 - sp / 2, y_inner + bd / 2, zr]],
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
    knob_ids = []
    for k, kx in enumerate(knob_x):
        kid = f"{pid}-knob" + (f"-{k + 1}" if two else "")
        knob_ids.append(kid)
        joints.append(
            Joint(
                id=kid, kind="knob", connection=ctx.joint("knob").connection, parts=[front],
                position=(kx, bay.y_face, (fz0 + fz1) / 2), hardware=ctx.hardware("knob"), direction=(0, -1, 0),
                explode=out(380),
                params={"diameter_mm": knob_p.get("diameter_mm", 40), "projection_mm": knob_p.get("projection_mm", 28)},
            )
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
              "reveal_mm": bay.reveal, "volume_dm3": math.prod(inside) / 1e6,
              "runner": "wood" if wood else "bought"},
    )


def drawer_layout(ctx: Context, span: float, n: int, min_middle: float) -> list[tuple[float, float]]:
    """Openings (x0, x1) for n drawers centred in a front `span` mm long between the legs."""
    dp = ctx.template.params["drawers"]
    mid = max(dp["min_middle_mm"], min_middle)
    room = span - 2 * dp["min_end_mm"] - (n - 1) * mid
    w = min(dp["max_width_mm"], room / n)
    if w < dp["min_width_mm"]:
        need = 2 * dp["min_end_mm"] + (n - 1) * mid + n * dp["min_width_mm"]
        raise DesignError(
            f"{n} drawers need {need:.0f} mm of front between the legs; there are {span:.0f} mm. "
            "Choose fewer drawers or a longer top."
        )
    w = math.floor(w)
    end = (span - n * w - (n - 1) * mid) / 2
    out = []
    x = -span / 2 + end
    for _ in range(n):
        out.append((x, x + w))
        x += w + mid
    return out


def drawer_measurements(drawers: list[Drawer]) -> list[Measurement]:
    if not drawers:
        return []
    d = drawers[0]
    w, depth, h = d.inside_mm
    wood = d.info.get("runner") == "wood"
    out = [
        Measurement("drawer_inside", "Inside each drawer", round(h), f"{w:.0f} x {depth:.0f} mm, {h:.0f} mm high"),
        Measurement("drawer_runner", "Drawer runners", d.runner_mm,
                    "beech strips, glued and screwed" if wood else "full extension, soft close"),
        Measurement(
            "drawer_travel", "Drawer opens", round(d.travel_mm),
            "travel stop fitted (FR-07)" if d.info["stop"] else "as far as the runners go",
        ),
    ]
    return out
