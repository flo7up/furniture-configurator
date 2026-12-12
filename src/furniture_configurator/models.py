"""Typed models for the pattern catalog.

ID scheme: ST structures, CN connections, CP stock parts, SF safety rules,
FR functional rules, RP repos, PT play-table options.
"""
from __future__ import annotations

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

    @property
    def display(self) -> str:
        return self.label or self.component.replace("-", " ")


class Connection(_Base):
    id: str = Field(pattern=r"^CN-\d{2}$")
    connection: str
    shop_term: str
    hardware_spec: str
    tool_tier: ToolTier
    knock_down: str
    kid_notes: str = ""
    source: str = ""
    drilling: str = ""
    hardware: list[HardwareReq] = []
    params: dict = {}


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


class JointSpec(_Base):
    connection: str
    per: Literal["leg"] | None = None


class DesignTemplate(_Base):
    """Parameters a generator needs for one play-table option."""

    name: str
    tagline: str = ""
    generator: str
    size_marks: list[int]
    defaults: dict
    limits: dict[str, tuple[int, int]]
    leg_inset_mm: int
    apron_setback_mm: int = 0
    edge_radius_mm: float = 0
    roles: dict[str, RoleSpec]
    joints: dict[str, JointSpec]


class PlayTableOption(_Base):
    id: str = Field(pattern=r"^PT-[A-Z]$")
    concept: str
    structures: list[str]
    connections: list[str]
    stock_parts: list[str]
    size_mark: int
    tool_tier: ToolTier
    pros: str = ""
    cons: str = ""
    design: DesignTemplate | None = None


class Species(_Base):
    id: str
    name: str
    hardwood: bool
    note: str = ""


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


class Materials(_Base):
    species: list[Species]
    tiers: list[Tier]
    finish: FinishSpec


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
    cut_service: CutService
    items: list[Sku]
