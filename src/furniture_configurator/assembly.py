"""Part, Joint, Assembly: the single object every check and output reads.

Coordinates are millimetres, z up, origin on the floor under the centre of the top.
x runs along the top's length, y along its depth.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from .materials import Material
from .models import HardwareReq

Axis = Literal["x", "y", "z"]
Vec = tuple[float, float, float]


@dataclass
class Part:
    id: str
    label: str  # short mark written on the part, e.g. "L1"
    role: str  # template role: top | legs | aprons | ends | rail | sides | shelves | rails
    name: str
    material: Material
    length_mm: float  # cut size along the grain
    width_mm: float
    thickness_mm: float
    center: Vec
    size: Vec  # extents along x, y, z
    grain: Axis
    explode: Vec = (0.0, 0.0, 0.0)  # offset in the exploded view
    kind: str = ""  # surface | leg | rail | panel | shelf, from the template role

    @property
    def stock(self) -> str:
        return self.material.stock

    @property
    def surface_m2(self) -> float:
        a, b, c = self.length_mm, self.width_mm, self.thickness_mm
        return 2 * (a * b + a * c + b * c) / 1e6

    @property
    def volume_m3(self) -> float:
        return self.length_mm * self.width_mm * self.thickness_mm / 1e9


@dataclass
class Joint:
    id: str
    kind: str  # template joint name, e.g. leg_frame, top_fixing, floor
    connection: str  # CN-xx
    parts: list[str]
    position: Vec
    hardware: list[HardwareReq]
    direction: Vec = (0.0, 0.0, 1.0)  # orientation hint for drawings and the 3D viewer
    explode: Vec = (0.0, 0.0, 0.0)
    params: dict = field(default_factory=dict)


@dataclass
class Mover:
    """Parts that move together when the piece is used: a drawer slides, a door or flap swings.

    slide: the parts move `travel_mm` along `axis` (a unit vector) when fully open.
    hinge: the parts turn `angle_deg` about the line through `origin` along `axis` (right-hand rule).
    """

    id: str
    kind: Literal["slide", "hinge"]
    label: str
    parts: list[str]
    joints: list[str] = field(default_factory=list)  # hardware that moves with the parts (knobs, stops)
    axis: Vec = (0.0, -1.0, 0.0)
    travel_mm: float = 0.0
    origin: Vec = (0.0, 0.0, 0.0)
    angle_deg: float = 0.0
    params: dict = field(default_factory=dict)


@dataclass
class Measurement:
    id: str
    label: str
    value_mm: float
    note: str = ""


@dataclass
class Assembly:
    option: str
    structure: str
    parts: list[Part]
    joints: list[Joint]
    length_mm: float
    width_mm: float
    height_mm: float
    seat_height_mm: float
    materials: dict[str, Material]
    measurements: list[Measurement] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    analysis: dict = field(default_factory=dict)  # structure-specific geometry the checks read
    movers: list[Mover] = field(default_factory=list)

    def measurement(self, mid: str) -> float | None:
        return next((m.value_mm for m in self.measurements if m.id == mid), None)

    def part(self, part_id: str) -> Part:
        return next(p for p in self.parts if p.id == part_id)

    def parts_by_role(self, role: str) -> list[Part]:
        return [p for p in self.parts if p.role == role]

    def joints_by_kind(self, kind: str) -> list[Joint]:
        return [j for j in self.joints if j.kind == kind]
