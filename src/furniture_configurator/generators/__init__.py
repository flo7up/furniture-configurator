"""Parametric generators, one per structure pattern (ST-xx)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

from ..assembly import Assembly
from ..catalog import Catalog
from ..materials import species_order
from ..models import DesignOption, DesignTemplate, HardwareReq, JointSpec, Shop, Tier
from ..preferences import Choices
from ..spec import DesignSpec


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

    def joint(self, name: str) -> JointSpec:
        """The joint as built: the template's, or the alternative a build preference chose."""
        if self.choices is not None:
            return self.choices.joints[name]
        return self.template.joints[name]

    def connection(self, name: str):
        return self.cat.connections[self.joint(name).connection]

    @property
    def height_mm(self) -> int:
        """Height of the top surface: table height, seat height, or the chosen overall height."""
        t = self.template
        if t.height_from == "seat":
            return self.seat_height_mm
        if t.height_from == "free":
            assert self.spec.height_mm is not None
            return self.spec.height_mm
        return self.table_height_mm

    def connection_params(self, joint: str) -> dict:
        return self.connection(joint).params

    def species(self, role: str) -> list[str]:
        r = self.template.roles[role]
        if r.species and role not in self.spec.species:
            return list(r.species)
        return species_order(role, self.tier, self.spec.species, r.tier_role)

    def hardware(self, joint: str) -> list[HardwareReq]:
        """The connection's hardware for one joint, with the template's quantity overrides applied."""
        js = self.joint(joint)
        hw = self.cat.connections[js.connection].hardware
        if not js.qty:
            return hw
        return [h.model_copy(update={"qty": js.qty.get(h.component, h.qty)}) for h in hw]


def _registry() -> dict[str, Callable[[Context], Assembly]]:
    from . import st01_frame, st02_direct_legs, st03_slab, st04_chest, st04_shelf

    def st04(ctx: Context) -> Assembly:
        # ST-04 boxes: a storage bench is a closed box under a lid, everything else an upright carcass
        return st04_chest.generate(ctx) if ctx.option.product == "bench" else st04_shelf.generate(ctx)

    return {
        "ST-01": st01_frame.generate,
        "ST-02": st02_direct_legs.generate,
        "ST-03": st03_slab.generate,
        "ST-04": st04,
    }


def generate(ctx: Context) -> Assembly:
    gen = _registry().get(ctx.template.generator)
    if gen is None:
        raise DesignError(f"No generator for {ctx.template.generator} yet")
    asm = gen(ctx)
    for p in asm.parts:
        p.kind = ctx.template.roles[p.role].kind or ""
    return asm


CORNERS = (  # (label, sign x, sign y, description); front is -y
    ("1", -1, -1, "front left"),
    ("2", 1, -1, "front right"),
    ("3", 1, 1, "back right"),
    ("4", -1, 1, "back left"),
)


def size_note(ctx: Context) -> str:
    mark = ctx.spec.size_mark
    over = ctx.template.height_overrides.get(mark) if mark is not None else None
    return f"Size mark {mark}" + (f" ({over.label})" if over and over.label else "")


def height_measurements(ctx: Context, knee_room: float | None, knee_label: str) -> list:
    """Height lines shared by the generators: table/desk height with seat and knee room, or seat height."""
    from ..assembly import Measurement

    t = ctx.template
    noun = ctx.cat.products[ctx.option.product].noun if ctx.option.product in ctx.cat.products else "table"
    if t.height_from == "seat":
        return [
            Measurement("seat_height", "Seat height", ctx.seat_height_mm, size_note(ctx)),
            Measurement("table_height", "Matching table height", ctx.table_height_mm, "FR-04: same size mark"),
        ]
    if t.height_from == "free":
        return [Measurement("height", "Height", ctx.height_mm)]
    out = [
        Measurement("table_height", f"{noun.capitalize()} height", ctx.table_height_mm, size_note(ctx)),
        Measurement("seat_height", "Matching seat height", ctx.seat_height_mm, "FR-04: same size mark"),
    ]
    if knee_room is not None:
        out.append(Measurement("knee_room", knee_label, knee_room, "FR-01"))
    return out
