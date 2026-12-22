"""Build manual: ordered steps derived from the assembly's parts and joints.

Every number in the text comes from the assembly or the catalog. Each step also says which parts the
3D viewer shows and highlights, so the web app can animate the build step by step.
"""
from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field

from . import holes as hs
from .assembly import Assembly, Joint
from .catalog import Catalog
from .checks import CheckResult
from .drilling import Drill, Sketch, corner_sketch, dowel_sketch, hole, labels
from .generators import Context
from .preferences import used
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
    drill: list[Drill] = field(default_factory=list)  # the holes and kerfs this step makes
    sketches: list[Sketch] = field(default_factory=list)  # small dimensioned drawings
    # how the piece lies while this step's parts and fittings go on: "upright", "upside_down", "on_side" (its left
    # side on the floor) or "hung" (on the wall at its height); "" means as in the step before (see _with_poses)
    pose: str = ""
    # the buying step's items as data, for a table: the boards with what is cut from each, and what else to buy
    cuts: list[dict] = field(default_factory=list)  # {board, left, parts: [{marks, count, size}]}
    buys: list[dict] = field(default_factory=list)  # {name, qty, shop ("" when the wood comes from there too), note}


def mm(v: float) -> str:
    return f"{round(v):,} mm".replace(",", "'")


def _n(v: float) -> str:
    """A size without its unit: 2.5, 8."""
    return f"{v:g}" if abs(v - round(v)) > 0.05 else str(round(v))


def handle_line(cat: Catalog, knob: Joint, where: str, extra: str = "") -> str:
    """How to fit a front's handle, in its style: `where` places it on the front ("through the middle of the
    front"), `extra` follows the placement (two handles on a wide drawer)."""
    conn = cat.connections[knob.connection]
    p = conn.params
    name = (conn.short or conn.connection).lower()
    shape = p.get("shape", "knob")
    if shape == "hole":
        return (f"With a {mm(p['diameter_mm'])} Forstner bit, drill the finger hole {where}{extra}: from the face "
                "until the centre spur shows at the back, then finish from the back so neither face splinters. Round "
                "both edges of the hole with sandpaper.")
    if shape in ("bar", "pull"):
        way = "one above the other" if knob.params.get("axis") == "z" else "side by side"
        return (f"Mark the two screw holes {mm(p['spacing_mm'])} apart, {way}, centred {where}{extra}. Drill them "
                f"through square to the face and screw the {name} on from the inside.")
    return f"Drill a hole {where}{extra} and screw the {name} on from the inside."


def handle_tools(cat: Catalog, knobs: list[Joint]) -> list[str]:
    """Tools a handle style adds: a Forstner bit for a finger hole."""
    if not knobs:
        return []
    p = cat.connections[knobs[0].connection].params
    return [f"Forstner bit {mm(p['diameter_mm'])}"] if p.get("shape") == "hole" else []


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


def _dowels(params: dict) -> bool:
    """A dowel connection (CN-02 style) rather than a bracket or angle."""
    return "dowel_d_mm" in params


def _screw(cat: Catalog, joints: list[Joint]) -> str:
    """'4 x 16 mm' style text for the screws of these joints, from the hardware label."""
    for j in joints:
        for h in j.hardware:
            if h.length_mm is not None:
                return h.display.lower().replace("wood screw ", "")
    return ""


_SIDE_WHERE = {"front": "at the front", "back": "at the back", "left": "at the left end", "right": "at the right end"}
_UNTURN = {"front": 0, "back": 180, "right": -90, "left": 90}  # a drawer's side back into the front's frame


def _front_frame(side: str, x: float, y: float) -> tuple[float, float]:
    """A plan point turned so the drawer's side faces the front (generators/frame_drawers.py builds it that way)."""
    deg = _UNTURN.get(side, 0)
    if deg == 180:
        return -x, -y
    if deg == 90:
        return -y, x
    if deg == -90:
        return y, -x
    return x, y


