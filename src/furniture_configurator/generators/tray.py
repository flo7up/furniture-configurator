"""Play tray on a table top (the option's params.tray): a rim of strips standing on edge around the top,
compartments at the ends, and a lid in two halves that rests on the rim.

The top is solid wood, so it swells and shrinks across its width (y) with the seasons. Strips along its grain
(the front and back of the rim, the dividers in a row of compartments) are glued their full length and screwed
from below through the top. Strips across the grain (the ends of the rim, the wall between the compartments and
the play area) are glued and screwed only in the middle; their other screws sit in wide holes under a large
washer, and the walls stop short of the rim at both ends, so the top can move under them. The end strips run the
full depth like breadboard ends; the front and back strips butt against them unglued, so the corners can slide.
All of it goes on before the top goes on the frame.

With a lid the table is built lower (Context.top_drop_mm) by half the rim and the lid, so the play surface and
the lid top straddle the size mark's table height, as far as the knee room allows (settle()).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from ..assembly import Assembly, Joint, Measurement, Mover, Part
from ..materials import Material, MaterialError, resolve_board, resolve_timber
from . import Context, DesignError

SIDES = ((-1, "left"), (1, "right"))


@dataclass
class _Strip:
    id: str
    label: str
    name: str
    x: tuple[float, float]
    y: tuple[float, float]
    along: bool  # along the top's grain (x): glued its full length


def kind(ctx: Context) -> str:
    """none, rim or lid."""
    if "tray" not in ctx.template.controls:
        return "none"
    return ctx.spec.tray or "none"


def _params(ctx: Context) -> dict:
    return ctx.template.params.get("tray", {})


def rim_material(ctx: Context) -> Material:
    """Strips for the rim and the dividers: the section nearest the chosen rim height, long enough for the longest
    strip in one piece."""
    t, spec = ctx.template, ctx.spec
    role = t.roles["rim"]
    thick = (role.thickness_mm or (20, 20))[0]
    longest = max(spec.length_mm - 2 * thick, spec.width_mm)
    want = spec.rim_height_mm or _params(ctx).get("rim_heights_mm", [40])[0]
    try:
        return resolve_timber(ctx.cat, ctx.shop, "rim", role, ctx.species("rim"), min_length=longest,
                              square=False, preferred=want)
    except MaterialError as e:
        species = ctx.species("rim")
        names = " or ".join(ctx.cat.species_name(s).lower() for s in species)
        stocked = any(i.stock in role.stock and i.species in species for i in ctx.shop.items)
        if not stocked:
            raise DesignError(f"{ctx.shop.shop} sells no {names} strips for the rim; choose another wood for it") from e
        raise DesignError(f"{ctx.shop.shop} has no {names} strips {longest} mm long for the rim; choose a shorter "
                          "table or another wood for the rim") from e


def lid_material(ctx: Context) -> Material:
    """Board for the two lid halves, each as long as the top and half as deep."""
    t, spec = ctx.template, ctx.spec
    gap = _params(ctx).get("lid_gap_mm", 2)
    return resolve_board(ctx.cat, ctx.shop, "lid", t.roles["lid"], ctx.species("lid"),
                         spec.length_mm, math.ceil((spec.width_mm - gap) / 2))


def drop(ctx: Context) -> int:
    """How far below the size mark's table height to build a table whose tray has a lid: half the rim and the lid,
    so the play surface sits as far below the table height as the lid top sits above it."""
    if kind(ctx) != "lid" or ctx.template.height_from != "table":
        return 0
    return round((rim_material(ctx).width_mm + lid_material(ctx).thickness_mm) / 2)


def settle(ctx: Context, asm: Assembly) -> bool:
    """Lower the table only as far as the knees allow: when the first build leaves too little knee room, the
    shortfall comes off the drop. True when the piece has to be built again."""
    if not ctx.top_drop_mm:
        return False
    from ..checks import knee_need

    knee, need = asm.measurement("knee_room"), knee_need(ctx)
    if knee is None or need is None or knee >= need:
        return False
    ctx.auto["top_drop_wanted_mm"] = ctx.top_drop_mm
    ctx.top_drop_mm = max(0, ctx.top_drop_mm - math.ceil(need - knee))
    return True


def screw_spots(length: float, cp: dict, odd: bool) -> list[float]:
    """Screws along a strip, from its middle (mm): at most max_spacing apart, end_distance from the ends. A strip
    across the grain gets an odd number, so one sits in the middle, where it stays fixed."""
    end = cp.get("end_distance_mm", 30)
    span = max(0.0, length - 2 * end)
    n = max(2, math.ceil(span / cp.get("max_spacing_mm", 150)) + 1)
    if odd and n % 2 == 0:
        n += 1
    return [round(-span / 2 + span * i / (n - 1), 1) for i in range(n)]


def rows_error(n: int, L: float, W: float, rt: float, p: dict) -> str | None:
    """Why n compartments (a row at each end, the left end taking the odd one) do not fit a top L x W inside a
    rim of strips rt thick, or None when they fit."""
    per_end = (math.ceil(n / 2), n // 2)
    cw = p.get("compartment_width_mm", 150)
    play = L - 2 * rt - sum(cw + rt for m in per_end if m)
    if n and play < p.get("min_play_mm", 300):
        return (f"{n} compartments leave {play:.0f} mm to play between them on a {L:g} mm table (at least "
                f"{p.get('min_play_mm', 300)} mm); choose fewer compartments or a longer table")
    for m in per_end:
        if m and (depth := (W - 2 * rt - (m - 1) * rt) / m) < p.get("min_compartment_mm", 80):
            return (f"{m} compartments at one end of a {W:g} mm deep table are only {depth:.0f} mm front to back "
                    f"(at least {p.get('min_compartment_mm', 80)} mm); choose fewer compartments")
    return None


def apply(ctx: Context, asm: Assembly) -> None:
    """Add the tray's parts, joints, lid movers, measurements and analysis to a table built by its generator."""
    k = kind(ctx)
    if k == "none":
        return
    t, spec, cat = ctx.template, ctx.spec, ctx.cat
    p = _params(ctx)
    top = asm.part("top")
    L, W, tt = top.length_mm, top.width_mm, top.thickness_mm
    z0 = top.center[2] + tt / 2  # the play surface
    rim = rim_material(ctx)
    rh, rt = rim.width_mm, rim.thickness_mm

    fix = ctx.joint("tray_fixing")
    cp = cat.connections[fix.connection].params
    screw = next(h for h in ctx.hardware("tray_fixing") if h.length_mm)
    bite = screw.length_mm - tt
    if bite < cp.get("min_bite_mm", 15):
        raise DesignError(f"Through a {tt:g} mm top the {screw.length_mm:g} mm screws hold only {bite:g} mm in the "
                          f"rim (at least {cp.get('min_bite_mm', 15)} mm); choose a thinner top")
    if rh - bite < cp.get("min_cover_mm", 10):
        raise DesignError(f"A {rh} mm rim is too low for the {screw.length_mm:g} mm screws through a {tt:g} mm top")

    xi, yi = L / 2 - rt, W / 2 - rt  # inside the rim, from the middle
    strips = [
        _Strip("rim-1", "R1", "Rim, front", (-xi, xi), (-W / 2, -yi), True),
        _Strip("rim-2", "R2", "Rim, right end", (xi, L / 2), (-W / 2, W / 2), False),
        _Strip("rim-3", "R3", "Rim, back", (-xi, xi), (yi, W / 2), True),
        _Strip("rim-4", "R4", "Rim, left end", (-L / 2, -xi), (-W / 2, W / 2), False),
    ]

    # Compartments: a row at each end, the left end first; a wall across the grain closes off each row.
    n = spec.tray_compartments or 0
    err = rows_error(n, L, W, rt, p)
    if err:
        raise DesignError(err)
    lo, hi = t.limits.get("tray_compartments", (0, 6))
    fit = max((k for k in range(int(lo), int(hi) + 1) if rows_error(k, L, W, rt, p) is None), default=0)
    per_end = {-1: math.ceil(n / 2), 1: n // 2}
    cw = p.get("compartment_width_mm", 150)
    gap = p.get("divider_gap_mm", 3)
    play = 2 * xi - sum(cw + rt for m in per_end.values() if m)
    supports = [-xi, xi]  # where the lid rests across its length: the end strips, and the walls
    rows: dict[str, dict] = {}
    k_div = 0
    for sx, side in SIDES:
        m = per_end[sx]
        if not m:
            continue
        inner = sx * xi
        row_x = tuple(sorted((inner, inner - sx * cw)))
        wall_x = tuple(sorted((inner - sx * cw, inner - sx * (cw + rt))))
        depth = (2 * yi - (m - 1) * rt) / m
        k_div += 1
        strips.append(_Strip(f"wall-{side[0]}", f"P{k_div}", f"Compartment wall, {side}", wall_x,
                             (-yi + gap, yi - gap), False))
        supports += list(wall_x)
        for j in range(1, m):
            k_div += 1
            y = -yi + j * depth + (j - 1) * rt
            strips.append(_Strip(f"divider-{side[0]}{j}", f"P{k_div}", f"Compartment divider, {side} {j}", row_x,
                                 (y, y + rt), True))
        rows[side] = {"count": m, "width_mm": cw, "depth_mm": round(depth, 1), "x_mm": list(row_x)}

    washer = [h for h in ctx.hardware("tray_fixing") if h.component != screw.component and not h.consumable]
    glue = [h for h in ctx.hardware("tray_fixing") if h.consumable]
    for s in strips:
        lx, ly = s.x[1] - s.x[0], s.y[1] - s.y[0]
        length = lx if s.along else ly
        cx, cy = (s.x[0] + s.x[1]) / 2, (s.y[0] + s.y[1]) / 2
        out = (0 if abs(cx) < 1 or not s.id.startswith("rim") else math.copysign(80, cx),
               0 if abs(cy) < 1 or not s.id.startswith("rim") else math.copysign(80, cy))
        asm.parts.append(Part(
            id=s.id, label=s.label, role="rim", name=s.name, material=rim,
            length_mm=length, width_mm=rh, thickness_mm=rt,
            center=(cx, cy, z0 + rh / 2), size=(lx, ly, rh), grain="x" if s.along else "y",
            explode=(out[0], out[1], 400),
        ))
        spots = screw_spots(length, cp, odd=not s.along)
        hw = [screw.model_copy(update={"qty": len(spots)})]
        if not s.along:
            hw += [h.model_copy(update={"qty": len(spots) - 1}) for h in washer]
        asm.joints.append(Joint(
            id=f"{s.id}-screws", kind="tray_fixing", connection=fix.connection, parts=[s.id, "top"],
            position=(cx, cy, z0), hardware=hw + glue, direction=(0.0, 0.0, 1.0), explode=(out[0], out[1], 330),
            params={
                "screws_mm": spots, "along": "x" if s.along else "y",
                "glue_mm": round(length) if s.along else min(round(length), cp.get("glue_middle_mm", 60)),
                "fixed": list(range(len(spots))) if s.along else [len(spots) // 2],
                "hole_mm": cp.get("clearance_hole_mm", 4.5),
                "wide_hole_mm": None if s.along else cp.get("slot_hole_mm", 9),
            },
        ))
    asm.materials["rim"] = rim

    info: dict = {
        "kind": k, "rim_height_mm": rh, "rim_thickness_mm": rt, "surface_mm": round(z0, 1),
        "play_mm": [round(play), round(2 * yi)], "rows": rows, "drop_mm": ctx.top_drop_mm,
        "drop_wanted_mm": ctx.auto.get("top_drop_wanted_mm", ctx.top_drop_mm),
        "strips": [s.id for s in strips],
    }
    lid_top = z0 + rh
    if k == "lid":
        lid_top = _lid(ctx, asm, info, L, W, xi, yi, z0 + rh, sorted(supports))
    asm.height_mm = round(lid_top)
    asm.analysis["tray"] = info
    # what the designer's compartment control may offer on this top
    asm.analysis.setdefault("layout", {})["tray_compartments_max"] = fit
    _measure(ctx, asm, info, rh, z0, lid_top, play, 2 * yi, rows)
    note = cat.connections[fix.connection].kid_notes
    if note and note not in asm.notes:
        asm.notes.append(note)


def _lid(ctx: Context, asm: Assembly, info: dict, L: float, W: float, xi: float, yi: float, zl: float,
         supports: list[float]) -> float:
    """Two lid halves on the rim, each kept in place by a block under each outer corner, just inside the rim.
    Returns the height of the lid top."""
    t, cat = ctx.template, ctx.cat
    p = _params(ctx)
    lid = lid_material(ctx)
    tl = lid.thickness_mm
    lg, play, bl = p.get("lid_gap_mm", 2), p.get("lid_play_mm", 2), p.get("block_length_mm", 80)
    depth = (W - lg) / 2
    blocks = resolve_timber(cat, ctx.shop, "lid_blocks", t.roles["lid_blocks"], ctx.species("lid_blocks"),
                            min_length=bl, square=False)
    bw, bt = blocks.width_mm, blocks.thickness_mm  # lying flat under the lid
    lid_j = ctx.joint("tray_lid")
    lift = cat.connections[lid_j.connection].params.get("lift_mm", 260)
    halves = []
    for sy, which, mark in ((-1, "front", "H1"), (1, "back", "H2")):
        pid = f"lid-{which}"
        asm.parts.append(Part(
            id=pid, label=mark, role="lid", name=f"Lid, {which} half", material=lid,
            length_mm=L, width_mm=depth, thickness_mm=tl,
            center=(0.0, sy * (lg + depth) / 2, zl + tl / 2), size=(L, depth, tl), grain="x",
            explode=(0.0, sy * 60, 560),
        ))
        ids, joints = [], []
        for sx, side in SIDES:
            bid = f"{pid}-block-{side[0]}"
            bx, by = sx * (xi - play - bl / 2), sy * (yi - play - bw / 2)
            asm.parts.append(Part(
                id=bid, label=f"{mark}{side[0].upper()}", role="lid_blocks", name=f"Lid block, {which} {side}",
                material=blocks, length_mm=bl, width_mm=bw, thickness_mm=bt,
                center=(bx, by, zl - bt / 2), size=(bl, bw, bt), grain="x", explode=(0.0, sy * 60, 500),
            ))
            jid = f"{bid}-screws"
            asm.joints.append(Joint(
                id=jid, kind="tray_lid", connection=lid_j.connection, parts=[bid, pid], position=(bx, by, zl),
                hardware=ctx.hardware("tray_lid"), direction=(0.0, 0.0, 1.0), explode=(0.0, sy * 60, 530),
                params={"screws_mm": [-bl / 4, bl / 4], "play_mm": play},
            ))
            ids.append(bid)
            joints.append(jid)
        asm.movers.append(Mover(
            id=pid, kind="slide", label=f"Lid, {which} half", parts=[pid, *ids], joints=joints,
            axis=(0.0, 0.0, 1.0), travel_mm=lift, params={"lift_off": True},
        ))
        halves.append(pid)
    asm.materials["lid"] = lid
    asm.materials["lid_blocks"] = blocks
    rho = cat.species(lid.species).density_kg_m3 or 0
    rho_b = cat.species(blocks.species).density_kg_m3 or 0
    mass = (rho * L * depth * tl + 2 * rho_b * bl * bw * bt) / 1e9
    gaps = [b - a for a, b in zip(supports[::2], supports[1::2])]
    info["lid"] = {
        "parts": halves, "thickness_mm": tl, "depth_mm": round(depth, 1), "length_mm": L,
        "mass_kg": round(mass, 2), "span_mm": round(max(gaps), 1), "supports_mm": [round(v, 1) for v in supports],
        "top_mm": round(zl + tl, 1),
    }
    return zl + tl


def _measure(ctx: Context, asm: Assembly, info: dict, rh: float, z0: float, lid_top: float, play: float,
             depth: float, rows: dict) -> None:
    """Heights and sizes of the tray in the measurements list; with a lid the table height becomes the height of
    the play surface, built lower than the size mark's table."""
    if info.get("lid"):
        for m in asm.measurements:
            if m.id == "table_height":
                m.label = "Play surface height"
                m.note = (f"Size mark {ctx.spec.size_mark} table {ctx.table_height_mm} mm; with the lid on, its top is "
                          f"at {lid_top:.0f} mm")
                m.value_mm = round(z0)
    asm.measurements.append(Measurement("rim_height", "Rim height", rh, "Above the play surface"))
    if info.get("lid"):
        asm.measurements.append(Measurement("lid_height", "Lid top height", round(lid_top), "With the lid on"))
    asm.measurements.append(Measurement("play_area", "Play area", round(play), f"{depth:.0f} mm front to back"))
    for side, r in rows.items():
        asm.measurements.append(Measurement(
            f"compartments_{side}", f"Inside each compartment, {side} end", rh,
            f"{r['width_mm']:.0f} x {r['depth_mm']:.0f} mm, {rh:.0f} mm deep; {r['count']} at this end",
        ))
