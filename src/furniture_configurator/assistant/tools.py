"""The design toolbox, as tools Claude can call.

Everything here runs the same core the web designer uses (catalog, generators, checks, pricing,
build manual). The tools never invent sizes or rules: they change the few inputs a user can
choose (DesignSpec) and report what the catalog-driven core makes of them.
"""
from __future__ import annotations

import json
import math
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError, field_validator

from ..catalog import Catalog
from ..design import build, to_json
from ..drilling import Drill
from ..generators import custom as own
from ..models import FRONT_KINDS, DesignTemplate
from ..preferences import offered
from ..room import RoomSettings, piece_box, resolve, room_fit
from ..spec import (
    LEG_LAYOUT_GENERATORS,
    SHAPES,
    CutoutSpec,
    DesignSpec,
    LegLayout,
    Repeat,
    free_height,
    thickness_base,
)


# Fields Claude may set. Most are nullable in the tool schema (null keeps the current value); fields added
# later use a plain type with a keep value, because strict schemas allow 16 union-typed fields per request.
def nullable(kind: str, description: str, **extra: Any) -> dict[str, Any]:
    """A property that may be null (null keeps the current value). anyOf works with strict schemas."""
    return {"anyOf": [{"type": kind, **extra}, {"type": "null"}], "description": description}


def choosable(cat: Catalog) -> dict[str, dict[str, list[str]]]:
    """Per style: the joints that offer a choice of fitting, and the connection ids each offers."""
    out: dict[str, dict[str, list[str]]] = {}
    for o in cat.options.values():
        t = o.design
        if t is None:
            continue
        out[o.id] = {k: [j.connection for j in offered(t, k)] for k in t.joints if len(offered(t, k)) > 1}
    return out


def spec_fields(cat: Catalog) -> dict[str, dict[str, Any]]:
    """The inputs Claude may set, with the catalog's option and tier ids as enums."""
    options = sorted(o.id for o in cat.options.values() if o.design is not None)
    tiers = [t.id for t in cat.materials.tiers]
    picks = choosable(cat)
    joints = sorted({k for per in picks.values() for k in per})
    fittings = sorted({c for per in picks.values() for ids in per.values() for c in ids})
    return {
        "option": nullable("string", "Design option (style) id. See list_options.", enum=options),
        "size_mark": nullable("integer", "Size mark: sets table or seat height for the user's age (see list_options)."),
        "length_mm": nullable("integer", "Top length along the grain; for a shelf or cabinet its width; for a bed the "
                                        "mattress length."),
        "width_mm": nullable("integer", "Top depth; for a shelf or cabinet its depth; for a bed the mattress width."),
        "height_mm": nullable("integer", "Height, for styles that list height_mm in their controls: a shelf's or "
                                        "cabinet's overall height, a table's top (side, coffee, dining), a bed's frame "
                                        "(top of the side rails)."),
        "shelves": nullable("integer", "Shelf boards including the fixed top and bottom (shelves only)."),
        "leg_section_mm": nullable("integer", "Square leg section in mm (framed styles)."),
        "leg_inset_mm": nullable("integer", "How far the legs sit in from the top's edge."),
        "sit_on": nullable("boolean", "Children may sit or stand on the top: it is then checked as a seat."),
        "drawers": nullable(
            "integer",
            "Drawers under the top, side by side at the front (frame styles that list 'drawers' in their controls). "
            "0 removes them.",
        ),
        "drawer_travel_mm": nullable(
            "integer",
            "How far the drawers may open. 0 = automatic: as far as the runners go while the open-drawer tip check "
            "passes (a travel stop is fitted when needed). Leave null unless the person asks.",
        ),
        "fronts": nullable(
            "array",
            "Shelf with fronts (styles that list 'fronts' in their controls) only: what is in front of each "
            "compartment, top to bottom, the whole list, one per compartment (shelves - 1). open; doors (cup hinges, "
            "two doors when the opening is wide); drawer; flap_down (opens down to a small desk); flap_up (opens up; "
            "it fails the safety check below a child's reach). Switch to the style with fronts first when the person "
            "wants doors, drawers or flaps in a shelf. A piece in columns gets this list in every column; "
            "set_storage sets columns apart.",
            items={"type": "string", "enum": list(FRONT_KINDS)},
        ),
        # The two shape fields are plain types (keep / 0 = no change): strict schemas allow only 16
        # union-typed fields per request, across every tool.
        "top_shape": {
            "type": "string",
            "enum": ["keep", *SHAPES],
            "description": (
                "Plan shape of the top or seat (styles that list top_shape in their controls); keep leaves it as "
                "it is. rectangle; rounded (rounded corners, see corner_radius_mm); round (length_mm is the "
                "diameter, the depth follows); oval (an ellipse in length x depth). The legs or end panels move in "
                "to follow the curve; the shop cuts a rectangle and the build guide shows how to saw the shape."
            ),
        },
        "corner_radius_mm": {
            "type": "integer",
            "description": "Corner radius of a rounded top in mm; 0 keeps the current one. Half the depth gives "
                           "fully round ends.",
        },
        # Drawer and compartment fields: plain types too (0, keep or [] = no change).
        "drawer_width_mm": {
            "type": "integer",
            "description": "Table or desk drawers (styles that list drawer_width_mm in their controls): width of "
                           "each drawer front in mm. 0 keeps it; -1 = as wide as fits. The design says the range that "
                           "fits when a width does not.",
        },
        "drawer_height_mm": {
            "type": "integer",
            "description": "Table or desk drawers: height of the drawer fronts in mm, from the aprons' height up "
                           "(deeper drawers hang below the aprons and take knee room in the middle). 0 keeps it; "
                           "-1 = as high as the aprons.",
        },
        "drawer_align": {
            "type": "string",
            "enum": ["keep", *cat.drawer_options.get("aligns", {})],
            "description": "Table or desk drawers: where they sit along the front. center; left; right; sides "
                           "(half at each end, two or more drawers: keeps the middle free for knees). keep leaves it.",
        },
        "drawer_insert": {
            "type": "string",
            "enum": ["keep", *cat.drawer_options.get("inserts", {})],
            "description": "Loose plywood dividers in every drawer (styles that list drawer_insert): none; two "
                           "(halves); three (lanes); grid (six trays). keep leaves it.",
        },
        "compartments_mm": {
            "type": "array",
            "items": {"type": "integer"},
            "description": "Shelves (styles that list compartments_mm): clear height of each compartment, top to "
                           "bottom, the whole list (shelves - 1 values); 0 = an equal share of what is left, so "
                           "leave at least one 0. All 0 makes them equal again. [] keeps the current heights.",
        },
        "hardware": nullable(
            "array",
            "Fittings to pick, only the joints to change: handles on drawers, doors and flaps (joint knob), door "
            "hinges, shelf pins, drawer runners, leg and bearer joints. list_options gives, per style, which "
            "fittings each joint offers (connection ids with names). fitting 'auto' hands the joint back to the "
            "cost level and build preferences. A pick beats a build preference; the design says so. A long handle "
            "that does not fit a small front is refused with the reason.",
            items=strict_object({
                "joint": {"type": "string", "enum": joints},
                "fitting": {"type": "string", "enum": [*fittings, "auto"]},
            }),
        ),
        "tier": nullable("string", "Cost level.", enum=tiers),
        "prefs": nullable(
            "array",
            "Build preferences, the whole list (replaces the current one; [] clears them): "
            + "; ".join(f"{p.id} = {p.label}" for p in cat.preferences.values())
            + ". Set them when the person says how they want to build (no metal, one shop trip, no power tools, "
            "first build). The design reports which joints changed and which stayed, and why.",
            items={"type": "string", "enum": list(cat.preferences)},
        ),
    }


class HardwarePick(BaseModel):
    """One fitting to use for one joint kind; 'auto' removes the pick."""

    model_config = ConfigDict(extra="ignore")

    joint: str
    fitting: str


class SpecChanges(BaseModel):
    """Validated tool input for a change to the design. None keeps the current value."""

    model_config = ConfigDict(extra="ignore")

    option: str | None = None
    size_mark: int | None = None
    length_mm: int | None = None
    width_mm: int | None = None
    height_mm: int | None = None
    shelves: int | None = None
    leg_section_mm: int | None = None
    leg_inset_mm: int | None = None
    sit_on: bool | None = None
    drawers: int | None = None
    drawer_travel_mm: int | None = None
    fronts: list[str] | None = None
    top_shape: str | None = None
    corner_radius_mm: int | None = None
    drawer_width_mm: int | None = None
    drawer_height_mm: int | None = None
    drawer_align: str | None = None
    drawer_insert: str | None = None
    drawer_depth_mm: int | None = None  # set_drawers (not strict): -1 = as deep as fits
    drawer_banks: list[dict[str, Any]] | None = None  # set_drawers: the back's and the ends' drawers, the whole list
    compartments_mm: list[int] | None = None
    tray: str | None = None  # set_play_top, which is not strict (the strict grammar is near the API's size limit)
    tray_compartments: int | None = None
    rim_height_mm: int | None = None
    columns: int | None = None  # set_storage (not strict)
    inside: list[str] | None = None
    headboard: bool | None = None  # set_bed (not strict)
    finish: str | None = None  # set_finish (not strict)
    legs: dict[str, Any] | None = None  # set_legs (not strict): a spec.LegLayout
    wall: str | None = None  # set_wall (not strict)
    mount_height_mm: int | None = None
    supports: int | None = None  # -1: the fewest that pass
    shelf_load: str | None = None
    hardware: list[HardwarePick] | None = None
    thickness: dict[str, int | None] | None = None  # set_thickness (not strict): per role, None = the style's own
    tier: str | None = None
    prefs: list[str] | None = None

    @field_validator("top_shape", mode="before")
    @classmethod
    def _keep_shape(cls, v: Any) -> Any:
        return None if v == "keep" else v

    @field_validator("corner_radius_mm", "drawer_width_mm", "drawer_height_mm", mode="before")
    @classmethod
    def _keep_radius(cls, v: Any) -> Any:
        return None if v == 0 else v

    @field_validator("drawer_align", "drawer_insert", mode="before")
    @classmethod
    def _keep_choice(cls, v: Any) -> Any:
        return None if v == "keep" else v

    @field_validator("compartments_mm", mode="before")
    @classmethod
    def _keep_heights(cls, v: Any) -> Any:
        return None if v == [] else v


# Strict tools are compiled into one grammar per request, and the API refuses a grammar that grows too
# large ("The compiled grammar is too large", HTTP 400 on every turn). Only the tools whose inputs are
# big enough to go wrong are strict; every input is still checked against its schema (schema_errors),
# since inputs stream eagerly and the API does not validate them either way.
STRICT_TOOLS = {"update_design"}


def strict_object(properties: dict[str, Any]) -> dict[str, Any]:
    """A strict-mode schema: every property required, nothing else allowed."""
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties),
        "additionalProperties": False,
    }


