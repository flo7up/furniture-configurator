"""Turn a DesignSpec into a full result: assembly, checks, shopping list, cost tiers and build manual.

A spec that cannot be built produces errors and cost tiers only. A design that fails a check keeps its
geometry and check results (so the viewer can show what fails) but produces no build outputs: no
shopping list, cut plan or manual.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from . import checks as checks_engine
from .assembly import Assembly
from .catalog import Catalog
from .checks import CheckResult
from .effort import estimate
from .generators import Context, DesignError, generate, tray
from .instructions import Step, manual
from .materials import MaterialError, available_leg_sections, board_thicknesses, species_order
from .preferences import Choices, offered, resolve, used
from .purchase import Purchase, plan
from .spec import (
    DesignSpec,
    drawer_count,
    label_joint,
    option_and_template,
    thickness_base,
    validate,
    with_defaults,
)


@dataclass
class TierQuote:
    id: str
    label: str
    pitch: str
    ok: bool
    total: float | None = None
    materials: dict[str, str] = field(default_factory=dict)
    hardwood_share: float = 0.0
    reason: str = ""
    fallbacks: list[str] = field(default_factory=list)
    checks_ok: bool = True
    failed: list[str] = field(default_factory=list)  # titles of failed checks
    warnings: list[str] = field(default_factory=list)


@dataclass
class DesignResult:
    spec: DesignSpec
    ok: bool
    errors: list[str]
    assembly: Assembly | None = None
    purchase: Purchase | None = None
    steps: list[Step] | None = None
    tiers: list[TierQuote] = field(default_factory=list)
    leg_sections: list[int] = field(default_factory=list)
    checks: list[CheckResult] = field(default_factory=list)
    choices: Choices | None = None  # what the build preferences changed and what stayed


def _report(ctx: Context, asm: Assembly) -> Choices | None:
    if ctx.choices is None:
        return None
    return used(ctx.choices, {j.kind for j in asm.joints})


def _context(spec: DesignSpec, cat: Catalog) -> Context:
    option, template = option_and_template(spec, cat)
    seat, table = cat.heights(spec.size_mark, template) if spec.size_mark is not None else (0, 0)
    if spec.height_mm is not None and "height_mm" in template.limits:
        if template.height_from == "table":
            # a table at a height the person chose (side, coffee, dining, or a child's table at a height of its
            # own): below params.sit_from_mm nobody sits at it on a chair, so it has no matching seat and no
            # knee room to check
            table = spec.height_mm
            seat = seat if table >= template.params.get("sit_from_mm", 0) else 0
        elif template.height_from == "seat":
            seat = spec.height_mm  # a bench or stool at a seat height of its own; the matching table stays the age's
    tier = next(t for t in cat.materials.tiers if t.id == spec.tier)
    shop = cat.shops[spec.shop]
    return Context(
        cat=cat, shop=shop, spec=spec, option=option, template=template,
        tier=tier, table_height_mm=table, seat_height_mm=seat,
        choices=resolve(template, spec.prefs, cat, shop, spec.hardware) if spec.prefs or spec.hardware else None,
    )


def _build_core(spec: DesignSpec, cat: Catalog) -> tuple[Context, Assembly, list[CheckResult]]:
    ctx = _context(spec, cat)
    # A lid on a play tray: build the table lower so the play surface and the lid top straddle the size mark's
    # table height, but only as far as the knee room allows (generators/tray.py).
    ctx.top_drop_mm = tray.drop(ctx)
    asm = generate(ctx)
    if tray.settle(ctx, asm):
        asm = generate(ctx)
    results = checks_engine.run(asm, ctx)
    # Drawers with no travel chosen open as far as the runners allow while FR-07 passes: when a full
    # opening could tip the piece, fit a travel stop at the longest safe travel and build again.
    # The stop changes the piece a little (the drawer's weight sits further in), so the travel that was safe
    # before it can be 10 mm too long after it: settle in a few rounds instead of leaving a failed check.
    if drawer_count(spec) and spec.drawer_travel_mm is None:
        for _ in range(3):
            safe = checks_engine.safe_drawer_travel(asm, ctx)
            if safe is None or safe < cat.checks["drawer_tip"]["min_travel_mm"]:
                break
            ctx.auto["drawer_travel_mm"] = safe
            asm = generate(ctx)
            results = checks_engine.run(asm, ctx)
    return ctx, asm, results


def _material_summary(asm: Assembly, cat: Catalog) -> dict[str, str]:
    out = {}
    for role, m in asm.materials.items():
        if cat.stock_parts[m.stock].category == "Board":
            out[role] = f"{m.species_name} {m.thickness_mm} mm"
        else:
            out[role] = f"{m.species_name} {m.width_mm} x {m.thickness_mm} mm"
    return out


def _hardwood_share(asm: Assembly, cat: Catalog) -> float:
    hard = {s.id for s in cat.materials.species if s.hardwood}
    vol = sum(p.length_mm * p.width_mm * p.thickness_mm for p in asm.parts)
    hw = sum(p.length_mm * p.width_mm * p.thickness_mm for p in asm.parts if p.material.species in hard)
    return round(hw / vol, 2) if vol else 0.0


def quote_tiers(spec: DesignSpec, cat: Catalog) -> list[TierQuote]:
    """Price the same geometry in every material tier."""
    quotes = []
    for tier in cat.materials.tiers:
        s = spec.model_copy(update={"tier": tier.id, "species": {}})
        try:
            ctx, asm, results = _build_core(s, cat)
        except (MaterialError, DesignError) as e:
            quotes.append(TierQuote(tier.id, tier.label, tier.pitch, ok=False, reason=str(e)))
            continue
        fallbacks = []
        for role, m in asm.materials.items():
            wanted = species_order(role, tier, {}, ctx.template.roles[role].tier_role)
            if wanted and m.species != wanted[0]:
                fallbacks.append(
                    f"{role.capitalize()}: no {cat.species_name(wanted[0]).lower()} in this size, "
                    f"uses {m.species_name.lower()}"
                )

        for role, mm in s.thickness.items():  # a chosen thickness this wood is not sold in
            ps = asm.parts_by_role(role)
            m = ps[0].material if ps else None
            if m is not None and m.thickness_mm != mm and cat.stock_parts[m.stock].category == "Board":
                fallbacks.append(f"{role.replace('_', ' ').capitalize()}: no {mm} mm {m.species_name.lower()} "
                                 f"in this size, uses {m.thickness_mm} mm")
        failed = [r.title for r in results if r.status == "fail"]
        warnings = [r.title for r in results if r.status == "warn"]
        q = TierQuote(
            tier.id, tier.label, tier.pitch, ok=not failed, materials=_material_summary(asm, cat),
            hardwood_share=_hardwood_share(asm, cat), fallbacks=fallbacks, checks_ok=not failed,
            failed=failed, warnings=warnings,
        )
        if failed:
            q.reason = "Fails the " + " and ".join(f.lower() for f in failed) + " check"
        else:
            try:
                q.total = plan(asm, cat, ctx.shop, spec.prefs, spec.finish).totals["total"]
            except ValueError as e:  # a part larger than any board the shop sells
                q.ok, q.reason = False, f"{e}. Make the piece or its fronts smaller."
        quotes.append(q)
    return quotes


def build(spec: DesignSpec, cat: Catalog, tiers: bool = True) -> DesignResult:
    try:
        spec = with_defaults(spec, cat)
    except ValueError as e:
        return DesignResult(spec=spec, ok=False, errors=[str(e)])
    errors = validate(spec, cat)
    if errors:
        return DesignResult(spec=spec, ok=False, errors=errors)
    quotes = quote_tiers(spec, cat) if tiers else []
    _, template = option_and_template(spec, cat)
    ctx = _context(spec, cat)
    sections: list[int] = []
    if "legs" in template.roles:
        leg_species = ctx.species("legs")
        if leg_species:
            sections = available_leg_sections(cat, ctx.shop, template.roles["legs"], leg_species[0])
    try:
        ctx, asm, results = _build_core(spec, cat)
    except (MaterialError, DesignError) as e:
        return DesignResult(spec=spec, ok=False, errors=[str(e)], tiers=quotes, leg_sections=sections)
    failed = [r for r in results if r.status == "fail"]
    if failed:
        return DesignResult(
            spec=spec, ok=False, errors=[f"{r.title}: {r.summary}" for r in failed], assembly=asm,
            tiers=quotes, leg_sections=sections, checks=results, choices=_report(ctx, asm),
        )
    try:
        buy = plan(asm, cat, ctx.shop, spec.prefs, spec.finish)
    except ValueError as e:  # a part larger than any board the shop sells
        return DesignResult(
            spec=spec, ok=False, errors=[f"{e}. Make the piece or its fronts smaller."], assembly=asm,
            tiers=quotes, leg_sections=sections, checks=results, choices=_report(ctx, asm),
        )
    return DesignResult(
        spec=spec, ok=True, errors=[], assembly=asm, purchase=buy, steps=manual(asm, ctx, buy, results),
        tiers=quotes, leg_sections=sections, checks=results, choices=_report(ctx, asm),
    )


def title(r: DesignResult, cat: Catalog) -> str:
    option = cat.options[r.spec.option]
    product = cat.products.get(option.product)
    name = option.design.name if option.design else option.id
    if product and product.pieces:  # the style is the piece: "Wardrobe", not "Wardrobe cabinet"
        return name
    return f"{name} {product.name.lower() if product else 'design'}"


# ---- JSON for the API and `fc design --json` -------------------------------------------------


def _outline_json(p) -> dict[str, Any] | None:
    """A shaped board's outline for the viewer: shape, corner radius and openings (mm, from its centre)."""
    o = p.outline
    if o is None:
        return None
    return {
        "shape": o.shape, "corner_radius_mm": o.radius(p.length_mm, p.width_mm),
        "cutouts": [{"id": c.id, "shape": c.shape, "u": c.u, "v": c.v, "length_mm": c.length_mm,
                     "width_mm": c.width_mm, "corner_radius_mm": c.radius, "label": c.label} for c in o.cutouts],
    }


