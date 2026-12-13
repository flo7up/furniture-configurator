"""Part, Joint, Assembly: the single object every check and output reads.

Coordinates are millimetres, z up, origin on the floor under the centre of the top.
x runs along the top's length, y along its depth.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from .materials import Material
from .models import HardwareReq

Axis = Literal["x", "y", "z"]
Vec = tuple[float, float, float]
AXES = ("x", "y", "z")


@dataclass
class Cutout:
    """An opening sawn through a board: a round hole, or a rectangle with rounded corners.

    u and v place its centre from the board's centre: u along the board's length (the grain), v across its
    width, both towards the positive world axis they lie along.
    """

    id: str
    shape: Literal["round", "rect"]
    u: float
    v: float
    length_mm: float  # along the board's length; the diameter of a round hole
    width_mm: float  # across the board's width; equal to length_mm for a round hole
    corner_radius_mm: float = 0.0
    label: str = ""  # what it is for, e.g. "Cable outlet"

    @property
    def radius(self) -> float:
        return min(self.corner_radius_mm, self.length_mm / 2, self.width_mm / 2)

    @property
    def area_mm2(self) -> float:
        if self.shape == "round":
            return math.pi / 4 * self.length_mm * self.width_mm
        return self.length_mm * self.width_mm - (4 - math.pi) * self.radius**2

    @property
    def perimeter_mm(self) -> float:
        if self.shape == "round":
            return math.pi * self.length_mm
        return 2 * (self.length_mm + self.width_mm) - (8 - 2 * math.pi) * self.radius


@dataclass
class Outline:
    """The face of a board seen from above (length x width) when it is not a plain rectangle.

    rectangle, rounded (corners of `corner_radius_mm`; half the width makes round ends), round (a circle
    with the length as diameter) or oval (an ellipse in the length x width box). Cutouts are openings
    sawn through it.
    """

    shape: Literal["rectangle", "rounded", "round", "oval"] = "rectangle"
    corner_radius_mm: float = 0.0
    cutouts: list[Cutout] = field(default_factory=list)

    def radius(self, length: float, width: float) -> float:
        return max(0.0, min(self.corner_radius_mm, length / 2, width / 2)) if self.shape == "rounded" else 0.0

    def area(self, length: float, width: float) -> float:
        if self.shape in ("round", "oval"):
            a = math.pi / 4 * length * width
        else:
            a = length * width - (4 - math.pi) * self.radius(length, width) ** 2
        return a - sum(c.area_mm2 for c in self.cutouts)

    def perimeter(self, length: float, width: float) -> float:
        """Edge length around the outside and every opening (mm)."""
        if self.shape in ("round", "oval"):
            a, b = length / 2, width / 2
            h = ((a - b) / (a + b)) ** 2 if a + b else 0.0
            p = math.pi * (a + b) * (1 + 3 * h / (10 + math.sqrt(4 - 3 * h)))  # Ramanujan
        else:
            p = 2 * (length + width) - (8 - 2 * math.pi) * self.radius(length, width)
        return p + sum(c.perimeter_mm for c in self.cutouts)

    def inside(self, u: float, v: float, length: float, width: float, margin: float = 0.0) -> bool:
        """Whether the point (u, v) from the centre lies at least `margin` mm inside the outer edge."""
        return edge_distance(self, u, v, length, width) >= margin - 1e-6


def edge_distance(o: Outline | None, u: float, v: float, length: float, width: float) -> float:
    """Distance from (u, v) to the outer edge, positive inside. Exact for rectangles, rounded corners and
    circles; for an ellipse the distance along the ray from the centre, a close stand-in."""
    a, b = length / 2, width / 2
    shape = o.shape if o else "rectangle"
    if shape in ("round", "oval"):
        k = math.hypot(u / a, v / b)  # 1 on the edge
        if k < 1e-9:
            return min(a, b)
        r = math.hypot(u, v)
        return r / k - r
    r = o.radius(length, width) if o else 0.0
    qx, qy = abs(u) - (a - r), abs(v) - (b - r)
    outside = math.hypot(max(qx, 0.0), max(qy, 0.0)) + min(max(qx, qy), 0.0) - r
    return -outside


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
    outline: Outline | None = None  # a board that is not a plain rectangle, or has openings
    custom: bool = False  # designed for this piece by the assistant, not by a generator
    # Turned about the vertical axis through its centre, degrees counter-clockwise seen from above. `size` stays
    # the extents before the turn; bounds() and footprint() give where it really is. A leg in a ring, an apron
    # between two such legs or an own part set at an angle.
    yaw_deg: float = 0.0
    end_cuts_deg: tuple[float, float] = (0.0, 0.0)  # plan angle of the saw cut at each end (0: square)

    @property
    def axes(self) -> tuple[Axis, Axis, Axis]:
        """The world axes its length (the grain), width and thickness lie along."""
        ext = dict(zip(AXES, self.size))
        others = [a for a in AXES if a != self.grain]
        thick = min(others, key=lambda a: (abs(ext[a] - self.thickness_mm), -others.index(a)))
        width = next(a for a in others if a != thick)
        return self.grain, width, thick  # type: ignore[return-value]

    @property
    def face_mm2(self) -> float:
        """Area of one broad face: length x width, less what the outline and openings take away."""
        if self.outline is None:
            return self.length_mm * self.width_mm
        return self.outline.area(self.length_mm, self.width_mm)

    @property
    def stock(self) -> str:
        return self.material.stock

    @property
    def surface_m2(self) -> float:
        a, b, c = self.length_mm, self.width_mm, self.thickness_mm
        if self.outline is not None:
            return (2 * self.face_mm2 + self.outline.perimeter(a, b) * c) / 1e6
        return 2 * (a * b + a * c + b * c) / 1e6

    @property
    def volume_m3(self) -> float:
        return self.face_mm2 * self.thickness_mm / 1e9

    def bounds(self) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float]]:
        """(min, max) along x, y and z; for a turned part the box that holds it."""
        if not self.yaw_deg:
            return tuple((c - s / 2, c + s / 2) for c, s in zip(self.center, self.size))  # type: ignore[return-value]
        pts = self.footprint()
        z = (self.center[2] - self.size[2] / 2, self.center[2] + self.size[2] / 2)
        return ((min(x for x, _ in pts), max(x for x, _ in pts)), (min(y for _, y in pts), max(y for _, y in pts)), z)

    def footprint(self) -> list[tuple[float, float]]:
        """The four corners of its box seen from above, turned by yaw_deg, counter-clockwise."""
        a = math.radians(self.yaw_deg)
        c, s = math.cos(a), math.sin(a)
        hx, hy = self.size[0] / 2, self.size[1] / 2
        cx, cy = self.center[0], self.center[1]
        return [(cx + c * u - s * v, cy + s * u + c * v) for u, v in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]

    def to_local(self, x: float, y: float) -> tuple[float, float]:
        """A plan point in the part's own unturned frame, from its centre."""
        a = math.radians(-self.yaw_deg)
        dx, dy = x - self.center[0], y - self.center[1]
        return math.cos(a) * dx - math.sin(a) * dy, math.sin(a) * dx + math.cos(a) * dy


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
