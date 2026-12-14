"""Parametric generators, one per structure pattern (ST-xx)."""
from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, field

from ..assembly import Assembly, Outline, edge_distance
from ..catalog import Catalog
from ..materials import solid_boards, species_order
from ..models import DesignOption, DesignTemplate, HardwareReq, JointSpec, RoleSpec, Shop, Tier
from ..preferences import Choices
from ..spec import DesignSpec, free_height, thickness_base


class DesignError(ValueError):
    """The inputs cannot be built from the catalog's parts; the message says why."""


@dataclass
class Context:
    cat: Catalog
    shop: Shop
    spec: DesignSpec
    option: DesignOption
    template: DesignTemplate
    tier: Tier
    table_height_mm: int  # 0 when the product has no size mark
    seat_height_mm: int
    auto: dict = field(default_factory=dict)  # values the pipeline settles after a first check run
    choices: Choices | None = None  # joints after the build preferences (None: the template's own)
    top_drop_mm: int = 0  # a table with a lidded play tray is built this much lower (generators/tray.py)
    # why a role's chosen board thickness could not be used (a fitting that needs a thicker board), for FR-13
    thickness_why: dict[str, str] = field(default_factory=dict)

    def joint(self, name: str) -> JointSpec:
        """The joint as built: the template's, or the alternative a build preference chose."""
        if self.choices is not None:
            return self.choices.joints[name]
        return self.template.joints[name]

    def connection(self, name: str):
        return self.cat.connections[self.joint(name).connection]

    @property
    def height_mm(self) -> int:
        """Height of the top surface: table height (less the drop under a lidded play tray), seat height, or the
        chosen overall height."""
        t = self.template
        if t.height_from == "seat":
            return self.seat_height_mm
        if t.height_from == "free":
            assert self.spec.height_mm is not None
            return self.spec.height_mm
        return self.table_height_mm - self.top_drop_mm

    def connection_params(self, joint: str) -> dict:
        return self.connection(joint).params

    def species(self, role: str) -> list[str]:
        r = self.template.roles[role]
        if r.species and role not in self.spec.species:
            return list(r.species)
        return species_order(role, self.tier, self.spec.species, r.tier_role)

    def board(self, role: str, base: str | None = None) -> RoleSpec:
        """The stock a board role is cut from (`base`: the role whose board it shares, e.g. hanging drawer fronts
        cut from the drawer-box board). With a thickness the person chose for the role, every solid board in the
        role's choice range counts and the one nearest that thickness wins."""
        r = self.template.roles[base or role]
        want = self.spec.thickness.get(role)
        if want is None:
            return r
        b = self.template.roles[thickness_base(self.template, role)]
        if b.thickness_choice_mm is None:
            return r
        stock = list(dict.fromkeys([*r.stock, *solid_boards(self.cat)]))
        return r.model_copy(update={"stock": stock, "thickness_mm": b.thickness_choice_mm,
                                    "preferred_thickness_mm": want})

    def hardware(self, joint: str) -> list[HardwareReq]:
        """The connection's hardware for one joint, with the template's quantity overrides applied."""
        js = self.joint(joint)
        hw = self.cat.connections[js.connection].hardware
        if not js.qty:
            return hw
        return [h.model_copy(update={"qty": js.qty.get(h.component, h.qty)}) for h in hw]


def _registry() -> dict[str, Callable[[Context], Assembly]]:
    from . import st01_frame, st02_direct_legs, st03_bed, st03_slab, st04_chest, st04_shelf, st17_wall

    def st03(ctx: Context) -> Assembly:
        # ST-03 slab ends: a desk or bench on two end panels, or a bed between a head and a foot panel
        family = ctx.cat.products[ctx.option.product].family if ctx.option.product in ctx.cat.products else ""
        return st03_bed.generate(ctx) if family == "bed" else st03_slab.generate(ctx)

    def st04(ctx: Context) -> Assembly:
        # ST-04 boxes: a storage bench is a closed box under a lid, everything else an upright carcass
        return st04_chest.generate(ctx) if ctx.option.product == "bench" else st04_shelf.generate(ctx)

    return {
        "ST-01": st01_frame.generate,
        "ST-02": st02_direct_legs.generate,
        "ST-03": st03,
        "ST-04": st04,
        "ST-17": st17_wall.generate,
    }


def generate(ctx: Context) -> Assembly:
    from . import custom, tray

    gen = _registry().get(ctx.template.generator)
    if gen is None:
        raise DesignError(f"No generator for {ctx.template.generator} yet")
    asm = gen(ctx)
    tray.apply(ctx, asm)
    for p in asm.parts:
        p.kind = ctx.template.roles[p.role].kind or ""
    outline = top_outline(ctx)
    if outline is not None:
        top = next((p for p in asm.parts if p.id == "top"), None)
        if top is not None:
            top.outline = outline
    custom.apply(ctx, asm)
    return asm