def _part_json(p, cat: Catalog) -> dict[str, Any]:
    m = p.material
    stock = cat.stock_parts.get(m.stock)
    out = {
        "id": p.id, "label": p.label, "role": p.role, "kind": p.kind, "name": p.name,
        "stock": m.stock, "stock_item": m.stock_item, "stock_category": stock.category if stock else "",
        "species": m.species, "species_name": m.species_name,
        "length_mm": p.length_mm, "width_mm": p.width_mm, "thickness_mm": p.thickness_mm,
        "center": list(p.center), "size": list(p.size), "grain": p.grain, "explode": list(p.explode),
        "axes": list(p.axes),
    }
    outline = _outline_json(p)
    if outline is not None:
        out["outline"] = outline
    if p.custom:
        out["custom"] = True
    if p.yaw_deg:
        out["yaw_deg"] = round(p.yaw_deg, 3)
    if any(p.end_cuts_deg):
        out["end_cuts_deg"] = [round(a, 1) for a in p.end_cuts_deg]
    return out


def _finish_json(cat: Catalog, finish_id: str | None) -> dict[str, Any]:
    f = cat.materials.chosen_finish(finish_id)
    return {"id": getattr(f, "id", "oil"), "label": getattr(f, "label", "Oiled"), "colour": getattr(f, "colour", None)}


