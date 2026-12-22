"""Build manual for wall-hung pieces (ST-17): boards on rods or brackets, or a box on a French cleat or hangers.

Every step that makes holes carries drill rows; the wall itself gets a drawing with every hole, its height above
the floor and its distance from the piece's left end, and a row per hole with the bit, the depth and whether the
hammer setting is on, all for the wall type the person chose (walls.yaml).
"""
from __future__ import annotations

from typing import TYPE_CHECKING

from . import holes as hs
from . import wallmount
from .assembly import Joint, Part
from .drilling import Drill, Sketch, hole, labels, wall_sketch

if TYPE_CHECKING:
    from .instructions import Step, _Manual


def _mm(v: float) -> str:
    from .instructions import mm

    return mm(v)


def _wall(m: _Manual) -> dict:
    return m.cat.wall(m.asm.analysis["mount"]["wall"])


def _detector_line() -> str:
    return ("Before you drill, check the wall for water pipes and electric cables with a detector: they often run "
            "straight up and down from sockets and switches, and straight across 15-30 cm under the ceiling.")


def _wall_drill(m: _Manual, joints: list[Joint], what: str, w: dict, fixture_mm: float, at: str) -> list[Drill]:
    """The plug holes in the wall for these joints: bit, depth and hammer from the wall type."""
    n = sum(len(j.params.get("wall_holes", [])) for j in joints)
    if not n:
        return []
    sc = wallmount.screw_for(m.cat, w, fixture_mm)
    depth = wallmount.hole_depth(w, sc["length_mm"] if sc else 0, fixture_mm)
    hammer = "hammer setting on" if w.get("hammer") else "hammer setting off"
    return [Drill(what=what, parts=f"wall ({w['label'].lower()})", count=n, d_mm=w["plug"]["d_mm"], depth_mm=depth,
                  at=at + ("" if depth else ", through the plasterboard"), angle=hammer, spots=hs.wall(m.asm, joints))]


def _sketch(m: _Manual, joints: list[Joint], outline: list[list[float]]) -> Sketch:
    a = m.asm.analysis
    L = m.asm.length_mm
    ids = {j.id for j in joints}
    holes = [h for h in a["wall_holes"] if h["joint"] in ids]
    d = max((_hole_d(m, j) for j in joints), default=8)
    return wall_sketch(L, outline, holes, d)


def _hole_d(m: _Manual, j: Joint) -> float:
    cp = m.cat.connections[j.connection].params
    if cp.get("own_plug"):
        return cp.get("wall_hole_d_mm", 10)
    return _wall(m)["plug"]["d_mm"]


def _plug_items(m: _Manual, w: dict) -> list[str]:
    plug = w["plug"]["label"]
    if w.get("cavity"):
        return [(f"Drill each hole {w['plug']['d_mm']} mm through the plasterboard without the hammer setting, fold "
                 f"a {plug} and push it in until its collar sits flush; it opens behind the board when the screw "
                 "goes in.")]
    return [(f"Drill each hole {w['plug']['d_mm']} mm with the {'hammer setting on' if w.get('hammer') else 'hammer setting off (it would break the hollow brick or the soft stone)'}"
             f", vacuum the dust out and tap a {plug} in flush with the wall.")]


def steps(m: _Manual) -> list[Step]:
    if m.asm.parts_by_role("boards"):
        return _boards(m)
    return _box(m)