@dataclass
class DesignSession:
    """The design one conversation works on, plus a listener that mirrors changes to the browser."""

    cat: Catalog
    spec: DesignSpec = field(default_factory=DesignSpec)
    result: dict[str, Any] | None = None
    on_event: Callable[[dict[str, Any]], None] = lambda event: None
    room: dict[str, Any] | None = None  # the room the person shows the piece in (room.resolve), if any

    def room_state(self) -> dict[str, Any] | None:
        """The room and whether the current design suits it (room.room_fit), or None without a room."""
        if self.room is None:
            return None
        r = self.current()
        fit = room_fit(self.room, r.get("family") or "table", r.get("product") or "", piece_box(r), self.cat)
        return {"room": self.room, "fit": fit}

    def current(self) -> dict[str, Any]:
        if self.result is None:
            self.result = to_json(build(self.spec, self.cat), self.cat)
            self.spec = DesignSpec(**self.result["spec"])
        return self.result

    def load(self, spec: DesignSpec) -> None:
        """Take over the design the user has open in the editor."""
        self.spec = spec
        self.result = None

    # -- changes ---------------------------------------------------------------------------------

    def merged(self, changes: SpecChanges, carry: bool = True) -> tuple[DesignSpec, list[str]]:
        """The spec with `changes` applied. Switching option keeps only values the new one allows
        (none of the sizes with carry=False)."""
        notes: list[str] = []
        base = self.current()["spec"]
        data = {k: v for k, v in base.items()}
        given = {k: v for k, v in changes.model_dump().items() if v is not None}
        option_id = given.get("option", data["option"])
        if option_id not in self.cat.options or self.cat.options[option_id].design is None:
            raise ToolError(f"Unknown option {option_id}. Call list_options for the ids.")
        if option_id != data["option"]:
            t = self.cat.options[option_id].design
            assert t is not None
            keep: dict[str, Any] = {"option": option_id, "tier": data.get("tier"), "prefs": data.get("prefs", [])}
            # Carry "children may sit on it" only when it was a choice before and is one now: a bench is
            # always a seat, which says nothing about sitting on a table.
            old = self.cat.options[data["option"]].design
            if "sit_on" in t.controls and old is not None and "sit_on" in old.controls:
                keep["sit_on"] = data.get("sit_on", False)
            # another kind of piece (a wardrobe after a sideboard, a bed after a table) starts from its own sizes
            products = self.cat.products
            new_p, old_p = products.get(self.cat.options[option_id].product), products.get(self.cat.options[data["option"]].product)
            if new_p is not None and (new_p.pieces or old_p is None or new_p.family != old_p.family):
                carry = False
            for key in ("length_mm", "width_mm", "height_mm", "shelves", "leg_section_mm", "drawers", "columns") if carry else ():
                lo, hi = t.limits.get(key, (None, None))
                value = data.get(key)
                if value is not None and lo is not None and lo <= value <= hi:
                    keep[key] = value
            if carry and data.get("size_mark") in t.size_marks:
                keep["size_mark"] = data["size_mark"]
            if carry and "fronts" in t.controls and data.get("fronts") and keep.get("columns") == data.get("columns"):
                keep["fronts"] = data["fronts"]
                if "inside" in t.controls and data.get("inside") and keep.get("shelves") == data.get("shelves"):
                    keep["inside"] = data["inside"]
            if data.get("finish"):
                keep["finish"] = data["finish"]
            for key in ("drawer_width_mm", "drawer_height_mm", "drawer_align", "drawer_insert", "drawer_depth_mm",
                        "drawer_banks", "compartments_mm",
                        "tray", "tray_compartments", "rim_height_mm", "wall", "mount_height_mm", "shelf_load"):
                if carry and key in t.controls and data.get(key) is not None:
                    keep[key] = data[key]
            if data.get("legs") and t.generator in LEG_LAYOUT_GENERATORS:
                keep["legs"] = data["legs"]  # the legs stay where they were (the new style's checks decide)
            if data.get("top_shape") in t.shapes or (keep.get("legs") and data.get("top_shape") and t.shapes):
                keep["top_shape"] = data["top_shape"]
                keep["corner_radius_mm"] = data.get("corner_radius_mm")
            # own parts and openings come along; any that no longer fit are left out and named
            keep["custom"] = data.get("custom") or []
            keep["cutouts"] = data.get("cutouts") or []
            # fittings the new style offers too (the same handle on a desk as on the table)
            offers = choosable(self.cat).get(option_id, {})
            keep["hardware"] = {k: v for k, v in (data.get("hardware") or {}).items() if v in offers.get(k, [])}
            # chosen board thicknesses for the roles the new style lets a person choose too, inside its range
            keep["thickness"] = {k: v for k, v in (data.get("thickness") or {}).items() if within_choice(t, k, v)}
            data = keep
            notes.append("Switched style; sizes the new style does not allow went back to its defaults.")
        picks = given.pop("hardware", None)
        boards = given.pop("thickness", None)
        data.update(given)
        if boards:
            thickness = dict(data.get("thickness") or {})
            for role, mm in boards.items():
                if mm is None:
                    thickness.pop(role, None)
                else:
                    thickness[role] = mm
            data["thickness"] = thickness
        tpl = self.cat.options[option_id].design
        if "size_mark" in given and "height_mm" not in given and tpl is not None and free_height(tpl):
            data["height_mm"] = None  # another age group brings its own height back
        if picks:
            hardware = dict(data.get("hardware") or {})
            for p in picks:
                if p["fitting"] == "auto":
                    hardware.pop(p["joint"], None)
                else:
                    hardware[p["joint"]] = p["fitting"]
            data["hardware"] = hardware
        if data.get("supports") == -1:
            data["supports"] = None  # the fewest fixings that pass
        if data.get("drawer_travel_mm") == 0 or not (data.get("drawers") or data.get("drawer_banks")):
            data["drawer_travel_mm"] = None  # automatic
        if data.get("drawer_depth_mm") == -1:
            data["drawer_depth_mm"] = None  # as deep as fits
        for key in ("drawer_width_mm", "drawer_height_mm"):
            if data.get(key) == -1:
                data[key] = None  # as wide as fits / as high as the aprons
        if data.get("drawer_align") == "center":
            data["drawer_align"] = None
        if data.get("drawer_insert") == "none":
            data["drawer_insert"] = None
        if data.get("compartments_mm") is not None and not any(data["compartments_mm"]):
            data["compartments_mm"] = None  # all equal
        if data.get("inside") is not None and all(v == "none" for v in data["inside"]):
            data["inside"] = None
        unknown = [p for p in data.get("prefs") or [] if p not in self.cat.preferences]
        if unknown:
            raise ToolError(f"Unknown build preference {unknown[0]}. Use any of {list(self.cat.preferences)}.")
        tiers = {t.id for t in self.cat.materials.tiers}
        if data.get("tier") not in (None, *tiers):
            raise ToolError(f"Unknown tier {data['tier']}. Use one of {sorted(tiers)}.")
        try:
            return DesignSpec(**{k: v for k, v in data.items() if v is not None}), notes
        except ValidationError as e:
            raise ToolError(str(e)) from e

    def variant(self, changes: SpecChanges) -> tuple[dict[str, Any], list[str]]:
        """The design with `changes` applied, built but not taken over (apply and offer_choices)."""
        spec, notes = self.merged(changes)
        result = to_json(build(spec, self.cat), self.cat)
        if result["errors"] and not result.get("parts") and spec.option != self.current()["spec"]["option"]:
            # sizes that fit the old style but do not build in the new one: start from the new style's own
            fresh, _ = self.merged(changes, carry=False)
            again = to_json(build(fresh, self.cat), self.cat)
            if again.get("parts"):
                notes.append("The old sizes do not build in this style (" + result["errors"][0] + "), so it "
                             "starts from the style's own sizes.")
                result = again
        return result, notes

    def apply(self, changes: SpecChanges, by: str, note: str = "") -> dict[str, Any]:
        result, notes = self.variant(changes)
        if result["errors"] and not result.get("parts"):
            # Inputs the catalog does not allow: report, keep the current design.
            return {"applied": False, "errors": result["errors"], "design": summary(self.current())}
        before = {d["id"] for d in (self.current().get("own") or {}).get("left_out", [])}
        self._commit(result, by, note)
        out: dict[str, Any] = {"applied": True, "notes": notes, "design": summary(result)}
        dropped = [d for d in (result.get("own") or {}).get("left_out", []) if d["id"] not in before]
        if dropped:
            out["left_out_now"] = dropped  # own parts or openings that no longer fit after this change
        return out

    def _commit(self, result: dict[str, Any], by: str, note: str) -> None:
        self.spec = DesignSpec(**result["spec"])
        self.result = result
        self.on_event({"type": "design", "spec": result["spec"], "by": by, "note": note})

    # -- own parts and openings ------------------------------------------------------------------

    def _try(self, spec: DesignSpec, own_id: str, kind: str, by: str, note: str) -> dict[str, Any]:
        """Build `spec`; keep it only when the own part or opening `own_id` found its place."""
        try:
            result = to_json(build(spec, self.cat), self.cat)
        except ValueError as e:
            raise ToolError(str(e)) from e
        if result["errors"] and not result.get("parts"):
            return {"applied": False, "errors": result["errors"]}
        left = (result.get("own") or {}).get("left_out", [])
        miss = next((d for d in left if d["id"] == own_id and d["kind"] == kind), None)
        if miss is not None:
            return {"applied": False, "errors": [f"{miss['name']} does not fit: {miss['reason']}."],
                    "hint": "Read get_design_details parts for the boxes of the parts around it and try again."}
        self._commit(result, by, note)
        out: dict[str, Any] = {"applied": True, "design": summary(result)}
        copies = [d for d in left if d["id"].startswith(own_id + "-") and d["kind"] == kind]
        if copies:
            out["copies_left_out"] = [f"{d['name']}: {d['reason']}" for d in copies]
        if kind == "part":
            part = next((p for p in result.get("parts", []) if p["id"] == f"x-{own_id}"), None)
            info = next((i for i in (result.get("own") or {}).get("parts", []) if i["id"] == own_id), {})
            if part is not None:
                out["part"] = {**part_row(part), "notes": info.get("notes", []),
                               "joints": [{"to": j["parts"][1], "connection": j["connection"],
                                           "fixings": next((h["qty"] for h in j["hardware"] if not h.get("consumable")), 1)}
                                          for j in result.get("joints", []) if j["parts"][0] == part["id"]
                                          and j["kind"] == "custom"]}
        return out

    def add_part(self, args: dict[str, Any], by: str = "designer") -> dict[str, Any]:
        """Add (or replace, by id) an own part given as a box in the piece's frame."""
        pid = str(args.get("id") or "").removeprefix("x-")
        current = self.current()
        if not current.get("parts"):
            raise ToolError("There is no built design to fit a part to yet: make one with update_design first.")
        others = [c for c in self.spec.custom if c.id != pid]
        base = build(self.spec.model_copy(update={"custom": others}), self.cat, tiers=False)
        if base.assembly is None:
            raise ToolError("The design without this part cannot be built: " + "; ".join(base.errors[:2]))
        data = {k: v for k, v in args.items() if v not in (None, "auto") and k not in ("note", "yaw_deg", "repeat")}
        if not data.get("corner_radius_mm"):
            data.pop("corner_radius_mm", None)  # 0 = the default radius
        data["id"] = pid
        box = data.get("box_mm")
        if not isinstance(box, dict) or any(
            not isinstance(box.get(a), list) or len(box[a]) != 2 or box[a][0] == box[a][1] for a in "xyz"
        ):
            raise ToolError("box_mm needs x, y and z, each [from, to] in mm with two different values.")
        cfg = self.cat.custom_parts.get("contact", {})
        yaw = float(args.get("yaw_deg") or 0.0)
        rep = args.get("repeat") if isinstance(args.get("repeat"), dict) else {}
        try:
            if yaw % 360:
                # a turned part: what it touches is found in its own frame (everything else turned the other
                # way), and it stays where it is put rather than following faces it no longer lies square to
                cx, cy = (sum(box["x"]) / 2, sum(box["y"]) / 2)
                local = own.turned(base.assembly, cx, cy, -yaw)
                found = own.from_box(local, data, float(cfg.get("tolerance_mm", 1.0)), float(cfg.get("min_overlap_mm", 15)))
                part = found.model_copy(update={
                    **{a: own.fixed_span(min(box[a]), max(box[a])) for a in "xyz"}, "yaw_deg": yaw})
            else:
                part = own.from_box(base.assembly, data, float(cfg.get("tolerance_mm", 1.0)),
                                    float(cfg.get("min_overlap_mm", 15)))
            if rep.get("kind") in ("ring", "row"):
                part = part.model_copy(update={"repeat": Repeat(
                    kind=rep["kind"], count=rep.get("count") or 2,
                    center_mm=list(rep.get("center_mm") or [0.0, 0.0])[:2],
                    step_mm=list(rep.get("step_mm") or [0.0, 0.0, 0.0])[:3])})
        except (ValidationError, ValueError, KeyError) as e:
            raise ToolError(f"INVALID_INPUT: {e}") from e
        if not part.joints:
            raise ToolError("The part touches no other part over a face, so it would hang in the air. Move the box "
                            "so a side lies on a face of a part it should be fixed to (get_design_details parts "
                            "gives every part's box).")
        listed = list(self.spec.custom)
        at = next((i for i, c in enumerate(listed) if c.id == pid), None)
        if at is None:
            listed.append(part)
        else:
            listed[at] = part
        try:
            spec = self.spec.model_copy(update={"custom": listed})
            spec = DesignSpec.model_validate(spec.model_dump())
        except ValidationError as e:
            raise ToolError(f"INVALID_INPUT: {e}") from e
        return self._try(spec, pid, "part", by, str(args.get("note") or "")[:80])

    def add_opening(self, args: dict[str, Any], by: str = "designer") -> dict[str, Any]:
        """Add (or replace, by id) an opening through a board, its centre given in the piece's frame."""
        current = self.current()
        part = next((p for p in current.get("parts", []) if p["id"] == args.get("part")), None)
        if part is None:
            raise ToolError(f"No part {args.get('part')}; take a board's id from get_design_details parts.")
        centre = args.get("center_mm") or {}
        la, wa = (("x", "y", "z").index(a) for a in part["axes"][:2])
        try:
            u = float(centre.get("xyz"[la], part["center"][la])) - part["center"][la]
            v = float(centre.get("xyz"[wa], part["center"][wa])) - part["center"][wa]
            cut = CutoutSpec(id=str(args.get("id") or ""), part=part["id"], shape=args.get("shape") or "round",
                             u=round(u, 1), v=round(v, 1), length_mm=args.get("length_mm"),
                             width_mm=args.get("width_mm") or None,  # 0 = round, or the default
                             corner_radius_mm=args.get("corner_radius_mm") or None,
                             label=str(args.get("label") or "")[:48])
        except (ValidationError, TypeError, ValueError) as e:
            raise ToolError(f"INVALID_INPUT: {e}") from e
        listed = [c for c in self.spec.cutouts if c.id != cut.id]
        at = next((i for i, c in enumerate(self.spec.cutouts) if c.id == cut.id), len(listed))
        listed.insert(at, cut)
        try:
            spec = DesignSpec.model_validate(self.spec.model_copy(update={"cutouts": listed}).model_dump())
        except ValidationError as e:
            raise ToolError(f"INVALID_INPUT: {e}") from e
        return self._try(spec, cut.id, "opening", by, str(args.get("note") or "")[:80])

    def remove_own(self, own_id: str, by: str = "designer") -> dict[str, Any]:
        """Take out an own part or an opening; report what else no longer fits without it."""
        own_id = own_id.removeprefix("x-")
        parts = [c for c in self.spec.custom if c.id != own_id]
        cuts = [c for c in self.spec.cutouts if c.id != own_id]
        if len(parts) == len(self.spec.custom) and len(cuts) == len(self.spec.cutouts):
            names = [c.id for c in self.spec.custom] + [c.id for c in self.spec.cutouts]
            raise ToolError(f"No own part or opening {own_id}" + (f" (there are: {', '.join(names)})" if names else
                                                                   " (this design has none)"))
        before = {d["id"] for d in (self.current().get("own") or {}).get("left_out", [])}
        spec = self.spec.model_copy(update={"custom": parts, "cutouts": cuts})
        result = to_json(build(spec, self.cat), self.cat)
        self._commit(result, by, f"Removed {own_id}")
        out: dict[str, Any] = {"applied": True, "design": summary(result)}
        dropped = [d for d in (result.get("own") or {}).get("left_out", []) if d["id"] not in before]
        if dropped:
            out["left_out_now"] = dropped
        return out