def _joint_json(j) -> dict[str, Any]:
    return {
        "id": j.id, "kind": j.kind, "connection": j.connection, "parts": j.parts,
        "position": list(j.position), "direction": list(j.direction), "explode": list(j.explode),
        "hardware": [h.model_dump() for h in j.hardware],
        "params": {k: [list(e) for e in v] if k == "ends" else v for k, v in j.params.items()},
    }


def _prefs_json(r: DesignResult, cat: Catalog) -> dict[str, Any]:
    c = r.choices
    return {
        "active": list(r.spec.prefs),
        "changes": [asdict(x) for x in c.changes] if c else [],
        "kept": [asdict(x) for x in c.kept] if c else [],
    }


def _hardware_json(r: DesignResult, cat: Catalog) -> list[dict[str, Any]]:
    """Each joint of this design that offers a choice of hardware: what it uses now and what it could use."""
    a = r.assembly
    t = cat.options[a.option].design if a else None
    if a is None or t is None:
        return []
    out = []
    for kind in dict.fromkeys(j.kind for j in a.joints):
        if kind not in t.joints or len(offered(t, kind)) < 2:
            continue
        conns = [cat.connections[j.connection] for j in offered(t, kind)]
        out.append({
            "joint": kind, "label": label_joint(cat, kind),
            "value": next(j.connection for j in a.joints if j.kind == kind),
            "picked": kind in r.spec.hardware,
            "count": sum(1 for j in a.joints if j.kind == kind),
            "options": [{"id": c.id, "name": c.short or c.connection, "blurb": c.blurb, "tool_tier": c.tool_tier,
                         "metal": c.metal, "pros": c.pros, "cons": c.cons} for c in conns],
        })
    # what people look at first (handles, hinges) before how the frame is joined: part_edits.yaml's order
    order = list(cat.part_edits.get("hardware", {}))
    return sorted(out, key=lambda h: order.index(h["joint"]) if h["joint"] in order else len(order))