def _final(m: _Manual, extra: list[str]) -> Step:
    from .instructions import Step

    asm = m.asm
    pull = next((r for r in m.results if r.rule == "SF-18"), None)
    warn = [f"Pulling on it: {pull.summary} {pull.fix}"] if pull and pull.status == "warn" else []
    return Step(
        id="finish",
        title="Load it and check",
        summary="Put things on it slowly and look at it from the side.",
        items=[
            *extra,
            "Put the load on bit by bit and check with the spirit level that nothing tilts forward.",
            *warn,
            (f"It was checked for {m.cat.shelf_load(asm.analysis['mount']['load'])['label'].lower()} "
             f"({m.cat.shelf_load(asm.analysis['mount']['load'])['kg_per_m']} kg per metre of shelf). Heavier "
             "things need the check again with that load."),
            "No climbing or hanging on it: it is a shelf, not a ladder.",
            m.checked(),
        ],
        tools=["Spirit level"],
        rules=["FR-12", "SF-18"],
        show=m.every,
        joints=[j.id for j in asm.joints if j.kind == "mount"],  # what holds it: rods, brackets, hangers, strip
        explode=0.0,
    )


# ------------------------------------------------------------------------------------------------- boards
def _boards(m: _Manual) -> list[Step]:
    from .instructions import Step, _hardware

    asm, cat = m.asm, m.cat
    a = asm.analysis
    boards: list[Part] = asm.parts_by_role("boards")
    mounts = asm.joints_by_kind("mount")
    conn = cat.connections[mounts[0].connection]
    cp = conn.params
    rods = a["mount"]["kind"] == "rods"
    w = _wall(m)
    L, D = asm.length_mm, asm.width_mm
    per = a["mount"]["count"]
    xs = sorted({round(j.params["from_left_mm"]) for j in mounts})
    at_x = ", ".join(_mm(x) for x in xs) + " from the left end"
    tb = boards[0].thickness_mm
    outline = [[0, p.center[2] - tb / 2, L, p.center[2] + tb / 2] for p in boards]
    steps = m.start()
    if rods:
        rh = hole(conn, "rod")
        depth = mounts[0].params["hole_depth_mm"]
        steps.append(Step(
            id="rod-holes",
            title="Drill the rod holes in the boards",
            summary="Each board slides on its rods, so the holes must run straight into the back edge.",
            items=[
                (f"On the back edge of {labels(boards)}, mark {per} hole centres {at_x}, in the middle of the "
                 f"{tb} mm thickness."),
                (f"Drill each one {rh.get('d_mm', 12)} mm across and {_mm(depth)} deep, square to the edge and parallel "
                 "to the faces: a dowelling jig or a drill guide keeps the bit straight. Put tape on the bit at the "
                 "depth."),
                ("Push a rod into each hole by hand: it should slide in and come out again without force."
                 + (f" The board is only {_mm(D)} deep, so saw each rod to {_mm(mounts[0].params['rod_mm'])} with a "
                    "hacksaw and file the end smooth." if mounts[0].params["rod_mm"] < cp.get("rod_len_mm", 200) else "")),
            ],
            tools=["Drill/driver", f"Wood drill {rh.get('d_mm', 12)} mm, long", "Dowelling jig or drill guide",
                   "Tape measure", "Pencil", "Masking tape"],
            show=[p.id for p in boards],
            focus=[p.id for p in boards],
            joints=[j.id for j in mounts],
            explode=1.0,
            drill=[Drill(what="Rod holes along the depth", parts=labels(boards), count=len(mounts),
                         d_mm=rh.get("d_mm", 12), depth_mm=depth,
                         at=f"back edge, {at_x}, in the middle of the thickness", spots=hs.rods(asm, mounts))],
        ))
    steps.append(m.oil())
    z_rows = sorted({round(h["z_mm"]) for h in a["wall_holes"]}, reverse=True)
    if rods:
        hole_d, hole_depth = cp.get("wall_hole_d_mm", 10), cp.get("wall_hole_depth_mm", 70)
        mark = [("Draw a level line for each board at the height of its rods (the middle of the board): "
                 + ", ".join(_mm(z) for z in z_rows) + " above the floor."),
                f"On every line mark the rods {at_x} of the board."]
        drill = [Drill(what="Rod plug holes", parts=f"wall ({w['label'].lower()})", count=len(mounts), d_mm=hole_d,
                       depth_mm=hole_depth, at="on the marks, square to the wall",
                       angle="hammer setting on" if w.get("hammer") else "hammer setting off", spots=hs.wall(asm, mounts))]
        drill_items = [(f"Drill each mark {hole_d} mm across and {hole_depth} mm deep, square to the wall, with the "
                        f"{'hammer setting on' if w.get('hammer') else 'hammer setting off'}; vacuum out the dust "
                        "and push in the plug from the rod set.")]
    else:
        b = mounts[0].params["bracket"]
        end = cp.get("hole_from_end_mm", 25)
        mark = [("Draw a level line for the underside of each board: "
                 + ", ".join(_mm(p.center[2] - tb / 2) for p in boards) + " above the floor."),
                (f"Hold a bracket with its arm against the line {at_x} and mark its two holes through it (about "
                 f"{_mm(end)} and {_mm(b['height_mm'] - end)} below the line).")]
        drill = _wall_drill(m, mounts, "Plug holes for the brackets", w, cp.get("fixture_mm", 2),
                            "on the marks through the bracket")
        drill_items = _plug_items(m, w)
    steps.append(Step(
        id="wall",
        title="Mark and drill the wall",
        summary=f"Every board hangs on its own {'rods' if rods else 'brackets'}: {per} per board, "
                f"{len(mounts)} in all.",
        items=[_detector_line(), *mark, *drill_items],
        tools=["Spirit level", "Tape measure", "Pencil", "Pipe and cable detector",
               "Hammer drill" if w.get("hammer") else "Drill/driver", "Vacuum cleaner"],
        rules=["FR-12"],
        hardware=[],
        show=m.every,
        joints=[j.id for j in mounts],
        explode=0.0,
        drill=drill,
        sketches=[_sketch(m, mounts, outline)],
    ))
    if rods:
        fit_items = [
            ("Screw the rods into their plugs as the set's leaflet shows, all the way, and check with the spirit "
             "level that each pair points straight out and level."),
            ("Slide each board onto its rods until the back edge meets the wall. A board that tips forward a little "
             "can be shimmed with a strip of tape in the top of each hole."),
        ]
    else:
        b = mounts[0].params["bracket"]
        sc = wallmount.screw_for(cat, w, cp.get("fixture_mm", 2))
        fit_items = [
            (f"Screw each {b['depth_mm']} x {b['height_mm']} mm bracket to the wall with two "
             f"{sc['label'].lower() if sc else 'screws for the plugs'}, the arm on the line and pointing out."),
            (f"Lay each board on its brackets, the back edge against the wall, and screw it on from below with "
             f"{cat.connections[conn.id].hardware[1].qty} wood screws 4 x 16 mm per bracket (2 mm pilot holes)."),
        ]
    steps.append(Step(
        id="hang",
        title="Fit the " + ("rods and slide the boards on" if rods else "brackets and the boards"),
        pose="hung",
        summary="Level first: a board that leans forward lets things roll off.",
        items=fit_items,
        tools=["Spirit level", "Drill/driver" if not rods else "Allen key from the rod set"],
        rules=["FR-12"],
        hardware=_hardware(mounts),
        show=m.every,
        focus=[p.id for p in boards],
        joints=[j.id for j in mounts],
        explode=0.0,
        drill=[] if rods else [Drill(what="Pilot holes for the bracket screws", parts=labels(boards),
                                     count=2 * len(mounts), d_mm=hole(conn, "screws").get("d_mm", 2),
                                     depth_mm=hole(conn, "screws").get("depth_mm", 10),
                                     at="underside, through the holes in the bracket arm",
                                     spots=hs.screws(asm, cat, mounts))],
    ))
    steps.append(_final(m, [n for n in asm.notes]))
    return steps


