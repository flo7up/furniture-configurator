"""The design toolbox, as tools Claude can call.

Everything here runs the same core the web designer uses (catalog, generators, checks, pricing,
build manual). The tools never invent sizes or rules: they change the few inputs a user can
choose (DesignSpec) and report what the catalog-driven core makes of them.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from pydantic import BaseModel, ConfigDict, ValidationError

from ..catalog import Catalog
from ..design import build, to_json
from ..models import FRONT_KINDS
from ..preferences import offered
from ..spec import DesignSpec


# Fields Claude may set. Every one is nullable in the tool schema: null keeps the current value.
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
        "length_mm": nullable("integer", "Top length along the grain; for a shelf its width."),
        "width_mm": nullable("integer", "Top depth; for a shelf its depth."),
        "height_mm": nullable("integer", "Overall height, only for products with a free height (desk, shelf)."),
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
            "wants doors, drawers or flaps in a shelf.",
            items={"type": "string", "enum": list(FRONT_KINDS)},
        ),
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
    hardware: list[HardwarePick] | None = None
    tier: str | None = None
    prefs: list[str] | None = None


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
            for key in ("length_mm", "width_mm", "height_mm", "shelves", "leg_section_mm", "drawers") if carry else ():
                lo, hi = t.limits.get(key, (None, None))
                value = data.get(key)
                if value is not None and lo is not None and lo <= value <= hi:
                    keep[key] = value
            if carry and data.get("size_mark") in t.size_marks:
                keep["size_mark"] = data["size_mark"]
            if carry and "fronts" in t.controls and data.get("fronts"):
                keep["fronts"] = data["fronts"]
            # fittings the new style offers too (the same handle on a desk as on the table)
            offers = choosable(self.cat).get(option_id, {})
            keep["hardware"] = {k: v for k, v in (data.get("hardware") or {}).items() if v in offers.get(k, [])}
            data = keep
            notes.append("Switched style; sizes the new style does not allow went back to its defaults.")
        picks = given.pop("hardware", None)
        data.update(given)
        if picks:
            hardware = dict(data.get("hardware") or {})
            for p in picks:
                if p["fitting"] == "auto":
                    hardware.pop(p["joint"], None)
                else:
                    hardware[p["joint"]] = p["fitting"]
            data["hardware"] = hardware
        if data.get("drawer_travel_mm") == 0 or not data.get("drawers"):
            data["drawer_travel_mm"] = None  # automatic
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

    def apply(self, changes: SpecChanges, by: str, note: str = "") -> dict[str, Any]:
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
        if result["errors"] and not result.get("parts"):
            # Inputs the catalog does not allow: report, keep the current design.
            return {"applied": False, "errors": result["errors"], "design": summary(self.current())}
        self.spec = DesignSpec(**result["spec"])
        self.result = result
        self.on_event({"type": "design", "spec": result["spec"], "by": by, "note": note})
        return {"applied": True, "notes": notes, "design": summary(result)}


class ToolError(Exception):
    """A tool input Claude can correct; returned to it as an error result."""


# -- summaries -------------------------------------------------------------------------------------


def money(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


def summary(r: dict[str, Any]) -> dict[str, Any]:
    """What Claude needs to talk about a design, without the geometry."""
    d = r.get("dimensions") or {}
    checks = r.get("checks") or []
    out: dict[str, Any] = {
        "title": r.get("title"),
        "product": r.get("product"),
        "spec": r["spec"],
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
    if r["spec"].get("fronts"):
        out["fronts_top_to_bottom"] = r["spec"]["fronts"]
    if r.get("hardware"):
        names = {o["id"]: o["name"] for h in r["hardware"] for o in h["options"]}
        out["fittings"] = [
            {"joint": h["joint"], "label": h["label"], "now": h["value"], "name": names.get(h["value"], h["value"]),
             "count": h["count"], "picked_by_person": h["picked"]}
            for h in r["hardware"]
        ]
    if r.get("purchase"):
        p = r["purchase"]
        out["price"] = {"currency": p["currency"], **{k: money(v) for k, v in p["totals"].items()}}
        out["build_steps"] = len(r.get("steps") or [])
    return out


def details(r: dict[str, Any], section: str) -> Any:
    if section == "parts":
        return [
            {"id": p["id"], "label": p["label"], "name": p["name"], "species": p["species_name"],
             "size_mm": f"{p['length_mm']} x {p['width_mm']} x {p['thickness_mm']}", "stock": p["stock_item"]}
            for p in r.get("parts", [])
        ]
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
                 "items": s["items"]} for i, s in enumerate(steps)]
    raise ToolError(f"Unknown section {section}")


def options_overview(cat: Catalog, option: str | None = None) -> dict[str, Any]:
    """Products, styles, limits and presets. With `option`, only that style."""
    from ..api import catalog_json  # api imports this package lazily; keep the cycle out of import time

    c = catalog_json(cat)
    marks = {m["size_mark"]: m for m in c["size_marks"]}
    products = []
    for p in c["products"]:
        opts = []
        for o in (x for x in c["options"] if x["product"] == p["id"] and option in (None, x["id"])):
            opts.append({
                "id": o["id"], "name": o["name"], "tagline": o["tagline"], "pros": o["pros"], "cons": o["cons"],
                "tools_needed": o["tool_tier"],
                # every input the style takes, with its [min, max] where it has one (fronts: see below)
                "controls": {k: o["limits"].get(k) for k in o["controls"]},
                **({"fronts": [f["id"] for f in o["fronts"]]} if o.get("fronts") else {}),
                **({"lid": o["lid"]} if o.get("lid") else {}),
                # fittings to pick per joint (the hardware input): the first is the cost level's default
                **({"fittings": {
                    joint: [{"id": i, "name": cat.connections[i].short or cat.connections[i].connection,
                             "about": cat.connections[i].blurb} for i in ids]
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
            products.append({"id": p["id"], "name": p["name"], "blurb": p["blurb"], "options": opts})
    return {
        "products": products,
        "cost_levels": [{"id": t["id"], "label": t["label"], "pitch": t["pitch"]} for t in c["tiers"]],
        "units": "millimetres",
    }


# -- tool definitions ------------------------------------------------------------------------------

VIEWS = ["3d", "front", "side", "top"]
SECTIONS = ["parts", "checks", "shopping", "steps"]


def tool_definitions(cat: Catalog) -> list[dict[str, Any]]:
    """Tools for the lead designer. Strict schemas; inputs stream as they are generated."""
    tools = [
        {
            "name": "list_options",
            "description": (
                "List what can be built: products (play table, desk, bench, shelf), their styles (option ids), "
                "the sizes each allows, size marks with heights, presets and the cost levels. Call it before "
                "the first design in a conversation."
            ),
            "input_schema": strict_object({}),
        },
        {
            "name": "update_design",
            "description": (
                "Create or change the design shown in the 3D view. Set the fields to change; null keeps "
                "the current value. Returns the new design's summary: whether it is buildable, which safety "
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
            "description": "Read one section of the current design: parts (sizes, wood), checks (all results), "
                           "shopping (lines, cuts, totals) or steps (the build manual).",
            "input_schema": strict_object({"section": {"type": "string", "enum": SECTIONS}}),
        },
        {
            "name": "show_in_3d",
            "description": (
                "Point the user's 3D view: camera angle, exploded or assembled, parts to highlight (part ids "
                "from get_design_details parts) and optionally one build step (1-based) to show."
            ),
            "input_schema": strict_object({
                "view": {"type": "string", "enum": VIEWS},
                "exploded": {"type": "boolean"},
                "highlight": {"type": "array", "items": {"type": "string"}},
                # a plain integer, not nullable: strict schemas allow 16 union-typed fields per request
                "step": {"type": "integer", "description": "Build step to show (1-based), or 0 for the whole piece."},
            }),
        },
        {
            "name": "review_with_team",
            "description": (
                "Hand the current design to the team. A reviewer runs every check and fixes failures in up to "
                "three rounds; then the structure, materials and price, and build-guide specialists look at the "
                "result in parallel and pin notes to parts in the 3D view. Returns their advice and any fixes. "
                "Call it once the design reflects the request, before your final answer."
            ),
            "input_schema": strict_object({
                "brief": {"type": "string",
                          "description": "The user's goal and hard requirements in one or two sentences."},
            }),
        },
    ]
    for t in tools:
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
    if name == "update_design":
        try:
            changes = SpecChanges.model_validate(args)
        except ValidationError as e:
            raise ToolError(f"INVALID_INPUT: {e}") from e
        note = args.get("note") if isinstance(args.get("note"), str) else ""
        return session.apply(changes, by="designer", note=note[:80])
    if name == "get_design_details":
        section = args.get("section")
        if section not in SECTIONS:
            raise ToolError(f"section must be one of {SECTIONS}")
        return details(session.current(), section)
    if name == "show_in_3d":
        view = args.get("view") if args.get("view") in VIEWS else "3d"
        part_ids = {p["id"] for p in session.current().get("parts", [])}
        highlight = [p for p in args.get("highlight") or [] if isinstance(p, str) and p in part_ids]
        step = args.get("step")
        steps = session.current().get("steps") or []
        if not isinstance(step, int) or not 1 <= step <= len(steps):
            step = None
        session.on_event({"type": "view", "view": view, "exploded": bool(args.get("exploded")),
                          "highlight": highlight, "step": step})
        return {"shown": True, "highlight": highlight, "step": step}
    raise ToolError(f"Unknown tool {name}")
