"""Typed models for the pattern catalog.

ID scheme: ST structures, CN connections, CP stock parts, SF safety rules,
FR functional rules, RP repos. Design options: PT play tables, DK desks, TB tables, BN benches,
SL stools, SH shelves, CB cabinets, BD beds.
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

ToolTier = Literal["T0", "T1", "T2", "T3"]
KidFit = Literal["High", "Medium", "Low"]


class _Base(BaseModel):
    model_config = ConfigDict(extra="allow")


class Structure(_Base):
    id: str = Field(pattern=r"^ST-\d{2}$")
    pattern: str
    how_it_works: str
    load_path_stability: str
    typical_furniture: str
    stock_parts: list[str] = []
    connections: list[str] = []
    tool_tier: ToolTier
    kid_fit: KidFit
    strengths: str = ""
    weaknesses: str = ""


class HardwareReq(_Base):
    """One hardware component a connection needs, per joint."""

    component: str
    label: str = ""
    stock: str
    qty: int = Field(ge=1)
    length_mm: float | None = None  # screws: overall length
    # screws: other lengths the shop sells of the same screw (component ids end in x<length>), for a screw that
    # passes through a board a person may choose thicker (the shortest that still bites is used)
    lengths_mm: list[float] = []
    through_mm: float | None = None  # screws: thickness of the fitting the screw passes first
    into: Literal["surface", "rail"] | None = None  # which part the screw bites into (SF-12)
    consumable: bool = False  # glue and the like: qty counts joints served, not pieces

    @property
    def display(self) -> str:
        return self.label or self.component.replace("-", " ")

    def at_length(self, length: float) -> HardwareReq:
        """The same screw in another length the shop sells (component wood-screw-4x45 -> wood-screw-4x60)."""
        if self.length_mm is None or length == self.length_mm:
            return self
        old = f"{self.length_mm:g}"
        component = re.sub(rf"x{old}$", f"x{length:g}", self.component)
        label = re.sub(rf"(\d) x {old} mm", rf"\g<1> x {length:g} mm", self.label)
        return self.model_copy(update={"component": component, "label": label, "length_mm": length})

    def fitted(self, through_mm: float, min_bite_mm: float) -> HardwareReq:
        """The screw through `through_mm` of wood that still bites `min_bite_mm` into the part behind: the listed
        length where it does, else the shortest longer one the shop sells (the longest when none does)."""
        assert self.length_mm is not None
        for length in [self.length_mm, *sorted(x for x in self.lengths_mm if x > self.length_mm)]:
            if length - through_mm >= min_bite_mm:
                return self.at_length(length)
        return self.at_length(max([self.length_mm, *self.lengths_mm]))


class Connection(_Base):
    id: str = Field(pattern=r"^CN-\d{2}$")
    connection: str
    short: str = ""  # name on a choice chip, where a joint offers this connection among others
    blurb: str = ""  # one line on what it is and why someone would pick it
    pros: str = ""  # what speaks for it against the joint's other choices, one short line
    cons: str = ""  # and what speaks against it
    shop_term: str
    hardware_spec: str
    tool_tier: ToolTier
    knock_down: str
    kid_notes: str = ""
    source: str = ""
    drilling: str = ""
    hardware: list[HardwareReq] = []
    params: dict = {}
    metal: bool = False  # needs bought metal fittings (screws and glue alone do not count)
    power_tools: bool = False  # cannot be done well without a power tool


class StockPart(_Base):
    id: str = Field(pattern=r"^CP-\d{2}$")
    category: str
    solid_wood: bool | None = None
    item: str
    standard_sizes: str
    used_in: list[str] = []
    source: str = ""


class SafetyRule(_Base):
    id: str = Field(pattern=r"^SF-\d{2}$")
    rule: str
    threshold: str
    applies_to: str
    type: str
    source: str


class SizeMark(_Base):
    size_mark: int = Field(ge=0, le=7)
    colour: str
    age_indication: str
    seat_height_mm: int | None = None
    table_height_mm: int | None = None
    source: str
    knee_rise_mm: int | None = None  # 95th-percentile knee height minus popliteal height (FR-01)
    body_mass_kg: float | None = None  # 95th-percentile body mass at the top of the band (FR-02, SF-10)
    stature_mm: tuple[int, int] | None = None  # body height band (size figures in the 3D view)


class FunctionalRule(_Base):
    id: str = Field(pattern=r"^FR-\d{2}$")
    rule: str
    description: str


class RoleSpec(_Base):
    """Which stock a part role may come from, and the allowed cross-section."""

    stock: list[str]
    thickness_mm: tuple[int, int] | None = None
    section_mm: tuple[int, int] | None = None
    preferred_section_mm: int | None = None
    height_mm: tuple[int, int] | None = None
    rule: str | None = None
    kind: Literal["surface", "leg", "rail", "panel", "shelf", "front", "drawer"] | None = None
    tier_role: str | None = None  # material tiers list species for top/legs/aprons; other roles borrow one
    species: list[str] | None = None  # fixed species, whatever the tier (e.g. beech plywood drawer bottoms)
    # Boards a person may choose the thickness of (spec.thickness): any solid board the shop sells in this range.
    # Unset: the thickness follows `thickness_mm` and the shop's boards alone.
    thickness_choice_mm: tuple[int, int] | None = None
    # Set by the design for a chosen thickness: the board nearest to it in `thickness_mm` wins (not the cheapest).
    preferred_thickness_mm: int | None = None


class JointSpec(_Base):
    connection: str
    per: Literal["leg"] | None = None
    qty: dict[str, int] = {}  # per-component quantity overrides for this joint
    keep_note: str = ""  # why this joint stays when a build preference would avoid it


class HeightOverride(_Base):
    """Replaces a size mark's heights for one product, e.g. an adult desk under size mark 7."""

    label: str = ""
    table_height_mm: int
    seat_height_mm: int
    source: str