def _lengths(values: list[float]) -> str:
    """Runner lengths in words: "400 mm long", or "300 and 400 mm long" when drawers differ."""
    seen = sorted({round(v) for v in values})
    return " and ".join(str(v) for v in seen) + " mm long"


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
        self.shown = list(self.every)  # parts a front step shows (the shelf manual narrows it)
        # words for where drawers sit; the shelf manual changes them
        self.around = "the aprons"  # what a drawer front sits flush with
        self.gap_where = "at both sides and on top"
        self.over = f"the {self.surface}"  # what is above a drawer
        self.carrier = "bearer"  # what the fixed runner half is screwed to
        edges = self.cat.checks["edges"]
        self.edge_r = max(self.t.edge_radius_mm, edges["min_radius_mm"])

    # ---- steps every manual shares -----------------------------------------------------------------

    def start(self) -> list[Step]:
        asm, buy = self.asm, self.buy
        cut_items, cuts = [], []
        for piece in buy.pieces:
            same: dict[str, list] = {}  # the parts of one size are one row
            what = []
            for p in map(asm.part, piece.parts):
                board = self.cat.stock_parts[p.stock].category == "Board"
                size = f"{mm(p.length_mm)} x {mm(p.width_mm)}" if board else mm(p.length_mm)
                what.append(f"{p.label} {size}")
                same.setdefault(size.replace(" mm x ", " × "), []).append(p)
            cut_items.append(f"{piece.sku.name}: cut {', '.join(what)} ({piece.offcut}).")
            cuts.append({"board": piece.sku.name, "left": piece.offcut.split(" board, ")[-1],
                         "parts": [{"marks": labels(ps), "count": len(ps), "size": size} for size, ps in same.items()]})
        cut_items.append("Ask for straight cuts only and check each part with a tape measure before you leave.")
        shop_items, buys = [], []
        for ln in buy.lines:
            if ln.kind == "wood":
                continue
            shop = ln.shop if ln.shop and ln.shop != buy.shop else ""
            note = ln.note if ln.total is None and ln.note else ""
            shop_items.append(f"Also buy: {ln.qty} x {ln.name}{f' ({shop})' if shop else ''}.{f' {note}.' if note else ''}")
            buys.append({"name": ln.name, "qty": ln.qty, "shop": shop, "note": note})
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
                cuts=cuts,
                buys=buys,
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

    def oil(self, extra: list[str] | None = None) -> Step:
        fin = self.cat.materials.chosen_finish(self.ctx.spec.finish)
        oil = next((ln for ln in self.buy.lines if ln.kind == "finish"), None)
        product = oil.name if oil else self.cat.stock_parts[fin.stock].item
        if getattr(fin, "colour", None):
            return Step(
                id="oil",
                title="Prime and paint all parts",
                summary="Painting before assembly reaches every face and keeps paint out of the joints.",
                items=[
                    *([("Prime the bare wood with a water-based wood primer and let it dry; on spruce or pine dab a knot "
                        "primer on every knot first, or the resin shows through the paint later.")]
                      if getattr(fin, "primer", False) else []),
                    "Sand lightly with 240 grit and wipe off the dust.",
                    (f"Roll or brush on {fin.coats} thin coats of {product}"
                     + (", mixed to your tone at the colour centre" if getattr(fin, "mixed", False) else "")
                     + "; sand lightly between coats."),
                    "Mask the faces that get glue, and keep paint out of the dowel and bolt holes: glue does not hold on paint.",
                    f"Use only a paint declared to EN 71-3 (SF-13) and let it cure fully, as the can says, before anyone uses the {self.noun}.",
                    *(extra or []),
                ],
                tools=["Foam roller and brush", "Sandpaper 240 grit", "Masking tape", "Gloves"],
                rules=["SF-13"],
                show=self.every,
                focus=self.every,
                explode=1.0,
            )
        return Step(
            id="oil",
            title="Oil all parts",
            summary="Finishing before assembly reaches every face, including the hidden ones.",
            items=[
                f"Apply {fin.coats} thin coats of {product}; wipe off the surplus after about 15 minutes.",
                "Sand lightly with 240 grit between coats.",
                f"Use only a finish declared to EN 71-3 (SF-13) and let it cure fully, as the can says, before anyone uses the {self.noun}.",
                "Keep oil out of the dowel and bolt holes: glue and fittings hold better in bare wood.",
                *(extra or []),
            ],
            tools=["Lint-free cloth", "Sandpaper 240 grit", "Gloves"],
            rules=["SF-13"],
            show=self.every,
            focus=self.every,
            explode=1.0,
        )

    # ---- drill plans: holes from the joints and the catalog's `holes` ------------------------------

    def dowel_drill(self, joints: list[Joint], at: dict[str, str] | None = None,
                    what: str = "Dowel holes") -> list[Drill]:
        """One row per kind of part and depth: every dowel needs a hole in both parts it joins. A hole in an
        18 mm board's face stays shallower and the hole across goes deeper (holes.dowels). `at` says where, by role."""
        if not joints:
            return []
        cn = self.cat.connections[joints[0].connection]
        h = hole(cn, "dowels") or (cn.params.get("holes") or [{}])[0]
        groups: dict[tuple[str, float], list[dict]] = {}
        for s in hs.dowels(self.asm, self.cat, joints):
            part = self.asm.part(s["part"])
            groups.setdefault((part.role, s["depth_mm"]), []).append(s)
        return [
            Drill(what=what, parts=labels([self.asm.part(pid) for pid in dict.fromkeys(x["part"] for x in spots)]),
                  count=len(spots), d_mm=h.get("d_mm", 8), depth_mm=depth,
                  at=(at or {}).get(role, "on the marks, square to the face"), spots=spots)
            for (role, depth), spots in groups.items()
        ]

    def face_and_end(self, joints: list[Joint]) -> str:
        """A sentence on how deep dowel holes go when some are in thin boards' faces: "" when all are alike."""
        ds = sorted({s["depth_mm"] for s in hs.dowels(self.asm, self.cat, joints)})
        if len(ds) < 2:
            return ""
        return (f"Drill the holes in the boards' faces only {_n(ds[0])} mm deep, so the bit does not come out the other "
                f"side, and the holes in their ends {_n(ds[-1])} mm deep, so each dowel finds room.")

    def dowel_depth(self, joints: list[Joint], role: str) -> str:
        """The depth of the dowel holes in the parts of `role`, as the step's text says it: "12" or "12 and 24"."""
        ds = sorted({s["depth_mm"] for s in hs.dowels(self.asm, self.cat, joints, role)})
        return " and ".join(_n(d) for d in ds) or _n(hole(self.cat.connections[joints[0].connection], "dowels")
                                                     .get("depth_mm", 19))

    def screw_drill(self, joints: list[Joint], what: str, at: str, parts: list | None = None) -> list[Drill]:
        """Pilot holes for the wood screws of these joints (the connection's `screws` hole)."""
        if not joints:
            return []
        h = hole(self.cat.connections[joints[0].connection], "screws")
        n = sum(x.qty for j in joints for x in j.hardware if x.length_mm is not None and not x.consumable)
        if not h or not n:
            return []
        if parts is None:
            parts = list({pid: self.asm.part(pid) for j in joints for pid in j.parts}.values())
        return [Drill(what=what, parts=labels(parts), count=n, d_mm=h["d_mm"], depth_mm=h.get("depth_mm"), at=at,
                      spots=hs.screws(self.asm, self.cat, joints, parts))]

    def bolt_drill(self, bolts: list[Joint], panels: list, rails: list, at: str) -> list[Drill]:
        """Connector bolts (CN-05 style): a bore through the panel and on into the rail's end, and the cross bore
        in the rail's inside face that meets it."""
        cn = self.cat.connections[bolts[0].connection]
        pp = cn.params
        n = sum(len(j.params.get("bolts_z") or j.params.get("from_top_edge_mm") or j.params.get("from_floor_mm") or [])
                or next((x.qty for x in j.hardware if x.component.startswith("connector-bolt")), 1) for j in bolts)
        te = panels[0].thickness_mm
        bore = hole(cn, "bolt").get("d_mm", pp.get("bolt_bore_mm", 7))
        cross = hole(cn, "cross")
        return [
            Drill(what="Bolt holes through the panels", parts=labels(panels), count=n, d_mm=bore, depth_mm=None, at=at,
                  spots=hs.bolts(self.asm, self.cat, bolts, "panel")),
            Drill(what="Bolt holes on into the rail ends", parts=labels(rails), count=n, d_mm=bore,
                  depth_mm=pp.get("bolt_len_mm", 100) - te, at="through the panel's holes, the rail clamped in place",
                  spots=hs.bolts(self.asm, self.cat, bolts, "rail")),
            Drill(what="Cross holes for the cross dowels", parts=labels(rails), count=n,
                  d_mm=cross.get("d_mm", pp.get("cross_bore_mm", 10)), depth_mm=cross.get("depth_mm"),
                  at=f"rail's inside face, {mm(pp.get('cross_from_end_mm', 55))} from the end, on each bolt's line",
                  spots=hs.bolts(self.asm, self.cat, bolts, "cross")),
        ]

    def handle_drill(self, knobs: list[Joint]) -> list[Drill]:
        """The holes a handle style needs in the fronts: one or two screw holes, or a finger hole."""
        if not knobs:
            return []
        cn = self.cat.connections[knobs[0].connection]
        p = cn.params
        fronts = list({j.parts[0]: self.asm.part(j.parts[0]) for j in knobs}.values())
        shape = p.get("shape", "knob")
        if shape == "hole":
            return [Drill(what="Finger hole", parts=labels(fronts), count=len(knobs), d_mm=p.get("diameter_mm", 30),
                          depth_mm=None, at="as marked; drill from the face until the spur shows, finish from the back",
                          spots=hs.handles(self.asm, self.cat, knobs))]
        h = hole(cn, "handle") or {"d_mm": 4}
        two = shape in ("bar", "pull")
        name = (cn.short or cn.connection).lower()
        return [Drill(what=f"Screw holes for the {name}", parts=labels(fronts), count=(2 if two else 1) * len(knobs),
                      d_mm=h["d_mm"], depth_mm=None,
                      at=(f"{mm(p['spacing_mm'])} apart, centred on the handle's place" if two
                          else "the middle of the knob's place"),
                      spots=hs.handles(self.asm, self.cat, knobs))]

    def checked(self) -> str:
        passed = [r.title.lower() for r in self.results if r.status in ("pass", "warn")]
        return "Checked against project rules: " + ", ".join(passed) + "."

    def seat_line(self) -> tuple[str, list[str]]:
        mark = self.ctx.spec.size_mark
        sm = self.ctx.cat.size_marks.get(mark) if mark is not None else None
        over = self.t.height_overrides.get(mark) if mark is not None else None
        who = (over.label.lower() + "s" if over and over.label
               else f"children of {sm.age_indication.lower()}" if sm else "the size chosen")
        if self.t.height_from == "seat":
            return f"Checked as a seat for {who} (SF-10).", ["SF-10"]
        if self.ctx.spec.sit_on:
            return f"Checked for {who} sitting on the edge (SF-10).", ["SF-10"]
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
            pose="upside_down",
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
            drill=self.screw_drill(joints, "Pilot holes for the angle screws",
                                   f"through the angles' holes: the round hole into the frame, the middle of the slot "
                                   f"into the {self.surface}"),
        )

    # ---- per structure -----------------------------------------------------------------------------

    def frame(self) -> list[Step]:
        if "ring" in self.asm.analysis:
            return self.ring_frame()
        asm, cat = self.asm, self.cat
        legs = asm.parts_by_role("legs")
        aprons = asm.parts_by_role("aprons")
        corners = asm.joints_by_kind("leg_frame")
        angles = asm.joints_by_kind("top_fixing")
        glides = asm.joints_by_kind("floor")
        cn_frame = cat.connections[corners[0].connection]
        dowelled = _dowels(cn_frame.params)
        inset = _measure(asm, "overhang")
        s = legs[0].width_mm
        diag = math.hypot(asm.length_mm - 2 * inset - s, asm.width_mm - 2 * inset - s)
        has_drawers = bool(asm.analysis.get("drawers"))
        ends = asm.joints_by_kind("bearer_end")
        ladder = has_drawers and _dowels(cat.connections[ends[0].connection].params)

        lines = []
        for a in aprons:
            mine = [j for j in angles if j.parts[0] == a.id]
            if not mine:
                continue
            along = 0 if a.grain == "x" else 1
            start = a.center[along] - a.length_mm / 2
            marks = ", ".join(mm(j.position[along] - start) for j in mine)
            lines.append(f"{a.label}: {marks} from the {'left' if along == 0 else 'front'} end")
        angle_marks = "Mark where the slotted angles go, on the inside face at the top edge: " + "; ".join(lines) + "."

        steps = self.start()
        if dowelled:
            steps += self._dowel_frame(legs, aprons, corners, angle_marks, diag, ladder)
        else:
            steps += self._bracket_frame(legs, aprons, corners, angles, angle_marks, diag, ladder)
        if has_drawers:
            if not ladder:
                steps.append(self.bearer_step())
            steps.append(self.runner_step())
        steps.append(self._apron_angles(angles, aprons, inset))
        extra = [] if dowelled else ["Re-tighten the cap nuts after two weeks and then every few months (SF-14)."]
        finish = self.finish(glides, extra=extra, rules=["SF-14"] if extra else [])
        if has_drawers:
            # the drawers go in once the piece stands on its legs: upside down they would slide out again
            boxes = self.drawer_steps()
            movers = {m.id: m.parts for m in asm.movers}
            drawer_ids = {pid for d in asm.analysis["drawers"] for pid in movers[d["mover"]]}
            steps.append(self._turn_over(finish, [pid for pid in self.every if pid not in drawer_ids]))
            steps += boxes
        steps.append(finish)
        return steps

    def _turn_over(self, finish: Step, shown: list[str]) -> Step:
        """The glides and the turn as a step of their own, taken out of the final check `finish`."""
        turn = Step(
            id="turn-over",
            title="Glides, turn over",
            summary=finish.summary,
            items=finish.items[:2],
            tools=finish.tools,
            hardware=finish.hardware,
            show=shown,
            joints=finish.joints,
            explode=0.0,
        )
        finish.title, finish.summary = "Final check", f"A last look before the {self.noun} is used."
        finish.items, finish.tools, finish.hardware, finish.joints = finish.items[2:], [], [], []
        finish.pose = "upright"
        return turn

    def _bearers_run(self) -> str:
        """Which way the drawer bearers run: y for drawers on the long sides, x for drawers at the ends."""
        b = [p for p in self.asm.parts_by_role("bearers") if p.id.startswith("bearer-")]
        return b[0].grain if b else "y"

    def _frame_parts(self, aprons, ladder: bool) -> tuple[str, list[str]]:
        """How the frame step names the aprons, and the part ids it shows."""
        ladder_ids = [p.id for p in self.asm.parts_by_role("bearers")]
        if not ladder:
            return ", ".join(f"{a.label} ({a.name.split(', ')[1]})" for a in aprons), [a.id for a in aprons]
        runs = self._bearers_run()
        sides = [a for a in aprons if a.grain == runs]  # the aprons the bearers run alongside
        long = [a for a in aprons if a.grain != runs]  # the ones the bearers join: the ladder's rungs end on them
        text = (", ".join(f"{a.label} ({a.name.split(', ')[1]})" for a in sides)
                + " and the drawer ladder (" + ", ".join(a.label for a in long) + " with the bearers)")
        return text, [a.id for a in aprons] + ladder_ids

    def _bracket_frame(self, legs, aprons, brackets, angles, angle_marks: str, diag: float, ladder: bool) -> list[Step]:
        asm, cat = self.asm, self.cat
        cn = cat.connections[brackets[0].connection]
        p = cn.params
        fit = brackets[0].params
        reach = p.get("bracket_reach_mm", 50)
        kerf, kerf_w = p.get("kerf_depth_mm", 8), p.get("kerf_width_mm", 3)
        pilot = hole(cn, "hanger")
        pilot_d = pilot.get("d_mm", p.get("pilot_bore_mm", 6))
        depth = fit.get("pilot_depth_mm", pilot.get("depth_mm", 30))
        out = fit.get("bolt_out_mm")
        screws = hole(cn, "screws")
        per = 2 * p.get("screws_per_tab", 2)
        ah = aprons[0].width_mm
        at = aprons[0].thickness_mm
        s = legs[0].width_mm
        setback = self.t.apron_setback_mm
        bolt = next((h.display for h in brackets[0].hardware if h.component.startswith("hanger-bolt")), "Hanger bolt M8")
        bolt_l = bolt[0].lower() + bolt[1:]
        names, ids = self._frame_parts(aprons, ladder)
        ids_frame = [p.id for p in legs] + ids
        sketch = corner_sketch(cn, fit, s, setback, at, ah)
        steps = [
            Step(
                id="kerfs",
                title="Saw the bracket kerfs, mark the angles",
                summary="Each corner bracket has a bent lip at both ends that hooks into a saw kerf on the inside of an apron.",
                items=[
                    f"On the inside face of every apron, draw a square line {mm(reach)} from each end (the end that meets a leg).",
                    (f"Saw a kerf about {_n(kerf_w)} mm wide and {mm(kerf)} deep on each line, across the apron's full "
                     f"height. A strip of tape on the saw blade at {mm(kerf)} marks the depth."),
                    ("Hold one bracket against an apron first, its plate across the corner: its lips must land on the lines. "
                     "If yours differ, saw where its lips land: the bracket's own leaflet wins."),
                    angle_marks,
                ],
                tools=["Hand saw or jigsaw", "Square", "Masking tape"],
                show=[a.id for a in aprons],
                focus=[a.id for a in aprons],
                joints=[j.id for j in brackets + angles],
                explode=0.6,
                drill=[Drill(what="Saw kerf for a bracket lip", parts=labels(aprons), count=2 * len(brackets),
                             d_mm=kerf_w, depth_mm=kerf,
                             at=f"inside face, {mm(reach)} from each end, across the full height", kind="kerf",
                             spots=hs.kerfs(asm, cat, brackets))],
                sketches=[sketch],
            ),
            Step(
                id="hanger-bolts",
                title="Fit the hanger bolts in the legs",
                summary=f"Each leg gets one {bolt_l} in its inside corner, at 45 degrees.",
                items=[
                    (f"On each leg, mark the inside corner edge (between the two faces the aprons meet) {mm(ah / 2)} below "
                     f"the top end (the end that meets the {self.surface}). Dent the mark with a nail punch so the bit "
                     "cannot slide off the edge."),
                    (f"Drill a {_n(pilot_d)} mm pilot hole {mm(depth)} deep there, at 45 degrees to both faces, aimed at the "
                     "centre of the leg. A strip of tape on the drill marks the depth."),
                    ("Lock two M8 nuts together on the hanger bolt and screw its wood thread in with a spanner"
                     + (f" until {mm(out)} stands out of the corner" if out else "") + ". Then remove the two nuts."),
                    *([(f"Not more: the cap nut is only {mm(p.get('cap_nut_depth_mm', 11))} deep inside. With more bolt "
                        "standing out it stops on the bolt end before the leg is tight.")] if out else []),
                ],
                tools=["Drill/driver", f"Wood drill {_n(pilot_d)} mm", "Nail punch", "13 mm spanner", "Ruler"],
                hardware=[f"{len(legs)} x {bolt}"],
                show=[p.id for p in legs],
                focus=[p.id for p in legs],
                joints=[j.id for j in brackets],
                explode=0.6,
                drill=[Drill(what=f"Pilot hole for the {bolt_l}", parts=labels(legs), count=len(legs),
                             d_mm=pilot_d, depth_mm=depth,
                             at=f"inside corner edge, {mm(ah / 2)} below the top end",
                             angle="45° to both faces, towards the leg's centre",
                             spots=hs.hanger_pilots(asm, brackets))],
                sketches=[sketch],
            ),
            self.oil(),
        ]
        if ladder:
            steps.append(self.ladder_step())
        steps.append(
            Step(
                id="frame",
                title="Join legs and aprons into the frame",
                pose="upside_down",
                summary="Build the frame upside down on a blanket.",
                items=[
                    f"Stand the four legs upside down and place the aprons between them: {names}.",
                    ("Put a bracket over each leg's hanger bolt and hook its two lips into the kerfs: the plate crosses "
                     "the corner and both arms lie flat on the aprons."),
                    (f"Drill {_n(screws.get('d_mm', 3))} mm pilot holes {mm(screws.get('depth_mm', 12))} deep through the "
                     f"bracket's {per} screw holes and screw it to both aprons with {_screw(cat, brackets)} screws."),
                    (
                        "Add a washer and a cap nut and tighten until the leg "
                        f"pulls tight against both aprons, with the apron faces {mm(setback)} back from the leg faces. "
                        "The cap nut covers the bolt end (SF-12)."
                    ),
                    f"Check the frame is square: both diagonals across the leg centres measure {mm(diag)}.",
                ],
                tools=["Drill/driver", f"Wood drill {_n(screws.get('d_mm', 3))} mm", "13 mm spanner", "Screwdriver",
                       "Tape measure"],
                rules=["SF-12"],
                hardware=_hardware(brackets),
                show=ids_frame,
                focus=ids_frame,
                joints=[j.id for j in brackets],
                explode=0.0,
                drill=[Drill(what="Pilot holes for the bracket screws", parts=labels(aprons),
                             count=per * len(brackets), d_mm=screws.get("d_mm", 3),
                             depth_mm=screws.get("depth_mm", 12),
                             at="through the bracket's screw holes, once its lips sit in the kerfs",
                             spots=hs.screws(asm, cat, brackets))],
            )
        )
        return steps

    def _dowel_frame(self, legs, aprons, dowels, angle_marks: str, diag: float, ladder: bool) -> list[Step]:
        asm, cat = self.asm, self.cat
        cn = cat.connections[dowels[0].connection]
        dowel = next(h for h in dowels[0].hardware if not h.consumable)
        hole = cn.params.get("holes", [{}])[0]
        at = aprons[0].thickness_mm
        setback = self.t.apron_setback_mm
        heights = dowels[0].params.get("dowels_from_top_mm", [])
        # The two sides are glued first, then joined by the other two aprons. With a drawer ladder at the ends
        # (bearers running along the length) the long sides go first and the ladder of short aprons joins them.
        pair = "x" if ladder and self._bearers_run() == "x" else "y"
        sides = [a for a in aprons if a.grain == pair]
        by_leg = {}
        for a in sides:
            mine = sorted({pid for j in dowels if a.id in j.parts for pid in j.parts if pid.startswith("leg-")})
            by_leg[a.id] = mine
        loose = [a for a in sides if not by_leg[a.id]]  # pieces between drawer openings: held by the bearers
        groups: dict[int, list] = {}
        for a in sides:
            if by_leg[a.id]:
                groups.setdefault(1 if (a.center[0] if pair == "y" else a.center[1]) > 0 else -1, []).append(a)
        texts = []
        for _, pieces in sorted(groups.items()):
            pieces.sort(key=lambda a: a.center[1] if pair == "y" else a.center[0])
            if len(pieces) == 1 and len(by_leg[pieces[0].id]) == 2:
                a = pieces[0]
                texts.append(f"{asm.part(by_leg[a.id][0]).label} + {a.label} + {asm.part(by_leg[a.id][1]).label}")
            else:
                texts.append(" and ".join(
                    (f"{asm.part(by_leg[a.id][0]).label} + {a.label}" if k == 0 else f"{a.label} + {asm.part(by_leg[a.id][0]).label}")
                    for k, a in enumerate(pieces)))
        side_text = "; ".join(texts)
        long = [a for a in aprons if a.grain != pair]
        middle = [a for a in long if "middle" in a.name]
        if ladder:
            names = "the drawer ladder (" + ", ".join(a.label for a in long) + " with the bearers)"
        else:
            names = " and ".join(f"{a.label} ({a.name.split(', ')[1]})" for a in long if a not in middle)
            if middle:
                names += " (" + ", ".join(a.label for a in middle) + " go in later with the drawer bearers)"
        if loose:
            side_text += " (" + ", ".join(a.label for a in loose) + " go in later with the drawer bearers)"
        side_word = "short" if pair == "y" else "long"
        clamp_side = mm(asm.width_mm if pair == "y" else asm.length_mm)
        ids_frame = [p.id for p in legs + aprons] + [p.id for p in asm.parts_by_role("bearers") if ladder]
        clamp = mm(max(asm.length_mm, asm.width_mm))
        steps = [
            Step(
                id="dowel-holes",
                title="Drill the dowel holes, mark the angles",
                summary=f"Every apron end joins its leg with {dowel.qty} glued wooden dowels: no metal in the frame.",
                items=[
                    (f"On each apron end, mark {dowel.qty} hole centres on the middle of its thickness, "
                     + " and ".join(mm(h) for h in heights) + " below its top edge."),
                    (f"On the two inside faces of each leg, mark the same heights from the leg's top end (the end that "
                     f"meets the {self.surface}), {mm(setback + at / 2)} in from the leg's outer face, so the apron "
                     f"sits {mm(setback)} back from the leg face."),
                    (f"Drill {hole.get('d_mm', 8)} mm holes {hole.get('depth_mm', 19)} mm deep with the dowel jig, into "
                     "the apron ends and the legs. A strip of tape on the drill marks the depth."),
                    angle_marks,
                ],
                tools=["Drill/driver", "Dowel jig", f"Wood drill {hole.get('d_mm', 8)} mm with depth stop", "Square",
                       "Tape measure"],
                show=[p.id for p in legs + aprons],
                focus=[p.id for p in legs + aprons],
                joints=[j.id for j in dowels],
                explode=0.6,
                drill=self.dowel_drill(dowels, {
                    "aprons": "apron ends, on the middle of the thickness, " + " and ".join(mm(h) for h in heights)
                              + " below the top edge",
                    "legs": (f"leg inside faces, {mm(setback + at / 2)} in from the outer face, the same heights from "
                             "the top end"),
                }),
                sketches=[dowel_sketch(cn, at, aprons[0].width_mm, heights, (legs[0].width_mm, setback + at / 2))],
            ),
            self.oil(extra=["Keep oil off the apron ends and the leg faces they meet: glue needs bare wood."]),
        ]
        if ladder:
            steps.append(self.ladder_step())
        steps += [
            Step(
                id="sides",
                title=f"Glue the two {side_word} sides",
                summary=f"Each side is two legs and a {side_word} apron, glued and clamped.",
                items=[
                    ("Dry-fit first: push the dowels in without glue, check every joint closes, then take it apart."),
                    (f"Glue {side_text}: glue in the holes and on the apron ends, dowels in, joints closed with a "
                     "clamp across the legs at apron height."),
                    "Check each side is square with a square at both corners; wipe off squeeze-out with a damp cloth.",
                    "Let the glue set as the bottle says before you take the clamps off.",
                ],
                tools=[f"Clamps (2, opening at least {clamp_side})", "Rubber mallet", "Damp cloth", "Square"],
                hardware=_hardware([j for j in dowels if any(a.id in j.parts for a in sides)]),
                show=[p.id for p in legs] + [a.id for a in sides],
                focus=[p.id for p in legs] + [a.id for a in sides],
                joints=[j.id for j in dowels if any(a.id in j.parts for a in sides)],
                explode=0.3,
            ),
            Step(
                id="frame",
                title="Glue the frame together",
                summary=(f"The {'long' if pair == 'y' else 'short'} aprons join the two sides into a rigid frame that "
                         "stays glued for good."),
                items=[
                    f"Dry-fit first, then glue {names} between the two sides the same way.",
                    *self._ladder_ends(ladder, sides),
                    (f"Clamp across the {'length' if pair == 'y' else 'depth'} at apron height and check the frame is "
                     "square: both diagonals across "
                     f"the leg centres measure {mm(diag)}. Push the long way until they match."),
                    "Stand the frame on a flat floor while the glue sets, so all four legs touch.",
                ],
                tools=[f"Clamps (2, opening at least {clamp})", "Rubber mallet", "Damp cloth", "Tape measure"],
                hardware=_hardware([j for j in dowels if not any(a.id in j.parts for a in sides)]),
                show=ids_frame,
                focus=ids_frame,
                joints=[j.id for j in dowels],
                explode=0.0,
            ),
        ]
        return steps

    # ---- drawers -----------------------------------------------------------------------------------

    def _openings(self) -> str:
        """Clear width between each pair of bearers, ' / '-separated (per side when drawers open on more than one)."""
        drawers = self.asm.analysis["drawers"]
        sides = list(dict.fromkeys(d.get("side", "front") for d in drawers))
        if len(sides) == 1:
            return " / ".join(mm(d["opening_mm"]) for d in drawers)
        return "; ".join(
            f"{' / '.join(mm(d['opening_mm']) for d in drawers if d.get('side', 'front') == side)} {_SIDE_WHERE[side]}"
            for side in sides
        )

    def _apron_words(self) -> tuple[str, str]:
        """What the bearers start from and run to, in words."""
        drawers = self.asm.analysis["drawers"]
        sides = list(dict.fromkeys(d.get("side", "front") for d in drawers))
        rails = [p for p in self.asm.parts_by_role("bearers") if p.id.startswith("rail-")]
        if sides == ["front"] and not rails:
            return "the front apron", "the back apron"
        start = "the apron with the drawer openings" if len(sides) == 1 else "each apron with drawer openings"
        end = "the cross rail or the apron opposite" if rails else "the apron opposite"
        return start, end

    def _rail_lines(self, dowelled: bool) -> list[str]:
        """The cross rails between drawers that meet, or behind drawers at the ends (generators/frame_drawers.py)."""
        rails = [p for p in self.asm.parts_by_role("bearers") if p.id.startswith("rail-")]
        if not rails:
            return []
        how = "glue and dowel each end" if dowelled else "fix each end with a steel angle, like the bearers"
        return [
            (f"Fit the cross rail{'s' if len(rails) > 1 else ''} first: " + "; ".join(
                f"{r.label} ({r.name.lower()}, {mm(r.length_mm)} long)" for r in rails)
             + f". Stand {'each' if len(rails) > 1 else 'it'} on edge, its top edge flush with the aprons' top edges, "
             f"and {how}. It stops the drawers and carries the bearers' inner ends."),
        ]

    def _ladder_ends(self, ladder: bool, sides: list) -> list[str]:
        """Ladder members whose ends meet the two sides (a cross rail, the bearers of drawers at an end): they are
        glued in as the ladder goes in between the sides."""
        if not ladder:
            return []
        side_ids = {a.id for a in sides}
        late = [j for j in self.asm.joints_by_kind("bearer_end") if j.parts[1] in side_ids]
        if not late:
            return []
        members = list(dict.fromkeys(self.asm.part(j.parts[0]).label for j in late))
        targets = list(dict.fromkeys(self.asm.part(j.parts[1]).label for j in late))
        return [(f"The ends of {', '.join(members)} go into the inside faces of {', '.join(targets)} at the same time: "
                "glue and dowels in, like the apron ends.")]

    def bearer_step(self) -> Step:
        asm, cat = self.asm, self.cat
        bearers = asm.parts_by_role("bearers")
        ends = asm.joints_by_kind("bearer_end")
        ids = [b.id for b in bearers]
        frame_ids = [p.id for p in asm.parts if p.role in ("legs", "aprons")] + ids
        start, end = self._apron_words()
        own = "the apron its drawer opens through" if start.startswith("each") else start
        pairs = [b for b in bearers if b.id.startswith("bearer-")]
        return Step(
            id="bearers",
            title="Fit the drawer bearers",
            summary=(f"Two bearers per drawer run from {start.replace('apron', 'aprons') if start == 'the front apron' else start} "
                     f"to {end} and carry the runners."),
            items=[
                *self._rail_lines(False),
                (f"Stand each bearer ({', '.join(b.label for b in pairs)}) on edge behind {own}, its inner face "
                 f"flush with the end of the apron piece, so the opening between two bearers measures "
                 f"{self._openings()}."),
                (f"Fix each end with a steel angle on the outer face (away from the drawer), {_screw(cat, ends)} screws, "
                 "the bearer's top edge flush with the aprons' top edges."),
                (f"Check with a square that each bearer meets {own} at a right angle; measure each opening at "
                 "both ends of its bearers: both must be the same."),
            ],
            tools=["Drill/driver", "Square", "Tape measure"],
            rules=["SF-12"],
            hardware=_hardware(ends),
            show=frame_ids,
            focus=ids,
            joints=[j.id for j in ends],
            explode=0.0,
            drill=self.screw_drill(ends, "Pilot holes for the angle screws", "through the angles' holes, once they sit in place"),
        )

    def ladder_step(self) -> Step:
        """Dowelled bearers: glued to the apron pieces they run between before the frame goes together."""
        asm, cat = self.asm, self.cat
        bearers = asm.parts_by_role("bearers")
        pairs = [b for b in bearers if b.id.startswith("bearer-")]
        rails = [b for b in bearers if b.id.startswith("rail-")]
        ends = asm.joints_by_kind("bearer_end")
        runs = self._bearers_run()
        long = [a for a in asm.parts_by_role("aprons") if a.grain != runs]
        dowel = next(h for h in ends[0].hardware if not h.consumable)
        hole = cat.connections[ends[0].connection].params.get("holes", [{}])[0]
        heights = ends[0].params.get("dowels_from_top_mm", [])
        ids = [b.id for b in bearers] + [a.id for a in long]
        start, _end = self._apron_words()
        which = "long" if runs == "y" else "short"
        return Step(
            id="bearers",
            title="Glue the drawer ladder",
            summary=(f"The bearers ({', '.join(b.label for b in pairs)}) join "
                     + ("the front apron pieces to the back apron" if start == "the front apron"
                        else f"the {which} aprons' pieces" + (" and the cross rail" if rails else ""))
                     + f". Glued flat first, this ladder then goes into the frame like one {which} apron pair."),
            items=[
                (f"Drill {dowel.qty} holes ({hole.get('d_mm', 8)} mm, {hole.get('depth_mm', 19)} mm deep) in each bearer "
                 "end, on the middle of its thickness, " + " and ".join(mm(h) for h in heights) + " below its top edge."),
                (f"Drill matching holes in the inside faces of {', '.join(a.label for a in long)}"
                 + (f" and in both faces of {', '.join(r.label for r in rails)}" if rails else "")
                 + f": each bearer's inner face lines up with the end of an apron piece, so the openings measure "
                 f"{self._openings()}."),
                ("Dry-fit, then glue and clamp the ladder flat on the bench, all top edges flush. Measure each opening at "
                 "both ends of its bearers: both must be the same."),
            ],
            tools=["Drill/driver", "Dowel jig", "Clamps", "Square", "Tape measure"],
            hardware=_hardware(ends),
            show=ids,
            focus=[b.id for b in bearers],
            joints=[j.id for j in ends],
            explode=0.4,
            drill=self.dowel_drill(ends, {
                "bearers": "bearer and rail ends, on the middle of the thickness, " + " and ".join(mm(h) for h in heights)
                           + " below the top edge",
                "aprons": f"inside faces of the {which} aprons, where each bearer or rail meets them, the same heights",
            }),
        )

    def runner_step(self) -> Step:
        asm, cat = self.asm, self.cat
        bearers = [b for b in asm.parts_by_role("bearers") if not b.id.startswith("rail-")]
        runners = asm.joints_by_kind("drawer_runner")
        clips = [j for j in asm.joints_by_kind("top_fixing") if j.parts[0] in {b.id for b in bearers}]
        ids = [b.id for b in bearers]
        front = asm.part(asm.analysis["drawers"][0]["front"])
        clip_line = f"Mark where the slotted angles go on the outer face of each bearer: {len(clips)} in all, spaced evenly."
        if "strips" in runners[0].params:
            fixed = [asm.part(pid) for j in runners for pid in j.params["strips"] if "-rail-" in pid]
            st = fixed[0]
            screws = cat.connections[runners[0].connection].params.get("screws_per_strip", 3)
            frame_ids = [p.id for p in asm.parts if p.role in ("legs", "aprons", "bearers")] + [p.id for p in fixed]
            return Step(
                id="runner-rails",
                title="Glue the runner strips to the bearers",
                summary="A beech strip along the bottom of each bearer carries the drawer.",
                items=[
                    (f"Glue and screw a strip ({', '.join(p.label for p in fixed)}, {mm(st.length_mm)} long) to the inside "
                     "face of each bearer, its bottom edge flush with the bearer's bottom edge and its front end flush with "
                     "the bearer's front end."),
                    (f"Use {screws} screws per strip, pre-drilled and countersunk so the heads sit below the surface: the "
                     "drawer's own strips slide over them."),
                    f"The strips stand {mm(st.thickness_mm)} proud of the bearers; the drawer's strips will ride on their top edges.",
                    clip_line,
                ],
                tools=["Drill/driver", "Countersink", "Clamps", "Tape measure"],
                rules=["SF-12"],
                hardware=_hardware(runners),
                show=frame_ids,
                focus=[p.id for p in fixed],
                joints=[],
                explode=0.0,
            )
        rp = cat.connections[runners[0].connection].params
        b0 = bearers[0]
        bottom_z = b0.center[2] - b0.width_mm / 2
        zr = runners[0].params["rails"][0][2]
        rail_bottom = zr - rp["height_mm"] / 2 - bottom_z
        frame_ids = [p.id for p in asm.parts if p.role in ("legs", "aprons")] + ids
        return Step(
            id="runner-rails",
            title="Screw the runner rails to the bearers",
            summary="Each runner comes apart into a rail for the bearer and a rail for the drawer side.",
            items=[
                (f"You need {len(runners)} pair{'s' if len(runners) > 1 else ''} of runners "
                 + _lengths([r.params["length_mm"] for r in runners]) + ". Take each runner apart as its leaflet shows."),
                (f"Screw the bearer half to the inside face of each bearer: its front end {mm(front.thickness_mm)} "
                 + ("behind the front face of the aprons" if not self._many_sides()
                    else "behind the outer face of the apron its drawer opens through")
                 + f" (the drawer front's thickness), its bottom edge {mm(rail_bottom)} above "
                 "the bearer's bottom edge, level along its length."),
                *(["A bearer between back-to-back drawers carries two runner halves, one from each end."]
                  if self.asm.analysis.get("layout", {}).get("shared_bearers") else []),
                "Use the slotted holes first, so you can still adjust the height; add the round-hole screws once the drawer runs well.",
                clip_line,
            ],
            tools=["Drill/driver", "Spirit level", "Tape measure"],
            rules=["SF-12"],
            hardware=[h for h in _hardware(runners) if "runner" not in h.lower()],
            show=frame_ids,
            focus=ids,
            joints=[j.id for j in runners],
            explode=0.0,
        )

    def _many_sides(self) -> bool:
        return len({d.get("side", "front") for d in self.asm.analysis.get("drawers", [])}) > 1 or any(
            d.get("side", "front") != "front" for d in self.asm.analysis.get("drawers", []))

    def _anchor_lines(self, anchors: list[Joint], rail) -> list[str]:
        """How the anti-tip fixings go on: steel angles under the top rail, or straps (CN-42 style)."""
        at = " and ".join(mm(j.params["from_left_mm"]) for j in anchors) + " from the inside of the left side"
        conn = self.cat.connections[anchors[0].connection]
        if "strap" in conn.connection.lower():
            return [
                (f"Screw one end of each of the {len(anchors)} straps to the back edge of {rail.label}, {at}, with the "
                 "screws from the strap pack."),
                ("Mark the wall holes level with the rail, drill for the plugs with the bit the plug pack names, screw "
                 "the straps' other ends to the wall and pull them tight, so the shelf cannot lean forward."),
            ]
        return [
            f"Screw the {len(anchors)} steel angles to the underside of {rail.label} with {_screw(self.cat, anchors)} screws, {at}.",
            "Mark the wall holes, drill for the plugs with the bit the plug pack names, and screw the angles to the wall.",
        ]

    def _divider_lines(self, drawers: list[dict]) -> list[str]:
        """Loose dividers (drawers.yaml inserts): what to cut, and the slots where they cross."""
        asm = self.asm
        divs = [asm.part(pid) for d in drawers for pid in d.get("dividers", [])]
        if not divs:
            return []
        first = [asm.part(pid) for pid in drawers[0].get("dividers", [])]
        along = [p for p in first if p.grain == "y"]
        across = [p for p in first if p.grain == "x"]
        sizes = "; ".join(
            f"{len(g)} x {mm(g[0].length_mm)} long, {mm(g[0].width_mm)} high" for g in (along, across) if g
        )
        out = [
            (f"Dividers ({', '.join(p.label for p in divs)}): cut them from the {mm(divs[0].thickness_mm)} plywood, per "
             f"drawer {sizes}. Sand the edges round and stand them on the drawer bottom, evenly spaced: they stay loose "
             "and lift out for cleaning."),
        ]
        if along and across:
            slot = self.cat.drawer_options.get("divider", {}).get("slot_mm", 1)
            out.append(
                f"Where two dividers cross, saw a slot {mm(divs[0].thickness_mm + slot)} wide halfway into each: from the "
                "top edge in the ones that run front to back, from the bottom edge in the one that runs side to side, so "
                "they slide together flush."
            )
        return out

    def drawer_steps(self) -> list[Step]:
        asm, cat = self.asm, self.cat
        drawers = asm.analysis["drawers"]
        movers = {m.id: m for m in asm.movers}
        box_joints = asm.joints_by_kind("drawer_box")
        bottom_joints = asm.joints_by_kind("drawer_bottom")
        knobs = [j for j in asm.joints_by_kind("knob") if j.parts[0] in {d["front"] for d in drawers}]
        stops = asm.joints_by_kind("drawer_stop")
        runners = asm.joints_by_kind("drawer_runner")
        rp = cat.connections[runners[0].connection].params
        d0 = drawers[0]
        m0 = movers[d0["mover"]]
        parts0 = [asm.part(pid) for pid in m0.parts]
        front = asm.part(d0["front"])
        side = next(p for p in parts0 if p.role == "drawer_box" and "side" in p.id)
        bottom = next(p for p in parts0 if p.role == "drawer_bottoms")
        turn = d0.get("side", "front")  # measured as if the drawer opened at the front
        side_in = ((_front_frame(turn, *side.center[:2])[0] - side.thickness_mm / 2)
                   - (_front_frame(turn, *front.center[:2])[0] - front.length_mm / 2))
        side_up = (side.center[2] - side.width_mm / 2) - (front.center[2] - front.width_mm / 2)
        all_ids = [pid for m in asm.movers for pid in m.parts]
        n = len(drawers)
        many = n > 1
        boxes = ", ".join(
            "/".join(asm.part(pid).label for pid in movers[d["mover"]].parts) for d in drawers
        )
        wood = "strips" in runners[0].params
        strip_line = []
        if wood:
            strips = [p for p in parts0 if p.role == "runners"]
            st = strips[0]
            above = (st.center[2] - st.width_mm / 2) - (side.center[2] - side.width_mm / 2)
            screws = cat.connections[runners[0].connection].params.get("screws_per_strip", 3)
            labels = ", ".join(asm.part(pid).label for m in asm.movers for pid in m.parts if asm.part(pid).role == "runners")
            strip_line = [
                (f"Glue and screw a runner strip ({labels}) along the outside of each side, its front end against the "
                 f"back of the front and its bottom edge {mm(above)} above the side's bottom edge, so it rides on the "
                 f"{self.carrier}'s strip. {screws} countersunk screws per strip, from the strip into the side.")
            ]
        steps = [
            Step(
                id="drawer-boxes",
                title="Build the drawer box" + ("es" if many else ""),
                pose="upright",
                summary="Each drawer is its front, two sides, a back and a thin bottom, glued and dowelled.",
                items=[
                    f"Parts per drawer: {boxes}.",
                    (
                        f"Drill dowel holes and glue the sides to the back face of the front, {mm(side_in)} in from each end "
                        f"of the front and {mm(side_up)} up from its bottom edge, two dowels per corner. "
                        + self.face_and_end(box_joints)
                    ),
                    "Glue and dowel the back between the sides at their back ends, its bottom edge level with the sides'.",
                    "Measure both diagonals of the box: equal means square. Let the glue set.",
                    (
                        f"Glue and screw the {mm(bottom.thickness_mm)} bottom under the sides and back with "
                        f"{bottom_joints[0].hardware[0].qty if bottom_joints[0].hardware else 6} screws, its front edge tight "
                        "against the front. A square bottom keeps the box square."
                    ),
                    handle_line(cat, knobs[0], "in the middle of the front",
                                " (two on a wide drawer, each a quarter in from the ends)" if len(knobs) > n else ""),
                    *strip_line,
                    *self._divider_lines(drawers),
                ],
                tools=["Drill/driver", "Dowel jig", "Clamps", "Tape measure", *handle_tools(cat, knobs)],
                rules=["SF-12"],
                hardware=_hardware(box_joints + bottom_joints + knobs),
                show=all_ids,
                focus=all_ids,
                joints=[j.id for j in box_joints + bottom_joints + knobs],
                explode=0.5,
                drill=self.dowel_drill(box_joints) + self.handle_drill(knobs),
            ),
        ]
        zr_side = 0 if rp.get("mount") == "bottom" else (side.width_mm - rp.get("height_mm", 0)) / 2
        hang = [
            (
                "Rub candle wax on the top edges of all runner strips. Slide the drawer in so its strips ride on the "
                f"{self.carrier}s' strips. The front should sit flush with {self.around} with an even "
                f"{mm(d0['reveal_mm'])} gap {self.gap_where}; plane or sand a strip's top edge if it sits high."
            ),
            (
                "Wooden runners have no end stop of their own: the travel stop below keeps the drawer in, and "
                f"{self.over} stops it tipping down when it is open."
            ),
            f"The {mm(d0['reveal_mm'])} gaps stay well under 8 mm, so small fingers cannot get trapped (SF-02).",
        ] if wood else [
            (
                "Screw the drawer half of each runner to the outside of the drawer sides, its front end against the back "
                "of the front, "
                + (f"{mm(zr_side)} up from the sides' bottom edge" if zr_side >= 2 else "flush with the sides' bottom edge")
                + f", so it meets the rail on the {self.carrier}."
            ),
            (f"Slide the drawer in. The front should sit flush with {self.around} with an even "
             f"{mm(d0['reveal_mm'])} gap {self.gap_where}; adjust in the slotted holes, then add the remaining screws."),
            (
                "Pull firmly: the runner's end stop and anti-roll-out catch must keep the drawer in, and the soft close "
                "must close it gently from the last few centimetres."
                if rp.get("travel") != "partial" else
                "Pull firmly: the runner's double stop and roll-out catch must keep the drawer in. Over the last few "
                "centimetres the rollers pull the drawer shut by themselves; there is no damper, so keep fingers off "
                "the front edge."
            ),
            f"The {mm(d0['reveal_mm'])} gaps stay well under 8 mm, so small fingers cannot get trapped (SF-02).",
        ]
        if stops:
            st = next((j for j in stops if j.id == f"{d0['mover']}-stop"), stops[0])
            sp = cat.connections[st.connection].params
            block = sp.get("block_mm", [40, 20, 12])
            button = sp.get("button_mm", [60, 20, 12])
            y_face = _front_frame(turn, d0["x"], d0["front_y"])[1]
            behind = (_front_frame(turn, *st.position[:2])[1] + block[1] / 2) - y_face
            travel = st.params["travel_mm"]
            hang += [
                (
                    f"Travel stop (FR-07): the drawer may open only {mm(travel)}; any further and a child leaning on it "
                    f"could tip the {self.noun}. Cut a block {block[0]} x {block[1]} x {block[2]} mm and a turn button "
                    f"{button[0]} x {button[1]} x {button[2]} mm from an offcut."
                ),
                (
                    f"Glue and screw the block under {self.over}, centred over each opening, its back face "
                    f"{mm(behind)} behind the front face of {self.around}. The drawer's back is {mm(sp.get('back_drop_mm', 15))} "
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
                tools=["Drill/driver", "Screwdriver"] + (["Saw"] if stops else []) + (["Candle"] if wood else []),
                rules=["SF-02", "FR-07"],
                hardware=_hardware(stops) + ([] if wood else [h for h in _hardware(runners) if "runner" in h.lower()]),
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

    def _leg_marks(self) -> str:
        """Where each leg centre goes on the top's underside, from the two centre lines (laid-out legs)."""
        out = []
        for leg in sorted(self.asm.parts_by_role("legs"), key=lambda p: int(p.label[1:]) if p.label[1:].isdigit() else 0):
            x, y = leg.center[0], leg.center[1]
            # the top lies face down: its left and right swap, front and back stay
            lr = "left" if x > 0 else "right"
            fb = "back" if y > 0 else "front"
            along = "on the long centre line" if abs(y) < 1 else f"{mm(abs(y))} to the {fb}"
            across = "on the short centre line" if abs(x) < 1 else f"{mm(abs(x))} {lr}"
            out.append(f"{leg.label} {across}, {along}")
        return "; ".join(out)

    def ring_frame(self) -> list[Step]:
        """A frame whose legs stand in a ring (generators/st01_ring.py): aprons with ends sawn at an angle,
        glued with dowels on a full-size layout drawn on the top's underside, closed with a strap."""
        asm, cat = self.asm, self.cat
        legs = asm.parts_by_role("legs")
        aprons = asm.parts_by_role("aprons")
        dowels = asm.joints_by_kind("leg_frame")
        angles = asm.joints_by_kind("top_fixing")
        glides = asm.joints_by_kind("floor")
        ring = asm.analysis["ring"]
        cn = cat.connections[dowels[0].connection]
        dowel = next(h for h in dowels[0].hardware if not h.consumable)
        hole = cn.params.get("holes", [{}])[0]
        heights = dowels[0].params.get("dowels_from_top_mm", [])
        n = len(legs)
        angled = [r for r in ring if max(r["end_cuts_deg"]) > 0.5]
        steps = self.start()
        if angled:
            cuts = []
            for r in ring:
                a = asm.part(r["apron"])
                c1, c2 = r["end_cuts_deg"]
                cuts.append(f"{a.label}: {mm(a.length_mm)} along its outside face, both ends sawn off square, "
                            f"{c1:.0f} and {c2:.0f} degrees")
            steps.append(Step(
                id="end-cuts",
                title="Saw the apron ends at their angle",
                summary=(f"The {n} legs stand in a ring, so each apron meets its legs a little off square. Sawing the "
                         "ends to that angle closes every joint."),
                items=[
                    ("Set a sliding bevel to the angle and draw it across the apron's top edge at each end, the long "
                     "side of the apron on the outside of the ring."),
                    *cuts,
                    "Saw on the line in a mitre box or with a mitre saw; sand the end flat but keep the angle.",
                ],
                tools=["Mitre box or mitre saw", "Sliding bevel", "Tape measure", "Pencil"],
                show=[a.id for a in aprons],
                focus=[a.id for a in aprons],
                explode=1.0,
            ))
        marks = self._leg_marks()
        lines = []
        for a in aprons:
            mine = [j for j in angles if j.parts[0] == a.id]
            if not mine:
                continue
            ux, uy = math.cos(math.radians(a.yaw_deg)), math.sin(math.radians(a.yaw_deg))
            start = -a.size[0] / 2
            marks_a = ", ".join(mm((j.position[0] - a.center[0]) * ux + (j.position[1] - a.center[1]) * uy - start)
                                for j in mine)
            lines.append(f"{a.label}: {marks_a}")
        steps += [
            Step(
                id="layout",
                title="Draw the legs on the top's underside",
                summary="A full-size drawing on the top is the jig the frame is glued on, so every leg lands where it should.",
                items=[
                    f"Lay the {self.surface} face down on a blanket and draw both centre lines across its underside.",
                    f"Mark each leg centre from the middle: {marks}.",
                    (f"Draw each leg's {mm(legs[0].width_mm)} square around its mark, turned as in the 3D view, and "
                     "join neighbouring squares with the aprons' outer lines."),
                ],
                tools=["Tape measure", "Long ruler or straight board", "Square", "Pencil"],
                show=["top", *[p.id for p in legs]],
                focus=[p.id for p in legs],
                explode=0.0,
            ),
            Step(
                id="dowel-holes",
                title="Drill the dowel holes, mark the angles",
                summary=f"Every apron end joins its leg with {dowel.qty} glued wooden dowels, drilled square into the leg face.",
                items=[
                    (f"On each apron end, mark {dowel.qty} hole centres on the middle of its thickness, "
                     + " and ".join(mm(h) for h in heights) + " below its top edge, and drill square to the sawn end."),
                    ("Stand each leg on its square of the drawing, hold the apron against it on its line and mark where "
                     "the apron's middle meets the leg face; mark the same heights there from the leg's top end."),
                    (f"Drill {hole.get('d_mm', 8)} mm holes {hole.get('depth_mm', 19)} mm deep with the dowel jig. "
                     "A strip of tape on the drill marks the depth."),
                    "Mark where the slotted angles go, on each apron's inside face at the top edge, from the end at "
                    "the lower leg number: " + "; ".join(lines) + ".",
                ],
                tools=["Drill/driver", "Dowel jig", f"Wood drill {hole.get('d_mm', 8)} mm with depth stop", "Pencil"],
                show=[p.id for p in legs + aprons],
                focus=[p.id for p in legs + aprons],
                joints=[j.id for j in dowels],
                explode=0.6,
                drill=self.dowel_drill(dowels, {
                    "aprons": "apron ends, on the middle of the thickness, " + " and ".join(mm(h) for h in heights)
                              + " below the top edge, square to the sawn end",
                    "legs": "leg faces, where the apron's middle meets them, the same heights from the top end",
                }),
                sketches=[dowel_sketch(cn, aprons[0].thickness_mm, aprons[0].width_mm, heights)],
            ),
            self.oil(extra=["Keep oil off the apron ends and the leg faces they meet: glue needs bare wood."]),
            Step(
                id="frame",
                title="Glue the ring of legs and aprons",
                pose="upside_down",
                summary="All joints close at once with a strap around the legs; the drawing keeps the ring true.",
                items=[
                    ("Dry-fit first on the drawing: legs upside down on their squares, aprons between them, dowels "
                     "in without glue. Every joint should close; then take it apart."),
                    ("Glue all the holes and apron ends, put the ring together on the drawing and pull a ratchet strap "
                     "around the legs at apron height until every joint is closed."),
                    ("Check each leg centre sits on its mark: the legs stand "
                     + ", ".join(f"{mm(r['leg_centres_mm'])}" for r in ring[:3])
                     + (" ..." if len(ring) > 3 else "") + " apart, centre to centre, around the ring."),
                    "Wipe off squeeze-out with a damp cloth and let the glue set as the bottle says.",
                ],
                tools=["Ratchet strap or band clamp", "Rubber mallet", "Damp cloth", "Tape measure"],
                hardware=_hardware(dowels),
                show=["top", *[p.id for p in legs + aprons]],
                focus=[p.id for p in legs + aprons],
                joints=[j.id for j in dowels],
                explode=0.0,
            ),
        ]
        step = self.angles_on(angles, [a.id for a in aprons],
                              "The frame already stands on its drawing, so it is centred: leave it there.")
        step.items = [i for i in step.items if not i.startswith("Lay the")]
        step.items.insert(
            0,
            f"Screw a slotted angle to the inside face of each apron at the marks, its top flush with the apron's top "
            f"edge, with one {_screw(cat, angles)} screw through the round hole.",
        )
        steps.append(step)
        level = f"All {n} legs must touch a flat floor; a felt glide evens out a small gap."
        steps.append(self.finish(glides, extra=[level], rules=[]))
        return steps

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
                drill=[Drill(what="Pilot hole for the hanger bolt", parts=labels(legs), count=len(legs),
                             d_mm=hole(cn, "hanger").get("d_mm", pilot or 6),
                             depth_mm=hole(cn, "hanger").get("depth_mm"),
                             at="centre of the top end (where the diagonals cross)", angle="straight down the leg",
                             spots=hs.hanger_pilots(asm, plates))],
            ),
            Step(
                id="plates",
                title=f"Screw the mounting plates to the {self.surface}",
                pose="upside_down",
                summary="The plates carry the legs, so their position sets the leg position.",
                items=[
                    f"Lay the {self.surface} face down on a blanket.",
                    (
                        f"Draw both centre lines across the {self.surface} and mark each leg centre from the middle: "
                        f"{self._leg_marks()}."
                    ) if "legs" in asm.analysis else (
                        f"Mark each leg centre {mm(p0['from_short_edge_mm'])} from the short edge and "
                        f"{mm(p0['from_long_edge_mm'])} from the long edge."
                    ) if top.outline is None or top.outline.shape == "rectangle" else (
                        f"Draw both centre lines across the {self.surface}. Mark each leg centre "
                        f"{mm(p0['from_center_mm'][0])} along the long line and {mm(p0['from_center_mm'][1])} "
                        "across from the middle, one in each quarter."
                    ),
                    f"Centre a plate on each mark with its long side ({mm(p0['plate_size_mm'][0])}) along the {self.noun}'s length."
                    if "legs" not in asm.analysis else
                    (f"Centre a plate on each mark with its long side ({mm(p0['plate_size_mm'][0])}) along the nearest "
                     f"edge of the {self.surface}, so the plate stays well inside it."),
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
                drill=self.screw_drill(plates, "Pilot holes for the plate screws",
                                       f"through the plate's holes into the {self.surface}'s underside", parts=[top]),
            ),
            Step(
                id="legs",
                title="Screw in the legs",
                summary="Hand-tight is enough; the leg end must sit flat on the plate.",
                items=[
                    "Screw each leg into its plate by hand until the end sits flat.",
                    f"Turn it back a little if needed so the leg faces run parallel to the {self.noun}'s edges."
                    if "legs" not in asm.analysis else
                    "Turn it back a little if needed so one face of each leg looks to the middle, as in the 3D view.",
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
                drill=self.bolt_drill(bolts, ends, [rail],
                                      f"{mm(rail_y_from_back)} from the back edge, {from_top} below the top edge"),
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

    def bed(self) -> list[Step]:
        """A panel bed: bolt holes, ledgers on the rails, oil, bolt the frame, centre beam, slats."""
        asm, cat = self.asm, self.cat
        b = asm.analysis["bed"]
        head, foot = asm.part("end-1"), asm.part("end-2")
        rails = asm.parts_by_role("rails")
        ledgers = asm.parts_by_role("ledgers")
        slats = asm.parts_by_role("slats")
        bolts = asm.joints_by_kind("rail_end")
        led = asm.joints_by_kind("ledger")
        slat_j = asm.joints_by_kind("slat")
        angles = asm.joints_by_kind("beam_end")
        glides = asm.joints_by_kind("floor")
        pp = cat.connections[bolts[0].connection].params
        lp = cat.connections[led[0].connection].params
        b0, l0, s0 = bolts[0].params, led[0].params, slat_j[0].params
        te = head.thickness_mm
        from_floor = " and ".join(mm(v) for v in b0["from_floor_mm"])
        into_rail = pp.get("bolt_len_mm", 100) - te
        frame_ids = [head.id, foot.id] + [r.id for r in rails]
        rail_ids = [r.id for r in rails] + [x.id for x in ledgers]
        beam = b.get("beam")
        steps = self.start()
        steps += [
            Step(
                id="drill",
                title="Drill the connector bolt holes",
                summary="Two bolts at each corner pull the side rails tight against the head and foot panels.",
                items=[
                    (
                        f"On the inside face of the head and the foot panel, mark where the side rails meet them: "
                        f"flush with the panels' side edges, the rails' top edge {mm(b0['from_floor_mm'][1] + b0['from_top_edge_mm'][0])} "
                        f"above the floor (the foot panel's top edge)."
                    ),
                    (
                        f"Drill two {pp.get('bolt_bore_mm', 7)} mm holes through each panel for each rail: "
                        f"{mm(b0['from_panel_edge_mm'])} in from the side edge, {from_floor} above the floor."
                    ),
                    (
                        f"Clamp a rail in place against the panel and drill on through the same holes, "
                        f"{mm(into_rail)} deep into the rail's end. Do this at all four corners and number them."
                    ),
                    (
                        f"From each rail's inside face, drill a {pp.get('cross_bore_mm', 10)} mm hole "
                        f"{mm(pp.get('cross_from_end_mm', 55))} from the end so it meets each bolt hole. "
                        "Follow the fitting's leaflet if its sizes differ."
                    ),
                ],
                tools=["Drill/driver", f"Wood drills {pp.get('bolt_bore_mm', 7)} and {pp.get('cross_bore_mm', 10)} mm",
                       "Square", "Clamps", "Depth stop or tape"],
                show=frame_ids, focus=frame_ids, joints=[j.id for j in bolts], explode=0.6,
                drill=self.bolt_drill(bolts, [head, foot], rails,
                                      f"{mm(b0['from_panel_edge_mm'])} in from the side edge, {from_floor} above the floor"),
            ),
            Step(
                id="ledgers",
                title="Glue and screw the ledger strips to the side rails",
                summary="The slats lie on these strips, so they carry everyone on the bed.",
                items=[
                    (
                        f"Draw a line along the inside face of each side rail, {mm(l0['top_below_rail_mm'])} below its top edge. "
                        f"The ledger's top edge goes on this line; it starts {mm(l0['from_rail_end_mm'])} from each end of the rail, "
                        "clear of the cross holes."
                    ),
                    (
                        f"Drill {l0['count']} {lp.get('clearance_hole_mm', 4.5)} mm holes through each ledger's wide face, "
                        f"about every {mm((ledgers[0].length_mm - 2 * lp.get('end_distance_mm', 50)) / (l0['count'] - 1))}, "
                        f"the first and last {mm(lp.get('end_distance_mm', 50))} from the ends, and countersink them."
                    ),
                    ("Spread glue on the ledger's back, clamp it on the line and screw it down with "
                     f"{_screw(cat, led)} screws. Wipe off the glue that squeezes out."),
                    "Both ledgers must sit at the same height: measure from the rails' top edges at both ends.",
                ],
                tools=["Drill/driver", f"Wood drill {lp.get('clearance_hole_mm', 4.5)} mm", "Countersink", "Clamps", "Tape measure"],
                hardware=_hardware(led),
                show=rail_ids, focus=[x.id for x in ledgers], joints=[j.id for j in led], explode=0.5,
                drill=[Drill(what="Clearance holes, countersunk", parts=labels(ledgers), count=l0["count"] * len(ledgers),
                             d_mm=lp.get("clearance_hole_mm", 4.5), depth_mm=None,
                             at=f"wide face, the first and last {mm(lp.get('end_distance_mm', 50))} from the ends",
                             spots=hs.ledger_screws(asm, led, "clearance")),
                       Drill(what="Pilot holes behind them", parts=labels(rails), count=l0["count"] * len(ledgers),
                             d_mm=lp.get("pilot_mm", 2.5), depth_mm=hole(cat.connections[led[0].connection], "screws").get("depth_mm"),
                             at="through the ledger's holes, once it is clamped on its line",
                             spots=hs.ledger_screws(asm, led, "pilot"))],
            ),
            self.oil(["The slats need no oil; sand their edges so they cannot mark the mattress."]),
            Step(
                id="frame",
                title="Bolt the side rails between the head and the foot panel",
                summary="Do this in the room the bed will stand in. The bolts come out again for a move.",
                items=[
                    "Stand the head panel against a wall, with a helper holding it. The ledgers face inwards.",
                    "Drop a cross dowel into each cross hole with its slot lined up with the bolt hole.",
                    "Push the bolts through the panel into the cross dowels of both rails and tighten them by hand.",
                    "Bolt the foot panel to the other ends the same way, then tighten all eight bolts with the Allen key.",
                    (f"Check: the frame is {mm(b['inside_mm'][0])} long and {mm(b['inside_mm'][1])} wide inside, "
                     "and both diagonals measure the same."),
                ],
                tools=["Allen key (comes with the bolts)", "Tape measure"],
                hardware=_hardware(bolts),
                show=frame_ids + [x.id for x in ledgers], focus=frame_ids, joints=[j.id for j in bolts], explode=0.0,
            ),
        ]
        if beam:
            a0 = next(j for j in angles if not j.params.get("foot"))
            feet = [p for p in asm.parts if p.id.startswith("beam-foot")]
            items = [
                (
                    f"The centre beam runs from the head to the foot panel in the middle of the bed, its top "
                    f"{mm(a0.params['beam_top_from_floor_mm'])} above the floor: level with the ledgers' top edges."
                ),
                "Screw two steel angles to each end of the beam, one on each side, flush with the end.",
            ]
            if feet:
                at = ", ".join(mm(f.center[0] + asm.part("beam").length_mm / 2) for f in feet)
                items.append(
                    f"Screw {'the foot' if len(feet) == 1 else f'the {len(feet)} feet'} ({mm(feet[0].length_mm)} long) under the "
                    f"beam, {at} from its head end, each with a steel angle on two sides, and tap a felt glide under each."
                )
            items += [
                ("Hold the beam between the panels, check its height with a slat laid across both ledgers, and screw "
                 "the angles to the panels."),
            ]
            steps.append(
                Step(
                    id="beam",
                    title="Fit the centre beam",
                    summary="Under a wide mattress the slats would bend too far; the beam carries them in the middle.",
                    items=items,
                    tools=["Drill/driver", "Wood drill 3 mm", "Tape measure"],
                    hardware=_hardware(angles),
                    show=frame_ids + [x.id for x in ledgers] + [p.id for p in asm.parts_by_role("beam")],
                    focus=[p.id for p in asm.parts_by_role("beam")], joints=[j.id for j in angles], explode=0.0,
                )
            )
        steps += [
            Step(
                id="slats",
                title=f"Lay and screw the {len(slats)} slats",
                summary="One screw at each end keeps a slat in place; the gaps let the mattress breathe.",
                items=[
                    "Lay the first slat at the head end of the ledgers and the last at the foot end.",
                    (
                        f"Space the others evenly: {mm(s0['gap_mm'])} between two slats. A scrap of wood cut to that "
                        "width makes a quick spacer."
                    ),
                    (
                        f"Drill a {lp.get('clearance_hole_mm', 4.5)} mm hole through each end of each slat over the middle of "
                        f"the ledger, countersink it, and screw the slat down with a {_screw(cat, slat_j)} screw. "
                        "The screw heads must sit below the surface."
                    ),
                    *(["The slats lie on the centre beam without screws."] if beam else []),
                ],
                tools=["Drill/driver", f"Wood drill {lp.get('clearance_hole_mm', 4.5)} mm", "Countersink"],
                hardware=_hardware(slat_j),
                show=self.every, focus=[x.id for x in slats], joints=[j.id for j in slat_j], explode=0.0,
                drill=[Drill(what="Clearance holes, countersunk", parts=labels(slats), count=2 * len(slats),
                             d_mm=lp.get("clearance_hole_mm", 4.5), depth_mm=None,
                             at="each end of each slat, over the middle of the ledger",
                             spots=hs.slat_screws(asm, slat_j))],
            ),
            Step(
                id="finish",
                title="Glides, mattress, final check",
                summary="The glides go on before the frame is bolted if you cannot lift it afterwards.",
                items=[
                    "Tap felt glides under the head and the foot panel" + (" and under the beam's feet." if beam and beam.get("feet") else "."),
                    "Sit down on the slats in the middle and at the edges: nothing should creak, crack or shift.",
                    f"Lay the mattress in: it sits {mm(asm.part('rail-1').center[2] + rails[0].width_mm / 2 - b['slat_top_mm'])} deep between the rails, so it cannot slide.",
                    "Re-tighten the connector bolts after two weeks and then every few months (SF-14).",
                    "A bed for a child under six: add a guard rail on any side that is not against a wall. This design has none.",
                    self.checked(),
                ],
                tools=["Hammer", "Allen key"],
                rules=["SF-14"],
                hardware=_hardware(glides),
                show=self.every, joints=[j.id for j in glides], explode=0.0,
            ),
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
        inner = [p for p in shelves if p.id.startswith("inner-")]  # loose shelves behind doors
        shelves = [p for p in shelves if p not in inner]
        top_shelf, bottom_shelf = shelves[0], shelves[-1]
        fixed_ids = a.get("fixed_shelves") or [top_shelf.id, bottom_shelf.id]
        fixed_shelves = [p for p in shelves if p.id in fixed_ids]
        middle = fixed_shelves[1:-1]
        fronts = a.get("fronts", [])
        tsh = top_shelf.thickness_mm
        h = asm.height_mm
        dividers = [p for p in sides if p.id.startswith("divider-")]
        feet = [p for p in rails if p.id.startswith("foot-")]
        sides = [p for p in sides if p not in dividers]
        rails = [p for p in rails if p not in feet]
        div_j = asm.joints_by_kind("divider")
        piece = self.noun
        foot = sides[0].center[2] - sides[0].length_mm / 2  # bottom end of the sides above the floor
        from_front = ", ".join(mm(v) for v in fixed_j[0].params["dowels_from_front_mm"])
        rail_from_top = ", ".join(mm(v) for v in rail_j[0].params["dowels_from_top_mm"])
        carcass = [p.id for p in sides + dividers + feet] + fixed_ids + [r.id for r in rails]
        diag = math.hypot(asm.length_mm - sides[0].thickness_mm, h - bottom_shelf.center[2])
        if fronts:
            self.around, self.gap_where = "the sides and shelves", "all round"
            self.over, self.carrier = "the shelf above", "side"
        # fixed shelves between the top and the bottom one: one line per height (the columns share the heights)
        by_height: dict[float, list] = {}
        for p in middle:
            by_height.setdefault(round(p.center[2], 1), []).append(p)
        mid_line = (
            " " + ", ".join(f"{'/'.join(p.label for p in ps)} {mm(z - foot)}" for z, ps in
                            sorted(by_height.items(), reverse=True)) + " above the bottom end"
            + (" (these hold the fronts)" if fronts else "") + ";"
            if middle else ""
        )
        names = [p.label for p in fixed_shelves]
        glue_list = ", ".join(names + [r.label for r in rails[:-1]]) + f" and {rails[-1].label}"
        div_items: list[str] = []
        if dividers:
            stagger = self.t.params.get("dowel_stagger_mm", 32)
            top_j = next(j for j in div_j if j.id.endswith("-top"))
            foot_j = next(j for j in div_j if j.params.get("foot"))
            at = ", ".join(mm(j.params["from_left_mm"]) for j in div_j if j.id.endswith("-top"))
            d0 = dividers[0]
            div_items = [
                (f"The divider{'s' if len(dividers) > 1 else ''} ({', '.join(p.label for p in dividers)}) stand"
                 f"{'' if len(dividers) > 1 else 's'} between {top_shelf.label} and {bottom_shelf.label}, front edges "
                 f"flush: draw {'their' if len(dividers) > 1 else 'its'} centre line{'s' if len(dividers) > 1 else ''} "
                 f"on the underside of {top_shelf.label} and the top face of {bottom_shelf.label}, {at} from the left "
                 f"end, and drill {hole.get('d_mm', 8)} mm holes {self.dowel_depth(div_j, top_shelf.role)} mm deep on "
                 f"{'them' if len(dividers) > 1 else 'it'} at "
                 + ", ".join(mm(v) for v in top_j.params["dowels_from_front_mm"]) + " from the front edge. "
                 f"Mark and drill the ends of the dividers to match with dowel centre points, "
                 f"{self.dowel_depth(div_j, d0.role)} mm deep."),
                (f"Under each divider a foot ({', '.join(p.label for p in feet)}) carries it to the floor: on the "
                 f"underside of {bottom_shelf.label}, on the same line, drill at "
                 + ", ".join(mm(v) for v in foot_j.params["dowels_from_front_mm"])
                 + " from the front edge, and the foot's top edge to match."),
            ]
            if middle:
                div_items.append(
                    f"Fixed shelves meet a divider on both faces. Draw their lines on the dividers measured from the "
                    f"divider's bottom end ({', '.join(f'{chr(47).join(p.label for p in ps)} {mm(z - (d0.center[2] - d0.length_mm / 2))}' for z, ps in sorted(by_height.items(), reverse=True))}), "
                    f"and drill the holes on a divider's right-hand face {mm(stagger)} further back than on its "
                    "left-hand face, so the dowels from the two sides do not meet inside the board."
                )
        steps = self.start()
        steps.append(
            Step(
                id="dowels",
                title="Drill the dowel holes",
                summary="Glued dowels make the fixed shelves and back rails one rigid frame with the sides.",
                items=[
                    (
                        f"On the inside face of each side, draw the centre lines of the fixed shelves: "
                        f"{top_shelf.label} {mm(tsh / 2)} below the top end;{mid_line} {bottom_shelf.label} "
                        f"{mm(bottom_shelf.center[2] - foot)} above the bottom end."
                    ),
                    (
                        f"Drill {hole.get('d_mm', 8)} mm holes {self.dowel_depth(fixed_j + rail_j, 'sides')} mm "
                        f"deep on each line at {from_front} from the front edge: no deeper, or the bit comes out of the "
                        "outside face."
                    ),
                    (
                        f"The back rails sit flush with the back edge: {rails[0].label} right under {top_shelf.label}, "
                        f"{rails[1].label} right under {bottom_shelf.label}. Drill two holes for each rail end, "
                        f"{rail_from_top} below the rail's top edge, at the middle of its thickness."
                    ),
                    ("Put dowel centre points in the holes, press the shelf and rail ends on to mark them, and drill "
                     f"those holes {self.dowel_depth(fixed_j + rail_j, 'shelves')} mm deep, so each dowel finds room."),
                    *div_items,
                ],
                tools=["Drill/driver", f"Wood drill {hole.get('d_mm', 8)} mm with depth stop", "Dowel centre points", "Square"],
                show=carcass,
                focus=carcass,
                joints=[j.id for j in fixed_j + rail_j + div_j],
                explode=0.7,
                drill=self.dowel_drill(fixed_j + rail_j + div_j, {
                    "sides": f"inside faces, on the shelf lines, {from_front} from the front edge",
                    "shelves": "shelf ends, matched with dowel centre points",
                    "rails": f"rail ends, {rail_from_top} below the top edge, matched with dowel centre points",
                }),
            )
        )
        inner_ids = {p.id for p in inner}
        if pins and cn_pin:
            open_z = sorted({j.params["height_mm"] for j in pins if j.parts[1] not in inner_ids}, reverse=True)
            inner_z = sorted({j.params["height_mm"] for j in pins if j.parts[1] in inner_ids}, reverse=True)
            heights = ", ".join(mm(v - foot) for v in open_z)
            uprights = "each side" if not dividers else "the sides and dividers (the faces a loose shelf meets)"
            setback = next((i["setback_mm"] for i in a.get("inside", []) if i["kind"] == "shelves"), 0)
            ph = cn_pin.params
            steps.append(
                Step(
                    id="pins",
                    title="Drill the shelf-pin holes",
                    summary="Loose shelves rest on four pins each, so you can move them later.",
                    items=[
                        *([(
                            f"On the inside face of {uprights}, drill {ph.get('hole_d_mm', 5)} mm holes "
                            f"{ph.get('hole_depth_mm', 12)} mm deep, {mm(ph.get('from_front_mm', 40))} from the front and the "
                            f"back edge" + (" of the shelf" if dividers else "") + f", at these heights above the "
                            f"side's bottom end: {heights}."
                        )] if open_z else []),
                        *([(
                            f"The shelves behind the doors ({', '.join(p.label for p in inner)}) sit {mm(setback)} back from "
                            f"the front edge, so the hinges clear them: drill their {ph.get('hole_d_mm', 5)} mm holes "
                            f"{ph.get('hole_depth_mm', 12)} mm deep, {mm(setback + ph.get('from_front_mm', 40))} from the "
                            f"front edge and {mm(ph.get('from_front_mm', 40))} in from the shelf's back edge, at these "
                            f"heights above the side's bottom end: {', '.join(mm(v - foot) for v in inner_z)}."
                        )] if inner_z else []),
                        *([(f"A divider starts {mm(dividers[0].center[2] - dividers[0].length_mm / 2 - foot)} above the "
                            "side's bottom end: take that off when you measure on a divider.")] if dividers else []),
                        "Use a strip of wood with drilled holes as a template so the four holes of each shelf line up.",
                        (f"Drill extra rows every 32 mm if you want to move shelves later; {ph.get('hole_d_mm', 5)} mm holes are too small to trap a finger (SF-01)."
                         if ph.get("spare_rows", True) else
                         f"Drill only these holes: an empty {ph.get('hole_d_mm', 8)} mm hole can trap a small finger (SF-01). "
                         "To move a shelf later, glue a dowel into each old hole and cut it flush."),
                    ],
                    tools=["Drill/driver", f"Wood drill {ph.get('hole_d_mm', 5)} mm with depth stop", "Template strip"],
                    rules=["SF-01"],
                    show=[p.id for p in sides + dividers],
                    focus=[p.id for p in sides + dividers],
                    joints=[j.id for j in pins],
                    explode=0.7,
                    drill=[Drill(what="Shelf-pin holes", parts=labels(sides + dividers), count=len(pins),
                                 d_mm=ph.get("hole_d_mm", 5), depth_mm=ph.get("hole_depth_mm", 12),
                                 at=f"inside faces, {mm(ph.get('from_front_mm', 40))} from the front and back edge, "
                                    "at the heights above",
                                 spots=hs.pins(asm, pins))],
                )
            )
        steps.append(self.oil())
        fit = self._side_fittings(foot)
        if fit:
            steps.append(fit)
        steps += [
            Step(
                id="carcass",
                title="Glue the frame together",
                pose="on_side",
                summary="Work on the floor: one side flat, the rest stands up on it.",
                items=[
                    *([(f"Start with the middle: glue the divider{'s' if len(dividers) > 1 else ''} between "
                        f"{top_shelf.label} and {bottom_shelf.label}, with the fixed shelves that sit between two "
                        "dividers, and the feet under the bottom shelf. Clamp and check it is square."
                        if len(dividers) > 1 else
                        f"Start with the middle: glue the divider ({dividers[0].label}) between {top_shelf.label} and "
                        f"{bottom_shelf.label} and the foot ({feet[0].label}) under the bottom shelf. Clamp and check "
                        "it is square.")] if dividers else []),
                    "Lay one side flat, inside face up. Put glue in its holes and tap in the dowels.",
                    f"Glue and fit {glue_list}, then glue and press on the other side.",
                    f"Clamp across, check that both diagonals measure {mm(diag)} (from the top corners to the bottom shelf), and wipe off squeezed-out glue.",
                    "Let the glue dry overnight before you stand it up.",
                ],
                tools=["Clamps (2 long)", "Rubber mallet", "Damp cloth", "Tape measure"],
                hardware=_hardware(fixed_j + rail_j + div_j),
                show=carcass,
                focus=carcass,
                joints=[j.id for j in fixed_j + rail_j + div_j],
                explode=0.0,
            ),
            Step(
                id="anchor",
                title="Stand it up and anchor it to the wall",
                pose="upright",
                summary="Fit the anchors before anything goes on the shelves or the fronts go on (SF-15).",
                items=[
                    f"Tap a felt glide under each end of both sides{' and of every foot' if feet else ''}, then stand "
                    f"the {piece} in place against the wall" + (" (two people for a piece this size)." if h > 1400 or asm.length_mm > 1200 else "."),
                    *self._anchor_lines(anchors, rails[0]),
                    "These plugs suit solid walls. For plasterboard or hollow walls buy cavity anchors instead; ask in store.",
                ],
                tools=["Drill/driver", "Masonry drill (as the plug pack says)", "Spirit level", "Pencil"],
                rules=["SF-15"],
                hardware=_hardware(anchors + glides),
                show=self.every if not pins and not fronts else carcass,
                focus=[rails[0].id],
                joints=[j.id for j in anchors + glides],
                explode=0.0,
            ),
        ]
        # fronts go on one kind at a time; each step shows the frame and the fronts hung so far
        front_parts = {pid for f in fronts for pid in f["parts"]}
        self.shown = [p.id for p in asm.parts if p.id not in front_parts]
        if any(f["kind"] == "doors" for f in fronts):
            self.shown += [pid for f in fronts if f["kind"] == "doors" for pid in f["parts"]]
            steps.append(self.door_step())
        for f in fronts:
            if f["kind"] in ("flap_down", "flap_up"):
                self.shown += f["parts"]
                steps.append(self.flap_down_step(f) if f["kind"] == "flap_down" else self.flap_up_step(f))
        if a.get("drawers"):
            steps += self.drawer_steps()
        rods = asm.joints_by_kind("clothes_rail")
        if rods:
            steps.append(self._clothes_rail_step(rods, foot))
        loose = [p.id for p in shelves + inner if p.id not in fixed_ids]
        steps.append(
            Step(
                id="finish",
                title="Shelves in, final check",
                summary="Heavy things go on the lowest shelves.",
                items=[
                    *(["Push four pins into the holes for each loose shelf and lay the shelf on them."] if loose else []),
                    f"Push sideways on the top: the {piece} must not move or creak.",
                    *(["Open and close every front: each must run freely with an even gap all round."] if fronts else []),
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

    def _clothes_rail_step(self, rods: list[Joint], foot: float) -> Step:
        """Cut the steel tube, screw a socket to each upright, drop the tube in."""
        asm, cat = self.asm, self.cat
        cp = cat.connections[rods[0].connection].params
        cuts = ", ".join(f"{mm(j.params['cut_mm'])}" for j in rods)
        places = "; ".join(
            f"between {asm.part(j.parts[0]).label} and {asm.part(j.parts[1]).label}: centre {mm(j.position[2] - foot)} "
            f"above the sides' bottom end, {mm(j.params['from_front_mm'])} from the front edge"
            for j in rods
        )
        many = len(rods) > 1
        return Step(
            id="clothes-rail",
            title="Fit the clothes rail" + ("s" if many else ""),
            summary="A steel tube in two sockets; it lifts out again.",
            items=[
                f"Cut the {cp.get('d_mm', 25)} mm tube to length with a hacksaw: {cuts}. File the cut ends smooth (SF-04).",
                (f"Screw a socket to each upright, open side up, so the tube's centre sits "
                 f"{mm(rods[0].params['below_shelf_mm'])} below the shelf above: {places}."),
                *([("Rails in neighbouring columns sit a little apart front to back, so the socket screws on the two "
                    "faces of a divider do not meet.")] if many else []),
                "Pre-drill 2 mm; the screws must not come through the board (SF-12). Drop the tube into the sockets.",
            ],
            tools=["Hacksaw", "Metal file", "Drill/driver", "Tape measure", "Pencil"],
            rules=["SF-04", "SF-12"],
            hardware=_hardware(rods),
            show=list(self.shown),
            focus=[pid for j in rods for pid in j.parts],
            joints=[j.id for j in rods],
            explode=0.0,
        )

    def chest(self) -> list[Step]:
        """Storage bench: hand holes, dowelled box, then the lid (lift-off strips or hinge and supports)."""
        asm, cat = self.asm, self.cat
        chest = asm.analysis["chest"]
        lid_info = chest["lid"]
        lid = asm.part("top")
        ends = asm.parts_by_role("ends")
        walls = asm.parts_by_role("walls")
        bottom = asm.part("bottom")
        corners = asm.joints_by_kind("box_corner")
        bottoms = asm.joints_by_kind("box_bottom")
        holes = asm.joints_by_kind("hand_hole")
        lid_j = asm.joints_by_kind("lid")
        glides = asm.joints_by_kind("floor")
        cn_dowel = cat.connections[corners[0].connection]
        hole = cn_dowel.params.get("holes", [{}])[0]
        d = hole.get("d_mm", 8)
        box = [p.id for p in ends + walls] + [bottom.id]
        te, tw = ends[0].thickness_mm, walls[0].thickness_mm
        hh = holes[0].params
        hp = cat.connections[holes[0].connection].params
        ends_from = [mm(v) for v in corners[0].params["dowels_from_top_mm"]]
        u_end = ", ".join(mm(v) for v in next(j for j in bottoms if j.parts[0].startswith("end")).params["dowels_from_front_mm"])
        u_wall = ", ".join(mm(v) for v in next(j for j in bottoms if j.parts[0].startswith("wall")).params["dowels_from_left_mm"])
        diag = math.hypot(walls[0].length_mm + 2 * te, ends[0].width_mm)
        steps = self.start()
        steps += [
            Step(
                id="hand-holes",
                title="Cut the hand holes",
                summary="One slot in each end panel: it carries the box and lets air in when the lid is shut (SF-16).",
                items=[
                    (
                        f"On the outside of {' and '.join(p.label for p in ends)}, mark a {mm(hh['width_mm'])} x "
                        f"{mm(hh['height_mm'])} slot in the middle, its centre {mm(hh['from_top_mm'])} below the top edge."
                    ),
                    (
                        f"Clamp the panel on a scrap board and drill a {mm(hp['holes'][0]['d_mm'])} hole at each end of the "
                        "slot with the Forstner bit, so the bit does not tear the back face."
                    ),
                    "Saw out the wood between the holes along the two lines with a jigsaw or a coping saw.",
                    f"File and sand the slot smooth and round its edges to {self.edge_r:g} mm all round, inside too (SF-04).",
                ],
                tools=["Drill/driver", f"Forstner bit {mm(hp['holes'][0]['d_mm'])}", "Jigsaw or coping saw", "Clamps",
                       "Rasp or file", "Sanding block"],
                rules=["SF-16", "SF-04", "SF-01"],
                show=[p.id for p in ends],
                focus=[p.id for p in ends],
                joints=[j.id for j in holes],
                explode=0.7,
                drill=[Drill(what="Forstner holes at the slot ends", parts=labels(ends), count=2 * len(holes),
                             d_mm=hp["holes"][0]["d_mm"], depth_mm=None,
                             at=f"the two ends of the slot, centre {mm(hh['from_top_mm'])} below the top edge",
                             spots=hs.hand_holes(asm, holes))],
            ),
            Step(
                id="dowels",
                title="Drill the dowel holes",
                summary="Glued dowels make the end panels, walls and bottom one stiff box.",
                items=[
                    (
                        f"On the inside face of each end panel, draw a line {mm(tw / 2)} in from the front and the back "
                        f"edge. Drill {d} mm holes {self.dowel_depth(corners + bottoms, 'ends')} mm deep on each line at "
                        + ", ".join(ends_from) + " below the top edge."
                    ),
                    (
                        f"For the bottom ({bottom.label}), drill holes on a line {mm(bottom.thickness_mm / 2)} above the "
                        f"bottom edge of each end panel, at {u_end} from the front edge, and on a line the same height on "
                        f"the inside of each wall, at {u_wall} from its left end."
                    ),
                    ("Put dowel centre points in the holes, press the wall ends and bottom edges on to mark them, and "
                     f"drill those holes {self.dowel_depth(corners + bottoms, 'bottom')} mm deep, so each dowel finds room."),
                ],
                tools=["Drill/driver", f"Wood drill {d} mm with depth stop", "Dowel centre points", "Square"],
                show=box,
                focus=box,
                joints=[j.id for j in corners + bottoms],
                explode=0.7,
                drill=self.dowel_drill(corners + bottoms, {
                    "ends": f"inside faces, {mm(tw / 2)} in from the front and back edge, and on the bottom's line",
                    "walls": "wall ends and the bottom's line, matched with dowel centre points",
                    "bottom": "bottom edges, matched with dowel centre points",
                }),
            ),
            self.oil(),
            Step(
                id="box",
                title="Glue the box together",
                pose="on_side",
                summary="Work on a flat floor: the bottom goes in with the walls, then the second end panel.",
                items=[
                    f"Lay {ends[0].label} flat, inside face up. Put glue in its holes and tap in the dowels.",
                    f"Glue and fit {walls[0].label}, {walls[1].label} and the bottom {bottom.label} between them, then glue and press on {ends[1].label}.",
                    f"Clamp across, check that both diagonals of the top measure {mm(diag)}, and wipe off squeezed-out glue.",
                    "Let the glue dry overnight.",
                ],
                tools=["Clamps (2 long)", "Rubber mallet", "Damp cloth", "Tape measure"],
                hardware=_hardware(corners + bottoms),
                show=box,
                focus=box,
                joints=[j.id for j in corners + bottoms],
                explode=0.0,
            ),
        ]
        if lid_info["kind"] == "lift_off":
            cleats = [asm.part(pid) for pid in lid_info["cleats"]]
            cp = cat.connections[lid_j[0].connection].params
            steps.append(
                Step(
                    id="lid",
                    title="Fit the strips under the lid",
                    pose="upright",
                    summary="The strips hold the lid in place on the box. No hinge, no catch: it lifts off (SF-16).",
                    items=[
                        (
                            f"Lay the lid {lid.label} face down. Draw a line {mm(lid_info['cleat_from_end_mm'])} in from each "
                            f"end and centre {' and '.join(c.label for c in cleats)} ({mm(cleats[0].length_mm)} long) "
                            "against the inside of the lines, across the grain."
                        ),
                        (
                            f"Drill each strip for {cp.get('screws_per_cleat', 3)} screws: the middle hole a snug pilot hole, "
                            f"the outer ones {mm(cp.get('clearance_hole_mm', 6))} wide so the lid can swell and shrink across "
                            "its width. Screw the strips on without glue."
                        ),
                        (
                            f"Put the lid on the box: the strips drop in just inside the end panels and the lid overhangs "
                            f"the box by {mm(self.t.params.get('lid_overhang_mm', 12))} all round."
                        ),
                        (
                            f"The lid weighs {lid_info['mass_kg']:.1f} kg, light enough for a child inside to push up. "
                            "Never fit a catch or a lock to it (SF-16)."
                        ),
                    ],
                    tools=["Drill/driver", "Wood drill 2 mm and 6 mm", "Square", "Pencil"],
                    rules=["SF-16"],
                    hardware=_hardware(lid_j),
                    show=self.every,
                    focus=[lid.id] + [c.id for c in cleats],
                    joints=[j.id for j in lid_j],
                    explode=0.4,
                )
            )
        else:
            j = lid_j[0]
            cp = cat.connections[j.connection].params
            steps.append(
                Step(
                    id="lid",
                    title="Hang the lid",
                    pose="upright",
                    summary="A piano hinge along the back, and a lid support each side that holds the lid wherever you let go (SF-16).",
                    items=[
                        (f"Cut the {mm(lid_info['hinge_length_mm'])} piano hinge to {mm(lid_info['hinge_cut_mm'])} with a "
                         "hacksaw and file the cut end smooth: no sharp burr may remain (SF-04)."),
                        (f"Lay the lid {lid.label} on the box, flush at the back and overhanging the front and the ends "
                         f"equally. Screw one leaf of the hinge to the underside of the lid along its back edge, the "
                         f"knuckle just past the edge, {mm(cp['hinge_margin_mm'])} short of each end, and the other leaf to "
                         f"the back face of {walls[1].label} along its top edge. Pre-drill every hole."),
                        (f"Fit the two toy-box lid supports as their leaflet shows: the base on the inside of each end "
                         f"panel, the arm under the lid. The lid weighs {lid_info['mass_kg']:.1f} kg: buy a pair rated "
                         "for that weight."),
                        ("Test it: let go of the lid at a hand's width open, half open and nearly upright. It must stay "
                         "where you let go every time; if it drops, adjust the supports as their leaflet says (SF-16)."),
                        "Never fit a catch or a lock to the lid (SF-16).",
                    ],
                    tools=["Hacksaw", "Metal file", "Drill/driver", "Screwdriver", "Tape measure"],
                    rules=["SF-16", "SF-04"],
                    hardware=_hardware(lid_j),
                    show=self.every,
                    focus=[lid.id],
                    joints=[j.id],
                    explode=0.0,
                )
            )
        steps.append(
            self.finish(
                glides,
                [
                    "Keep the hand holes free: do not stand the bench with both end panels against walls.",
                    "Heavy toys go in last, on the bottom; nothing sits on the lid edge while a child looks inside.",
                ],
                ["SF-16"],
                title="Glides, final check",
            )
        )
        return steps

    def _side_fittings(self, foot: float) -> Step | None:
        """Runner halves and hinge plates go on the sides while they lie flat, before the glue-up."""
        asm, cat = self.asm, self.cat
        items: list[str] = []
        joints: list[str] = []
        hardware: list[Joint] = []
        sides = asm.parts_by_role("sides")
        front_y = -asm.width_mm / 2
        for d in asm.analysis.get("drawers", []):
            run = next(j for j in asm.joints_by_kind("drawer_runner") if j.id == f"{d['mover']}-runners")
            ft = asm.part(d["front"]).thickness_mm
            name = asm.part(d["front"]).name.replace(" front", "")
            if "strips" in run.params:
                fixed = [asm.part(pid) for pid in run.params["strips"] if "-rail-" in pid]
                st = fixed[0]
                screws = cat.connections[run.connection].params.get("screws_per_strip", 3)
                items.append(
                    f"{name}: glue and screw the runner strips ({', '.join(p.label for p in fixed)}, {mm(st.length_mm)} long) "
                    f"to the inside of each side, front end {mm(ft)} behind the front edge, bottom edge "
                    f"{mm(st.center[2] - st.width_mm / 2 - foot)} above the bottom end (on the shelf below). "
                    f"{screws} countersunk screws per strip, heads below the surface."
                )
            else:
                rp = cat.connections[run.connection].params
                zr = run.params["rails"][0][2]
                items.append(
                    f"{name}: take each runner apart as its leaflet shows and screw the cabinet half to the inside of each "
                    f"side, front end {mm(ft)} behind the front edge, bottom edge {mm(zr - rp['height_mm'] / 2 - foot)} "
                    "above the bottom end, level along its length. Use the slotted holes first."
                )
                hardware.append(run)
            joints.append(run.id)
        hinges = asm.joints_by_kind("door_hinge")
        for door in [p for p in asm.parts_by_role("fronts") if p.id.startswith("door-")]:
            mine = [j for j in hinges if j.parts[1] == door.id]
            side = asm.part(mine[0].parts[0])
            plate = mine[0].params["plate_y"] - front_y
            # a divider stands on the bottom shelf: measure on it from its own bottom end
            base = side.center[2] - side.length_mm / 2 if side.id.startswith("divider-") else foot
            items.append(
                f"{door.name} ({door.label}): screw a hinge mounting plate to "
                + (f"{side.label}, on the face towards the door," if side.id.startswith("divider-") else f"the inside of {side.label}")
                + f" for each hinge, its centre line {mm(plate)} from the front edge, at "
                + ", ".join(mm(j.position[2] - base) for j in mine)
                + (" above the divider's bottom end." if side.id.startswith("divider-") else " above the bottom end.")
            )
            joints += [j.id for j in mine]
        if not items:
            return None
        dividers = [p for p in sides if p.id.startswith("divider-")]
        if dividers:
            items = [i.replace("to the inside of each side", "to the two uprights of its column") for i in items]
            d0 = dividers[0]
            if asm.analysis.get("drawers"):
                items.append(f"Heights are from the sides' bottom end. A divider starts {mm(d0.center[2] - d0.length_mm / 2 - foot)} "
                             "higher: take that off when you measure on a divider.")
            runs = asm.joints_by_kind("drawer_runner")
            both = [d for d in dividers if sum(1 for j in runs if d.id in j.parts[:2]) > 1
                    and len({j.parts[:2].index(d.id) for j in runs if d.id in j.parts[:2]}) > 1]
            if both:
                items.append(
                    f"{', '.join(d.label for d in both)} carr{'y' if len(both) > 1 else 'ies'} runners on both faces at "
                    "the same height. Use different screw holes of the runner on each face (a runner has several), "
                    "at least 20 mm apart, so the screws from the two sides do not meet inside the board."
                )
        what = " and ".join(w for w, on in (("runners", asm.analysis.get("drawers")), ("hinge plates", hinges)) if on)
        return Step(
            id="fittings",
            title=f"Fit the {what} to the sides",
            summary="Easiest now, while the sides lie flat: everything is measured from the front edge and the bottom end.",
            items=items + ["Pre-drill every screw hole 2 mm so the wood does not split; no screw may come through (SF-12)."],
            tools=["Drill/driver", "Square", "Tape measure", "Pencil"],
            rules=["SF-12"],
            hardware=[x for x in _hardware(hardware) if "runner" not in x.lower()] if hardware else [],
            show=[p.id for p in sides],
            focus=[p.id for p in sides],
            joints=joints,
            explode=0.7,
        )

    def door_step(self) -> Step:
        asm, cat = self.asm, self.cat
        hinges = asm.joints_by_kind("door_hinge")
        cp = cat.connections[hinges[0].connection].params
        doors = [p for p in asm.parts_by_role("fronts") if p.id.startswith("door-")]
        knobs = [j for j in asm.joints_by_kind("knob") if j.parts[0] in {d.id for d in doors}]
        fp = self.t.params.get("fronts", {})
        r = asm.analysis["fronts"][0]["reveal_mm"]
        marks = []
        for d in doors:
            mine = [j for j in hinges if j.parts[1] == d.id]
            bottom = d.center[2] - d.size[2] / 2
            edge = "left" if mine[0].params["hinge_edge_x"] < d.center[0] else "right"
            marks.append(f"{d.label} ({edge} edge): " + ", ".join(mm(j.position[2] - bottom) for j in mine))
        pair = any(d.id.endswith(("l", "r")) and d.label[-1] in "LR" for d in doors)
        return Step(
            id="doors",
            title="Hang the door" + ("s" if len(doors) > 1 else ""),
            summary="Cup hinges sit in a round hole in the back of each door and clip onto the plates on the sides.",
            items=[
                (f"Lay each door face down. On the back, mark the hinge cup centres {mm(cp['cup_from_edge_mm'])} in from "
                 "the hinge edge, measured from the door's bottom end: " + "; ".join(marks) + "."),
                (f"Drill each cup hole with a {cp['cup_d_mm']} mm Forstner bit, {cp['cup_depth_mm']} mm deep and square "
                 "to the face: use a drill guide or drill stand with a depth stop, and try it on an offcut first. "
                 "Never drill through the door."),
                "Press each hinge cup into its hole, square to the edge, and screw it down with the screws from the pack.",
                (f"Clip each hinge arm onto its plate. Turn the hinge's adjusting screws until the gap is an even {mm(r)} "
                 "all round and the door sits flush with the front edges"
                 + (f"; leave {mm(r)} between the two doors in the middle." if pair else ".")
                 + (" The damper in each hinge slows the door before it shuts, so it closes quietly." if cp.get("soft_close") else "")),
                handle_line(cat, knobs[0], f"on each door {mm(fp.get('knob_from_edge_mm', 50))} in from the free edge, "
                                "halfway up"),
                f"The {mm(r)} gaps stay well under 8 mm, so small fingers cannot get trapped (SF-02).",
            ],
            tools=["Drill/driver", f"Forstner bit {cp['cup_d_mm']} mm", "Drill guide or drill stand", "Screwdriver",
                   "Tape measure", *handle_tools(cat, knobs)],
            rules=["SF-02"],
            hardware=_hardware(hinges + knobs),
            show=list(self.shown),
            focus=[d.id for d in doors],
            joints=[j.id for j in hinges + knobs],
            explode=0.0,
            drill=[Drill(what="Hinge cups (Forstner bit)", parts=labels(doors), count=len(hinges), d_mm=cp["cup_d_mm"],
                         depth_mm=cp["cup_depth_mm"],
                         at=f"back of the door, centre {mm(cp['cup_from_edge_mm'])} in from the hinge edge",
                         spots=hs.cups(asm, hinges))]
                  + self.handle_drill(knobs),
        )

    def flap_down_step(self, f: dict) -> Step:
        asm, cat = self.asm, self.cat
        main = next(j for j in asm.joints if j.id == f["joint"])
        cp = cat.connections[main.connection].params
        flap = asm.part(f["parts"][0])
        above, below = asm.part(main.parts[-1]), asm.part(main.parts[0])
        knob = next(j for j in asm.joints_by_kind("knob") if j.parts[0] == flap.id)
        fp = self.t.params.get("fronts", {})
        load = cat.checks["flap_load"]["load_kg"]
        return Step(
            id=f"flap-{f['compartment']}",
            title=f"Hang the flap ({flap.label})",
            summary="It opens down to a small desk: a piano hinge along the bottom, a stay each side, a magnet to keep it shut.",
            items=[
                (f"Cut the {mm(f['hinge_length_mm'])} piano hinge to {mm(f['hinge_cut_mm'])} with a hacksaw and file the "
                 "cut end smooth: no sharp burr may remain (SF-04)."),
                (f"Lay the flap face down. Screw one leaf to its back along the bottom edge, the knuckle just past the edge, "
                 f"{mm(cp['hinge_margin_mm'])} short of each end. Pre-drill every hole."),
                (f"Hold the flap in its opening on {mm(f['reveal_mm'])} spacers and screw the other leaf to the top face of "
                 f"{below.label} along its front edge."),
                ("Fit the two stays as their leaflet shows: one end on the inside of each side, the other on the back of "
                 "the flap, so that the open flap stops level."),
                (f"Screw the magnetic catch under {above.label} in the middle, set back by the flap's thickness, and its "
                 "plate on the back of the flap where it meets the catch."),
                handle_line(cat, knob, f"on the flap {mm(fp.get('knob_from_edge_mm', 50))} below its top edge, in the middle"),
                (f"The open flap carries itself and about {load:g} kg on top (FR-08); it is not a step or a seat. "
                 "It drops open by its own weight once the magnet lets go: open it with a hand on it (SF-03)."),
            ],
            tools=["Hacksaw", "Metal file", "Drill/driver", "Screwdriver", "Tape measure", *handle_tools(cat, [knob])],
            rules=["SF-03", "SF-04", "FR-08"],
            hardware=_hardware([main, knob]),
            show=list(self.shown),
            focus=[flap.id],
            joints=[main.id, knob.id],
            explode=0.0,
            drill=self.handle_drill([knob]),
        )

    def flap_up_step(self, f: dict) -> Step:
        asm, cat = self.asm, self.cat
        main = next(j for j in asm.joints if j.id == f["joint"])
        cp = cat.connections[main.connection].params
        flap = asm.part(f["parts"][0])
        above = asm.part(main.parts[0])
        knob = next(j for j in asm.joints_by_kind("knob") if j.parts[0] == flap.id)
        fp = self.t.params.get("fronts", {})
        n = f["stays"]
        return Step(
            id=f"flap-{f['compartment']}",
            title=f"Hang the flap ({flap.label})",
            summary="It opens up on two cup hinges under the shelf above; a spring stay holds it open.",
            items=[
                (f"On the back of the flap, mark two cup centres {mm(cp['cup_from_edge_mm'])} below the top edge and "
                 f"{mm(cp['hinge_from_end_mm'])} in from each end. Drill them with a {cp['cup_d_mm']} mm Forstner bit, "
                 f"{cp['cup_depth_mm']} mm deep, square to the face (drill guide or drill stand, depth stop)."),
                (f"Screw two hinge mounting plates under {above.label}, their centre line {mm(cp['plate_from_front_mm'])} "
                 "from its front edge, in line with the cups. Press in and screw the hinges, then clip the arms on."),
                (f"Fit the {'two stays, one each side' if n > 1 else 'stay on one side'} as the leaflet shows: the body on "
                 "the inside of the side, the arm on the back of the flap."),
                handle_line(cat, knob, f"on the flap {mm(fp.get('knob_from_edge_mm', 50))} above its bottom edge, in the middle"),
                ("Adjust the hinges for an even gap all round. The stay holds the flap fully open, not half open: close "
                 "it with your hand on it (SF-03)."),
            ],
            tools=["Drill/driver", f"Forstner bit {cp['cup_d_mm']} mm", "Drill guide or drill stand", "Screwdriver",
                   "Tape measure", *handle_tools(cat, [knob])],
            rules=["SF-03"],
            hardware=_hardware([main, knob]),
            show=list(self.shown),
            focus=[flap.id],
            joints=[main.id, knob.id],
            explode=0.0,
            drill=[Drill(what="Hinge cups (Forstner bit)", parts=flap.label, count=2, d_mm=cp["cup_d_mm"],
                         depth_mm=cp["cup_depth_mm"],
                         at=(f"back of the flap, {mm(cp['cup_from_edge_mm'])} below the top edge, "
                             f"{mm(cp['hinge_from_end_mm'])} in from each end"),
                         spots=hs.cups(asm, [main]))] + self.handle_drill([knob]),
        )


def manual(asm: Assembly, ctx: Context, buy: Purchase, results: list[CheckResult]) -> list[Step]:
    m = _Manual(asm, ctx, buy, results)
    box = m.chest if "chest" in asm.analysis else m.shelf
    slab = m.bed if "bed" in asm.analysis else m.slab
    from . import wall_manual

    build = {"ST-01": m.frame, "ST-02": m.direct_legs, "ST-03": slab, "ST-04": box,
             "ST-17": lambda: wall_manual.steps(m)}.get(asm.structure)
    if build is None:
        raise ValueError(f"No manual for {asm.structure} yet")
    return _with_poses(_with_prefs(_with_custom(_with_tray(build(), m), m), asm, ctx))


def _with_poses(steps: list[Step]) -> list[Step]:
    """Every step says how the piece lies: as the step does itself, else as in the step before it."""
    pose = "upright"
    for s in steps:
        pose = s.pose = s.pose or pose
    return steps


# ---- shapes, openings and own parts: steps added to any manual ---------------------------------------------

FACE_WORDS = {("x", "min"): "left end", ("x", "max"): "right end", ("y", "min"): "front", ("y", "max"): "back",
              ("z", "min"): "underside", ("z", "max"): "top"}
TOWARDS = {"x": ("to the left of", "to the right of"), "y": ("in front of", "behind"), "z": ("below", "above")}


def _with_custom(steps: list[Step], m: _Manual) -> list[Step]:
    """Insert the shape step after the shopping step and one step per own part before the final check."""
    shape = _shape_step(m)
    if shape is not None:
        at = next((i + 1 for i, s in enumerate(steps) if s.id == "buy"), 0)
        steps.insert(at, shape)
    own = _own_part_steps(m)
    if own:
        at = next((i for i, s in enumerate(steps) if s.id == "finish"), len(steps))
        steps[at:at] = own
    return steps


def _with_tray(steps: list[Step], m: _Manual) -> list[Step]:
    """A play tray (generators/tray.py): the rim and the lid blocks go on the bare top and lid before the oil, so
    the glue holds; the top step and the final check mention the rim and the lid."""
    tray = m.asm.analysis.get("tray")
    if not tray:
        return steps
    new = [_tray_step(m, tray)]
    if tray.get("lid"):
        new.append(_lid_step(m, tray))
    at = next((i for i, s in enumerate(steps) if s.id == "oil"), None)
    if at is None:
        at = next((i for i, s in enumerate(steps) if s.id == "top"), len(steps))
    steps[at:at] = new
    for s in steps:
        if s.id == "top":
            at = next((i + 1 for i, it in enumerate(s.items) if it.startswith("Lay the")), 1)
            s.items.insert(at, "The rim rests on the blanket" + ("; keep the lid halves aside until the end."
                                                                 if tray.get("lid") else "."))
        if s.id == "finish" and tray.get("lid"):
            s.items.insert(len(s.items) - 2, "Put the two lid halves on the rim, outer edges flush: the blocks under "
                                             "them drop just inside the rim and keep them in place.")
    return steps


def _spots_words(spots: list[float], length: float) -> str:
    """'5 screws, 30 mm from each end and 125 mm apart' for screws along a strip."""
    if len(spots) < 2:
        return f"{len(spots)} screw in the middle"
    end = length / 2 + spots[0]
    return f"{len(spots)} screws, {mm(end)} from each end and {mm(spots[1] - spots[0])} apart"


def _labels(parts: list) -> str:
    return ", ".join(p.label for p in parts)


def _tray_step(m: _Manual, tray: dict) -> Step:
    asm, cat = m.asm, m.cat
    top = asm.part("top")
    strips = [asm.part(pid) for pid in tray["strips"]]
    joints = asm.joints_by_kind("tray_fixing")
    by_part = {j.parts[0]: j for j in joints}
    cp = cat.connections[joints[0].connection].params
    rim = [p for p in strips if p.id.startswith("rim")]
    walls = [p for p in strips if p.id.startswith("wall")]
    dividers = [p for p in strips if p.id.startswith("divider")]
    along = [p for p in strips if by_part[p.id].params["along"] == "x"]
    across = [p for p in strips if by_part[p.id].params["along"] == "y"]
    screw = next(h for h in joints[0].hardware if h.length_mm)
    bite = screw.length_mm - top.thickness_mm
    ends = [p for p in rim if p.grain == "y"]
    sides = [p for p in rim if p.grain == "x"]
    items = []
    stock, rh = tray.get("rim_stock_mm", tray["rim_height_mm"]), tray["rim_height_mm"]
    if stock > rh:  # a rim between the shop's strip heights: sawn down from the next higher strip
        items.append(f"Saw every strip ({_labels(strips)}) down from {mm(stock)} to {mm(rh)} high before cutting them "
                     "to length: ask the shop to rip them when you buy them, or clamp a straight batten on as a guide "
                     f"and saw along it with the jigsaw. Sand the sawn edge flat; it goes down against the "
                     f"{m.surface}, the shop's smooth edge stays on top.")
    items += [
        (f"Lay the {m.surface} face up on two trestles or a table, its edges free. The strips go on now, before the "
         f"{m.surface} goes on the frame, because they are screwed from below."),
        (f"Rim: the end strips {_labels(ends)} ({mm(ends[0].length_mm)}) go flush with the ends of the {m.surface}; "
         f"the front and back strips {_labels(sides)} ({mm(sides[0].length_mm)}) fit between them, flush with the "
         "long edges. The corners only butt together: no glue there, so they can slide when the top moves."),
    ]
    rows = tray.get("rows", {})
    for w in walls:
        side = "left" if w.center[0] < 0 else "right"
        row = rows.get(side, {})
        gap = (asm.width_mm - 2 * tray["rim_thickness_mm"] - w.length_mm) / 2
        line = (f"Compartment wall {w.label}: {mm(row.get('width_mm', 0))} in from the {side} end strip, stopping "
                f"{mm(gap)} short of the front and back strips so the top can move.")
        mine = [d for d in dividers if (d.center[0] < 0) == (w.center[0] < 0)]
        if mine:
            front = -asm.width_mm / 2 + tray["rim_thickness_mm"]
            at = ", ".join(mm(d.center[1] - d.size[1] / 2 - front) for d in mine)
            line += (f" Dividers {_labels(mine)} ({mm(mine[0].length_mm)}) run from the wall to the end strip, "
                     f"{at} behind the front strip, which makes {row.get('count', 0)} compartments of "
                     f"{mm(row.get('depth_mm', 0))}.")
        items.append(line)
    spot_lines = []
    for group in (along, across):
        seen: set[tuple[float, int]] = set()
        for p in group:
            j = by_part[p.id]
            key = (round(p.length_mm), len(j.params["screws_mm"]))
            if key in seen:
                continue
            seen.add(key)
            same = [q for q in group if (round(q.length_mm), len(by_part[q.id].params["screws_mm"])) == key]
            spot_lines.append(f"{_labels(same)}: {_spots_words(j.params['screws_mm'], p.length_mm)}")
    items.append("Draw round each strip in pencil, then mark its screws on the centre line between the pencil lines: "
                 + "; ".join(spot_lines) + ".")
    hole, wide, pilot = cp.get("clearance_hole_mm", 4.5), cp.get("slot_hole_mm", 9), cp.get("pilot_mm", 2.5)
    if across:
        items.append(f"Drill straight through the {m.surface} at each mark: {hole:g} mm under {_labels(along)} and under "
                     f"the middle screw of {_labels(across)}; {wide:g} mm under the other screws of {_labels(across)}, "
                     f"which run across the grain: the {m.surface} moves around those screws with the seasons.")
    else:
        items.append(f"Drill straight through the {m.surface} at each mark with a {hole:g} mm bit.")
    items.append(f"Turn the {m.surface} over and countersink the {hole:g} mm holes so the screw heads sit flush."
                 + (f" Leave the {wide:g} mm holes as they are: a washer goes under each of those screws." if across else ""))
    glue_mid = cp.get("glue_middle_mm", 60)
    items.append(f"Turn it face up again. Glue {_labels(along)} along their whole length"
                 + (f"; glue {_labels(across)} only on the middle {mm(glue_mid)}" if across else "")
                 + ". Set each strip on its lines and clamp it down.")
    items.append(f"From below, drill a {pilot:g} mm pilot hole through each hole {mm(bite)} into the "
                 f"strip (tape on the bit {mm(top.thickness_mm + bite)} from its tip) and drive a "
                 f"{_screw(cat, joints)} screw"
                 + (f"; under each {wide:g} mm hole put a washer and centre the screw in the hole, snug, not tight" if across else "")
                 + ".")
    items.append("Wipe off glue squeeze-out with a damp cloth straight away and let the glue dry as the bottle says.")
    return Step(
        id="tray", title="Glue and screw the rim" + (" and the compartments" if walls else "") + f" onto the {m.surface}",
        summary=(f"A rim of {tray['rim_height_mm']} mm strips keeps pencils and puzzle pieces on the {m.noun}. "
                 + ("Strips across the grain are fixed only in the middle, so the top can still swell and shrink."
                    if across else "")),
        items=items,
        tools=["Drill/driver", f"Wood drill {pilot:g}, {hole:g}" + (f" and {wide:g} mm" if across else " mm"),
               "Countersink bit", "Clamps", "Pencil", "Tape measure", "Damp cloth",
               *(["Jigsaw", "Straight batten as a saw guide", "Sanding block"] if stock > rh else [])],
        hardware=_hardware(joints),
        show=["top", *[p.id for p in strips]],
        focus=[p.id for p in strips],
        joints=[j.id for j in joints],
        explode=0.0,
    )


def _lid_step(m: _Manual, tray: dict) -> Step:
    asm = m.asm
    lid = tray["lid"]
    halves = [asm.part(pid) for pid in lid["parts"]]
    blocks = asm.parts_by_role("lid_blocks")
    joints = asm.joints_by_kind("tray_lid")
    play = joints[0].params.get("play_mm", 2)
    inset = tray["rim_thickness_mm"] + play
    pilot = m.cat.connections[asm.joints_by_kind("tray_fixing")[0].connection].params.get("pilot_mm", 2.5)
    return Step(
        id="lid", title="Fit the blocks under the lid halves",
        summary=(f"The lid lies on the rim in two halves of {lid['mass_kg']:.1f} kg each; a block under each outer "
                 "corner keeps a half from sliding off."),
        items=[
            f"Lay the lid halves {_labels(halves)} face down.",
            (f"Glue and screw a block ({_labels(blocks)}) under each outer corner, {mm(inset)} in from the end and "
             f"from the long outer edge, its {mm(blocks[0].length_mm)} length along the lid's grain: two "
             f"{_screw(m.cat, joints)} screws each, in {pilot:g} mm pilot holes."),
            f"Try each half on the rim: the blocks should drop just inside the rim with about {mm(play)} to spare.",
        ],
        tools=["Drill/driver", f"Wood drill {pilot:g} mm", "Clamps", "Tape measure"],
        hardware=_hardware(joints),
        show=[*[p.id for p in halves], *[b.id for b in blocks]],
        focus=[b.id for b in blocks],
        joints=[j.id for j in joints],
        explode=0.0,
    )


def _shape_step(m: _Manual) -> Step | None:
    asm, cfg = m.asm, m.cat.custom_parts.get("cutouts", {})
    shaped = [p for p in asm.parts if p.outline is not None and p.outline.shape != "rectangle"]
    cut = [(p, c) for p in asm.parts if p.outline is not None for c in p.outline.cutouts]
    if not shaped and not cut:
        return None
    items: list[str] = []
    tools = ["Pencil", "Tape measure", "Clamps", "Jigsaw", "Sanding block", "Sandpaper 80 / 120 grit"]
    for p in shaped:
        o = p.outline
        assert o is not None
        L, W = p.length_mm, p.width_mm
        name = f"{p.name.lower()} ({p.label})"
        if o.shape == "round":
            items.append(f"Draw both diagonals on the {mm(L)} square blank of the {name}; they cross at the centre.")
            items.append(f"Make a trammel from a scrap strip: a nail at one end and a pencil hole {mm(L / 2)} away. "
                         f"Turn it round the nail to draw the {mm(L)} circle.")
            tools += ["Nail", "Scrap strip"]
        elif o.shape == "oval":
            a, b = L / 2, W / 2
            c = math.sqrt(max(0.0, a * a - b * b))
            items.append(f"Draw the long and the short centre line on the {name}.")
            items.append(f"Drive two nails on the long line, {mm(c)} either side of the centre. Tie a loop of string "
                         f"{mm(2 * a + 2 * c)} long, lay it round both nails and run a pencil round inside the taut "
                         f"loop: that draws the {mm(L)} x {mm(W)} oval.")
            tools += ["Nails", "String"]
        else:
            r = o.radius(L, W)
            items.append(f"Set a compass or a trammel to {mm(r)} and draw each corner of the {name}: the point goes "
                         f"{mm(r)} in from both edges.")
            tools += ["Compass or trammel"]
        items.append("Clamp it with the line just past the bench edge and saw a hair outside the line with the "
                     "jigsaw (a fine, clean-cutting blade, good face down). Then sand down to the line.")
    saw_max = cfg.get("hole_saw_max_mm", 120)
    for p, c in cut:
        where = _offset_words(p, c.u, c.v)
        what = f"{mm(c.length_mm)} round" if c.shape == "round" else f"{mm(c.length_mm)} x {mm(c.width_mm)}"
        purpose = f" for the {c.label.lower()}" if c.label else ""
        items.append(f"Opening{purpose}: {what}, its centre {where} of the {p.name.lower()} ({p.label}).")
        if c.shape == "round" and c.length_mm <= saw_max:
            items.append(f"Drill it with a {mm(c.length_mm)} hole saw, halfway from each face so neither face "
                         "splinters.")
            tools.append(f"Hole saw {mm(c.length_mm)}")
        else:
            corner = f" with {mm(c.radius)} round corners" if c.shape == "rect" else ""
            items.append(f"Draw it{corner}, drill a 10 mm start hole inside the line and saw it out with the jigsaw.")
            tools += ["Drill/driver", "Wood drill 10 mm"]
    items.append(f"Round every new edge to at least {m.edge_r:g} mm like all the others (SF-04).")
    names = [p.name.lower() for p in shaped] + ([f"{len(cut)} opening{'s' * (len(cut) > 1)}"] if cut else [])
    show = sorted({p.id for p in shaped} | {p.id for p, _ in cut})
    title = (f"Saw the {shaped[0].outline.shape if shaped[0].outline.shape != 'rounded' else 'rounded'} "  # type: ignore[union-attr]
             f"{shaped[0].name.lower()}") if shaped and not cut else "Saw the shapes and openings"
    return Step(
        id="shape", title=title,
        summary="The shop saw cuts straight only, so the curves and openings are yours: " + ", ".join(names) + ".",
        items=items, tools=list(dict.fromkeys(tools)), rules=["SF-04"], show=show, focus=show, explode=1.0,
    )


def _offset_words(p, u: float, v: float) -> str:
    la, wa, _ = p.axes
    bits = []
    for axis, d in ((la, u), (wa, v)):
        if abs(d) < 0.5:
            continue
        bits.append(f"{mm(abs(d))} {TOWARDS[axis][1 if d > 0 else 0]}")
    return (" and ".join(bits) + " the centre") if bits else "on the centre"


def _own_part_steps(m: _Manual) -> list[Step]:
    asm, cat = m.asm, m.cat
    specs = {c.id: c for c in m.ctx.spec.custom}
    out = []
    shown = [q.id for q in asm.parts if not q.custom]  # the piece so far: generated parts, then own parts in order
    for info in asm.analysis.get("custom_parts", []):
        p = asm.part(info["part"])
        shown.append(p.id)
        cp = specs.get(info["id"])
        joints = [j for j in asm.joints if j.parts and j.parts[0] == p.id]
        glides = [j for j in joints if j.kind == "floor"]
        fixings = [j for j in joints if j.kind == "custom"]
        kind = "board" if cat.stock_parts[p.stock].category == "Board" else "timber"
        size = f"{mm(p.length_mm)} x {mm(p.width_mm)} x {mm(p.thickness_mm)}"
        items = [f"{p.label} {p.name}: {size}, {p.material.species_name.lower()} {kind}."]
        first = asm.part(f"x-{info['copy_of']}") if info.get("copy_of") else None
        if first is not None:
            rep = specs[info["copy_of"]].repeat if info["copy_of"] in specs else None
            how = (f"turned {p.yaw_deg - first.yaw_deg:.0f} degrees further round the ring" if rep and rep.kind == "ring"
                   else "moved along the row")
            items.append(f"It is a copy of {first.label}, {how}: set it like {first.label}, as the 3D view shows.")
        elif p.yaw_deg:
            items.append(f"It stands turned {p.yaw_deg:.0f} degrees from the {m.noun}'s length, its middle "
                         f"{mm(abs(p.center[0]))} {'right' if p.center[0] >= 0 else 'left'} and "
                         f"{mm(abs(p.center[1]))} {'behind' if p.center[1] >= 0 else 'in front of'} the centre: draw "
                         "its outline in place with a sliding bevel set to that angle.")
        else:
            items += _where(asm, p, cp)
        tools = ["Tape measure", "Pencil", "Square"]
        for j in fixings:
            other = asm.part(j.parts[1])
            hw = j.hardware
            n = next((h.qty for h in hw if not h.consumable), 1)
            to = f"the {other.name.lower()} ({other.label})"
            if j.connection == "CN-02":
                d = j.params.get("depth_mm", {})
                dowels = "a glued dowel" if n == 1 else f"{n} glued dowels"
                items.append(f"Join it to {to} with {dowels}: mark them with the dowel jig, drill "
                             f"{mm(d.get(p.id, 18))} deep into {p.label} and {mm(d.get(other.id, 18))} into {other.label}, "
                             "glue, tap the dowels in and clamp until the glue has set.")
                tools += ["Dowel jig", "Drill/driver", "Wood drill 8 mm", "Clamps"]
            elif j.connection in ("CN-09", "CN-11"):
                screws = next((h.qty for h in hw if h.component.startswith("wood-screw")), 0)
                what = "slotted angle" if j.connection == "CN-11" else "steel angle"
                extra = (" Leave the screws in the slots a turn loose so the board can move with the seasons."
                         if j.connection == "CN-11" else "")
                side = {(0, 0, -1): "underneath", (0, 1, 0): "at the back", (0, -1, 0): "at the front",
                        (1, 0, 0): "on the right", (-1, 0, 0): "on the left"}.get(
                    tuple(round(v) for v in j.params.get("flange_a", (0, 0, -1))), "")
                angles = f"a {what} in the inside corner" if n == 1 else f"{n} {what}s in the inside corner"
                items.append(f"Fix it to {to} with {angles} {side}, {screws} screws in all; pre-drill every "
                             f"screw.{extra}".replace("  ", " ").replace(" ,", ","))
                tools += ["Drill/driver", "Wood drill 3 mm"]
            elif j.connection == "CN-20":
                cn = cat.connections["CN-20"].params
                items.append(f"Drill {n} holes {cn.get('hole_d_mm', 5)} mm across and {cn.get('hole_depth_mm', 12)} mm "
                             f"deep into {to} (tape on the drill marks the depth), push in the shelf pins and lay "
                             f"{p.label} on them.")
                tools += ["Drill/driver", f"Wood drill {cn.get('hole_d_mm', 5)} mm"]
        if glides:
            items.append(f"Tap {'a felt glide' if len(glides) == 1 else f'{len(glides)} felt glides'} under it where "
                         "it stands on the floor.")
            tools.append("Hammer")
        out.append(Step(
            id=f"own-{info['id']}", title=f"Fit the {p.name[:1].lower() + p.name[1:]}",
            summary=(f"A part designed for this {m.noun}. It goes in once the rest is built, with fixings you can "
                     "make with it in place."),
            items=items, tools=list(dict.fromkeys(tools)), rules=["SF-12"] if any(
                h.length_mm for j in fixings for h in j.hardware) else [],
            hardware=_hardware(fixings + glides), show=list(shown), focus=[p.id], joints=[j.id for j in joints],
            explode=0.0,
        ))
    return out


def _where(asm: Assembly, p, cp) -> list[str]:
    """Where an own part goes, in the words of its anchors: flush with a face, or so far from it."""
    if cp is None:
        return []
    names = {q.id: f"the {q.name.lower()} ({q.label})" for q in asm.parts}
    lines = []
    for axis in ("x", "y", "z"):
        span = getattr(cp, axis)
        bits = []
        for side in ("min", "max", "mid"):
            a = getattr(span, side)
            if a is None or a.ref in (None, "*") or a.ref not in names:
                continue
            own = {"min": FACE_WORDS[(axis, "min")], "max": FACE_WORDS[(axis, "max")], "mid": "middle"}[side]
            face = "middle" if a.face == "center" else FACE_WORDS[(axis, a.face)]
            if abs(a.offset) < 0.5:
                verb = "lines up with" if side == "mid" else "goes flush with"
                bits.append(f"its {own} {verb} the {face} of {names[a.ref]}")
            else:
                bits.append(f"its {own} goes {mm(abs(a.offset))} {TOWARDS[axis][1 if a.offset > 0 else 0]} the {face} "
                            f"of {names[a.ref]}")
        if bits:
            text = " and ".join(bits)
            lines.append(text[:1].upper() + text[1:] + ".")
    z0 = p.center[2] - p.size[2] / 2
    if z0 > 1 and p.size[2] < max(p.size[0], p.size[1]):
        lines.append(f"Its underside is {mm(z0)} above the floor.")
    return lines


def _with_prefs(steps: list[Step], asm: Assembly, ctx: Context) -> list[Step]:
    """Build preferences: rename tools (no power tools), and open with their tips and what stays as it is."""
    prefs = [ctx.cat.preferences[p] for p in ctx.spec.prefs if p in ctx.cat.preferences]
    if not prefs:
        return steps
    renames: dict[str, str | list[str]] = {}
    for p in prefs:
        renames.update(p.tools)
    for s in steps:
        tools: list[str] = []
        for t in s.tools:
            r = renames.get(t, t)
            tools += r if isinstance(r, list) else [r]
        s.tools = list(dict.fromkeys(tools))
    kept = used(ctx.choices, {j.kind for j in asm.joints}).kept if ctx.choices else []
    items = [t for p in prefs for t in p.tips]
    items += [f"{k.label} ({k.name.lower()}): {k.note}" for k in kept]
    steps.insert(
        0,
        Step(
            id="before",
            title="Before you start",
            summary="Built for your settings: " + ", ".join(p.short.lower() for p in prefs) + ".",
            items=items or ["Every joint follows your settings."],
            show=[p.id for p in asm.parts],
            explode=1.0,
        ),
    )
    return steps


def to_markdown(asm: Assembly, steps: list[Step], title: str, results: list[CheckResult] | None = None) -> str:
    out = [f"# {title}", ""]
    for n, s in enumerate(steps, 1):
        out += [f"## {n}. {s.title}", "", s.summary, ""]
        out += [f"- {i}" for i in s.items]
        if s.hardware:
            out += ["", "Hardware: " + ", ".join(s.hardware)]
        if s.tools:
            out += ["", "Tools: " + ", ".join(s.tools)]
        if s.drill:
            out += ["", "Drill plan:"] + [f"- {d.text()}" for d in s.drill]
        out.append("")
    if results:
        out += ["## Checked against project rules", ""]
        out += [f"- {r.status.upper()} {r.rule} {r.title}: {r.summary}" for r in results]
        out.append("")
    return "\n".join(out)