def thickness_offers(r: DesignResult, cat: Catalog) -> dict[str, dict[str, Any]]:
    """For each board role whose thickness can be chosen: the thickness now, the one chosen (or None), and the
    thicknesses the shop sells the role's wood in, in a board that covers its largest part."""
    a = r.assembly
    t = cat.options[a.option].design if a else None
    if a is None or t is None:
        return {}
    shop = cat.shops[r.spec.shop]
    out: dict[str, dict[str, Any]] = {}
    for role in dict.fromkeys(q.role for q in a.parts if not q.custom):
        base = t.roles.get(thickness_base(t, role))
        parts = a.parts_by_role(role)
        m = parts[0].material
        if base is None or base.thickness_choice_mm is None or cat.stock_parts[m.stock].category != "Board":
            continue
        p = max(parts, key=lambda q: q.length_mm * q.width_mm)
        offered = board_thicknesses(cat, shop, m.species, base.thickness_choice_mm,
                                    max(p.length_mm, p.width_mm), min(p.length_mm, p.width_mm))
        out[role] = {"now": m.thickness_mm, "chosen": r.spec.thickness.get(role), "offered": offered,
                     "range": list(base.thickness_choice_mm)}
    return out


def to_json(r: DesignResult, cat: Catalog) -> dict[str, Any]:
    out: dict[str, Any] = {
        "spec": r.spec.model_dump(),
        "ok": r.ok,
        "errors": r.errors,
        "tiers": [asdict(t) for t in r.tiers],
        "leg_sections": r.leg_sections,
        "checks": [asdict(c) for c in r.checks],
        "preferences": _prefs_json(r, cat),
    }
    if r.assembly is None:
        return out
    a = r.assembly
    option = cat.options[a.option]
    out.update(
        {
            "title": title(r, cat),
            "product": option.product,
            "family": cat.products[option.product].family if option.product in cat.products else "table",
            "preview": not r.ok,
            "structure": a.structure,
            "dimensions": {"length_mm": a.length_mm, "width_mm": a.width_mm, "height_mm": a.height_mm},
            "seat_height_mm": a.seat_height_mm,
            "edge_radius_mm": option.design.edge_radius_mm if option.design else 0,
            "finish": _finish_json(cat, r.spec.finish),
            "materials": {
                role: {
                    "species": m.species, "species_name": m.species_name, "stock": m.stock,
                    "stock_item": m.stock_item, "width_mm": m.width_mm, "thickness_mm": m.thickness_mm,
                }
                for role, m in a.materials.items()
            },
            "thickness": thickness_offers(r, cat),  # board thicknesses a person may choose, per role
            "parts": [_part_json(p, cat) for p in a.parts],
            "own": {  # parts the assistant designed and openings: where they are, and what was left out and why
                "parts": a.analysis.get("custom_parts", []),
                "left_out": a.analysis.get("custom_dropped", []),
            },
            "joints": [_joint_json(j) for j in a.joints],
            "hardware": _hardware_json(r, cat),
            "movers": [asdict(m) for m in a.movers],
            "layout": a.analysis.get("layout", {}),  # what the drawer and compartment controls may offer
            "legs": a.analysis.get("legs", []),  # each leg's centre and turn, when they are laid out (spec.legs)
            # a piece hung on the wall: how high it hangs, what carries it and the holes in the wall (ST-17)
            "hung": {"mount_height_mm": a.analysis["mount_height_mm"], "mount": a.analysis["mount"],
                     "wall_holes": a.analysis["wall_holes"]} if a.analysis.get("hung") else None,
            "measurements": [asdict(m) for m in a.measurements],
            "notes": a.notes,
        }
    )
    if not r.ok or r.purchase is None:
        return out
    b = r.purchase
    out.update(
        {
            "purchase": {
                "shop": b.shop, "currency": b.currency, "retrieved": b.retrieved,
                "lines": [asdict(ln) for ln in b.lines],
                "pieces": [
                    {"sku": p.sku.sku, "name": p.sku.name, "size_mm": list(p.sku.size_mm or []),
                     "parts": p.parts, "labels": p.labels, "cuts": p.cuts, "offcut": p.offcut,
                     "strips": p.strips}
                    for p in b.pieces
                ],
                "cuts": b.cuts, "totals": b.totals, "unpriced": b.unpriced, "notes": b.notes,
                "shops": b.shops, "by_shop": b.by_shop,
            },
            "steps": [asdict(s) for s in (r.steps or [])],
            # hours of work, drying time and the tools the steps name (a rough estimate, see effort.py)
            "effort": estimate(a, cat, r.steps or [], r.spec.finish),
        }
    )
    return out