class Surface(_Base):
    label: str = "Top"
    mark: str = "T"


class DesignTemplate(_Base):
    """Parameters a generator needs for one design option."""

    name: str
    tagline: str = ""
    generator: str
    height_from: Literal["table", "seat", "free"] = "table"
    height_overrides: dict[int, HeightOverride] = {}
    surface: Surface = Surface()
    size_marks: list[int]
    controls: list[str] = []
    presets: list[dict] = []
    labels: dict[str, str] = {}
    defaults: dict
    limits: dict[str, tuple[int, int]]
    leg_inset_mm: int
    apron_setback_mm: int = 0
    edge_radius_mm: float = 0
    shapes: list[Literal["rectangle", "rounded", "round", "oval"]] = []  # plan shapes the top may take
    params: dict = {}
    roles: dict[str, RoleSpec]
    joints: dict[str, JointSpec]
    alternatives: dict[str, list[JointSpec]] = {}  # other connections a joint may use (build preferences)


Avoid = Literal["metal", "other_shop", "power_tools", "above_t0"]

# What a shelf compartment can have in front of it; an option lists the ones it offers in params.fronts.kinds.
FrontKind = Literal["open", "doors", "drawer", "flap_down", "flap_up"]
FRONT_KINDS: tuple[str, ...] = ("open", "doors", "drawer", "flap_down", "flap_up")


class Preference(_Base):
    """A build preference the user can switch on (preferences.yaml)."""

    id: str
    label: str
    short: str
    help: str = ""
    avoid: Avoid
    avoids: str  # plain words for what it avoids, e.g. "metal fittings"
    tools: dict[str, str | list[str]] = {}  # tool renames in the build manual (a list: several tools)
    tips: list[str] = []


# What a product is used as: decides which checks apply and how the designer and the 3D view present it. A wall
# piece hangs on the wall with nothing on the floor.
Family = Literal["table", "seat", "carcass", "bed", "wall"]


class Product(_Base):
    id: str
    name: str
    noun: str
    blurb: str = ""
    family: Family = "table"
    # the styles are different pieces (sideboard, wardrobe): choosing one starts from its own sizes
    pieces: bool = False
    options_file: str


class DesignOption(_Base):
    id: str = Field(pattern=r"^(PT|DK|TB|BN|SL|SH|CB|BD|WS)-[A-Z]$")
    product: str = ""
    concept: str
    structures: list[str]
    connections: list[str]
    stock_parts: list[str]
    size_mark: int
    tool_tier: ToolTier
    pros: str = ""
    cons: str = ""
    design: DesignTemplate | None = None


PlayTableOption = DesignOption  # older name


class Species(_Base):
    id: str
    name: str
    hardwood: bool
    note: str = ""
    strength_class: str = ""
    e_mpa: float | None = None  # mean modulus of elasticity along the grain
    density_kg_m3: float | None = None
    fm_k_mpa: float | None = None  # characteristic bending strength


class Tier(_Base):
    id: str
    label: str
    pitch: str
    species: dict[str, list[str]]


class FinishSpec(_Base):
    stock: str
    component: str
    coats: int = 1
    rule: str = ""


class FinishChoice(FinishSpec):
    """A finish the person can choose: what to buy, how it looks, what speaks for and against it."""

    id: str
    label: str
    blurb: str = ""
    pros: str = ""
    cons: str = ""
    colour: str | None = None  # paint: the colour that covers the wood in the 3D view
    primer: bool = False
    mixed: bool = False  # mixed to order: the listed can stands in for the price


class Materials(_Base):
    species: list[Species]
    tiers: list[Tier]
    finish: FinishSpec
    finishes: list[FinishChoice] = []

    def chosen_finish(self, finish_id: str | None) -> FinishSpec:
        """The finish a design uses: the chosen one, or the default."""
        return next((f for f in self.finishes if f.id == finish_id), self.finish)


class Sku(_Base):
    """One product at one shop. Boards and timber have size_mm = (length, width, thickness)."""

    sku: str
    stock: str
    name: str
    species: str | None = None
    size_mm: tuple[int, int, int] | None = None
    component: str | None = None
    pack: int = 1
    price: float | None = None
    url: str = ""
    note: str = ""
    volume_l: float | None = None
    coverage_m2_per_l: float | None = None
    declared: list[str] = []  # declarations printed on the product, e.g. EN 71-3 (SF-13)


class CutService(_Base):
    kerf_mm: float
    min_piece_mm: tuple[int, int] | None = None
    price_per_cut: float | None = None
    note: str = ""


class Shop(_Base):
    id: str
    shop: str
    currency: str
    retrieved: str
    hardware_only: bool = False  # only used to fill in hardware the main shop does not stock
    cut_service: CutService | None = None
    items: list[Sku]
