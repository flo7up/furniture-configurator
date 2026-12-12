"""Typed models for the pattern catalog.

ID scheme: ST structures, CN connections, CP stock parts, SF safety rules,
FR functional rules, RP repos, PT play-table options.
"""
from __future__ import annotations

from typing import Literal, Optional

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


class Connection(_Base):
    id: str = Field(pattern=r"^CN-\d{2}$")
    connection: str
    shop_term: str
    hardware_spec: str
    tool_tier: ToolTier
    knock_down: str
    kid_notes: str = ""
    source: str = ""


class StockPart(_Base):
    id: str = Field(pattern=r"^CP-\d{2}$")
    category: str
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
    seat_height_mm: Optional[int] = None
    table_height_mm: Optional[int] = None
    source: str


class FunctionalRule(_Base):
    id: str = Field(pattern=r"^FR-\d{2}$")
    rule: str
    description: str


class PlayTableOption(_Base):
    id: str = Field(pattern=r"^PT-[A-Z]$")
    concept: str
    structures: list[str]
    connections: list[str]
    stock_parts: list[str]
    size_mark: int
    tool_tier: ToolTier