def top_outline(ctx: Context) -> Outline | None:
    """The top's plan shape when it is not a plain rectangle."""
    shape = ctx.spec.top_shape or "rectangle"
    if shape == "rectangle":
        return None
    return Outline(shape=shape, corner_radius_mm=float(ctx.spec.corner_radius_mm or 0))


def leg_corner(ctx: Context, length: float, width: float, inset: float) -> tuple[float, float]:
    """Outer corner (x, y > 0) of the corner legs or posts under the top.

    On a rectangle it sits `inset` in from both edges. Under a rounded top that corner would stick out past
    the curve, so it moves in along the diagonal until it is `inset` inside the edge again. Under a round or
    oval top the legs stand on the largest rectangle inside the outline drawn `inset` in from the edge (its
    corners at 45 degrees on that ellipse), so the overhang grows in step along the length and the depth.
    """
    a, b = length / 2 - inset, width / 2 - inset
    shape = ctx.spec.top_shape or "rectangle"
    if a <= 0 or b <= 0:
        raise DesignError("The legs are set in further than half the top")
    if shape in ("round", "oval"):
        return a / math.sqrt(2), b / math.sqrt(2)
    u = 0.0
    if shape == "rounded":
        r = max(min(float(ctx.spec.corner_radius_mm or 0), length / 2, width / 2) - inset, 0.0)
        u = r * (1 - 1 / math.sqrt(2))
    return a - u, b - u


def half_width_at(ctx: Context, length: float, width: float, x: float) -> float:
    """Half the top's depth at `x` from its centre along the length."""
    shape = ctx.spec.top_shape or "rectangle"
    a, b, x = length / 2, width / 2, min(abs(x), length / 2)
    if shape in ("round", "oval"):
        return b * math.sqrt(max(0.0, 1 - (x / a) ** 2))
    if shape == "rounded":
        r = max(0.0, min(float(ctx.spec.corner_radius_mm or 0), a, b))
        if x > a - r:
            return b - r + math.sqrt(max(0.0, r * r - (x - (a - r)) ** 2))
    return b


def fits_top(ctx: Context, length: float, width: float, points: list[tuple[float, float]], margin: float = 0.0) -> bool:
    """Whether every point lies at least `margin` inside the top's outline."""
    o = top_outline(ctx)
    return all(edge_distance(o, x, y, length, width) >= margin - 1e-6 for x, y in points)


CORNERS = (  # (label, sign x, sign y, description); front is -y
    ("1", -1, -1, "front left"),
    ("2", 1, -1, "front right"),
    ("3", 1, 1, "back right"),
    ("4", -1, 1, "back left"),
)


def size_note(ctx: Context) -> str:
    mark = ctx.spec.size_mark
    over = ctx.template.height_overrides.get(mark) if mark is not None else None
    if over and over.label:
        return over.label
    sm = ctx.cat.size_marks.get(mark) if mark is not None else None
    return f"for {sm.age_indication[:1].lower()}{sm.age_indication[1:]}" if sm else ""


def height_measurements(ctx: Context, knee_room: float | None, knee_label: str) -> list:
    """Height lines shared by the generators: table/desk height with seat and knee room, or seat height."""
    from ..assembly import Measurement

    t = ctx.template
    noun = ctx.cat.products[ctx.option.product].noun if ctx.option.product in ctx.cat.products else "table"
    own = ctx.spec.height_mm is not None and free_height(t)  # a height of its own instead of the age group's

    def note(k: int) -> str:
        if not own or ctx.spec.size_mark is None:
            return size_note(ctx)
        return f"own height; {ctx.cat.heights(ctx.spec.size_mark, t)[k]} mm {size_note(ctx)}".rstrip()

    if t.height_from == "seat":
        return [
            Measurement("seat_height", "Seat height", ctx.seat_height_mm, note(0)),
            Measurement("table_height", "Matching table height", ctx.table_height_mm, "for the same age group"),
        ]
    if t.height_from == "free":
        return [Measurement("height", "Height", ctx.height_mm)]
    if "height_mm" in t.controls:  # a table at a height the person chose
        out = [Measurement("table_height", f"{noun.capitalize()} height", ctx.table_height_mm)]
        if ctx.seat_height_mm:
            out.append(Measurement("seat_height", "Matching seat height", ctx.seat_height_mm))
    else:
        out = [
            Measurement("table_height", f"{noun.capitalize()} height", ctx.table_height_mm, note(1)),
            Measurement("seat_height", "Matching seat height", ctx.seat_height_mm, "for the same age group"),
        ]
    if knee_room is not None:
        out.append(Measurement("knee_room", knee_label, knee_room))
    return out
