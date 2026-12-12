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
from .checks import CheckResult
from .generators import Context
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
    consumables: list[str] = []
    for j in joints:
        for h in j.hardware:
            if h.consumable:
                if h.display not in consumables:
                    consumables.append(h.display)
                continue
            c[h.display] += h.qty
    return [f"{n} x {name}" for name, n in c.items()] + consumables


def _screw(cat: Catalog, joints: list[Joint]) -> str:
    """'4 x 16 mm' style text for the screws of these joints, from the hardware label."""
    for j in joints:
        for h in j.hardware:
            if h.length_mm is not None:
                return h.display.lower().replace("wood screw ", "")
    return ""


class _Manual:
    """Shared context for one manual."""

    def __init__(self, asm: Assembly, ctx: Context, buy: Purchase, results: list[CheckResult]):
        self.asm, self.ctx, self.buy, self.results = asm, ctx, buy, results
        self.cat = ctx.cat
        self.t = ctx.template
        product = self.cat.products.get(ctx.option.product)
        self.noun = product.noun if product else "table"
        self.surface = self.t.surface.label.lower()
        self.every = [p.id for p in asm.parts]
        edges = self.cat.checks["edges"]
        self.edge_r = max(self.t.edge_radius_mm, edges["min_radius_mm"])

    # ---- steps every manual shares -----------------------------------------------------------------

    def start(self) -> list[Step]:
        asm, buy = self.asm, self.buy
        cut_items = []
        for piece in buy.pieces:
            parts = [asm.part(pid) for pid in piece.parts]
            what = ", ".join(
                f"{p.label} {mm(p.length_mm)}"
                if self.cat.stock_parts[p.stock].category != "Board"
                else f"{p.label} {mm(p.length_mm)} x {mm(p.width_mm)}"
                for p in parts
            )
            cut_items.append(f"{piece.sku.name}: cut {what} ({piece.offcut}).")
        cut_items.append("Ask for straight cuts only and check each part with a tape measure before you leave.")
        shop_items = []
        for ln in buy.lines:
            if ln.kind == "wood":
                continue
            where = f" ({ln.shop})" if ln.shop and ln.shop != buy.shop else ""
            shop_items.append(f"Also buy: {ln.qty} x {ln.name}{where}.")
        shops = " and ".join(buy.shops) if buy.shops else buy.shop
        return [
            Step(
                id="buy",
                title="Buy and have the wood cut",
                summary=f"Everything comes from {shops}. The cutting service at {buy.shop} makes the {buy.cuts} straight cuts.",
                items=cut_items + shop_items + [n for n in buy.notes[1:]],
                tools=["Tape measure"],
                show=self.every,
                explode=1.0,
            ),
            Step(
                id="prepare",
                title="Label, sand and round the edges",
                summary="Smooth parts are safer for small hands and take the oil evenly.",
                items=[
                    "Write each part's mark (" + ", ".join(p.label for p in asm.parts) + ") in pencil on a face that will be hidden.",
                    "Sand every face with 120 grit, then 180 grit, along the grain.",
                    f"Round every edge and corner to at least {self.edge_r:g} mm radius with a sanding block (SF-04).",
                    "No splinters or rough spots may remain anywhere a child can reach (SF-11).",
                ],
                tools=["Sanding block", "Sandpaper 120 / 180 grit", "Pencil"],
                rules=["SF-04", "SF-11"],
                show=self.every,
                focus=self.every,
                explode=1.0,
            ),
        ]

    def oil(self) -> Step:
        fin = self.cat.materials.finish
        oil = next((ln for ln in self.buy.lines if ln.kind == "finish"), None)
        product = oil.name if oil else self.cat.stock_parts[fin.stock].item
        return Step(
            id="oil",
            title="Oil all parts",
            summary="Finishing before assembly reaches every face, including the hidden ones.",
            items=[
                f"Apply {fin.coats} thin coats of {product}; wipe off the surplus after about 15 minutes.",
                "Sand lightly with 240 grit between coats.",
                f"Use only a finish declared to EN 71-3 (SF-13) and let it cure fully, as the can says, before anyone uses the {self.noun}.",
                "Keep oil out of the dowel and bolt holes: glue and fittings hold better in bare wood.",
            ],
            tools=["Lint-free cloth", "Sandpaper 240 grit", "Gloves"],
            rules=["SF-13"],
            show=self.every,
            focus=self.every,
            explode=1.0,
        )

    def checked(self) -> str:
        passed = [r.title.lower() for r in self.results if r.status in ("pass", "warn")]
        return "Checked against project rules: " + ", ".join(passed) + "."

    def seat_line(self) -> tuple[str, list[str]]:
        mark = self.ctx.spec.size_mark
        if self.t.height_from == "seat":
            return f"Checked as a seat for children up to size mark {mark} (SF-10).", ["SF-10"]
        if self.ctx.spec.sit_on:
            return f"Checked for a child of size mark {mark} sitting on the edge (SF-10).", ["SF-10"]
        return (
            f"Sitting or standing on the {self.surface} was not checked: it is a {self.noun}, not a seat (SF-10).",
            ["SF-10"],
        )

    def finish(self, glides: list[Joint], extra: list[str], rules: list[str], title: str = "") -> Step:
        seat, seat_rules = self.seat_line()
        return Step(
            id="finish",
            title=title or "Glides, turn over, final check",
            summary=f"Two people turn the {self.noun} over.",
            items=[
                f"Tap a felt glide under each {'leg' if any(p.kind == 'leg' for p in self.asm.parts) else 'end of the panels'}.",
                f"Turn the {self.noun} upright and push on each corner and sideways on the {self.surface}: nothing should wobble or creak.",
                *extra,
                seat,
                self.checked(),
            ],
            tools=["Hammer"],
            rules=rules + seat_rules,
            hardware=_hardware(glides),
            show=self.every,
            joints=[j.id for j in glides],
            explode=0.0,
        )

    def angles_on(self, joints: list[Joint], frame_ids: list[str], inset_line: str) -> Step:
        top = self.asm.part("top")
        screw = _screw(self.cat, joints)
        return Step(
            id="top",
            title=f"Fasten the {self.surface} with slotted angles",
            summary=f"The slots let the solid {self.surface} move with the seasons. Never glue it.",
            items=[
                f"Lay the {self.surface} face down on a blanket and set the frame upside down on it.",
                inset_line,
                (
                    f"Screw each angle's slotted leg to the {self.surface} with a {screw} screw set in the middle of "
                    f"the slot. The {mm(top.thickness_mm)} {self.surface} leaves wood above every screw tip (SF-12)."
                ),
            ],
            tools=["Drill/driver", "Tape measure"],
            rules=["SF-12"],
            hardware=[h for h in _hardware(joints)],
            show=self.every,
            focus=["top"],
            joints=[j.id for j in joints],
            explode=0.0,
        )

    # ---- per structure -----------------------------------------------------------------------------

    def frame(self) -> list[Step]:
        asm, cat = self.asm, self.cat
        legs = asm.parts_by_role("legs")
        aprons = asm.parts_by_role("aprons")
        brackets = asm.joints_by_kind("leg_frame")
        angles = asm.joints_by_kind("top_fixing")
        glides = asm.joints_by_kind("floor")
        cn_frame = cat.connections[brackets[0].connection]
        reach = cn_frame.params.get("bracket_reach_mm", 50)
        kerf = cn_frame.params.get("kerf_depth_mm")
        pilot = cn_frame.params.get("pilot_bore_mm")
        ah = aprons[0].width_mm
        inset = _measure(asm, "overhang")
        setback = self.t.apron_setback_mm
        s = legs[0].width_mm
        diag = math.hypot(asm.length_mm - 2 * inset - s, asm.width_mm - 2 * inset - s)

        lines = []
        for a in aprons:
            mine = [j for j in angles if j.parts[0] == a.id]
            if not mine:
                continue
            along = 0 if a.grain == "x" else 1
            start = a.center[along] - a.length_mm / 2
            marks = ", ".join(mm(j.position[along] - start) for j in mine)
            lines.append(f"{a.label}: {marks} from the {'left' if along == 0 else 'front'} end")

        ids_frame = [p.id for p in legs + aprons]
        steps = self.start()
        steps += [
            Step(
                id="kerfs",
                title="Saw the bracket kerfs, mark the angles",
                summary="The corner brackets hook into saw kerfs on the inside of the aprons.",
                items=[
                    f"On the inside face of every apron, mark a line {mm(reach)} from each end."
                    + (f" Saw a kerf about {mm(kerf)} deep on each line." if kerf else ""),
                    "Check the distance against the leaflet that comes with your brackets; it wins if it differs.",
                    "Mark where the slotted angles go, on the inside face at the top edge: " + "; ".join(lines) + ".",
                ],
                tools=["Hand saw or jigsaw", "Square"],
                show=[a.id for a in aprons],
                focus=[a.id for a in aprons],
                joints=[j.id for j in brackets + angles],
                explode=0.6,
            ),
            Step(
                id="hanger-bolts",
                title="Fit the hanger bolts in the legs",
                summary="Each leg gets one M8 hanger bolt at its inside corner.",
                items=[
                    f"On each leg, mark the inside corner edge {mm(ah / 2)} below the top end (the end that meets the {self.surface}).",
                    f"Drill a {pilot} mm pilot hole there, aimed at the centre of the leg at 45 degrees."
                    if pilot else "Drill a pilot hole there, aimed at the centre of the leg at 45 degrees.",
                    (
                        "Lock two M8 nuts together on the hanger bolt and screw it in with a spanner, "
                        "leaving enough thread for the bracket, washer and cap nut. Then remove the two nuts."
                    ),
                ],
                tools=["Drill/driver", f"Wood drill {pilot} mm" if pilot else "Wood drill", "13 mm spanner"],
                hardware=[f"{len(legs)} x Hanger bolt M8"],
                show=[p.id for p in legs],
                focus=[p.id for p in legs],
                joints=[j.id for j in brackets],
                explode=0.6,
            ),
            self.oil(),
            Step(
                id="frame",
                title="Join legs and aprons into the frame",
                summary="Build the frame upside down on a blanket.",
                items=[
                    "Stand the four legs upside down and place the aprons between them: "
                    + ", ".join(f"{a.label} ({a.name.split(', ')[1]})" for a in aprons) + ".",
                    f"Hook a corner bracket into the two kerfs at each corner and screw it to both aprons with {_screw(cat, brackets)} screws.",
                    (
                        "Slide the bracket over the leg's hanger bolt, add a washer and a cap nut, and tighten until the leg "
                        f"pulls tight against both aprons, with the apron faces {mm(setback)} back from the leg faces. "
                        "The cap nut covers the bolt end (SF-12)."
                    ),
                    f"Check the frame is square: both diagonals across the leg centres measure {mm(diag)}.",
                ],
                tools=["13 mm spanner", "Screwdriver", "Tape measure"],
                rules=["SF-12"],
                hardware=_hardware(brackets),
                show=ids_frame,
                focus=ids_frame,
                joints=[j.id for j in brackets],
                explode=0.0,
            ),
        ]
        has_drawers = bool(asm.analysis.get("drawers"))
        if has_drawers:
            steps += self.bearer_steps()
        steps.append(self._apron_angles(angles, aprons, inset))
        if has_drawers:
            steps += self.drawer_steps()
        steps.append(
            self.finish(glides, extra=["Re-tighten the cap nuts after two weeks and then every few months (SF-14)."],
                        rules=["SF-14"])
        )
        return steps

    # ---- drawers -----------------------------------------------------------------------------------

    def bearer_steps(self) -> list[Step]:
        asm, cat = self.asm, self.cat
        bearers = asm.parts_by_role("bearers")
        ends = asm.joints_by_kind("bearer_end")
        runners = asm.joints_by_kind("drawer_runner")
        clips = [j for j in asm.joints_by_kind("top_fixing") if j.parts[0] in {b.id for b in bearers}]
        rp = cat.connections[runners[0].connection].params
        front = asm.part(asm.analysis["drawers"][0]["front"])
        b0 = bearers[0]
        bottom_z = b0.center[2] - b0.width_mm / 2
        zr = runners[0].params["rails"][0][2]
        rail_bottom = zr - rp["height_mm"] / 2 - bottom_z
        opening_lines = []
        for r in runners:
            (xl, _, _), (xr, _, _) = r.params["rails"]
            w = xr - xl + r.params["width_mm"]
            opening_lines.append(mm(w))
        ids = [b.id for b in bearers]
        frame_ids = [p.id for p in asm.parts if p.role in ("legs", "aprons")] + ids
        return [
            Step(
                id="bearers",
                title="Fit the drawer bearers",
                summary="Two bearers per drawer run from the front aprons to the back apron and carry the runners.",
                items=[
                    (f"Stand each bearer ({', '.join(b.label for b in bearers)}) on edge behind the front apron, its inner face "
                    f"flush with the end of the front apron piece, so the opening between two bearers measures "
                    f"{' / '.join(opening_lines)}."),
                    (f"Fix each end with a steel angle on the outer face (away from the drawer), {_screw(cat, ends)} screws, "
                    "the bearer's top edge flush with the aprons' top edges."),
                    ("Check with a square that each bearer meets the front apron at a right angle; measure the opening at the "
                    "front and at the back: both must be the same."),
                ],
                tools=["Drill/driver", "Square", "Tape measure"],
                rules=["SF-12"],
                hardware=_hardware(ends),
                show=frame_ids,
                focus=ids,
                joints=[j.id for j in ends],
                explode=0.0,
            ),
            Step(
                id="runner-rails",
                title="Screw the runner rails to the bearers",
                summary="Each runner comes apart into a rail for the bearer and a rail for the drawer side.",
                items=[
                    (f"You need {len(runners)} pair{'s' if len(runners) > 1 else ''} of runners "
                    f"{mm(runners[0].params['length_mm'])} long. Take each runner apart as its leaflet shows."),
                    (f"Screw the bearer half to the inside face of each bearer: its front end {mm(front.thickness_mm)} "
                    f"behind the front face of the aprons (the drawer front's thickness), its bottom edge {mm(rail_bottom)} above "
                    "the bearer's bottom edge, level along its length."),
                    "Use the slotted holes first, so you can still adjust the height; add the round-hole screws once the drawer runs well.",
                    f"Mark where the slotted angles go on the outer face of each bearer: {len(clips)} in all, spaced evenly.",
                ],
                tools=["Drill/driver", "Spirit level", "Tape measure"],
                rules=["SF-12"],
                hardware=[h for h in _hardware(runners) if "runner" not in h.lower()],
                show=frame_ids,
                focus=ids,
                joints=[j.id for j in runners],
                explode=0.0,
            ),
        ]

    def drawer_steps(self) -> list[Step]:
        asm, cat = self.asm, self.cat
        drawers = asm.analysis["drawers"]
        movers = {m.id: m for m in asm.movers}
        box_joints = asm.joints_by_kind("drawer_box")
        bottom_joints = asm.joints_by_kind("drawer_bottom")
        knobs = asm.joints_by_kind("knob")
        stops = asm.joints_by_kind("drawer_stop")
        runners = asm.joints_by_kind("drawer_runner")
        rp = cat.connections[runners[0].connection].params
        d0 = drawers[0]
        m0 = movers[d0["mover"]]
        parts0 = [asm.part(pid) for pid in m0.parts]
        front = asm.part(d0["front"])
        side = next(p for p in parts0 if p.role == "drawer_box" and "side" in p.id)
        bottom = next(p for p in parts0 if p.role == "drawer_bottoms")
        side_in = (side.center[0] - side.thickness_mm / 2) - (front.center[0] - front.length_mm / 2)
        side_up = (side.center[2] - side.width_mm / 2) - (front.center[2] - front.width_mm / 2)
        all_ids = [pid for m in asm.movers for pid in m.parts]
        n = len(drawers)
        many = n > 1
        boxes = ", ".join(
            "/".join(asm.part(pid).label for pid in movers[d["mover"]].parts) for d in drawers
        )
        knob_p = cat.connections[knobs[0].connection].params
        steps = [
            Step(
                id="drawer-boxes",
                title="Build the drawer box" + ("es" if many else ""),
                summary="Each drawer is its front, two sides, a back and a thin bottom, glued and dowelled.",
                items=[
                    f"Parts per drawer: {boxes}.",
                    (
                        f"Drill dowel holes and glue the sides to the back face of the front, {mm(side_in)} in from each end "
                        f"of the front and {mm(side_up)} up from its bottom edge, two dowels per corner."
                    ),
                    "Glue and dowel the back between the sides at their back ends, its bottom edge level with the sides'.",
                    "Measure both diagonals of the box: equal means square. Let the glue set.",
                    (
                        f"Glue and screw the {mm(bottom.thickness_mm)} bottom under the sides and back with "
                        f"{bottom_joints[0].hardware[0].qty if bottom_joints[0].hardware else 6} screws, its front edge tight "
                        "against the front. A square bottom keeps the box square."
                    ),
                    f"Drill a hole through the middle of the front and screw the {knob_p.get('diameter_mm', 40)} mm knob on from the inside"
                    + (" (two knobs on a wide drawer, each a quarter in from the ends)." if len(knobs) > n else "."),
                ],
                tools=["Drill/driver", "Dowel jig", "Clamps", "Tape measure"],
                rules=["SF-12"],
                hardware=_hardware(box_joints + bottom_joints + knobs),
                show=all_ids,
                focus=all_ids,
                joints=[j.id for j in box_joints + bottom_joints + knobs],
                explode=0.5,
            ),
        ]
        zr_side = (side.width_mm - rp["height_mm"]) / 2
        hang = [
            (
                "Screw the drawer half of each runner to the outside of the drawer sides, its front end against the back "
                "of the front, "
                + (f"{mm(zr_side)} up from the sides' bottom edge" if zr_side >= 2 else "flush with the sides' bottom edge")
                + ", so it meets the rail on the bearer."
            ),
            ("Slide the drawer in. The front should sit level with the aprons with an even "
            f"{mm(d0['reveal_mm'])} gap at both sides and on top; adjust in the slotted holes, then add the remaining screws."),
            (
                "Pull firmly: the runner's end stop and anti-roll-out catch must keep the drawer in, and the soft close "
                "must close it gently from the last few centimetres."
            ),
            f"The {mm(d0['reveal_mm'])} gaps stay well under 8 mm, so small fingers cannot get trapped (SF-02).",
        ]
        if stops:
            st = stops[0]
            sp = cat.connections[st.connection].params
            block = sp.get("block_mm", [40, 20, 12])
            button = sp.get("button_mm", [60, 20, 12])
            y_face = d0["front_y"]
            behind = (st.position[1] + block[1] / 2) - y_face
            travel = st.params["travel_mm"]
            hang += [
                (
                    f"Travel stop (FR-07): the drawer may open only {mm(travel)}; any further and a child leaning on it "
                    f"could tip the {self.noun}. Cut a block {block[0]} x {block[1]} x {block[2]} mm and a turn button "
                    f"{button[0]} x {button[1]} x {button[2]} mm from an offcut."
                ),
                (
                    f"Glue and screw the block under the {self.surface}, centred over each opening, its back face "
                    f"{mm(behind)} behind the front face of the aprons. The drawer's back is {mm(sp.get('back_drop_mm', 15))} "
                    "lower than its sides, so it passes under the block."
                ),
                (
                    "Screw the turn button loosely to the inside of the drawer back. Pull the drawer fully out, turn the "
                    "button up so it stands above the back, and push the drawer in: now it stops when the button meets "
                    "the block. To take the drawer out, turn the button down again."
                ),
            ]
        steps.append(
            Step(
                id="drawers-in",
                title="Hang the drawer" + ("s" if many else ""),
                summary="The runners carry the drawers; the gaps and the stop make them safe for small hands.",
                items=hang,
                tools=["Drill/driver", "Screwdriver"] + (["Saw"] if stops else []),
                rules=["SF-02", "FR-07"],
                hardware=_hardware(stops) + [h for h in _hardware(runners) if "runner" in h.lower()],
                show=self.every,
                focus=all_ids,
                joints=[j.id for j in runners + stops + knobs],
                explode=0.0,
            )
        )
        return steps

    def _apron_angles(self, angles: list[Joint], aprons, inset: float) -> Step:
        step = self.angles_on(angles, [a.id for a in aprons], f"Centre the frame: every leg sits {mm(inset)} in from the edges.")
        step.items.insert(
            0,
            f"Screw a slotted angle to the inside face of each apron at the marks, its top flush with the apron's top edge, "
            f"with one {_screw(self.cat, angles)} screw through the round hole.",
        )
        return step

    def direct_legs(self) -> list[Step]:
        asm, cat = self.asm, self.cat
        legs = asm.parts_by_role("legs")
        top = asm.part("top")
        plates = asm.joints_by_kind("leg_top")
        glides = asm.joints_by_kind("floor")
        cn = cat.connections[plates[0].connection]
        pilot = cn.params.get("pilot_bore_mm")
        p0 = plates[0].params
        steps = self.start()
        steps += [
            self.oil(),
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
                title=f"Screw the mounting plates to the {self.surface}",
                summary="The plates carry the legs, so their position sets the leg position.",
                items=[
                    f"Lay the {self.surface} face down on a blanket.",
                    (
                        f"Mark each leg centre {mm(p0['from_short_edge_mm'])} from the short edge and "
                        f"{mm(p0['from_long_edge_mm'])} from the long edge."
                    ),
                    f"Centre a plate on each mark with its long side ({mm(p0['plate_size_mm'][0])}) along the {self.noun}'s length.",
                    (
                        f"Pre-drill and fix each plate with 4 {_screw(cat, plates)} screws; the {mm(top.thickness_mm)} "
                        f"{self.surface} leaves wood above every screw tip (SF-12)."
                    ),
                ],
                tools=["Drill/driver", "Tape measure", "Square"],
                rules=["SF-12"],
                hardware=[h for h in _hardware(plates) if "hanger" not in h.lower()],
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
                    f"Turn it back a little if needed so the leg faces run parallel to the {self.noun}'s edges.",
                ],
                show=self.every,
                focus=[p.id for p in legs],
                joints=[j.id for j in plates],
                explode=0.0,
            ),
            self.finish(glides, extra=[f"{cn.kid_notes}. Re-tighten the legs every few months (SF-14)."], rules=["SF-14"]),
        ]
        return steps

    def slab(self) -> list[Step]:
        asm, cat = self.asm, self.cat
        ends = asm.parts_by_role("ends")
        rail = asm.part("rail")
        bolts = asm.joints_by_kind("rail_end")
        angles = asm.joints_by_kind("top_fixing")
        glides = asm.joints_by_kind("floor")
        cn = cat.connections[bolts[0].connection]
        pp = cn.params
        te = ends[0].thickness_mm
        end_d = ends[0].width_mm
        b0 = bolts[0].params
        from_top = " and ".join(mm(v) for v in b0["from_top_edge_mm"])
        rail_back = asm.part("rail").name.startswith("Rail, back")
        if rail_back:
            where = f"its back face {mm(end_d / 2 - b0['bolt_y'] - rail.thickness_mm / 2)} in from the panels' back edge"
            rail_y_from_back = end_d / 2 - b0["bolt_y"]
        else:
            where = "centred across the panels"
            rail_y_from_back = end_d / 2
        rname = rail.name.split(",")[0].lower()
        inset = _measure(asm, "overhang")
        side_inset = (asm.width_mm - end_d) / 2
        end_angles = [j for j in angles if j.parts[0].startswith("end")]
        rail_angles = [j for j in angles if j.parts[0] == "rail"]
        end_marks = ", ".join(mm(j.params["from_front_mm"]) for j in end_angles if j.parts[0] == ends[0].id)
        rail_marks = ", ".join(mm(j.params["from_left_mm"]) for j in rail_angles)
        into_rail = pp.get("bolt_len_mm", 100) - te
        ids_frame = [p.id for p in ends] + ["rail"]

        steps = self.start()
        steps += [
            Step(
                id="drill",
                title="Drill the connector bolt holes",
                summary=f"Two bolts at each end pull the {rname} tight against the end panels.",
                items=[
                    (
                        f"Mark the {rname} on the inside face of each end panel: right under the top edge, "
                        f"{mm(rail.width_mm)} high, {where}."
                    ),
                    (
                        f"Drill two {pp.get('bolt_bore_mm', 7)} mm holes through each end panel on the {rname}'s centre line, "
                        f"{mm(rail_y_from_back)} from the back edge and {from_top} below the top edge."
                    ),
                    (
                        f"Clamp the {rname} in place against the panel and drill on through the same holes, "
                        f"{mm(into_rail)} deep into the {rname}'s end."
                    ),
                    (
                        f"From the {rname}'s inner face, drill a {pp.get('cross_bore_mm', 10)} mm hole "
                        f"{mm(pp.get('cross_from_end_mm', 55))} from each end so it meets each bolt hole. "
                        "Follow the fitting's leaflet if its sizes differ."
                    ),
                ],
                tools=["Drill/driver", f"Wood drills {pp.get('bolt_bore_mm', 7)} and {pp.get('cross_bore_mm', 10)} mm",
                       "Square", "Clamps", "Depth stop or tape"],
                show=ids_frame,
                focus=ids_frame,
                joints=[j.id for j in bolts],
                explode=0.6,
            ),
            self.oil(),
            Step(
                id="frame",
                title=f"Bolt the {rname} between the end panels",
                summary="The bolts come out again, so the piece can be taken apart for moving.",
                items=[
                    f"Stand both end panels up on a blanket with the {rname} between them, top edges flush.",
                    "Drop a cross dowel into each cross hole with its slot lined up with the bolt hole.",
                    (
                        "Push the bolts through the end panels into the cross dowels and tighten with the Allen key "
                        f"until the {rname} pulls tight and square against the panels."
                    ),
                    f"Check: the clear width between the panels is {mm(rail.length_mm)} at the top and at the bottom.",
                ],
                tools=["Allen key (comes with the bolts)", "Square", "Tape measure"],
                hardware=_hardware(bolts),
                show=ids_frame,
                focus=ids_frame,
                joints=[j.id for j in bolts],
                explode=0.0,
            ),
        ]
        top_step = self.angles_on(
            angles, ids_frame,
            f"Centre the frame: the end panels sit {mm(inset)} in from the short edges and {mm(side_inset)} from the long edges.",
        )
        top_step.items.insert(
            0,
            (
                f"Screw slotted angles to the inside face of each end panel at the top edge, {end_marks} from the front edge, "
                f"and along the {rname}'s front face at {rail_marks} from its left end, with one "
                f"{_screw(cat, angles)} screw through the round hole."
            ),
        )
        steps += [
            top_step,
            self.finish(glides, extra=["Re-tighten the connector bolts after two weeks and then every few months (SF-14)."],
                        rules=["SF-14"]),
        ]
        return steps

    def shelf(self) -> list[Step]:
        asm, cat = self.asm, self.cat
        a = asm.analysis
        sides = asm.parts_by_role("sides")
        shelves = asm.parts_by_role("shelves")
        rails = asm.parts_by_role("rails")
        fixed_j = asm.joints_by_kind("fixed_shelf")
        rail_j = asm.joints_by_kind("rail")
        pins = asm.joints_by_kind("loose_shelf")
        anchors = asm.joints_by_kind("wall")
        glides = asm.joints_by_kind("floor")
        cn_dowel = cat.connections[fixed_j[0].connection]
        cn_pin = cat.connections[pins[0].connection] if pins else None
        hole = cn_dowel.params.get("holes", [{}])[0]
        top_shelf, bottom_shelf = shelves[0], shelves[-1]
        tsh = top_shelf.thickness_mm
        h = asm.height_mm
        from_front = ", ".join(mm(v) for v in fixed_j[0].params["dowels_from_front_mm"])
        rail_from_top = ", ".join(mm(v) for v in rail_j[0].params["dowels_from_top_mm"])
        fixed = [p.id for p in sides] + [top_shelf.id, bottom_shelf.id] + [r.id for r in rails]
        diag = math.hypot(asm.length_mm - sides[0].thickness_mm, h - bottom_shelf.center[2])
        steps = self.start()
        steps.append(
            Step(
                id="dowels",
                title="Drill the dowel holes",
                summary="Glued dowels make the fixed shelves and back rails one rigid frame with the sides.",
                items=[
                    (
                        f"On the inside face of each side, draw the centre lines of the fixed shelves: "
                        f"{top_shelf.label} {mm(tsh / 2)} below the top end, {bottom_shelf.label} "
                        f"{mm(bottom_shelf.center[2])} above the bottom end."
                    ),
                    (
                        f"Drill {hole.get('d_mm', 8)} mm holes {hole.get('depth_mm', 19)} mm deep on each line at "
                        f"{from_front} from the front edge."
                    ),
                    (
                        f"The back rails sit flush with the back edge: {rails[0].label} right under {top_shelf.label}, "
                        f"{rails[1].label} right under {bottom_shelf.label}. Drill two holes for each rail end, "
                        f"{rail_from_top} below the rail's top edge, at the middle of its thickness."
                    ),
                    "Put dowel centre points in the holes, press the shelf and rail ends on to mark them, and drill those holes too.",
                ],
                tools=["Drill/driver", f"Wood drill {hole.get('d_mm', 8)} mm with depth stop", "Dowel centre points", "Square"],
                show=fixed,
                focus=fixed,
                joints=[j.id for j in fixed_j + rail_j],
                explode=0.7,
            )
        )
        if pins and cn_pin:
            heights = ", ".join(mm(v) for v in a.get("pin_heights_mm", []))
            ph = cn_pin.params
            steps.append(
                Step(
                    id="pins",
                    title="Drill the shelf-pin holes",
                    summary="Loose shelves rest on four pins each, so you can move them later.",
                    items=[
                        (
                            f"On the inside face of each side, drill {ph.get('hole_d_mm', 5)} mm holes "
                            f"{ph.get('hole_depth_mm', 12)} mm deep, {mm(ph.get('from_front_mm', 40))} from the front and the "
                            f"back edge, at these heights above the floor: {heights}."
                        ),
                        "Use a strip of wood with drilled holes as a template so the four holes of each shelf line up.",
                        f"Drill extra rows every 32 mm if you want to move shelves later; {ph.get('hole_d_mm', 5)} mm holes are too small to trap a finger (SF-01).",
                    ],
                    tools=["Drill/driver", f"Wood drill {ph.get('hole_d_mm', 5)} mm with depth stop", "Template strip"],
                    rules=["SF-01"],
                    show=[p.id for p in sides],
                    focus=[p.id for p in sides],
                    joints=[j.id for j in pins],
                    explode=0.7,
                )
            )
        steps += [
            self.oil(),
            Step(
                id="carcass",
                title="Glue the frame together",
                summary="Work on the floor: one side flat, the rest stands up on it.",
                items=[
                    "Lay one side flat, inside face up. Put glue in its holes and tap in the dowels.",
                    f"Glue and fit {top_shelf.label}, {bottom_shelf.label}, {rails[0].label} and {rails[1].label}, then glue and press on the other side.",
                    f"Clamp across, check that both diagonals measure {mm(diag)} (from the top corners to the bottom shelf), and wipe off squeezed-out glue.",
                    "Let the glue dry overnight before you stand it up.",
                ],
                tools=["Clamps (2 long)", "Rubber mallet", "Damp cloth", "Tape measure"],
                hardware=_hardware(fixed_j + rail_j),
                show=fixed,
                focus=fixed,
                joints=[j.id for j in fixed_j + rail_j],
                explode=0.0,
            ),
            Step(
                id="anchor",
                title="Stand it up and anchor it to the wall",
                summary="Fit the anchors before anything goes on the shelves (SF-15).",
                items=[
                    "Tap a felt glide under each end of both sides, then stand the shelf in place against the wall.",
                    (
                        f"Screw the {len(anchors)} steel angles to the underside of {rails[0].label} with "
                        f"{_screw(cat, anchors)} screws, " + " and ".join(mm(j.params['from_left_mm']) for j in anchors)
                        + " from the inside of the left side."
                    ),
                    "Mark the wall holes, drill for the plugs with the bit the plug pack names, and screw the angles to the wall.",
                    "These plugs suit solid walls. For plasterboard or hollow walls buy cavity anchors instead; ask in store.",
                ],
                tools=["Drill/driver", "Masonry drill (as the plug pack says)", "Spirit level", "Pencil"],
                rules=["SF-15"],
                hardware=_hardware(anchors + glides),
                show=self.every if not pins else fixed,
                focus=[rails[0].id],
                joints=[j.id for j in anchors + glides],
                explode=0.0,
            ),
        ]
        loose = [p.id for p in shelves[1:-1]]
        steps.append(
            Step(
                id="finish",
                title="Shelves in, final check",
                summary="Heavy things go on the lowest shelves.",
                items=[
                    *(["Push four pins into the holes for each loose shelf and lay the shelf on them."] if loose else []),
                    "Push sideways on the top: the shelf must not move or creak.",
                    "Load the heaviest things on the lowest shelves.",
                    self.checked(),
                ],
                rules=["SF-15"],
                hardware=_hardware(pins),
                show=self.every,
                focus=loose,
                joints=[j.id for j in pins + anchors],
                explode=0.0,
            )
        )
        return steps


def manual(asm: Assembly, ctx: Context, buy: Purchase, results: list[CheckResult]) -> list[Step]:
    m = _Manual(asm, ctx, buy, results)
    build = {"ST-01": m.frame, "ST-02": m.direct_legs, "ST-03": m.slab, "ST-04": m.shelf}.get(asm.structure)
    if build is None:
        raise ValueError(f"No manual for {asm.structure} yet")
    return build()


def to_markdown(asm: Assembly, steps: list[Step], title: str, results: list[CheckResult] | None = None) -> str:
    out = [f"# {title}", ""]
    for n, s in enumerate(steps, 1):
        out += [f"## {n}. {s.title}", "", s.summary, ""]
        out += [f"- {i}" for i in s.items]
        if s.hardware:
            out += ["", "Hardware: " + ", ".join(s.hardware)]
        if s.tools:
            out += ["", "Tools: " + ", ".join(s.tools)]
        out.append("")
    if results:
        out += ["## Checked against project rules", ""]
        out += [f"- {r.status.upper()} {r.rule} {r.title}: {r.summary}" for r in results]
        out.append("")
    return "\n".join(out)
