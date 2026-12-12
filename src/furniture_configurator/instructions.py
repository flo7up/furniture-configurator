"""Build manual: ordered steps derived from the assembly's parts and joints.

Every number in the text comes from the assembly or the catalog. Each step also says which parts the
3D viewer shows and highlights, so the web app can animate the build step by step.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from .assembly import Assembly, Joint
from .catalog import Catalog
from .purchase import Purchase


@dataclass
class Step:
    id: str
    title: str
    summary: str
    items: list[str]
    tools: list[str] = field(default_factory=list)
    rules: list[str] = field(default_factory=list)
    hardware: list[str] = field(default_factory=list)
    show: list[str] = field(default_factory=list)  # part ids visible in the 3D view
    focus: list[str] = field(default_factory=list)  # part ids highlighted
    joints: list[str] = field(default_factory=list)  # joint ids drawn
    explode: float = 0.0  # 0 assembled .. 1 fully exploded


def mm(v: float) -> str:
    return f"{round(v):,} mm".replace(",", "'")


def _measure(asm: Assembly, mid: str) -> float:
    return next(m.value_mm for m in asm.measurements if m.id == mid)


def _hardware(joints: list[Joint]) -> list[str]:
    c: Counter[str] = Counter()
    for j in joints:
        for h in j.hardware:
            c[h.display] += h.qty
    return [f"{n} x {name}" for name, n in c.items()]


def _common_start(asm: Assembly, cat: Catalog, buy: Purchase, edge_r: float) -> list[Step]:
    every = [p.id for p in asm.parts]
    cut_items = []
    for piece in buy.pieces:
        what = ", ".join(
            f"{asm.part(pid).label} {mm(asm.part(pid).length_mm)}"
            if asm.part(pid).role != "top"
            else f"{asm.part(pid).label} {mm(asm.part(pid).length_mm)} x {mm(asm.part(pid).width_mm)}"
            for pid in piece.parts
        )
        cut_items.append(f"{piece.sku.name}: cut {what} ({piece.offcut}).")
    cut_items.append("Ask for straight cuts only and check each part with a tape measure before you leave.")
    shop_items = [f"{ln.qty} x {ln.name}" for ln in buy.lines if ln.kind != "wood"]
    return [
        Step(
            id="buy",
            title="Buy and have the wood cut",
            summary=f"Everything comes from {buy.shop}. The shop's cutting service makes the {buy.cuts} straight cuts.",
            items=cut_items + [f"Also buy: {s}." for s in shop_items],
            tools=["Tape measure"],
            show=every,
            explode=1.0,
        ),
        Step(
            id="prepare",
            title="Label, sand and round the edges",
            summary="Smooth parts are safer for small hands and take the oil evenly.",
            items=[
                "Write each part's mark (" + ", ".join(p.label for p in asm.parts) + ") in pencil on a face that will be hidden.",
                "Sand every face with 120 grit, then 180 grit, along the grain.",
                (
                    f"Round every edge and corner to about {edge_r:g} mm radius with a sanding block (SF-04). "
                    "The project has not fixed a minimum radius yet."
                ),
                "No splinters or rough spots may remain anywhere a child can reach (SF-11).",
            ],
            tools=["Sanding block", "Sandpaper 120 / 180 grit", "Pencil"],
            rules=["SF-04", "SF-11"],
            show=every,
            focus=every,
            explode=1.0,
        ),
    ]


def _oil_step(asm: Assembly, cat: Catalog, buy: Purchase) -> Step:
    fin = cat.materials.finish
    oil = next((ln for ln in buy.lines if ln.kind == "finish"), None)
    product = oil.name if oil else cat.stock_parts[fin.stock].item
    return Step(
        id="oil",
        title="Oil all parts",
        summary="Finishing before assembly reaches every face, including the hidden ones.",
        items=[
            f"Apply {fin.coats} thin coats of {product}; wipe off the surplus after about 15 minutes.",
            "Sand lightly with 240 grit between coats.",
            "Use only a finish declared to EN 71-3 (SF-13) and let it cure fully, as the can says, before children use the table.",
        ],
        tools=["Lint-free cloth", "Sandpaper 240 grit", "Gloves"],
        rules=["SF-13"],
        show=[p.id for p in asm.parts],
        focus=[p.id for p in asm.parts],
        explode=1.0,
    )


def _frame_manual(asm: Assembly, cat: Catalog, buy: Purchase, edge_r: float) -> list[Step]:
    legs = asm.parts_by_role("legs")
    aprons = asm.parts_by_role("aprons")
    top = asm.part("top")
    brackets = asm.joints_by_kind("leg_frame")
    clips = asm.joints_by_kind("top_fixing")
    glides = asm.joints_by_kind("floor")
    cn_frame = cat.connections[brackets[0].connection]
    cn_clip = cat.connections[clips[0].connection]
    reach = cn_frame.params.get("bracket_reach_mm", 50)
    kerf = cn_frame.params.get("kerf_depth_mm")
    pilot = cn_frame.params.get("pilot_bore_mm")
    ah = aprons[0].width_mm
    inset = _measure(asm, "overhang")
    template = cat.play_table_options[asm.option].design
    setback = template.apron_setback_mm if template else 0
    span_x = asm.length_mm - 2 * inset
    span_y = asm.width_mm - 2 * inset
    diag = math.hypot(span_x, span_y)
    margin = cn_clip.params.get("screw_margin_mm", 6)

    clip_lines = []
    for a in aprons:
        mine = [j for j in clips if j.parts[0] == a.id]
        along = 0 if a.grain == "x" else 1
        start = a.center[along] - a.length_mm / 2
        marks = ", ".join(mm(j.position[along] - start) for j in mine)
        clip_lines.append(f"{a.label}: {marks} from the {'left' if along == 0 else 'front'} end")

    ids_frame = [p.id for p in legs + aprons]
    steps = _common_start(asm, cat, buy, edge_r)
    steps += [
        Step(
            id="kerfs",
            title="Saw the bracket kerfs and clip recesses",
            summary="The corner brackets hook into saw kerfs on the inside of the aprons.",
            items=[
                f"On the inside face of every apron, mark a line {mm(reach)} from each end."
                + (f" Saw a kerf about {mm(kerf)} deep on each line." if kerf else ""),
                "Check the distance against the leaflet that comes with your brackets; it wins if it differs.",
                "Mark the clip positions on the inside top edge: " + "; ".join(clip_lines) + ".",
                "At each mark, cut a shallow recess as deep as the clip is thick so the top will sit flat.",
            ],
            tools=["Hand saw or jigsaw", "Square", "Chisel"],
            show=[a.id for a in aprons],
            focus=[a.id for a in aprons],
            joints=[j.id for j in brackets + clips],
            explode=0.6,
        ),
        Step(
            id="hanger-bolts",
            title="Fit the hanger bolts in the legs",
            summary="Each leg gets one M8 hanger bolt at its inside corner.",
            items=[
                f"On each leg, mark the inside corner edge {mm(ah / 2)} below the top end (the end that meets the top).",
                f"Drill a {pilot} mm pilot hole there, aimed at the centre of the leg at 45 degrees."
                if pilot else "Drill a pilot hole there, aimed at the centre of the leg at 45 degrees.",
                (
                    "Lock two M8 nuts together on the hanger bolt and screw it in with a spanner, "
                    "leaving enough thread for the bracket, washer and nut. Then remove the two nuts."
                ),
            ],
            tools=["Drill/driver", f"Wood drill {pilot} mm" if pilot else "Wood drill", "13 mm spanner"],
            hardware=[f"{len(legs)} x Hanger bolt M8"],
            show=[p.id for p in legs],
            focus=[p.id for p in legs],
            joints=[j.id for j in brackets],
            explode=0.6,
        ),
        _oil_step(asm, cat, buy),
        Step(
            id="frame",
            title="Join legs and aprons into the frame",
            summary="Build the frame upside down on a blanket.",
            items=[
                "Stand the four legs upside down and place the aprons between them: "
                + ", ".join(f"{a.label} ({a.name.split(', ')[1]})" for a in aprons) + ".",
                "Hook a corner bracket into the two kerfs at each corner and screw it to both aprons.",
                (
                    "Slide the bracket over the leg's hanger bolt, add washer and nut, and tighten until the leg pulls "
                    f"tight against both aprons, with the apron faces {mm(setback)} back from the leg faces."
                ),
                f"Check the frame is square: both diagonals across the leg corners measure {mm(diag)}.",
            ],
            tools=["13 mm spanner", "Screwdriver", "Tape measure"],
            hardware=_hardware(brackets),
            show=ids_frame,
            focus=ids_frame,
            joints=[j.id for j in brackets],
            explode=0.0,
        ),
        Step(
            id="top",
            title="Fasten the top",
            summary="Clips hold the top but let the solid wood move with the seasons. Never glue the top.",
            items=[
                "Lay the top face down on a blanket and set the frame upside down on it.",
                f"Centre the frame: every leg sits {mm(inset)} in from the edges.",
                (
                    f"Put a clip in each recess and screw it to the top with screws no longer than {mm(top.thickness_mm - margin)} "
                    "so no tip can come through the top (SF-12)."
                ),
            ],
            tools=["Drill/driver", "Tape measure"],
            rules=["SF-12"],
            hardware=_hardware(clips),
            show=[p.id for p in asm.parts],
            focus=["top"],
            joints=[j.id for j in brackets + clips],
            explode=0.0,
        ),
        _finish_step(asm, glides, extra=[
            "Re-tighten the bracket nuts after two weeks and then every few months (SF-14).",
            "Sit-on loads are not checked yet (SF-10): treat it as a table, not a seat, for now.",
        ], rules=["SF-14", "SF-10"]),
    ]
    return steps


def _finish_step(asm: Assembly, glides: list[Joint], extra: list[str], rules: list[str]) -> Step:
    return Step(
        id="finish",
        title="Glides, turn over, final check",
        summary="Two people turn the table over.",
        items=[
            "Tap a felt glide centred under each leg.",
            "Turn the table upright and push on each corner and sideways on the top: nothing may wobble or creak.",
            *extra,
        ],
        tools=["Hammer"],
        rules=rules,
        hardware=_hardware(glides),
        show=[p.id for p in asm.parts],
        joints=[j.id for j in glides],
        explode=0.0,
    )


def _direct_legs_manual(asm: Assembly, cat: Catalog, buy: Purchase, edge_r: float) -> list[Step]:
    legs = asm.parts_by_role("legs")
    top = asm.part("top")
    plates = asm.joints_by_kind("leg_top")
    glides = asm.joints_by_kind("floor")
    cn = cat.connections[plates[0].connection]
    pilot = cn.params.get("pilot_bore_mm")
    margin = cn.params.get("screw_margin_mm", 6)
    p0 = plates[0].params
    steps = _common_start(asm, cat, buy, edge_r)
    steps += [
        _oil_step(asm, cat, buy),
        Step(
            id="hanger-bolts",
            title="Fit the hanger bolts in the legs",
            summary="Each leg gets one M8 hanger bolt in the centre of its top end.",
            items=[
                "Find the centre of each leg's top end by drawing both diagonals.",
                f"Drill a {pilot} mm pilot hole straight down, about half the hanger bolt's length deep."
                if pilot else "Drill a pilot hole straight down, about half the hanger bolt's length deep.",
                (
                    "Lock two M8 nuts together on the hanger bolt, screw it in with a spanner until the wood thread "
                    "is fully in, then remove the nuts."
                ),
            ],
            tools=["Drill/driver", f"Wood drill {pilot} mm" if pilot else "Wood drill", "13 mm spanner"],
            hardware=[f"{len(legs)} x Hanger bolt M8"],
            show=[p.id for p in legs],
            focus=[p.id for p in legs],
            explode=0.7,
        ),
        Step(
            id="plates",
            title="Screw the mounting plates to the top",
            summary="The plates carry the legs, so their position sets the leg position.",
            items=[
                "Lay the top face down on a blanket.",
                (
                    f"Mark each leg centre {mm(p0['from_short_edge_mm'])} from the short edge and "
                    f"{mm(p0['from_long_edge_mm'])} from the long edge."
                ),
                f"Centre a plate on each mark with its long side ({mm(p0['plate_size_mm'][0])}) along the table's length.",
                (
                    f"Pre-drill and fix each plate with 4 screws no longer than {mm(top.thickness_mm - margin)} "
                    "so no tip can come through the top (SF-12)."
                ),
            ],
            tools=["Drill/driver", "Tape measure", "Square"],
            rules=["SF-12"],
            hardware=_hardware(plates)[:1] + [h for h in _hardware(plates) if "screw" in h.lower()],
            show=["top"],
            focus=["top"],
            joints=[j.id for j in plates],
            explode=0.0,
        ),
        Step(
            id="legs",
            title="Screw in the legs",
            summary="Hand-tight is enough; the leg end must sit flat on the plate.",
            items=[
                "Screw each leg into its plate by hand until the end sits flat.",
                "Turn it back a little if needed so the leg faces run parallel to the table edges.",
            ],
            show=[p.id for p in asm.parts],
            focus=[p.id for p in legs],
            joints=[j.id for j in plates],
            explode=0.0,
        ),
        _finish_step(asm, glides, extra=[
            f"{cn.kid_notes}. Re-tighten the legs every few months.",
            "This design is a table, not a seat: children must not sit or stand on it (SF-10).",
        ], rules=["SF-10"]),
    ]
    return steps


def manual(asm: Assembly, cat: Catalog, buy: Purchase) -> list[Step]:
    template = cat.play_table_options[asm.option].design
    edge_r = template.edge_radius_mm if template else 0
    if asm.structure == "ST-01":
        return _frame_manual(asm, cat, buy, edge_r)
    if asm.structure == "ST-02":
        return _direct_legs_manual(asm, cat, buy, edge_r)
    raise ValueError(f"No manual for {asm.structure} yet")


def to_markdown(asm: Assembly, steps: list[Step], title: str) -> str:
    out = [f"# {title}", ""]
    for n, s in enumerate(steps, 1):
        out += [f"## {n}. {s.title}", "", s.summary, ""]
        out += [f"- {i}" for i in s.items]
        if s.hardware:
            out += ["", "Hardware: " + ", ".join(s.hardware)]
        if s.tools:
            out += ["", "Tools: " + ", ".join(s.tools)]
        out.append("")
    return "\n".join(out)