class ToolError(Exception):
    """A tool input Claude can correct; returned to it as an error result."""


# -- summaries -------------------------------------------------------------------------------------


def money(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def summary(r: dict[str, Any]) -> dict[str, Any]:
    """What Claude needs to talk about a design, without the geometry."""
    d = r.get("dimensions") or {}
    checks = r.get("checks") or []
    spec = dict(r["spec"])
    # own parts and openings by id only: their anchors are long, and own_parts / openings below say what they are
    spec["custom"] = [c["id"] for c in spec.get("custom") or []]
    spec["cutouts"] = [c["id"] for c in spec.get("cutouts") or []]
    out: dict[str, Any] = {
        "title": r.get("title"),
        "product": r.get("product"),
        "spec": spec,
        "buildable": r["ok"],
        "dimensions_mm": {k.replace("_mm", ""): v for k, v in d.items()},
        "errors": r["errors"],
        "checks": {
            "failed": [{"title": c["title"], "summary": c["summary"], "fix": c.get("fix", "")}
                       for c in checks if c["status"] == "fail"],
            "warnings": [{"title": c["title"], "summary": c["summary"], "fix": c.get("fix", "")}
                         for c in checks if c["status"] == "warn"],
            "passed": sum(1 for c in checks if c["status"] == "pass"),
        },
        "measurements": [
            f"{m['label']}: {m['value_mm']:g} mm" + (f" ({m['note']})" if m.get("note") else "")
            for m in r.get("measurements", [])
        ],
        "cost_levels": [
            {"id": t["id"], "label": t["label"], "materials": t.get("materials", {}),
             "total": money(t.get("total")), "buildable": t.get("ok", False), "reason": t.get("reason", "")}
            for t in r.get("tiers", [])
        ],
    }
    prefs = r.get("preferences") or {}
    if prefs.get("active"):
        out["build_preferences"] = {
            "active": prefs["active"],
            "changed": [f"{c['label']}: {c['now_name'].lower()} instead of {c['was_name'].lower()}"
                        for c in prefs.get("changes", [])],
            "stays": [f"{k['label']}: {k['name'].lower()}. {k['note']}" for k in prefs.get("kept", [])],
        }
    if r.get("effort"):
        e = r["effort"]
        out["build"] = {"work_hours": e["work_h"], "drying_hours": e["drying_h"], "tools": e["tools"],
                        "note": e["note"]}
    if r.get("finish"):
        out["finish"] = r["finish"]["label"]
    if r.get("legs"):
        out["legs"] = [f"{g['label']} {g['where']} at x {g['x_mm']:g}, y {g['y_mm']:g}"
                       + (f", turned {g['yaw_deg']:g} deg" if g["yaw_deg"] else "") for g in r["legs"]]
    if r["spec"].get("columns", 1) not in (None, 1):
        out["columns"] = r["spec"]["columns"]
    if r["spec"].get("inside"):
        out["inside"] = r["spec"]["inside"]
    if r["spec"].get("fronts"):
        out["fronts_top_to_bottom"] = r["spec"]["fronts"]
    if r.get("layout"):
        # drawer sizes as built and the [min, max] that fit; shelf compartment heights top to bottom
        out["layout"] = r["layout"]
    if r["spec"].get("top_shape") not in (None, "rectangle"):
        out["top_shape"] = r["spec"]["top_shape"] + (
            f", {r['spec'].get('corner_radius_mm')} mm corners" if r["spec"]["top_shape"] == "rounded" else "")
    own_info = r.get("own") or {}
    mine = [p for p in r.get("parts", []) if p.get("custom")]
    if mine:
        out["own_parts"] = [f"{p['id']} {p['name']}: {p['length_mm']:g} x {p['width_mm']:g} x {p['thickness_mm']:g} mm "
                            f"{p['species_name'].lower()}" for p in mine]
    if r["spec"].get("cutouts"):
        out["openings"] = [f"{c['id']} in {c['part']}: {c.get('label') or c['shape']}" for c in r["spec"]["cutouts"]]
    if own_info.get("left_out"):
        out["left_out"] = [f"{d['name']} ({d['kind']} {d['id']}): {d['reason']}" for d in own_info["left_out"]]
    if r.get("hardware"):
        names = {o["id"]: o["name"] for h in r["hardware"] for o in h["options"]}
        out["fittings"] = [
            {"joint": h["joint"], "label": h["label"], "now": h["value"], "name": names.get(h["value"], h["value"]),
             "count": h["count"], "picked_by_person": h["picked"]}
            for h in r["hardware"]
        ]
    if r.get("thickness"):
        # boards whose thickness can be chosen (set_thickness): as built, as chosen, and what the shop sells
        out["board_thickness"] = {
            role: {"now_mm": o["now"], **({"chosen_mm": o["chosen"]} if o.get("chosen") else {}),
                   "sold_mm": o["offered"], "range_mm": o["range"]}
            for role, o in r["thickness"].items()
        }
    if r.get("purchase"):
        p = r["purchase"]
        out["price"] = {"currency": p["currency"], **{k: money(v) for k, v in p["totals"].items()}}
        out["build_steps"] = len(r.get("steps") or [])
    return out


def part_row(p: dict[str, Any]) -> dict[str, Any]:
    """One part for Claude: what it is, its wood and size, and the box it fills in the piece's frame."""
    row: dict[str, Any] = {
        "id": p["id"], "label": p["label"], "name": p["name"], "role": p["role"], "species": p["species_name"],
        "size_mm": f"{p['length_mm']:g} x {p['width_mm']:g} x {p['thickness_mm']:g}", "stock": p["stock_item"],
        "box_mm": {a: [round(c - s / 2, 1), round(c + s / 2, 1)] for a, c, s in zip("xyz", p["center"], p["size"])},
    }
    yaw = p.get("yaw_deg") or 0.0
    if yaw % 360:
        # a turned part: box_mm is its box before the turn; outer_box_mm is what it fills after it, and what a
        # new part's box touches when it is put against it
        c, s = abs(math.cos(math.radians(yaw))), abs(math.sin(math.radians(yaw)))
        hx = (c * p["size"][0] + s * p["size"][1]) / 2
        hy = (s * p["size"][0] + c * p["size"][1]) / 2
        row["yaw_deg"] = round(yaw, 1)
        row["outer_box_mm"] = {"x": [round(p["center"][0] - hx, 1), round(p["center"][0] + hx, 1)],
                               "y": [round(p["center"][1] - hy, 1), round(p["center"][1] + hy, 1)],
                               "z": row["box_mm"]["z"]}
    if p.get("custom"):
        row["own"] = True
    o = p.get("outline")
    if o:
        if o["shape"] != "rectangle":
            row["shape"] = o["shape"] + (f", {o['corner_radius_mm']:g} mm corners" if o["shape"] == "rounded" else "")
        if o["cutouts"]:
            row["openings"] = [f"{c['id']}: {c['label'] or c['shape']} {c['length_mm']:g}"
                               + ("" if c["shape"] == "round" else f" x {c['width_mm']:g}") + " mm"
                               for c in o["cutouts"]]
    return row


def details(r: dict[str, Any], section: str) -> Any:
    if section == "parts":
        return [part_row(p) for p in r.get("parts", [])]
    if section == "own":
        spec = r.get("spec") or {}
        own_info = r.get("own") or {}
        return {
            "parts": [{"id": c["id"], "name": c["name"], "material": c["material"], "carries": c["carries"],
                       "joints": c["joints"],
                       "placed": next((i.get("notes", []) for i in own_info.get("parts", []) if i["id"] == c["id"]),
                                      None)}
                      for c in spec.get("custom", [])],
            "openings": spec.get("cutouts", []),
            "left_out": own_info.get("left_out", []),
        }
    if section == "checks":
        return [
            {k: c.get(k) for k in ("rule", "title", "status", "summary", "measured", "limit", "fix", "source")}
            for c in r.get("checks", [])
        ]
    if section == "shopping":
        p = r.get("purchase")
        if not p:
            return {"error": "No shopping list while a check fails or the inputs are invalid."}
        return {
            "shops": p.get("shops"), "currency": p["currency"], "totals": p["totals"],
            "lines": [{"name": ln["name"], "qty": ln["qty"], "total": ln["total"], "shop": ln.get("shop"),
                       "uses": ln.get("uses", "")} for ln in p["lines"]],
            "cuts": p.get("cuts"), "notes": p.get("notes", []),
        }
    if section == "steps":
        steps = r.get("steps")
        if not steps:
            return {"error": "No build manual while a check fails or the inputs are invalid."}
        return [{"n": i + 1, "title": s["title"], "summary": s["summary"], "tools": s.get("tools", []),
                 "items": s["items"], **({"drill": [_drill_line(d) for d in s["drill"]]} if s.get("drill") else {})}
                for i, s in enumerate(steps)]
    raise ToolError(f"Unknown section {section}")


def _drill_line(d: dict[str, Any]) -> str:
    """A drill-plan row as one line: what, how many, where, size."""
    return Drill(**d).text()


def _pc(entry: dict[str, Any]) -> dict[str, str]:
    """An option's pros and cons, only where the catalog states them."""
    return {k: entry[k] for k in ("pros", "cons") if entry.get(k)}


def options_overview(cat: Catalog, option: str | None = None) -> dict[str, Any]:
    """Products, styles, limits and presets. With `option`, only that style."""
    from ..api import catalog_json  # api imports this package lazily; keep the cycle out of import time

    c = catalog_json(cat)
    marks = {m["size_mark"]: m for m in c["size_marks"]}
    products = []
    for p in c["products"]:
        opts = []
        for o in (x for x in c["options"] if x["product"] == p["id"] and option in (None, x["id"])):
            thick = {k: v["thickness"] for k, v in o["roles"].items() if v.get("thickness")}
            opts.append({
                "id": o["id"], "name": o["name"], "tagline": o["tagline"], "pros": o["pros"], "cons": o["cons"],
                "tools_needed": o["tool_tier"],
                # every input the style takes, with its [min, max] where it has one (fronts: see below)
                "controls": {k: o["limits"].get(k) for k in o["controls"]},
                **({"fronts": [f["id"] for f in o["fronts"]],
                    "fronts_compared": {f["id"]: _pc(f) for f in o["fronts"]}} if o.get("fronts") else {}),
                **({"drawer_align": {a["id"]: _pc(a) for a in c["drawers"]["aligns"]}}
                   if "drawer_align" in o["controls"] else {}),
                **({"drawer_insert": {i["id"]: _pc(i) for i in c["drawers"]["inserts"]}}
                   if "drawer_insert" in o["controls"] else {}),
                # drawers on the back and the ends: set with set_drawers
                **({"drawer_sides": {x["id"]: _pc(x) for x in c["drawers"]["sides"]}}
                   if "drawer_banks" in o["controls"] else {}),
                # boards whose thickness a person may choose, with the range: set with set_thickness
                **({"board_thickness_mm": thick} if thick else {}),
                **({"shapes": o["shapes"]} if o.get("shapes") else {}),
                **({"round_diameter_mm": o["round_limits"]} if o.get("round_limits") else {}),
                **({"lid": o["lid"]} if o.get("lid") else {}),
                # columns side by side and what sits behind doors: set with set_storage
                **({"behind_doors": [i["id"] for i in o["inside"]]} if o.get("inside") else {}),
                # a wall shelf: the wall, the height and the load, set with set_wall
                **({"walls": {w["id"]: f"{w['label']}: {w['plug']}, {w['load_n']} N per plug" for w in c["walls"]},
                    "shelf_loads": {x["id"]: f"{x['label']}, {x['kg_per_m']} kg per metre" for x in c["shelf_loads"]}}
                   if "wall" in o["controls"] else {}),
                # a play tray on the top: set with set_play_top
                **({"play_top": {k["id"]: _pc(k) for k in o["tray"]["kinds"]},
                    "rim_heights_mm": o["tray"]["rim_heights_mm"]} if o.get("tray") else {}),
                # fittings to pick per joint (the hardware input): the first is the cost level's default
                **({"fittings": {
                    joint: [{"id": i, "name": cat.connections[i].short or cat.connections[i].connection,
                             "about": cat.connections[i].blurb, **_pc(cat.connections[i].model_dump())}
                            for i in ids]
                    for joint, ids in o["hardware"].items()
                }} if o.get("hardware") else {}),
                "size_marks": [
                    {"size_mark": s, "who": marks.get(s, {}).get("age_indication") or o["heights"][str(s)]["label"],
                     "height_mm": o["heights"][str(s)]["height_mm"]}
                    for s in o["size_marks"]
                ],
                "defaults": o["defaults"],
                "presets": o["presets"],
            })
        if opts:
            products.append({"id": p["id"], "name": p["name"], "blurb": p["blurb"], "options": opts,
                             **({"note": "Each style is a different piece: switching starts from its own sizes."}
                                if p.get("pieces") else {})})
    return {
        "products": products,
        "cost_levels": [{"id": t["id"], "label": t["label"], "pitch": t["pitch"]} for t in c["tiers"]],
        # for every piece: set with set_finish; the first is the default
        "finishes": [{"id": f["id"], "label": f["label"], "about": f["blurb"], **_pc(f)} for f in c["finishes"]],
        "units": "millimetres",
    }


# -- tool definitions ------------------------------------------------------------------------------

VIEWS = ["3d", "front", "side", "top"]
SECTIONS = ["parts", "own", "checks", "shopping", "steps"]
FRAME = (
    "Coordinates are millimetres in the piece's frame: x from left to right, y from front (negative) to back, z up "
    "from the floor; x = 0, y = 0 is the middle of the footprint. get_design_details parts gives every part's box "
    "(box_mm: x, y, z as [from, to]); a turned part also gives yaw_deg and outer_box_mm, the box it fills after the "
    "turn, which is what a new part touches when it is put against it."
)


def own_part_schema(cat: Catalog) -> dict[str, Any]:
    conns = cat.custom_parts.get("connections", {})
    species = [s.id for s in cat.materials.species]
    pair = {"type": "array", "items": {"type": "number"}, "description": "[from, to] in mm"}
    return strict_object({
        "id": {"type": "string", "description": "Short id, lowercase letters, digits and dashes (e.g. lower-shelf). "
                                                "An existing id replaces that part."},
        "name": {"type": "string", "description": "What the person calls it, e.g. 'Lower shelf'."},
        "material": {"type": "string", "enum": ["board", "timber"],
                     "description": "board: a glued solid-wood panel 18-28 mm (shelves, panels, edges); timber: a "
                                    "planed batten or square (stretchers, rails, cleats, posts)."},
        "box_mm": strict_object({"x": pair, "y": pair, "z": pair}),
        "joints": {
            "type": "array",
            "items": strict_object({
                "to": {"type": "string", "description": "Id of a part it touches over a face."},
                "connection": {"type": "string", "enum": ["auto", *conns]},
            }),
            "description": "What it is fixed to: parts its box touches over a face, each with a connection (auto: "
                           "the designer picks one it can be fitted with). [] fixes it to every part it touches, "
                           "with `connection`.",
        },
        "connection": {"type": "string", "enum": ["auto", *conns],
                       "description": "Connection for joints found automatically. auto (best): dowels into the parts "
                                      "it rests on or that one face meets, steel angles where it sits between parts."},
        "carries": {"type": "string", "enum": ["nothing", "storage", "lean", "sitting"],
                    "description": "What it carries, for the strength checks: nothing, storage (toys, books), lean "
                                   "(a hand or forearm, like a top) or sitting (a child sits or stands on it)."},
        "species": {"type": "string", "enum": ["auto", *species],
                    "description": "Wood species; auto takes the wood of the part it is most like."},
        "shape": {"type": "string", "enum": list(SHAPES),
                  "description": "Boards only: rectangle for most parts; rounded, round or oval."},
        "corner_radius_mm": {"type": "number", "description": "Corner radius of a rounded board; 0 for the default."},
        "yaw_deg": {"type": "number",
                    "description": "Turn about the vertical axis through the box's centre, degrees counter-clockwise "
                                   "seen from above; box_mm is the box before the turn. 0 for none."},
        "repeat": strict_object({
            "kind": {"type": "string", "enum": ["none", "ring", "row"]},
            "count": {"type": "integer", "description": "How many in all, the part itself included (2-12)."},
            "center_mm": {"type": "array", "items": {"type": "number"},
                          "description": "ring: [x, y] it turns round, usually [0, 0]."},
            "step_mm": {"type": "array", "items": {"type": "number"},
                        "description": "row: [dx, dy, dz] from one copy to the next."},
        }),
        "note": {"type": "string", "description": "Under 8 words, shown on the 3D view."},
    })


def play_top_schema(cat: Catalog) -> dict[str, Any]:
    """set_play_top's input: the tray kinds and rim heights the catalog offers, with keep values like
    update_design's. Not strict: the strict tools share one grammar that is close to the API's size limit."""
    t = next((o.design for o in cat.options.values() if o.design and "tray" in o.design.controls), None)
    p = t.params.get("tray", {}) if t else {}
    lo, hi = t.limits.get("tray_compartments", (0, 6)) if t else (0, 6)
    presets = list(p.get("rim_heights_mm") or (40, 55))
    rim = t.limits.get("rim_height_mm", (min(presets), max(presets))) if t else (min(presets), max(presets))
    return strict_object({
        "tray": {"type": "string", "enum": ["keep", *(p.get("kinds") or ("none", "rim", "lid"))]},
        "compartments": {"type": "integer",
                         "description": f"{lo}-{hi} at the ends of the tray, left end first; 0 for none, -1 keeps."},
        "rim_height_mm": {"type": "integer", "minimum": 0, "maximum": rim[1],
                          "description": f"{rim[0]}-{rim[1]} mm, 0 keeps. The shop's strips are "
                                         f"{' and '.join(str(h) for h in presets)} mm high; any height between is "
                                         "sawn down from the next higher strip."},
        "note": {"type": "string", "description": "Under 8 words, shown on the 3D view."},
    })


def play_top_changes(session: DesignSession, args: dict[str, Any]) -> SpecChanges:
    """set_play_top's input as a change to the design; only a style with a play tray takes it."""
    option = session.current()["spec"]["option"]
    t = session.cat.options[option].design
    if t is None or "tray" not in t.controls:
        offered = [o.id for o in session.cat.options.values() if o.design and "tray" in o.design.controls]
        raise ToolError(f"{option} has no play tray. Switch to {' or '.join(offered)} with update_design first.")
    tray, n, rim = args.get("tray"), args.get("compartments"), args.get("rim_height_mm")
    changes = SpecChanges(tray=None if tray == "keep" else tray,
                          tray_compartments=None if n is None or n < 0 else n,
                          rim_height_mm=rim or None)
    # the rim is cut from straight strips: a tray on a rounded or round top makes it rectangular again
    if (changes.tray or session.spec.tray or "none") != "none" and (session.spec.top_shape or "rectangle") != "rectangle":
        changes.top_shape = "rectangle"
    return changes


def storage_schema(cat: Catalog) -> dict[str, Any]:
    """set_storage's input: columns, and fronts and contents column by column, with keep values like
    update_design's. Not strict (see play_top_schema)."""
    from ..spec import INSIDE

    hi = max((o.design.limits["columns"][1] for o in cat.options.values()
              if o.design and "columns" in o.design.limits), default=3)
    column = lambda kinds, what: {
        "type": "array", "description": what,
        "items": {"type": "array", "items": {"type": "string", "enum": list(kinds)}},
    }
    return strict_object({
        "columns": {"type": "integer",
                    "description": f"Columns side by side (1-{hi}), with an upright divider between two. 0 keeps."},
        "fronts": column(FRONT_KINDS, "One list per column, left to right; each lists the fronts of its "
                                      "compartments top to bottom (shelves - 1 entries). One list alone "
                                      "applies to every column. [] keeps."),
        "inside": column(INSIDE, "Laid out like fronts: what each compartment holds behind its doors. none; "
                                 "1-4 loose shelves on pins (behind doors only); rail (a clothes rail). [] keeps."),
        "note": {"type": "string", "description": "Under 8 words, shown on the 3D view."},
    })


def storage_changes(session: DesignSession, args: dict[str, Any]) -> SpecChanges:
    """set_storage's input as a change to the design: lists per column become the spec's flat lists."""
    from ..spec import pack_columns, per_column

    spec = session.current()["spec"]
    t = session.cat.options[spec["option"]].design
    assert t is not None
    if "fronts" not in t.controls and "columns" not in t.controls:
        offered = [o.id for o in session.cat.options.values() if o.design and "columns" in o.design.controls]
        raise ToolError(f"{spec['option']} has no columns or fronts. Switch to one of {', '.join(offered)} with "
                        "update_design first.")
    args = {**args, "columns": args.get("columns") or None, "fronts": args.get("fronts") or None,
            "inside": args.get("inside") or None}
    if args["columns"] is not None and "columns" not in t.controls:
        raise ToolError(f"{spec['option']} has one column; it cannot be divided.")
    if args.get("inside") and "inside" not in t.controls:
        raise ToolError(f"{spec['option']} takes nothing behind its doors (no loose shelves, no clothes rail).")
    cols = args.get("columns") or spec.get("columns") or 1
    rows = max(0, (spec.get("shelves") or 2) - 1)

    def flat(key: str, fill: str) -> list[str] | None:
        given = args.get(key)
        if given is None:
            if args.get("columns") in (None, spec.get("columns") or 1):
                return None
            # another number of columns: what was set column by column no longer lines up; keep the first column's
            return per_column(spec.get(key), rows, spec.get("columns") or 1, fill)[0] if spec.get(key) else None
        if len(given) not in (1, cols):
            raise ToolError(f"{key}: give one list for every column ({cols}), or one list for all of them.")
        bad = [c for c in given if len(c) != rows]
        if bad:
            raise ToolError(f"{key}: each column has {rows} compartments (shelves - 1), top to bottom; got {len(bad[0])}.")
        return pack_columns([list(c) for c in (given if len(given) == cols else given * cols)])

    changes = SpecChanges(columns=args.get("columns"), fronts=flat("fronts", "open"), inside=flat("inside", "none"))
    if changes.fronts is not None and changes.inside is None and spec.get("inside"):
        # contents stay where their doors stay; the design drops them where a front is no longer doors
        changes.inside = pack_columns(per_column(spec["inside"], rows, cols, "none")) if (
            args.get("columns") in (None, spec.get("columns") or 1)) else None
    return changes


def legs_schema() -> dict[str, Any]:
    """set_legs' input. Not strict (see play_top_schema)."""
    return strict_object({
        "pattern": {"type": "string", "enum": ["corners", "ring", "sides", "free"]},
        "count": {"type": "integer",
                  "description": "ring: 3-8 legs; sides: 4, 6 or 8 (half along each long side); 0 otherwise."},
        "start_deg": {"anyOf": [{"type": "number"}, {"type": "null"}],
                      "description": "ring only: where the first leg stands, degrees counter-clockwise from the right "
                                     "end (-90 is the front); null keeps the front open between two legs."},
        "positions_mm": {"type": "array", "items": {"type": "array", "items": {"type": "number"}},
                         "description": "free only: each leg centre [x, y] in mm from the top's centre (x to the "
                                        "right, y to the back), 3 to 8 of them; [] otherwise."},
        "note": {"type": "string", "description": "Under 8 words, shown on the 3D view."},
    })


def legs_changes(session: DesignSession, args: dict[str, Any]) -> SpecChanges:
    option = session.current()["spec"]["option"]
    t = session.cat.options[option].design
    if t is None or t.generator not in LEG_LAYOUT_GENERATORS:
        offered = [o.id for o in session.cat.options.values() if o.design and o.design.generator in LEG_LAYOUT_GENERATORS]
        raise ToolError(f"{option} stands on panels, not legs. Styles with legs: {', '.join(offered)}.")
    pattern = args.get("pattern")
    data: dict[str, Any] = {"pattern": pattern}
    if pattern in ("ring", "sides"):
        data["count"] = args.get("count")
    if pattern == "ring" and isinstance(args.get("start_deg"), (int, float)):
        data["start_deg"] = args["start_deg"]
    if pattern == "free":
        data["positions_mm"] = args.get("positions_mm") or []
    try:
        lay = LegLayout.model_validate(data)
    except ValidationError as e:
        raise ToolError("INVALID_INPUT: " + "; ".join(err["msg"] for err in e.errors())) from e
    return SpecChanges(legs=lay.model_dump())


DRAWER_SIDES = ("front", "back", "left", "right")


def drawers_schema(cat: Catalog) -> dict[str, Any]:
    """set_drawers' input. Not strict (see play_top_schema)."""
    aligns = list(cat.drawer_options.get("aligns", {}))
    inserts = list(cat.drawer_options.get("inserts", {}))
    return strict_object({
        "sides": {
            "type": "array",
            "description": "Only the sides to change; sides left out keep their drawers.",
            "items": strict_object({
                "side": {"type": "string", "enum": list(DRAWER_SIDES)},
                "count": {"type": "integer", "description": "Drawers on that side, side by side; 0 removes them."},
                "width_mm": {"type": "integer", "description": "Width of each front; 0 keeps it, -1 = as wide as fits."},
                "align": {"type": "string", "enum": ["keep", *aligns],
                          "description": "Where they sit along that side. left and right as the piece is seen from "
                                         "the front; on an end, left = towards the front, right = towards the back."},
                "depth_mm": {"type": "integer",
                             "description": "How far the drawers reach in from their front face; 0 keeps it, -1 = as "
                                            "deep as fits (half way when the opposite side has drawers too)."},
            }),
        },
        "height_mm": {"type": "integer", "description": "Front height for every drawer, from the aprons' height up "
                                                        "(taller ones hang below); 0 keeps it, -1 = as high as the aprons."},
        "insert": {"type": "string", "enum": ["keep", *inserts], "description": "Loose dividers in every drawer."},
        "note": {"type": "string", "description": "Under 8 words, shown on the 3D view."},
    })


def drawers_changes(session: DesignSession, args: dict[str, Any]) -> SpecChanges:
    """set_drawers' input as a change: the front's drawers go to the drawers fields, the others to drawer_banks."""
    spec = session.current()["spec"]
    option = spec["option"]
    t = session.cat.options[option].design
    if t is None or "drawer_banks" not in t.controls:
        offered = [o.id for o in session.cat.options.values() if o.design and "drawer_banks" in o.design.controls]
        raise ToolError(f"{option} has no drawers under a top. Styles with table drawers: {', '.join(offered)}. "
                        "A shelf's or cabinet's drawers are fronts (update_design fronts, set_storage).")
    data: dict[str, Any] = {}
    banks = {b["side"]: dict(b) for b in spec.get("drawer_banks") or []}
    for row in args.get("sides") or []:
        side = row.get("side")
        if side not in DRAWER_SIDES:
            raise ToolError(f"INVALID_INPUT: side must be one of {list(DRAWER_SIDES)}")
        count = row.get("count")
        if not isinstance(count, int) or count < 0:
            raise ToolError("INVALID_INPUT: count must be 0 or more")
        width, align, depth = row.get("width_mm", 0), row.get("align", "keep"), row.get("depth_mm", 0)
        if side == "front":
            data["drawers"] = count
            if width:
                data["drawer_width_mm"] = width
            if align != "keep":
                data["drawer_align"] = align
            if depth:
                data["drawer_depth_mm"] = depth
            continue
        if count == 0:
            banks.pop(side, None)
            continue
        b = banks.get(side, {"side": side})
        b["count"] = count
        for key, value, unset in (("width_mm", width, -1), ("depth_mm", depth, -1)):
            if value == unset:
                b.pop(key, None)
            elif value:
                b[key] = value
        if align == "center":
            b.pop("align", None)
        elif align != "keep":
            b["align"] = align
        banks[side] = b
    data["drawer_banks"] = [banks[s] for s in DRAWER_SIDES if s in banks]
    if args.get("height_mm"):
        data["drawer_height_mm"] = args["height_mm"]
    if args.get("insert") not in (None, "keep"):
        data["drawer_insert"] = args["insert"]
    return SpecChanges(**data)


def wall_schema(cat: Catalog) -> dict[str, Any]:
    """set_wall's input. Not strict (see play_top_schema)."""
    walls = [w["id"] for w in cat.walls.get("walls", [])]
    loads = [x["id"] for x in cat.walls.get("loads", [])]
    return strict_object({
        "wall": {"type": "string", "enum": ["keep", *walls],
                 "description": "What the wall is made of; it decides the plugs, the screws and what one plug holds."},
        "mount_height_mm": {"type": "integer",
                            "description": "Lowest edge above the floor (a board's underside, the box's bottom); 0 "
                                           "keeps it."},
        "supports": {"type": "integer",
                     "description": "Fixings: rods or brackets per board, plugs in the wall strip or cabinet hangers; "
                                    "-1 = the fewest that pass the checks (the default), 0 keeps it."},
        "shelf_load": {"type": "string", "enum": ["keep", *loads],
                       "description": "What goes on it: decides the load the sag and fixing checks use."},
        "note": {"type": "string", "description": "Under 8 words, shown on the 3D view."},
    })


def wall_changes(session: DesignSession, args: dict[str, Any]) -> SpecChanges:
    option = session.current()["spec"]["option"]
    t = session.cat.options[option].design
    if t is None or "wall" not in t.controls:
        offered = [o.id for o in session.cat.options.values() if o.design and "wall" in o.design.controls]
        raise ToolError(f"{option} stands on the floor. Wall shelves: {', '.join(offered)} (switch with update_design).")
    walls = [w["id"] for w in session.cat.walls.get("walls", [])]
    loads = [x["id"] for x in session.cat.walls.get("loads", [])]
    out = SpecChanges()
    if args.get("wall") not in (None, "keep"):
        if args["wall"] not in walls:
            raise ToolError(f"wall must be one of {walls}")
        out.wall = args["wall"]
    if args.get("shelf_load") not in (None, "keep"):
        if args["shelf_load"] not in loads:
            raise ToolError(f"shelf_load must be one of {loads}")
        out.shelf_load = args["shelf_load"]
    if isinstance(args.get("mount_height_mm"), int) and args["mount_height_mm"] > 0:
        out.mount_height_mm = args["mount_height_mm"]
    if isinstance(args.get("supports"), int) and args["supports"] != 0:
        out.supports = args["supports"]
    return out


def bed_changes(session: DesignSession, args: dict[str, Any]) -> SpecChanges:
    option = session.current()["spec"]["option"]
    t = session.cat.options[option].design
    if t is None or "headboard" not in t.controls:
        offered = [o.id for o in session.cat.options.values() if o.design and "headboard" in o.design.controls]
        raise ToolError(f"{option} is not a bed. Switch to {' or '.join(offered)} with update_design first.")
    if not isinstance(args.get("headboard"), bool):
        raise ToolError("headboard must be true or false")
    return SpecChanges(headboard=args["headboard"])


def within_choice(t: DesignTemplate, role: str, mm: Any) -> bool:
    """Whether a style lets a person choose the role's board thickness, and `mm` is inside that range."""
    base = t.roles.get(thickness_base(t, role))
    rng = base.thickness_choice_mm if base is not None else None
    return rng is not None and isinstance(mm, int) and rng[0] <= mm <= rng[1]


def thickness_roles(cat: Catalog) -> list[str]:
    """Every part role whose board thickness some style lets a person choose (fronts cut from the drawer-box
    board included)."""
    roles = {role for o in cat.options.values() if o.design
             for role in o.design.roles if o.design.roles[role].thickness_choice_mm is not None
             or thickness_base(o.design, role) != role}
    return sorted(roles)


def thickness_schema(cat: Catalog) -> dict[str, Any]:
    """set_thickness' input. Not strict (see play_top_schema)."""
    return strict_object({
        "boards": {
            "type": "array",
            "description": "Only the boards to change; roles left out keep their thickness.",
            "items": strict_object({
                "role": {"type": "string", "enum": ["all", *thickness_roles(cat)],
                         "description": "Which boards, by part role (the design summary's board_thickness lists "
                                        "the ones this piece lets a person choose); all = every one of them."},
                "thickness_mm": {"type": "integer",
                                 "description": "The thickness wanted; 0 = back to the style's own."},
            }),
        },
        "note": {"type": "string", "description": "Under 8 words, shown on the 3D view."},
    })


def thickness_changes(session: DesignSession, args: dict[str, Any]) -> SpecChanges:
    """set_thickness' input as a change: a thickness per role, None where it goes back to the style's own."""
    r = session.current()
    offers: dict[str, dict[str, Any]] = r.get("thickness") or {}
    if not offers:
        raise ToolError(f"{r['spec']['option']} has no board whose thickness can be chosen.")
    boards: dict[str, int | None] = {}
    for row in args.get("boards") or []:
        role, mm = row.get("role"), row.get("thickness_mm")
        if not isinstance(mm, int) or isinstance(mm, bool) or mm < 0:
            raise ToolError("INVALID_INPUT: thickness_mm must be a whole number of mm, 0 for the style's own")
        if role != "all" and role not in offers:
            raise ToolError(f"The thickness of the {str(role).replace('_', ' ')} cannot be chosen on this piece. Boards "
                            f"whose thickness can be chosen: {', '.join(offers)}.")
        for x in list(offers) if role == "all" else [role]:
            lo, hi = offers[x]["range"]
            if mm == 0:
                boards[x] = None
            elif lo <= mm <= hi:
                boards[x] = mm
            elif role != "all":
                raise ToolError(f"The {x.replace('_', ' ')} can be {lo}-{hi} mm thick; the shop sells this wood "
                                f"{', '.join(f'{v:g}' for v in offers[x]['offered'])} mm thick in this size.")
    if not boards:
        raise ToolError("Nothing to change: give boards with a role and thickness_mm inside the ranges in "
                        "board_thickness.")
    return SpecChanges(thickness=boards)


# -- choices shown as cards ------------------------------------------------------------------------

# The tools a card may stand for: each card is one change, written as that tool's input.
CHOICE_TOOLS = ("update_design", "set_finish", "set_legs", "set_drawers", "set_play_top", "set_storage", "set_bed",
                "set_wall", "set_thickness")
MAX_CHOICES = 6
DICT_FIELDS = ("hardware", "species", "thickness")  # compared and applied key by key
# How a card's picture is framed: handles close up on one front; hinges, runners and drawer dividers with
# the fronts open; a play tray or a top's shape from higher up.
FRONT_JOINTS = {"knob"}
OPEN_JOINTS = {"door_hinge", "drawer_runner"}
OPEN_FIELDS = {"drawer_insert"}
HIGH_FIELDS = {"tray", "tray_compartments", "rim_height_mm", "top_shape", "corner_radius_mm"}
WHOLE_FIELDS = {"finish", "tier", "species", "prefs"}  # material and finish show on every part


def changes_for(session: DesignSession, name: str, args: dict[str, Any]) -> SpecChanges:
    """One tool's input (any of CHOICE_TOOLS) as a change to the design. Fields left out keep their value."""
    if name == "update_design":
        try:
            return SpecChanges.model_validate(args)
        except ValidationError as e:
            raise ToolError(f"INVALID_INPUT: {e}") from e
    if name == "set_finish":
        ids = [f.id for f in session.cat.materials.finishes]
        if args.get("finish") not in ids:
            raise ToolError(f"finish must be one of {ids}")
        return SpecChanges(finish=args["finish"])
    if name == "set_legs":
        return legs_changes(session, args)
    if name == "set_drawers":
        return drawers_changes(session, args)
    if name == "set_play_top":
        return play_top_changes(session, args)
    if name == "set_storage":
        return storage_changes(session, args)
    if name == "set_bed":
        return bed_changes(session, args)
    if name == "set_wall":
        return wall_changes(session, args)
    if name == "set_thickness":
        return thickness_changes(session, args)
    raise ToolError(f"Unknown tool {name}")


def spec_patch(base: dict[str, Any], new: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """The fields `new` changes against `base`, and the values they had in `base` (a tap on the card again
    takes the change back). Fittings and species go key by key; None there removes a key."""
    patch: dict[str, Any] = {}
    revert: dict[str, Any] = {}
    for k, v in new.items():
        was = base.get(k)
        if v == was:
            continue
        if k in DICT_FIELDS and isinstance(v, dict) and isinstance(was, (dict, type(None))):
            old = was or {}
            keys = sorted(x for x in {*v, *old} if v.get(x) != old.get(x))
            patch[k] = {x: v.get(x) for x in keys}
            revert[k] = {x: old.get(x) for x in keys}
        else:
            patch[k] = v
            revert[k] = was
    return patch, revert


def picture(base: dict[str, Any], new: dict[str, Any], patch: dict[str, Any]) -> tuple[dict[str, Any], bool]:
    """How the browser frames a card's 3D picture: the parts the choice changes (none = the whole piece),
    the camera (persp, front or high) and whether drawers, doors and flaps stand open. Also whether any part
    or fitting changes at all."""
    before = {p["id"]: p for p in base.get("parts", [])}
    moving = {pid for m in new.get("movers", []) for pid in m["parts"]}
    changed: list[str] = []
    for p in new.get("parts", []):
        q = before.get(p["id"])
        if q is None or any(q.get(k) != p.get(k) for k in ("center", "size", "outline", "yaw_deg", "species")):
            changed.append(p["id"])
    was = {j["id"]: j["connection"] for j in base.get("joints", [])}
    kinds: set[str] = set()
    for j in new.get("joints", []):
        if was.get(j["id"]) == j["connection"]:
            continue
        kinds.add(j["kind"])
        # a fitting between a front and the carcass shows on the front (the door, not the side it hangs on)
        on_fronts = [pid for pid in j["parts"] if pid in moving] or j["parts"]
        changed += [pid for pid in on_fronts if pid not in changed]
    n = len(new.get("parts", []))
    boards = set(patch.get("thickness") or {})
    if boards and set(patch) == {"thickness"}:
        # a thicker board moves the parts around it too: point at the boards themselves
        mine = [p["id"] for p in new.get("parts", []) if p["role"] in boards]
        if mine and len(mine) <= 0.6 * n:
            return {"focus": mine, "view": "persp", "opened": False}, bool(changed)
    whole = not changed or len(changed) > 0.6 * n or bool(WHOLE_FIELDS & set(patch))
    view = "persp"
    if kinds and kinds <= FRONT_JOINTS and not whole:
        view = "front"
    if HIGH_FIELDS & set(patch):
        view = "high"
    opened = bool(kinds & OPEN_JOINTS or OPEN_FIELDS & set(patch))
    return {"focus": [] if whole else changed, "view": view, "opened": opened}, bool(changed)


def shape_of(patch: dict[str, Any]) -> list[str]:
    """Which inputs a patch sets (fittings and species by joint and role): cards of one kind share it."""
    return sorted(f"{k}.{x}" if isinstance(v, dict) else k for k, v in patch.items()
                  for x in (v if isinstance(v, dict) else [None]))


def glyph(cat: Catalog, new: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any] | None:
    """A drawn stand-in for the card's picture where the browser cannot render 3D: a handle, a colour, a wood."""
    for joint, cid in (patch.get("hardware") or {}).items():
        c = cat.connections.get(cid or "")
        if joint == "knob" and c is not None:
            return {"kind": "handle", "shape": c.params.get("shape", "knob"), "finish": c.params.get("finish", "wood")}
    finish = (new.get("finish") or {}).get("colour") if "finish" in patch else None
    if finish:
        return {"kind": "colour", "colour": finish}
    top = next((p for p in new.get("parts", []) if p["role"] in ("top", "seat")), None) or next(
        iter(new.get("parts", [])), None)
    return {"kind": "wood", "species": top["species"]} if top else None


def price_of(result: dict[str, Any]) -> float | None:
    p = result.get("purchase")
    return money(p["totals"].get("total")) if p else None


_SCHEMAS: dict[int, dict[str, Any]] = {}


def input_schemas(cat: Catalog) -> dict[str, Any]:
    if id(cat) not in _SCHEMAS:
        _SCHEMAS[id(cat)] = {t["name"]: t["input_schema"] for t in tool_definitions(cat)}
    return _SCHEMAS[id(cat)]


def choice_card(cat: Catalog, base: dict[str, Any], result: dict[str, Any], label: str, why: str = "") -> dict[str, Any]:
    """One choice as a card, without its id: the change against `base`, how to take it back, the built design
    for its picture, its price difference and failed checks, and how the browser frames it."""
    patch, revert = spec_patch(base["spec"], result["spec"])
    failed = [ch["title"] for ch in result.get("checks", []) if ch["status"] == "fail"]
    price, base_price = price_of(result), price_of(base)
    delta = None if price is None or base_price is None else money(price - base_price)
    frame, changed = picture(base, result, patch)
    # naming the fitting or finish the piece already has changes the spec, not the piece: the current one
    same_finish = (base.get("finish") or {}).get("id") == (result.get("finish") or {}).get("id")
    current = not patch or (not changed and same_finish and not delta)
    return {
        "label": label, "why": why, "patch": patch, "revert": revert, "spec": result["spec"], "current": current,
        "ok": bool(result["ok"]), "failed": failed[:2], "delta": delta,
        "currency": (result.get("purchase") or base.get("purchase") or {}).get("currency", "CHF"),
        **frame, "glyph": glyph(cat, result, patch),
    }


def frame_alike(cards: list[dict[str, Any]]) -> None:
    """A card that changes nothing it can point at (the current handle) is framed like the others in its set."""
    for card in cards:
        if card["focus"] or WHOLE_FIELDS & set(card["patch"]):
            continue
        keys = shape_of(card["patch"])
        like = next((o for o in cards if o["focus"] and shape_of(o["patch"]) == keys), None)
        if like is not None:
            card.update(focus=like["focus"], view=like["view"], opened=like["opened"])


def offer_choices(session: DesignSession, args: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """Build every choice beside the current design without taking it over: the cards for the browser (a
    `choices` event) and what Claude learns about them. A choice that does not build is left out with the
    reason; the same change twice is shown once."""
    base = session.current()
    if not base.get("parts"):
        raise ToolError("There is no built design to offer choices for yet: make one with update_design first.")
    raw = args.get("choices")
    if not isinstance(raw, list) or not raw:
        raise ToolError(f"choices needs 1 to {MAX_CHOICES} entries.")
    schemas = input_schemas(session.cat)
    cards: list[dict[str, Any]] = []
    told: list[dict[str, Any]] = []
    left_out: list[dict[str, str]] = []
    seen: dict[str, str] = {}
    now: str | None = None  # the card that is the design as it stands
    for i, c in enumerate(raw[:MAX_CHOICES]):
        label = str(c.get("label") or "").strip()[:40] if isinstance(c, dict) else ""
        try:
            if not isinstance(c, dict) or not label:
                raise ToolError("every choice needs a label")
            name, given = c.get("tool"), c.get("input")
            if name not in CHOICE_TOOLS:
                raise ToolError(f"tool must be one of {list(CHOICE_TOOLS)}")
            if not isinstance(given, dict):
                raise ToolError(f"input must be the {name} input, as an object")
            # only the fields the choice changes are given: the rest keep their value
            problems = [p for p in schema_errors(schemas[name], given) if not p.endswith(": missing")]
            if problems:
                raise ToolError("INVALID_INPUT: " + "; ".join(problems[:4]))
            result, notes = session.variant(changes_for(session, name, given))
        except ToolError as e:
            left_out.append({"label": label or f"choice {i + 1}", "reason": str(e)[:300]})
            continue
        if result["errors"] and not result.get("parts"):
            left_out.append({"label": label, "reason": "; ".join(result["errors"][:2])[:300]})
            continue
        card = choice_card(session.cat, base, result, label, str(c.get("why") or "").strip()[:160])
        key = json.dumps(card["patch"], sort_keys=True)
        if key in seen:
            left_out.append({"label": label, "reason": f"the same change as {seen[key]}"})
            continue
        seen[key] = label
        if card["current"] and now is not None:
            # a second card for the piece as it stands would be marked "now" too: one says it
            left_out.append({"label": label, "reason": f"builds the same piece as the design now ({now})"})
            continue
        if card["current"]:
            now = label
        cards.append({"id": f"c{len(cards) + 1}", **card})
        failed = [ch["title"] for ch in result.get("checks", []) if ch["status"] == "fail"]
        told.append({"label": label, "current": card["current"], "buildable": card["ok"],
                     "price_difference": card["delta"], "failed_checks": failed, **({"notes": notes} if notes else {})})
    frame_alike(cards)
    if not cards:
        raise ToolError("None of the choices could be shown: "
                        + "; ".join(f"{d['label']}: {d['reason']}" for d in left_out))
    event = {"type": "choices", "id": uuid.uuid4().hex[:10], "question": str(args.get("question") or "").strip()[:90],
             "choices": cards}
    reply: dict[str, Any] = {
        "shown": len(cards), "choices": told,
        "note": "The person sees these as cards with a 3D picture of each and taps one to apply it; nothing has "
                "changed yet. Their pick arrives with their next message.",
    }
    if left_out:
        reply["left_out"] = left_out
    return event, reply


def tool_connections_text(cat: Catalog) -> str:
    return "; ".join(f"{cid} ({cat.connections[cid].connection.lower()}): {c.get('use', '')}"
                     for cid, c in cat.custom_parts.get("connections", {}).items())


def room_schema(cat: Catalog) -> dict[str, Any]:
    """set_room's input. Every field is present, like the other tools: 0 and keep leave a value as it is."""
    limits = cat.room.get("limits", {})

    def size(key: str, what: str) -> dict[str, Any]:
        lo, hi = limits.get(key, (0, 100_000))
        return {"type": "integer", "description": f"{what}, {lo} to {hi}; 0 keeps it."}

    def pick(key: str, extra: list[str] = ()) -> dict[str, Any]:
        return {"type": "string", "enum": ["keep", *extra, *[x["id"] for x in cat.room.get(key, [])]]}

    return strict_object({
        "width_mm": size("width_mm", "Length of the wall the piece stands at"),
        "depth_mm": size("depth_mm", "From that wall to the wall opposite"),
        "height_mm": size("height_mm", "Floor to ceiling"),
        "place": pick("places", ["auto"]),
        "floor": pick("floors"),
        "walls": {**pick("walls"), "description": "Wall paint."},
        "show": {"type": "boolean", "description": "false hides the room again."},
    })


def set_room(session: DesignSession, args: dict[str, Any]) -> dict[str, Any]:
    """Change the room (the values not kept), show it in the browser and say how the piece fits."""
    base = session.room or resolve(None, session.cat)
    given = {k: v for k, v in args.items() if k in RoomSettings.model_fields and k != "on" and v not in (0, "keep")}
    room = resolve({**base, **given, "on": args.get("show", True) is not False}, session.cat)
    clamped = [k for k in ("width_mm", "depth_mm", "height_mm") if k in given and abs(given[k] - room[k]) >= 10]
    session.room = room
    session.on_event({"type": "room", "room": room})
    state = session.room_state() or {}
    out: dict[str, Any] = {"shown": room["on"], **state}
    if clamped:
        limits = session.cat.room.get("limits", {})
        out["notes"] = [f"{k} kept inside {limits[k][0]}..{limits[k][1]} mm" for k in clamped]
    return out


def tool_definitions(cat: Catalog) -> list[dict[str, Any]]:
    """Tools for the lead designer. Strict schemas; inputs stream as they are generated."""
    tools = [
        {
            "name": "list_options",
            "description": (
                "List what can be built: products (play table, desk, table, bench, stool, shelf, cabinet, bed), their "
                "styles (option ids), "
                "the sizes each allows, size marks with heights, presets and the cost levels. Call it before "
                "the first design in a conversation."
            ),
            "input_schema": strict_object({}),
        },
        {
            "name": "update_design",
            "description": (
                "Create or change the design shown in the 3D view. Set the fields to change; null (top_shape: "
                "keep, corner_radius_mm: 0) keeps the current value. Returns the new design's summary: whether it is buildable, which safety "
                "and stability checks fail or warn (with fixes), measurements and the price per cost level. "
                "If inputs are out of range nothing changes and the errors say why."
            ),
            "input_schema": strict_object({
                **spec_fields(cat),
                "note": {"type": "string", "description": "Under 8 words, shown on the 3D view, e.g. 'Desk for two screens'."},
            }),
        },
        {
            "name": "get_design_details",
            "description": "Read one section of the current design: parts (sizes, wood and the box each fills), own "
                           "(your own parts and openings, and any left out with the reason), checks (all results), "
                           "shopping (lines, cuts, totals) or steps (the build manual).",
            "input_schema": strict_object({"section": {"type": "string", "enum": SECTIONS}}),
        },
        {
            "name": "show_in_3d",
            "description": (
                "Point the user's 3D view: camera angle, exploded or assembled, drawers, doors and flaps open or "
                "closed, parts to highlight (part ids from get_design_details parts) and optionally one build step "
                "(1-based) to show."
            ),
            "input_schema": strict_object({
                "view": {"type": "string", "enum": VIEWS},
                "exploded": {"type": "boolean"},
                "opened": {"type": "boolean", "description": "Show drawers, doors, flaps and a lid open."},
                "highlight": {"type": "array", "items": {"type": "string"}},
                # a plain integer, not nullable: strict schemas allow 16 union-typed fields per request
                "step": {"type": "integer", "description": "Build step to show (1-based), or 0 for the whole piece."},
            }),
        },
        {
            "name": "add_part",
            "description": (
                "Design a part of your own for this piece when no input of the style gives what the person wants: a "
                "low shelf between the legs, stretchers, a raised rim, a cleat, a riser, a divider. Give the box it "
                "fills; it is cut from stocked solid wood (the box snaps to a stocked board thickness or timber "
                "section), joined to the parts it touches, and runs through every check, the shopping list, the 3D "
                "view and the build guide. Its sides follow the faces they lie on, so it adapts when the piece "
                "changes size. It is refused, with the reason, if it would hang in the air, run into a part or a "
                "moving drawer, or no stock fits. Arrange freely: yaw_deg sets it at an angle, and repeat makes "
                "copies in a ring (a stretcher between two legs, repeated round the ring, joins every pair of "
                "neighbouring legs) or in a row (slats, shelves, dividers); each copy is fixed to what it touches in "
                "its own place and checked like the first. " + FRAME + " Connections: " + tool_connections_text(cat)
            ),
            "input_schema": own_part_schema(cat),
        },
        {
            "name": "add_opening",
            "description": (
                "Saw an opening through a board part (the top, a shelf, an own board): a cable outlet, a hole a toy "
                "tub hangs in, a hand hole. Round (length_mm is the diameter) or rect with rounded corners. "
                "center_mm is the opening's middle in the piece's frame; the value across the board's thickness is "
                "ignored (the middle of a board is the middle of its box_mm). Openings keep wood to the edge and to "
                "the fittings under the board; openings a child's head fits through get a warning. An existing id "
                "replaces that opening. " + FRAME
            ),
            "input_schema": strict_object({
                "id": {"type": "string", "description": "Short id, e.g. cable-outlet."},
                "part": {"type": "string", "description": "Id of the board to cut, e.g. top."},
                "shape": {"type": "string", "enum": ["round", "rect"]},
                "center_mm": strict_object({
                    "x": {"type": "number"}, "y": {"type": "number"}, "z": {"type": "number"},
                }),
                "length_mm": {"type": "number", "description": "Diameter, or the size along the board's length."},
                "width_mm": {"type": "number", "description": "rect: the size across the board; 0 for round."},
                "corner_radius_mm": {"type": "number",
                                     "description": "rect: corner radius, at least 10 mm; 0 for the default."},
                "label": {"type": "string", "description": "What it is for, e.g. 'Cable outlet'."},
                "note": {"type": "string", "description": "Under 8 words, shown on the 3D view."},
            }),
        },
        {
            "name": "set_play_top",
            "description": (
                "Play tables in the Frame style (PT-A, rectangle top): a play tray on the top, in the manner of a "
                "3-in-1 play table. tray: none; rim (strips standing round the edge keep pencils, marbles and "
                "puzzle pieces on the table); or lid (the rim plus a lid in two light halves resting on it: lift it "
                "off to play, put it back for a flat table, and an unfinished puzzle stays underneath; the table is "
                "then built a little lower so the play surface and the lid top both suit the size mark). "
                "compartments: storage at the ends of the tray for pencils and small toys, left end first. "
                "rim_height_mm: the rim above the top. keep, -1 and 0 keep the current value. Returns the design "
                "summary like update_design."
            ),
            "input_schema": play_top_schema(cat),
        },
        {
            "name": "set_storage",
            "description": (
                "Shelves and cabinets (styles that list columns or fronts in their controls): divide the piece into "
                "columns side by side, give each column its own fronts, and say what sits behind doors. A divider "
                "also shortens what a shelf spans, which is the fix when a wide piece fails the shelf sag check. "
                "Example, a wardrobe with 2 columns and 2 compartments each: fronts [[doors, doors]], inside "
                "[[none, rail], [none, 3]] hangs clothes on the left and puts three shelves on the right. 0 and [] "
                "keep the current value. Set the number of shelves and compartment heights with update_design "
                "first. Returns the design summary like update_design."
            ),
            "input_schema": storage_schema(cat),
        },
        {
            "name": "set_drawers",
            "description": (
                "Drawers under the top of a framed table, play table or desk (styles that list drawer_banks in their "
                "controls), on any side: the front, the back (the other long side) and either end (the short sides). "
                "Each side has its own count, front width, position along it and depth (how far the drawers reach in). "
                "Drawers from opposite sides meet inside the frame: each reaches about half way (a cross rail between "
                "them stops them; back-to-back drawers whose openings line up share their bearers). Steel runners "
                "need a minimum depth, so on a shallow top front-and-back drawers may only fit on wooden strip runners "
                "(the result's error names the depth that fits and the alternatives). Drawers at the ends of a frame "
                "with drawers on its long sides too stay short, with a rail behind them, and the long sides' drawers "
                "sit between those rails. Back drawers need free floor behind the piece, so they suit a table that "
                "stands free. Only the sides given change. Returns the design summary like update_design; its "
                "layout.sides gives per side the widths and depths that fit."
            ),
            "input_schema": drawers_schema(cat),
        },
        {
            "name": "set_legs",
            "description": (
                "Where the legs stand, for styles with legs (framed tables, desks, benches and stools, and the "
                "screw-on-leg style): corners (the style's own, one in each corner); ring (count legs spread evenly "
                "around the top: 5 or 6 under a round table); sides (count legs in two rows along the long edges, "
                "so a long top gets legs in the middle); free (positions_mm: a leg centre wherever you choose). In "
                "a framed style an apron joins each pair of neighbouring legs, so every leg must stand on the "
                "outside of the ring; the apron ends are sawn at a small angle and glued with dowels (corner "
                "brackets only fit square corners). Screw-on legs can stand anywhere under the top. A style that "
                "leaves out round or oval tops for its corner legs takes them with a ring: the tip checks decide. "
                "Drawers and the play tray need the corner legs. Stability: the feet's outline is what the tip "
                "checks use, so three legs tip most easily (a round top reaches far past the line between two of "
                "them), more legs or legs further out steady it, and legs in the middle of a long side shorten the "
                "span the top has to carry. Returns the design summary like update_design, with each leg's place."
            ),
            "input_schema": legs_schema(),
        },
        {
            "name": "set_wall",
            "description": (
                "Wall shelves (styles WS-*), fixed straight to the wall with nothing on the floor: the wall it goes "
                "on, how high it hangs, how many fixings carry it and what goes on it. Ask what the wall is made of "
                "when the person has not said (knock: hollow sounds like plasterboard; drill dust: grey = concrete, "
                "red = brick, white = plasterboard or aerated concrete) and say which wall you assumed until then. "
                "The wall decides the plug (fischer DuoPower in masonry, a DuoTec cavity anchor in plasterboard), "
                "the screw and what one plug holds: hidden rods only go into concrete or solid brick, cabinet "
                "hangers not into plasterboard or aerated concrete. Fixings default to the fewest that pass the "
                "wall-fixing (FR-12) and sag (FR-06) checks. The fixing itself (hidden rods or brackets for boards, "
                "French cleat or cabinet hangers for the box) is the hardware pick 'mount' in update_design. A front "
                "edge lower than 1400 mm is within a child's reach: SF-18 warns when a child hanging on it would "
                "overload the fixings. Returns the design summary like update_design."
            ),
            "input_schema": wall_schema(cat),
        },
        {
            "name": "set_bed",
            "description": "Beds: headboard true makes the head panel stand up behind the pillow, false keeps both "
                           "ends as low as the side rails. Mattress size and frame height go through update_design "
                           "(length_mm, width_mm, height_mm).",
            "input_schema": strict_object({"headboard": {"type": "boolean"}}),
        },
        {
            "name": "set_finish",
            "description": (
                "The finish on the wood, for any piece: clear hardwax oil (the default; the wood shows) or a satin "
                "paint in one of the listed colours (covers the grain; needs a primer). It changes the 3D view, the "
                "shopping list and the finishing step of the build guide. list_options gives each finish's pros "
                "and cons. A colour that is not listed: take the nearest and say that the colour centre mixes "
                "any tone of the same lacquer."
            ),
            "input_schema": strict_object({"finish": {"type": "string",
                                                      "enum": [f.id for f in cat.materials.finishes]}}),
        },
        {
            "name": "set_thickness",
            "description": (
                "How thick the boards are, for any piece whose design summary lists board_thickness: the top, the "
                "sides, the shelves, the fronts and so on, each by its part role. A thicker board is stiffer (a "
                "shelf sags less, a top feels solid) and heavier and costs more; a thinner one is lighter and "
                "cheaper. Only thicknesses the shop sells in that wood and size are built: another one gives the "
                "nearest board, and the check 'Chosen board thickness' says so (board_thickness gives the sold "
                "ones: offer those). Screws, dowel and drill depths, the shopping list, the 3D view and the build "
                "guide follow the board. Doors on cup hinges need fronts 26 mm thick or less, hidden rods a board "
                "26 mm or more. 0 takes a role back to the style's own thickness. Returns the design summary like "
                "update_design."
            ),
            "input_schema": thickness_schema(cat),
        },
        {
            "name": "remove_own",
            "description": "Take out one of your own parts or openings by its id. Parts fixed only to it are left out "
                           "and named.",
            "input_schema": strict_object({"id": {"type": "string"}}),
        },
        {
            "name": "note_wish",
            "description": (
                "Record a wish you could not fully meet with these tools (a material, mechanism, shape or product "
                "the configurator does not have), and what you built instead. The owner reads these to decide what "
                "to add next. Call it once per wish, after building the closest design."
            ),
            "input_schema": strict_object({
                "wish": {"type": "string", "description": "What the person wanted, in a few words."},
                "closest": {"type": "string", "description": "What you built instead, in a few words."},
            }),
        },
        {
            "name": "offer_choices",
            "description": (
                "Show the person a few choices as cards in the chat, each with a small 3D picture of their own "
                "piece with that choice applied, its price difference and whether it passes the checks; a tap "
                "applies one (nothing changes until then, and a second tap takes it back). Use it for decisions "
                "that are the person's by taste or budget: handles and knobs, hinges, runners, shelf pins, the leg "
                "layout, the top's shape, drawers and their dividers, fronts, the play tray, the finish or paint "
                "colour, the cost level. Each choice is one change, written as the input of one of these tools "
                "with only the fields it changes: " + ", ".join(CHOICE_TOOLS) + " (for example tool update_design "
                "with input {\"hardware\": [{\"joint\": \"knob\", \"fitting\": \"CN-33\"}]}, tool set_finish with "
                "input {\"finish\": \"paint-sage\"}, tool set_legs with input {\"pattern\": \"ring\", \"count\": 5}, "
                "tool set_drawers with input {\"sides\": [{\"side\": \"back\", \"count\": 2}]}). "
                "A choice equal to the current design is shown as the current one. Offer 2 to 4 choices, once the "
                "design is built, and at most one set per turn. The result says which choices build, their price "
                "difference and any failed check; a choice that cannot be built is left out with the reason. The "
                "cards stand below your reply: point to them in a sentence instead of listing the choices again."
            ),
            "input_schema": strict_object({
                "question": {"type": "string",
                             "description": "A short heading above the cards, in the person's language, e.g. "
                                            "'Which handles?'"},
                "choices": {
                    "type": "array",
                    "items": strict_object({
                        "label": {"type": "string",
                                  "description": "2 to 4 words in the person's language, e.g. 'Leather pull'."},
                        "why": {"type": "string",
                                "description": "One short sentence: what speaks for it. Shown under the cards."},
                        "tool": {"type": "string", "enum": list(CHOICE_TOOLS)},
                        "input": {"type": "object",
                                  "description": "That tool's input with only the fields this choice changes."},
                    }),
                },
            }),
        },
        {
            "name": "set_room",
            "description": (
                "Show the piece in a room the size of the person's (the 3D view draws the floor, walls, a window "
                "and daylight) and find out whether it suits that room: whether it fits along the wall and under the "
                "ceiling, whether a tall cabinet put together lying down can be tipped up under the ceiling, and "
                "whether there is floor left in front to open doors and drawers, pull out a chair or get into bed. "
                "Use it when the person gives a room size, a ceiling height or a wall width, or asks how the piece "
                "looks or fits in their room. The room is the person's: it does not change the design, its checks "
                "or its price. 0 and keep leave a value as it is; width_mm runs along the wall the piece stands "
                "at, depth_mm away from it. place: wall (back to the wall), left or right corner, middle (free), or auto (where "
                "such a piece usually stands). Returns the room and its fit notes."
            ),
            "input_schema": room_schema(cat),
        },
        {
            "name": "review_with_team",
            "description": (
                "Hand the current design to the team. A reviewer runs every check and fixes failures in up to "
                "three rounds; then the structure, materials and price, and build-guide specialists look at the "
                "result in parallel and each leave one note on a part, which the person opens with the notes "
                "button on the 3D view. Returns their advice and any fixes. Takes about twenty seconds, so call it "
                "only when the person asks for a review or a second opinion, or when a check still fails after "
                "your own fix; never as a routine step after a first design."
            ),
            "input_schema": strict_object({
                "brief": {"type": "string",
                          "description": "The user's goal and hard requirements in one or two sentences, written "
                                         "in the person's language: the team answers in the brief's language."},
            }),
        },
    ]
    for t in tools:
        if t["name"] in STRICT_TOOLS:
            t["strict"] = True
        t["eager_input_streaming"] = True
    return tools


def schema_errors(schema: dict[str, Any], value: Any, path: str = "input") -> list[str]:
    """Check a tool input against the subset of JSON Schema these tools use.

    Inputs stream eagerly, so the API does not validate them; a cut-off input can still parse.
    """
    if "anyOf" in schema:
        if any(not schema_errors(s, value, path) for s in schema["anyOf"]):
            return []
        return [f"{path}: does not match any allowed type"]
    kind = schema.get("type")
    checks = {
        "object": lambda v: isinstance(v, dict),
        "array": lambda v: isinstance(v, list),
        "string": lambda v: isinstance(v, str),
        "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
        "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
        "boolean": lambda v: isinstance(v, bool),
        "null": lambda v: v is None,
    }
    if kind and not checks[kind](value):
        return [f"{path}: expected {kind}"]
    if "enum" in schema and value not in schema["enum"]:
        return [f"{path}: must be one of {schema['enum']}"]
    errors: list[str] = []
    if kind == "object":
        props = schema.get("properties", {})
        errors += [f"{path}.{k}: missing" for k in schema.get("required", []) if k not in value]
        if schema.get("additionalProperties") is False:
            errors += [f"{path}.{k}: not allowed" for k in value if k not in props]
        for k, v in value.items():
            if k in props:
                errors += schema_errors(props[k], v, f"{path}.{k}")
    if kind == "array" and "items" in schema:
        for i, v in enumerate(value):
            errors += schema_errors(schema["items"], v, f"{path}[{i}]")
    return errors


def run_tool(session: DesignSession, name: str, args: Any) -> Any:
    """Run one of the synchronous tools. review_with_team is async and handled by the agent."""
    if not isinstance(args, dict):
        raise ToolError("Tool input must be a JSON object.")
    if name == "list_options":
        return options_overview(session.cat)
    if name in CHOICE_TOOLS:
        note = args.get("note") if isinstance(args.get("note"), str) else ""
        changes = changes_for(session, name, args)
        out = session.apply(changes, by="designer", note=note[:80])
        if name == "set_play_top" and changes.top_shape and out.get("applied"):
            out["notes"].append("The top is a rectangle again: the rim is cut from straight strips.")
        if out.get("applied") and session.room and session.room["on"]:
            fit = (session.room_state() or {}).get("fit", {})
            out["room_fit"] = [n["text"] for n in fit.get("notes", []) if n["status"] != "pass"] or "fits the room"
        return out
    if name == "get_design_details":
        section = args.get("section")
        if section not in SECTIONS:
            raise ToolError(f"section must be one of {SECTIONS}")
        return details(session.current(), section)
    if name == "offer_choices":
        event, reply = offer_choices(session, args)
        session.on_event(event)
        return reply
    if name == "add_part":
        return session.add_part(args)
    if name == "add_opening":
        return session.add_opening(args)
    if name == "remove_own":
        return session.remove_own(str(args.get("id") or ""))
    if name == "note_wish":
        wish = str(args.get("wish") or "").strip()
        if not wish:
            raise ToolError("wish is empty")
        return {"noted": True}
    if name == "set_room":
        return set_room(session, args)
    if name == "show_in_3d":
        view = args.get("view") if args.get("view") in VIEWS else "3d"
        part_ids = {p["id"] for p in session.current().get("parts", [])}
        highlight = [p for p in args.get("highlight") or [] if isinstance(p, str) and p in part_ids]
        step = args.get("step")
        steps = session.current().get("steps") or []
        if not isinstance(step, int) or not 1 <= step <= len(steps):
            step = None
        session.on_event({"type": "view", "view": view, "exploded": bool(args.get("exploded")),
                          "opened": bool(args.get("opened")) and not args.get("exploded"),
                          "highlight": highlight, "step": step})
        return {"shown": True, "highlight": highlight, "step": step}
    raise ToolError(f"Unknown tool {name}")
