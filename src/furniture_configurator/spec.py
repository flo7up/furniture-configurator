"""DesignSpec: the few inputs a user chooses, validated against the catalog."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from .catalog import Catalog
from .models import DesignOption, DesignTemplate

Shape = Literal["rectangle", "rounded", "round", "oval"]
DrawerAlign = Literal["center", "left", "right", "sides"]
# The sides of a table's or desk's frame drawers can open from, besides the front: the back (the other long side)
# and the two ends (the short sides).
DrawerSide = Literal["back", "left", "right"]
DRAWER_SIDES: tuple[str, ...] = ("front", "back", "left", "right")
DrawerInsert = Literal["none", "two", "three", "grid"]
TrayKind = Literal["none", "rim", "lid"]
SHAPES: tuple[str, ...] = ("rectangle", "rounded", "round", "oval")
# What a carcass compartment holds besides its front: nothing, loose shelves behind doors, or a clothes rail.
INSIDE: tuple[str, ...] = ("none", "1", "2", "3", "4", "rail")
PART_ID = r"^[a-z0-9][a-z0-9-]{0,23}$"
# Structures whose legs can stand where a leg layout puts them: the leg-and-apron frame and screw-on legs.
LEG_LAYOUT_GENERATORS: tuple[str, ...] = ("ST-01", "ST-02")


class Anchor(BaseModel):
    """One side (or the middle) of a custom part along one axis.

    On a face of another part (`ref` a part id, `face` min, max or center, plus `offset` mm), on the
    piece's own frame (`ref` "*": the box around the generated parts) or at a fixed coordinate (`ref`
    None, `offset` is the coordinate). `at` keeps the coordinate it had when it was set, for when the part
    it follows is gone after a change.
    """

    model_config = ConfigDict(extra="forbid")

    ref: str | None = None
    face: Literal["min", "max", "center"] = "min"
    offset: float = 0.0
    at: float | None = None


class AxisSpan(BaseModel):
    """Where a custom part lies along one axis: two of min, max, mid (anchors) and size (mm)."""

    model_config = ConfigDict(extra="forbid")

    min: Anchor | None = None
    max: Anchor | None = None
    mid: Anchor | None = None
    size: float | None = Field(default=None, gt=0)

    @model_validator(mode="after")
    def _two(self) -> AxisSpan:
        given = tuple(k for k in ("min", "max", "mid", "size") if getattr(self, k) is not None)
        if given not in (("min", "max"), ("min", "size"), ("max", "size"), ("mid", "size")):
            raise ValueError("give min and max, or a size with one of min, max and mid")
        return self


class CustomJoint(BaseModel):
    """How a custom part is fixed to another part: a connection from the catalog's custom-part list, or auto
    (the generator picks one the part can be fitted with, see generators/custom.py)."""

    model_config = ConfigDict(extra="forbid")

    to: str = Field(max_length=64)
    connection: str = Field(default="auto", pattern=r"^(CN-\d{2}|auto)$")


class Repeat(BaseModel):
    """Copies of an own part: in a ring (turned round `center_mm`, `count` in all, the part itself the first) or in
    a row (each one `step_mm` further on). Every copy is placed, joined and checked like the part itself."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["ring", "row"] = "ring"
    count: int = Field(ge=2, le=12)
    center_mm: list[float] = Field(default_factory=lambda: [0.0, 0.0], min_length=2, max_length=2)
    step_mm: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0], min_length=3, max_length=3)