# ---------------------------------------------------------------------------------------------------- box
def _box(m: _Manual) -> list[Step]:
    from .instructions import Step, _hardware

    asm, cat = m.asm, m.cat
    a = asm.analysis
    sides = asm.parts_by_role("sides")
    shelves = asm.parts_by_role("shelves")
    rails = asm.parts_by_role("rails")
    strips = asm.parts_by_role("wall_strips")
    fixed_j = asm.joints_by_kind("fixed_shelf")
    rail_j = asm.joints_by_kind("rail")
    mounts = asm.joints_by_kind("mount")
    conn = cat.connections[mounts[0].connection]
    cp = conn.params
    cleat = a["mount"]["kind"] == "cleat"
    w = _wall(m)
    L = asm.length_mm
    z0 = a["mount_height_mm"]
    H = a["piece_height_mm"]
    dh = (fixed_j[0] and cat.connections[fixed_j[0].connection].params.get("holes", [{}])[0]) or {}
    from_front = ", ".join(_mm(v) for v in fixed_j[0].params["dowels_from_front_mm"])
    rail_from_top = ", ".join(_mm(v) for v in rail_j[0].params["dowels_from_top_mm"])
    lines = "; ".join(f"{p.label} {_mm(p.center[2] - z0)}" for p in shelves)
    top_rail, bottom_rail = rails[0], rails[1]
    plugs = [j for j in mounts if j.params.get("wall_holes") and not j.params.get("lock")]
    locks = [j for j in mounts if j.params.get("lock")]
    box_ids = [p.id for p in sides + shelves + rails] + (["strip-box"] if cleat else [])
    steps = m.start()
    if cleat:
        c1, c2 = strips
        steps.append(Step(
            id="bevel",
            title="Bevel the two cleat strips",
            summary=f"A {cp['bevel_deg']}° bevel along one long edge of each strip makes the hook.",
            items=[
                (f"Saw or plane a {cp['bevel_deg']}° bevel along one long edge of {c1.label} and {c2.label}, the "
                 f"whole {c1.thickness_mm} mm thickness: a circular saw with the blade tilted and a guide rail, or a "
                 "hand plane down to a pencil line on both faces."),
                "Hold the two bevels together: the strips should lie flat in one plane without a step.",
            ],
            tools=["Circular saw with guide rail, or a hand plane", "Combination square", "Pencil", "Clamps (4)"],
            show=[p.id for p in strips],
            focus=[p.id for p in strips],
            explode=1.0,
            drill=[Drill(what=f"{cp['bevel_deg']}° bevel along one edge", parts=labels(strips), count=2,
                         d_mm=c1.thickness_mm, depth_mm=c1.thickness_mm, at="one long edge, the full thickness",
                         angle=f"{cp['bevel_deg']}°", kind="kerf")],
        ))
    steps.append(Step(
        id="dowels",
        title="Drill the dowel holes",
        summary="Glued dowels make the shelves and back rails one rigid box with the sides.",
        items=[
            f"On the inside face of each side, draw the centre lines of the shelves, measured from the bottom end: {lines}.",
            (f"Drill {dh.get('d_mm', 8)} mm holes {m.dowel_depth(fixed_j + rail_j, 'sides')} mm deep on each line at "
             f"{from_front} from the front edge: no deeper, or the bit comes out of the outside face."),
            (f"{top_rail.label} sits right under {shelves[0].label}"
             + (f", {_mm(strips[0].thickness_mm)} in from the back edge (the cleat strip goes behind it); "
                if cleat else ", flush with the back edge; ")
             + f"{bottom_rail.label} sits right on {shelves[-1].label}, flush with the back edge. Drill two holes "
             f"for each rail end, {rail_from_top} below the rail's top edge, at the middle of its thickness."),
            ("Put dowel centre points in the holes, press the shelf and rail ends on to mark them, and drill those "
             f"holes {m.dowel_depth(fixed_j + rail_j, 'shelves')} mm deep, so each dowel finds room."),
        ],
        tools=["Drill/driver", f"Wood drill {dh.get('d_mm', 8)} mm with depth stop", "Dowel centre points", "Square"],
        show=[p.id for p in sides + shelves + rails],
        focus=[p.id for p in sides + shelves + rails],
        joints=[j.id for j in fixed_j + rail_j],
        explode=0.7,
        drill=m.dowel_drill(fixed_j + rail_j, {
            "sides": f"inside faces, on the shelf lines, {from_front} from the front edge",
            "shelves": "shelf ends, matched with dowel centre points",
            "rails": f"rail ends, {rail_from_top} below the top edge, matched with dowel centre points",
        }),
    ))
    hangers = [j for j in mounts if "bore_d_mm" in j.params]
    if hangers:
        at = ", ".join(_mm(j.params["from_left_mm"]) for j in hangers)
        steps.append(Step(
            id="hanger-holes",
            title="Drill the holes for the hangers",
            summary=f"Each hanger is pressed into a round hole in the back of {top_rail.label}.",
            items=[
                (f"On the back face of {top_rail.label}, mark {len(hangers)} centres {_mm(cp.get('from_top_mm', 30))} "
                 f"below its top edge, {at} from its left end."),
                (f"Drill each one {cp['bore_d_mm']} mm across and {cp['bore_depth_mm']} mm deep with a Forstner bit "
                 "and a depth stop, square to the face."),
            ],
            tools=["Drill/driver", f"Forstner bit {cp['bore_d_mm']} mm", "Depth stop", "Pencil"],
            show=[top_rail.id],
            focus=[top_rail.id],
            joints=[j.id for j in hangers],
            explode=1.0,
            drill=[Drill(what="Hanger holes (Forstner bit)", parts=top_rail.label, count=len(hangers),
                         d_mm=cp["bore_d_mm"], depth_mm=cp["bore_depth_mm"],
                         at=f"back face, {_mm(cp.get('from_top_mm', 30))} below the top edge, {at} from the left end",
                         spots=hs.hanger_bores(asm, hangers, top_rail))],
        ))
    steps.append(m.oil())
    glue_items = [
        "Put glue in the holes and on the dowels, push the shelves and rails into one side, then put the other side on.",
        "Clamp across, wipe off the glue that squeezes out, and check that both diagonals are the same length.",
    ]
    glue_j = list(fixed_j + rail_j)
    if cleat:
        cj = next(j for j in mounts if j.id == "cleat-box")
        n_box = cj.params["screws"]
        glue_items.append(
            f"Glue {strips[0].label} behind {top_rail.label}, against the underside of {shelves[0].label}, its bevel at "
            f"the bottom and sloping up towards the wall. Drill {n_box} pilot holes through {top_rail.label} from the "
            f"front, {_mm(cp['box_screw_spacing_mm'])} apart or less, and screw it on with wood screws 4 x 30 mm.")
        glue_j.append(cj)
    steps.append(Step(
        id="glue",
        title="Glue up the box",
        pose="on_side",
        summary="The box is glued in one go; the glue sets in about an hour, the joints are strong after a day.",
        items=glue_items,
        tools=["Clamps (4)", "Wood glue", "Rubber mallet", "Tape measure", "Damp cloth"]
              + (["Drill/driver", "Wood drill 2.5 mm"] if cleat else []),
        hardware=_hardware(glue_j),
        show=box_ids,
        focus=box_ids,
        joints=[j.id for j in glue_j],
        explode=0.0,
        drill=m.screw_drill([cj], "Pilot holes for the strip screws", "through the top rail from the front, into the strip",
                            [top_rail, strips[0]]) if cleat else [],
    ))
    outline = [[0, z0, L, z0 + H]]
    z_fix = plugs[0].params["wall_holes"][0][1]
    if cleat:
        c2 = strips[1]
        mark = [
            (f"Draw a level line {_mm(z_fix)} above the floor: the middle of the wall strip {c2.label}. Its top "
             f"edge comes {_mm(c2.center[2] + c2.width_mm / 2)} above the floor, and the box's bottom edge then "
             f"hangs {_mm(z0)} above the floor."),
            (f"Hold {c2.label} on the line, bevel up and sloping down towards the wall, centred on where the box goes, "
             f"and mark {len(plugs)} holes through it: "
             + ", ".join(_mm(j.params['wall_holes'][0][0]) for j in plugs) + " from the box's left end."),
        ]
    else:
        mark = [
            (f"Draw a level line {_mm(z_fix)} above the floor, at the hanger holes; the box's bottom edge then hangs "
             f"{_mm(z0)} above the floor (check against your hangers' leaflet: the hook may sit a little higher)."),
            ("On the line mark one hook for each hanger: "
             + ", ".join(_mm(j.params['wall_holes'][0][0]) for j in plugs) + " from the box's left end."),
        ]
    sc = wallmount.screw_for(cat, w, strips[0].thickness_mm if cleat else cp.get("fixture_mm", 0))
    steps.append(Step(
        id="wall",
        title="Mark and drill the wall",
        summary=f"The {'wall strip carries' if cleat else 'hooks carry'} the box; one more plug behind "
                f"{bottom_rail.label} keeps it from being lifted off.",
        items=[_detector_line(), *mark, *_plug_items(m, w)],
        tools=["Spirit level", "Tape measure", "Pencil", "Pipe and cable detector",
               "Hammer drill" if w.get("hammer") else "Drill/driver", "Vacuum cleaner"],
        rules=["FR-12"],
        show=m.every,
        joints=[j.id for j in plugs],
        explode=0.0,
        drill=_wall_drill(m, plugs, "Plug holes for the wall strip" if cleat else "Plug holes for the hooks", w,
                          strips[0].thickness_mm if cleat else cp.get("fixture_mm", 0),
                          "on the level line, on the marks"),
        sketches=[_sketch(m, plugs + locks, outline)],
    ))
    lock = locks[0] if locks else None
    lock_sc = wallmount.screw_for(cat, w, bottom_rail.thickness_mm)
    hang_items = [
        (f"Screw {strips[1].label} to the wall with {len(plugs)} {sc['label'].lower() if sc else 'screws'}, bevel up, "
         "and check it with the spirit level." if cleat else
         f"Screw the {len(plugs)} hooks from the hanger pack into the plugs, leaving them out as far as the leaflet says."),
        (f"Lift the box {_mm(cp.get('lift_mm', 20))} higher than its place, push it to the wall and let it down: the "
         "strip in the box hooks over the wall strip and pulls the box to the wall." if cleat else
         "Lift the box onto the hooks so each hanger catches its hook, and let it down."),
    ]
    if lock is not None:
        hang_items.append(
            f"Drill through {bottom_rail.label} in the middle, {_mm(lock.params['wall_holes'][0][1] - z0)} above the "
            f"box's bottom edge, into the wall: {w['plug']['d_mm']} mm through the rail, then on into the wall for a "
            f"plug, and drive a {lock_sc['label'].lower() if lock_sc else 'screw'} through the rail into it. Now the "
            "box cannot be lifted off.")
    steps.append(Step(
        id="hang",
        title="Hang the box",
        pose="hung",
        summary="Two people: one holds the box, the other checks it sits level and tight to the wall.",
        items=hang_items,
        tools=["Spirit level", "Drill/driver"] + (["Hammer drill"] if w.get("hammer") else []),
        rules=["FR-12"],
        hardware=_hardware(plugs + locks),
        show=m.every,
        joints=[j.id for j in plugs + locks],
        explode=0.0,
        drill=_wall_drill(m, locks, "Plug hole behind the bottom rail", w, bottom_rail.thickness_mm,
                          "through the bottom rail in the middle, on into the wall") if locks else [],
    ))
    steps.append(_final(m, [n for n in asm.notes]))
    return steps