class CustomPart(BaseModel):
    """A part the design assistant designs for this piece: a board or a length of timber from stock,
    placed by anchors so it follows the piece when its size changes, fixed with catalog connections."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=PART_ID)
    name: str = Field(min_length=1, max_length=48)
    material: Literal["board", "timber"] = "board"
    like: str | None = Field(default=None, description="Role whose wood it takes (top, legs, aprons, ...)")
    species: str | None = None
    grain: Literal["x", "y", "z"] | None = None
    x: AxisSpan
    y: AxisSpan
    z: AxisSpan
    shape: Shape = "rectangle"
    corner_radius_mm: float | None = Field(default=None, ge=0)
    joints: list[CustomJoint] = Field(default_factory=list, max_length=8)
    carries: Literal["nothing", "storage", "lean", "sitting"] = "nothing"
    # turned about the vertical axis through the box's centre (degrees, counter-clockwise seen from above): the
    # box is given as it lies before the turn
    yaw_deg: float = Field(default=0.0, ge=-360, le=360)
    repeat: Repeat | None = None


class LegLayout(BaseModel):
    """Where the legs of a table, desk, bench or stool stand when not one at each corner.

    corners: four legs, one in each corner (the style's own layout). ring: `count` legs spread evenly around
    the top, `start_deg` turning the ring. sides: `count` legs (even) in two rows along the long edges, so a long
    top gets legs in the middle. free: a leg centre at each of `positions_mm` ([x, y] mm from the top's centre,
    x along the length, y towards the back), for whatever the person or the assistant has in mind.
    """

    model_config = ConfigDict(extra="forbid")

    pattern: Literal["corners", "ring", "sides", "free"] = "corners"
    count: int | None = Field(default=None, ge=3, le=8)
    start_deg: float | None = Field(
        default=None, ge=-360, le=360,
        description="ring: where the first leg stands, degrees counter-clockwise from the right end; "
                    "unset = the front stays open between two legs",
    )
    positions_mm: list[list[float]] = Field(default_factory=list, max_length=8)

    @model_validator(mode="after")
    def _fits(self) -> LegLayout:
        if self.pattern == "ring" and self.count is None:
            raise ValueError("a ring of legs needs a count (3 to 8)")
        if self.pattern == "sides" and (self.count is None or self.count % 2 or self.count < 4):
            raise ValueError("legs along the sides need an even count (4, 6 or 8)")
        if self.pattern == "free" and (not 3 <= len(self.positions_mm) <= 8
                                       or any(len(q) != 2 for q in self.positions_mm)):
            raise ValueError("free legs need 3 to 8 positions, each [x, y] in mm from the top's centre")
        return self

    @property
    def is_corners(self) -> bool:
        return self.pattern == "corners" or (self.pattern == "sides" and self.count == 4)


class DrawerBank(BaseModel):
    """Drawers that open from another side of a table's or desk's frame than the front: the back (the other long
    side) or an end (left or right, the short sides). The front's drawers are `drawers`, `drawer_width_mm`,
    `drawer_align` and `drawer_depth_mm`; height, dividers and travel are the same for every drawer."""

    model_config = ConfigDict(extra="forbid")

    side: DrawerSide
    count: int = Field(ge=1, le=6)
    width_mm: int | None = Field(default=None, description="Width of each front; unset = as wide as fits")
    align: DrawerAlign | None = Field(default=None, description="Where they sit along that side; unset = centred")
    depth_mm: int | None = Field(
        default=None, gt=0,
        description="How far they reach in from the front face; unset = as deep as fits (to the middle when the "
                    "opposite side has drawers too)",
    )


class CutoutSpec(BaseModel):
    """An opening sawn through a board part: round, or a rectangle with rounded corners."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(pattern=PART_ID)
    part: str = Field(max_length=64)
    shape: Literal["round", "rect"] = "round"
    u: float = 0.0
    v: float = 0.0
    length_mm: float = Field(gt=0)
    width_mm: float | None = Field(default=None, gt=0)
    corner_radius_mm: float | None = Field(default=None, ge=0)
    label: str = Field(default="", max_length=48)


class DesignSpec(BaseModel):
    """User inputs. Anything left out is taken from the option's defaults in the catalog."""

    model_config = ConfigDict(extra="forbid")

    option: str = "PT-A"
    size_mark: int | None = None
    length_mm: int | None = Field(default=None, description="Top length (along the grain); shelf width")
    width_mm: int | None = Field(default=None, description="Top depth; shelf depth")
    height_mm: int | None = Field(default=None, description="Overall height, for products not sized by size mark")
    shelves: int | None = Field(default=None, description="Shelf boards, fixed top and bottom included")
    sit_on: bool = Field(default=False, description="Children may sit on the top (checked as a seat, SF-10)")
    tier: str | None = Field(default=None, description="Material tier id from materials.yaml")
    species: dict[str, str] = Field(default_factory=dict, description="Per-role species override")
    thickness: dict[str, int] = Field(
        default_factory=dict,
        description="Per-role board thickness in mm, e.g. {'top': 40}: the shop's board of that wood nearest to it",
    )
    leg_section_mm: int | None = None
    leg_inset_mm: int | None = None
    legs: LegLayout | None = Field(
        default=None, description="Where the legs stand (framed and screw-on-leg styles); unset = one at each corner",
    )
    drawers: int | None = Field(default=None, description="Drawers under the top, side by side at the front")
    drawer_travel_mm: int | None = Field(
        default=None,
        description="How far the drawers open; unset = as far as the runners allow while the tip check passes",
    )
    drawer_width_mm: int | None = Field(
        default=None, description="Width of each drawer front at a table or desk; unset = as wide as fits",
    )
    drawer_height_mm: int | None = Field(
        default=None,
        description="Height of the drawer fronts at a table or desk; unset = the aprons' height (more hangs below)",
    )
    drawer_align: DrawerAlign | None = Field(
        default=None, description="Where a table's or desk's drawers sit along the front (drawers.yaml aligns)",
    )
    drawer_insert: DrawerInsert | None = Field(
        default=None, description="Loose dividers in every drawer (drawers.yaml inserts); unset = none",
    )
    drawer_depth_mm: int | None = Field(
        default=None, gt=0,
        description="How far a table's or desk's front drawers reach in from their front face; unset = as deep as "
                    "fits (to the middle when the back has drawers too)",
    )
    drawer_banks: list[DrawerBank] = Field(
        default_factory=list, max_length=3,
        description="Drawers on the other sides of a table or desk: the back and the two ends",
    )
    fronts: list[str] | None = Field(
        default=None,
        description="One front per compartment, top to bottom: open, doors, drawer, flap_down or flap_up",
    )
    compartments_mm: list[int] | None = Field(
        default=None,
        description="Clear height of each shelf compartment, top to bottom; 0 = an equal share of what is left",
    )
    columns: int | None = Field(
        default=None, description="Carcass columns side by side, with upright dividers between them; unset = 1",
    )
    inside: list[str] | None = Field(
        default=None,
        description="What each compartment holds, top to bottom like fronts: none, 1-4 (loose shelves behind "
                    "doors) or rail (a clothes rail)",
    )
    headboard: bool | None = Field(default=None, description="A bed's head panel stands up as a headboard")
    wall: str | None = Field(
        default=None, description="The wall a wall piece is fixed to: an id from walls.yaml (concrete, drywall, ...)",
    )
    mount_height_mm: int | None = Field(
        default=None, description="A wall piece's lowest edge above the floor",
    )
    supports: int | None = Field(
        default=None,
        description="Fixings that carry a wall piece: rods or brackets per board, hangers or plugs in the wall strip; "
                    "unset = the fewest that pass the checks",
    )
    shelf_load: str | None = Field(
        default=None, description="What goes on a wall piece's shelves: an id from walls.yaml loads (books, mixed, light)",
    )
    finish: str | None = Field(default=None, description="The finish on the wood: an id from materials.yaml finishes")
    hardware: dict[str, str] = Field(
        default_factory=dict,
        description="Hardware picked per joint, e.g. {'knob': 'CN-33'}: the joint's own connection or one of its alternatives",
    )
    prefs: list[str] = Field(
        default_factory=list, description="Build preferences from preferences.yaml (wood, one_shop, hand_tools, beginner)",
    )
    top_shape: Shape | None = Field(
        default=None, description="Plan shape of the top: rectangle, rounded (corners), round (length = diameter) or oval",
    )
    corner_radius_mm: int | None = Field(default=None, description="Corner radius of a rounded top")
    tray: TrayKind | None = Field(
        default=None,
        description="Play tray on a table top: none, rim (strips around the edge) or lid (a rim with a lid in two halves)",
    )
    tray_compartments: int | None = Field(
        default=None, description="Compartments at the ends of a play tray (left end first); 0 = none",
    )
    rim_height_mm: int | None = Field(
        default=None, description="Rim height above the top; the strip the shop stocks nearest to it is used",
    )
    custom: list[CustomPart] = Field(
        default_factory=list, max_length=16, description="Parts the design assistant designed for this piece",
    )
    cutouts: list[CutoutSpec] = Field(
        default_factory=list, max_length=8, description="Openings sawn through board parts (the top, own parts)",
    )
    shop: str = "hornbach-ch"


@dataclass(frozen=True)
class Bank:
    """The drawers on one side of a table's or desk's frame, the front's included (see DrawerBank)."""

    side: str  # front, back, left or right
    count: int
    width_mm: int | None = None
    align: str | None = None
    depth_mm: int | None = None


def drawer_banks(spec: DesignSpec) -> list[Bank]:
    """Every side of a table's or desk's frame that has drawers, front first, then back, left and right."""
    out = [Bank("front", spec.drawers, spec.drawer_width_mm, spec.drawer_align, spec.drawer_depth_mm)] if spec.drawers else []
    out += [Bank(b.side, b.count, b.width_mm, b.align, b.depth_mm) for b in spec.drawer_banks]
    return sorted(out, key=lambda b: DRAWER_SIDES.index(b.side))


def drawer_count(spec: DesignSpec) -> int:
    """Every drawer under a table's or desk's top: the front's and those on the other sides."""
    return (spec.drawers or 0) + sum(b.count for b in spec.drawer_banks)


def option_and_template(spec: DesignSpec, cat: Catalog) -> tuple[DesignOption, DesignTemplate]:
    option = cat.options.get(spec.option)
    if option is None:
        raise ValueError(f"Unknown option {spec.option}")
    if option.design is None:
        raise ValueError(f"{spec.option} has no generator yet")
    return option, option.design


def with_defaults(spec: DesignSpec, cat: Catalog) -> DesignSpec:
    """Fill every unset field from the option's catalog defaults."""
    _, t = option_and_template(spec, cat)
    d = t.defaults

    def pick(name: str, fallback=None):
        value = getattr(spec, name)
        return value if value is not None else d.get(name, fallback)

    cols = spec.columns
    if "columns" in t.limits:
        cols = pick("columns", 1)
    k = cols if cols and cols > 0 else 1
    fronts = spec.fronts  # kept for an option without fronts, so validate() can name the problem
    if "fronts" in t.controls:
        # one per compartment; when the shelf count changes, the list keeps its bottom end (drawers stay low)
        fronts = list(spec.fronts if spec.fronts is not None else d.get("fronts", []))
        n = (pick("shelves") or 2) - 1
        fronts = pack_columns(per_column(fronts, n, k, "open"))
    inside = spec.inside
    if "inside" in t.controls:
        inside = list(spec.inside if spec.inside is not None else d.get("inside", []))
        n = (pick("shelves") or 2) - 1
        cols_in = per_column(inside, n, k, "none")
        if "fronts" in t.controls:
            # what a compartment holds goes with its front: shelves behind doors, a rail behind doors or in the
            # open. When the front changes, what no longer fits goes (validate() names unknown values).
            cols_f = per_column(fronts, n, k, "open")
            cols_in = [[v if v not in INSIDE or inside_fits(v, f) else "none" for v, f in zip(ci, cf)]
                       for ci, cf in zip(cols_in, cols_f)]
        inside = pack_columns(cols_in)
        if all(v == "none" for v in inside):
            inside = None

    comps = spec.compartments_mm
    # a style that starts with unequal compartments (a wardrobe's hat shelf) keeps them while they still fit
    if (comps is None and "compartments_mm" in t.controls and d.get("compartments_mm")
            and len(d["compartments_mm"]) == (pick("shelves") or 2) - 1):
        comps = list(d["compartments_mm"])
    if comps is not None and "shelves" in t.limits:
        # like the fronts, one per compartment; a changed shelf count keeps the bottom end
        n = (pick("shelves") or 2) - 1
        comps = ([0] * max(0, n - len(comps)) + list(comps))[-n:] if n > 0 else []
        if not any(comps):
            comps = None

    shape = (spec.top_shape or d.get("top_shape", "rectangle")) if t.shapes else spec.top_shape
    length, width = pick("length_mm"), pick("width_mm")
    laid_out = (spec.legs is not None and not spec.legs.is_corners and t.generator in LEG_LAYOUT_GENERATORS
                and bool(t.shapes))
    if shape == "round" and length is not None and (shape in t.shapes or laid_out):
        width = length  # one size: the diameter (a style without round tops only gets the error saying so)
    radius = None
    if shape == "rounded":
        radius = spec.corner_radius_mm if spec.corner_radius_mm is not None else d.get("corner_radius_mm", 50)

    # a play tray: kept as given on a style without one, so validate() can name the problem
    tray, tray_n, rim_h = spec.tray, spec.tray_compartments, spec.rim_height_mm
    if "tray" in t.controls:
        tray = pick("tray", "none")
        on = tray != "none"
        tray_n = pick("tray_compartments", 0) if on else 0
        rim_h = pick("rim_height_mm") if on else None

    return spec.model_copy(
        update={
            "fronts": fronts,
            "columns": cols,
            "inside": inside,
            "headboard": bool(pick("headboard", False)) if "headboard" in t.controls else None,
            # a wall piece: kept as given on a piece without, so validate() can name the problem
            "wall": pick("wall") if "wall" in t.controls else spec.wall,
            "mount_height_mm": pick("mount_height_mm") if "mount_height_mm" in t.controls else spec.mount_height_mm,
            "shelf_load": pick("shelf_load") if "shelf_load" in t.controls else spec.shelf_load,
            "compartments_mm": comps,
            "size_mark": pick("size_mark") if t.size_marks else None,
            "length_mm": length,
            "width_mm": width,
            "top_shape": shape,
            "corner_radius_mm": radius,
            "tray": tray,
            "tray_compartments": tray_n,
            "rim_height_mm": rim_h,
            # a free height: products without a size mark, and tables whose height the person chooses
            "height_mm": pick("height_mm") if t.height_from == "free" or "height_mm" in t.limits else None,
            "shelves": pick("shelves") if "shelves" in t.limits else None,
            "drawers": (
                pick("drawers", 0) if "drawers" in t.limits
                else sum(c.count("drawer") for c in per_column(fronts, (pick("shelves") or 2) - 1, k, "open"))
                if "fronts" in t.controls else (spec.drawers or None)
            ),
            # back, left, right; kept as given on a style without table drawers, so validate() can name it
            "drawer_banks": sorted(spec.drawer_banks, key=lambda b: DRAWER_SIDES.index(b.side)),
            "tier": pick("tier"),
            # catalog order, no repeats; unknown ids stay so validate() can name them
            "prefs": [p for p in cat.preferences if p in spec.prefs] + [p for p in spec.prefs if p not in cat.preferences],
            "leg_inset_mm": spec.leg_inset_mm if spec.leg_inset_mm is not None else t.leg_inset_mm,
            # one leg in each corner is the style's own layout: stored as unset
            "legs": spec.legs if spec.legs is not None and not spec.legs.is_corners else None,
            # a bench is always checked as a seat; other products only when the user says so
            "sit_on": True if t.height_from == "seat" else spec.sit_on,
        }
    )


def inside_fits(what: str, front: str) -> bool:
    """Whether a compartment with this front can hold `what`: a rail hangs in the open or behind doors,
    loose shelves only behind doors (an open compartment gets more shelves instead)."""
    if what == "none":
        return True
    return front in ("open", "doors") if what == "rail" else front == "doors"


def per_column(values: list | None, rows: int, cols: int, fill):
    """One list per carcass column (left to right), each with `rows` entries top to bottom.

    `values` is either one column's list (every column gets it) or the columns one after another. A list
    that is too short is filled at the top, one that is too long keeps its bottom end, as before columns.
    """
    values = list(values or [])
    if rows <= 0:
        return [[] for _ in range(max(1, cols))]
    cols = max(1, cols)
    if cols > 1 and len(values) > rows and len(values) % cols == 0:
        size = len(values) // cols
        chunks = [values[i * size:(i + 1) * size] for i in range(cols)]
    else:
        chunks = [values] * cols
    return [([fill] * max(0, rows - len(c)) + list(c))[-rows:] for c in chunks]


def pack_columns(columns: list[list]) -> list:
    """The flat list a spec stores: one column's list when every column is alike, else all of them in a row."""
    if all(c == columns[0] for c in columns):
        return list(columns[0])
    return [v for c in columns for v in c]


def label(t: DesignTemplate, key: str) -> str:
    defaults = {
        "length_mm": "Length", "width_mm": "Depth", "height_mm": "Height", "shelves": "Shelves",
        "leg_inset_mm": "Leg inset", "leg_section_mm": "Leg section", "size_mark": "Size mark",
        "drawers": "Drawers", "drawer_travel_mm": "Drawer travel", "fronts": "Fronts",
        "top_shape": "Shape", "corner_radius_mm": "Corner radius",
        "drawer_width_mm": "Drawer width", "drawer_height_mm": "Drawer height", "drawer_align": "Drawer position",
        "drawer_insert": "Drawer dividers", "compartments_mm": "Compartment heights",
        "drawer_depth_mm": "Drawer depth", "drawer_banks": "Drawers on the other sides",
        "tray": "Play top", "tray_compartments": "Tray compartments", "rim_height_mm": "Rim height",
        "columns": "Columns", "inside": "Inside", "headboard": "Headboard", "finish": "Finish",
        "wall": "Wall", "mount_height_mm": "Height above the floor", "supports": "Fixings",
        "shelf_load": "What goes on it",
    }
    return t.labels.get(key, defaults.get(key, key))


def free_height(t: DesignTemplate) -> bool:
    """Whether a style sized by age also takes a height of its own (height_mm in its limits but not one of its
    controls): unset, the age group's table or seat height holds; set, FR-04 checks it against the age group."""
    return (t.height_from in ("table", "seat") and bool(t.size_marks) and "height_mm" in t.limits
            and "height_mm" not in t.controls)


def round_limits(t: DesignTemplate) -> tuple[int, int] | None:
    """Diameter range of a round top: a size both a length and a depth may have (the depth's lower end,
    since a small round table is not a short table)."""
    lw, ww = t.limits.get("length_mm"), t.limits.get("width_mm")
    if not lw or not ww:
        return None
    return ww[0], min(lw[1], ww[1])
def label_joint(cat: Catalog, joint: str) -> str:
    return cat.joint_labels.get(joint, joint.replace("_", " ").capitalize())


def validate(spec: DesignSpec, cat: Catalog) -> list[str]:
    """Return readable errors for inputs the catalog does not allow. Expects defaults filled in."""
    errors: list[str] = []
    try:
        option, t = option_and_template(spec, cat)
    except ValueError as e:
        return [str(e)]
    if t.size_marks and spec.size_mark not in t.size_marks:
        sizes = ", ".join(str(m) for m in t.size_marks)
        errors.append(f"Size {spec.size_mark} is not offered for the {t.name} (choose one of {sizes})")
    shape = spec.top_shape or "rectangle"
    if spec.legs is not None and not spec.legs.is_corners:
        if t.generator not in LEG_LAYOUT_GENERATORS:
            errors.append(f"The {t.name} style ({option.id}) stands on panels, not legs: its legs cannot be laid "
                          "out differently (a style with legs can)")
        elif t.generator == "ST-01" and (drawer_count(spec) or (spec.tray or "none") != "none"):
            errors.append("Drawers and the play tray need the four corner legs (their runners and rim hang on the "
                          "square frame): choose one at each corner, or take the drawers and the tray off")
    keys = ["length_mm", "width_mm", "height_mm", "leg_inset_mm", "shelves", "drawers", "columns",
            "mount_height_mm", "supports"]
    laid_out = spec.legs is not None and not spec.legs.is_corners and t.generator in LEG_LAYOUT_GENERATORS
    # A style leaves a shape out when its corner legs tip under it; with the legs laid out otherwise (a ring
    # under a round top) the tip checks decide instead.
    if shape != "rectangle" and shape not in t.shapes and not (laid_out and t.shapes):
        offered = ", ".join(t.shapes) if t.shapes else "rectangle"
        errors.append(f"The {t.name} style ({option.id}) does not offer a {shape} {t.surface.label.lower()} "
                      f"(it offers: {offered})")
    elif shape == "round":
        keys = [k for k in keys if k not in ("length_mm", "width_mm")]
        lim = round_limits(t)
        if lim and spec.length_mm is not None and not lim[0] <= spec.length_mm <= lim[1]:
            errors.append(f"Diameter {spec.length_mm} mm is outside {lim[0]}-{lim[1]} mm")
    if shape == "rounded" and spec.corner_radius_mm is not None:
        lo, hi = t.limits.get("corner_radius_mm", (10, 400))
        half = min(spec.length_mm or 0, spec.width_mm or 0) / 2
        if not lo <= spec.corner_radius_mm <= hi:
            errors.append(f"Corner radius {spec.corner_radius_mm} mm is outside {lo}-{hi} mm")
        elif spec.corner_radius_mm > half:
            errors.append(f"Corner radius {spec.corner_radius_mm} mm is more than half the "
                          f"{label(t, 'width_mm').lower()} ({half:g} mm)")
    for key in keys:
        lo, hi = t.limits.get(key, (None, None))
        value = getattr(spec, key)
        if lo is None or value is None:
            continue
        if not lo <= value <= hi:
            unit = "" if key in ("shelves", "drawers", "columns", "supports") else " mm"
            errors.append(f"{label(t, key)} {value}{unit} is outside {lo}-{hi}{unit}")
    finishes = [f.id for f in cat.materials.finishes]
    if spec.finish is not None and spec.finish not in finishes:
        errors.append(f"Unknown finish {spec.finish} (choose from {', '.join(finishes)})")
    if spec.columns not in (None, 1) and "columns" not in t.limits:
        errors.append(f"The {t.name} style ({option.id}) has one column only")
    errors += _inside_errors(spec, t, option.id)
    carcass = t.height_from == "free" and "shelves" in t.limits  # its boards run their grain as they are cut
    if (spec.width_mm is not None and spec.length_mm is not None and spec.width_mm > spec.length_mm
            and not carcass):
        errors.append(
            f"{label(t, 'width_mm')} must not exceed {label(t, 'length_mm').lower()} "
            "(the grain runs along the length)"
        )
    kinds = t.params.get("fronts", {}).get("kinds", {}) if "fronts" in t.controls else {}
    if not kinds and any(f != "open" for f in spec.fronts or []):
        errors.append(f"The {t.name} style ({option.id}) has no fronts; choose the style with fronts")
    for f in spec.fronts or []:
        if kinds and f not in kinds:
            errors.append(f"Unknown front {f} (choose from {', '.join(kinds)})")
    if spec.drawers and "drawers" not in t.limits and not kinds:
        errors.append(f"The {t.name} style ({option.id}) cannot take drawers yet")
    if not drawer_count(spec) and spec.drawer_travel_mm is not None:
        errors.append(f"{option.id} has no drawers, so it has no drawer travel")
    if spec.drawer_travel_mm is not None and spec.drawer_travel_mm <= 0:
        errors.append("Drawer travel must be more than 0 mm")
    errors += _drawer_errors(spec, t, cat, option.id)
    errors += _tray_errors(spec, t, cat, option)
    if spec.sit_on and t.height_from == "free":
        errors.append(f"{option.id} is not a seat or table, so it cannot be checked for sitting on")
    if spec.tier not in {x.id for x in cat.materials.tiers}:
        errors.append(f"Unknown material tier {spec.tier}")
    known = {s.id for s in cat.materials.species}
    for role, sp in spec.species.items():
        if role not in t.roles:
            errors.append(f"{option.id} has no part role '{role}'")
        if sp not in known:
            errors.append(f"Unknown species {sp}")
    for role, mm in spec.thickness.items():
        base = t.roles.get(thickness_base(t, role))
        if base is None:
            errors.append(f"{option.id} has no part role '{role}'")
        elif base.thickness_choice_mm is None:
            errors.append(f"The thickness of the {role.replace('_', ' ')} of {option.id} cannot be chosen")
        elif not base.thickness_choice_mm[0] <= mm <= base.thickness_choice_mm[1]:
            lo, hi = base.thickness_choice_mm
            errors.append(f"Thickness {mm} mm for the {role.replace('_', ' ')} is outside {lo}-{hi} mm")
    for joint, cn in spec.hardware.items():
        if joint not in t.joints:
            errors.append(f"{option.id} has no joint '{joint}' to pick hardware for")
            continue
        offered = [t.joints[joint].connection, *(a.connection for a in t.alternatives.get(joint, []))]
        if cn not in offered:
            names = ", ".join(f"{c} ({cat.connections[c].short or cat.connections[c].connection})" for c in offered)
            errors.append(f"{cn} is not offered for {label_joint(cat, joint).lower()} (choose from {names})")
    for p in spec.prefs:
        if p not in cat.preferences:
            errors.append(f"Unknown build preference {p} (choose from {', '.join(cat.preferences)})")
    errors += _wall_errors(spec, t, cat, option.id)
    errors += _custom_errors(spec, t, cat, known)
    shop = cat.shops.get(spec.shop)
    if shop is None:
        errors.append(f"Unknown shop {spec.shop}")
    elif shop.hardware_only:
        errors.append(f"{shop.shop} sells no wood; choose a main shop")
    return errors


# Parts cut from another role's board: a front of a drawer that hangs below a table's aprons is cut from the
# drawer-box board, so its thickness is chosen within that role's range.
BORROWED_BOARDS = {"fronts": "drawer_box"}


def thickness_base(t: DesignTemplate, role: str) -> str:
    """The role whose range a part role's chosen thickness keeps to: its own, or the board it is cut from."""
    r = t.roles.get(role)
    if r is not None and r.thickness_choice_mm is not None:
        return role
    other = BORROWED_BOARDS.get(role)
    if other and other in t.roles and t.roles[other].thickness_choice_mm is not None:
        return other
    return role


def _wall_errors(spec: DesignSpec, t: DesignTemplate, cat: Catalog, oid: str) -> list[str]:
    """A wall piece: a known wall and load, and a fixing that suits the wall."""
    hung = "wall" in t.controls
    given = [k for k in ("wall", "mount_height_mm", "supports", "shelf_load") if getattr(spec, k) is not None]
    if not hung:
        return [f"The {t.name} style ({oid}) stands on the floor: it has no {label(t, k).lower()}" for k in given]
    errors: list[str] = []
    walls = {w["id"]: w for w in cat.walls.get("walls", [])}
    loads = [x["id"] for x in cat.walls.get("loads", [])]
    if spec.wall not in walls:
        errors.append(f"Unknown wall {spec.wall} (choose from {', '.join(walls)})")
    if spec.shelf_load not in loads:
        errors.append(f"Unknown load {spec.shelf_load} (choose from {', '.join(loads)})")
    if spec.supports is not None and "supports" not in t.limits:
        errors.append(f"The {t.name} style ({oid}) sets its own fixings")
    joint = "mount"
    if spec.wall in walls and joint in t.joints:
        cn = spec.hardware.get(joint) or t.joints[joint].connection
        conn = cat.connections.get(cn)
        allowed = conn.params.get("walls") if conn else None
        if allowed and spec.wall not in allowed:
            others = [a.connection for a in [t.joints[joint], *t.alternatives.get(joint, [])]
                      if a.connection != cn and spec.wall in cat.connections[a.connection].params.get("walls", walls)]
            names = " or ".join(fitting_name(cat.connections[c].short or cat.connections[c].connection)
                                for c in others)
            errors.append(
                f"{conn.short or conn.connection} need {' or '.join(walls[w]['label'].lower() for w in allowed)}; "
                f"{walls[spec.wall]['label'].lower()} does not hold them"
                + (f". Choose {names} for this wall." if names else ".")
            )
    return errors  # the top's height above the floor is checked where the piece is built (generators/st17_wall.py)


def fitting_name(name: str) -> str:
    """A fitting's short name inside a sentence: "brackets", "a French cleat" (proper words keep their capital)."""
    first, _, rest = name.partition(" ")
    if first not in ("French",):
        first = first.lower()
    words = f"{first} {rest}".strip()
    return words if words.endswith("s") else f"a {words}"


def _inside_errors(spec: DesignSpec, t: DesignTemplate, oid: str) -> list[str]:
    """What the compartments hold: only where the style offers it, and only what goes with the front."""
    if not spec.inside or all(v == "none" for v in spec.inside):
        return []
    if "inside" not in t.controls:
        return [f"The {t.name} style ({oid}) has no shelves behind doors and no clothes rail"]
    errors: list[str] = []
    rows = (spec.shelves or 2) - 1
    k = spec.columns or 1
    for col, (ins, fronts) in enumerate(zip(per_column(spec.inside, rows, k, "none"),
                                            per_column(spec.fronts, rows, k, "open")), 1):
        for row, (v, f) in enumerate(zip(ins, fronts), 1):
            where = f"compartment {row}" + (f" of column {col}" if k > 1 else "")
            if v not in INSIDE:
                errors.append(f"Unknown content {v} for {where} (choose from {', '.join(INSIDE)})")
            elif not inside_fits(v, f):
                errors.append(inside_error(v, f, where))
    return errors


def inside_error(what: str, front: str, where: str) -> str:
    if what == "rail":
        return f"A clothes rail needs an open compartment or one with doors; {where} has a {front.replace('_', ' ')}"
    return (f"Loose shelves inside go behind doors; {where} is {front.replace('_', ' ')}. "
            "For more open shelves raise the number of shelves instead.")


def _drawer_errors(spec: DesignSpec, t: DesignTemplate, cat: Catalog, oid: str) -> list[str]:
    """Drawer size, position and dividers, and shelf compartment heights. Whether they fit the piece is
    checked when it is built (generators/fronts.py drawer_layout, st04_shelf)."""
    errors: list[str] = []
    dopt = cat.drawer_options
    table_drawers = "drawers" in t.limits  # drawers under a table's or desk's top
    has_drawers = bool(spec.drawers) or "drawer" in (spec.fronts or [])
    layout = {"drawer_width_mm": spec.drawer_width_mm, "drawer_height_mm": spec.drawer_height_mm,
              "drawer_align": spec.drawer_align, "drawer_depth_mm": spec.drawer_depth_mm,
              "drawer_banks": spec.drawer_banks or None}
    for key, value in layout.items():
        if value is None:
            continue
        if not table_drawers:
            what = "drawer fronts fill their compartment" if "fronts" in t.controls else "it has no drawers"
            errors.append(f"{label(t, key)} is for a table's or desk's drawers; on {oid} {what}")
            continue
        lo, hi = t.limits.get(key, (None, None))
        if isinstance(value, int) and lo is not None and not lo <= value <= hi:
            errors.append(f"{label(t, key)} {value} mm is outside {lo}-{hi} mm")
    aligns = dopt.get("aligns", {})
    if table_drawers:
        errors += _bank_errors(spec, t, aligns)
    if spec.drawer_align is not None and spec.drawer_align in aligns and table_drawers and spec.drawers:
        need = aligns[spec.drawer_align].get("min_drawers", 1)
        if spec.drawers < need:
            errors.append(f"Drawers {aligns[spec.drawer_align]['label'].lower()} need {need} drawers or more; "
                          f"{spec.drawers} is set (choose left, right or centred for one)")
    if spec.drawer_insert is not None:
        if spec.drawer_insert not in dopt.get("inserts", {}):
            errors.append(f"Unknown drawer insert {spec.drawer_insert}")
        elif spec.drawer_insert != "none" and not has_drawers and not table_drawers and "fronts" not in t.controls:
            errors.append(f"{oid} has no drawers to divide")
    if spec.compartments_mm is not None:
        if "shelves" not in t.limits:
            errors.append(f"{oid} has no shelves, so it has no compartment heights")
        elif any(v < 0 for v in spec.compartments_mm):
            errors.append("A compartment height must be 0 (share the rest) or more")
        else:
            gap = t.params.get("min_gap_mm", 0)
            low = [v for v in spec.compartments_mm if 0 < v < gap]
            if low:
                errors.append(f"A compartment needs {gap} mm or more ({low[0]} mm is set); 0 shares out the rest")
    return errors


def _bank_errors(spec: DesignSpec, t: DesignTemplate, aligns: dict) -> list[str]:
    """Drawers on the back and the ends: one row per side, each within the style's counts and widths. Whether
    they fit around each other is checked when the frame is built (generators/frame_drawers.py)."""
    errors: list[str] = []
    seen: set[str] = set()
    names = {"back": "at the back", "left": "at the left end", "right": "at the right end"}
    hi_n = t.limits.get("drawers", (0, 3))[1]
    w_lim = t.limits.get("drawer_width_mm")
    for b in spec.drawer_banks:
        where = names[b.side]
        if b.side in seen:
            errors.append(f"Drawers {where} are set twice; give each side one row")
        seen.add(b.side)
        if b.count > hi_n:
            errors.append(f"Drawers {where}: {b.count} is more than the {hi_n} a side can take")
        if b.width_mm is not None and w_lim and not w_lim[0] <= b.width_mm <= w_lim[1]:
            errors.append(f"Drawer width {where} {b.width_mm} mm is outside {w_lim[0]}-{w_lim[1]} mm")
        if b.align is not None and b.align in aligns and b.count < aligns[b.align].get("min_drawers", 1):
            errors.append(f"Drawers {where} {aligns[b.align]['label'].lower()} need "
                          f"{aligns[b.align].get('min_drawers', 1)} drawers or more; {b.count} is set")
    return errors


def _tray_errors(spec: DesignSpec, t: DesignTemplate, cat: Catalog, option: DesignOption) -> list[str]:
    """A play tray's inputs. Whether the compartments fit the top is checked when it is built (generators/tray.py)."""
    errors: list[str] = []
    if "tray" not in t.controls:
        if (spec.tray or "none") != "none" or spec.tray_compartments or spec.rim_height_mm is not None:
            others = [o.design.name for o in cat.options.values()
                      if o.product == option.product and o.design is not None and "tray" in o.design.controls]
            hint = f"; choose the {' or '.join(others)} style" if others else ""
            errors.append(f"The {t.name} style ({option.id}) has no play tray (rim, compartments, lid){hint}")
        return errors
    if spec.tray == "none":
        return errors
    shape = spec.top_shape or "rectangle"
    if shape != "rectangle":
        errors.append(f"A play tray needs a rectangular {t.surface.label.lower()}: the rim is cut from straight strips "
                      f"(the {t.surface.label.lower()} is {shape})")
    for key in ("tray_compartments", "rim_height_mm"):
        lo, hi = t.limits.get(key, (None, None))
        value = getattr(spec, key)
        if lo is not None and value is not None and not lo <= value <= hi:
            unit = "" if key == "tray_compartments" else " mm"
            errors.append(f"{label(t, key)} {value}{unit} is outside {lo}-{hi}{unit}")
    return errors


def _custom_errors(spec: DesignSpec, t: DesignTemplate, cat: Catalog, species: set[str]) -> list[str]:
    """Inputs of the custom parts and openings the catalog does not allow. Where they go and whether they
    fit is checked when the piece is built (generators/custom.py)."""
    errors: list[str] = []
    cfg = cat.custom_parts
    allowed = cfg.get("connections", {})
    roles = set(t.roles) | {r for tier in cat.materials.tiers for r in tier.species}
    ids = [c.id for c in spec.custom]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        errors.append(f"Two own parts are called {dup}")
    limit = cfg.get("limits", {}).get("max_parts", 16)
    if len(spec.custom) > limit:
        errors.append(f"At most {limit} own parts per piece")
    for c in spec.custom:
        if not c.joints:
            errors.append(f"{c.name} ({c.id}) is not fixed to anything: give it at least one joint")
        for j in c.joints:
            if j.connection != "auto" and j.connection not in allowed:
                errors.append(f"{c.name} ({c.id}): {j.connection} is not a connection for own parts "
                              f"(use {', '.join(allowed)})")
        if c.species and c.species not in species:
            errors.append(f"{c.name} ({c.id}): unknown species {c.species}")
        if c.like and c.like not in roles:
            errors.append(f"{c.name} ({c.id}): no part role {c.like} to take the wood from")
        if c.material == "timber" and c.shape != "rectangle":
            errors.append(f"{c.name} ({c.id}): only boards can be {c.shape}")
    cuts = [c.id for c in spec.cutouts]
    for dup in sorted({i for i in cuts if cuts.count(i) > 1}):
        errors.append(f"Two openings are called {dup}")
    return errors
