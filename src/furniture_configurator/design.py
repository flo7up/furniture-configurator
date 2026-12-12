"""Turn a DesignSpec into a full result: assembly, shopping list, cost tiers and build manual.

A spec that fails produces errors and cost tiers only, never build outputs.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

from .assembly import Assembly
from .catalog import Catalog
from .generators import Context, DesignError, generate
from .instructions import Step, manual
from .materials import MaterialError, available_leg_sections, species_order
from .purchase import Purchase, plan
from .spec import DesignSpec, option_and_template, validate, with_defaults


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


def _context(spec: DesignSpec, cat: Catalog) -> Context:
    option, template = option_and_template(spec, cat)
    seat, table = cat.heights(spec.size_mark)
    tier = next(t for t in cat.materials.tiers if t.id == spec.tier)
    return Context(
        cat=cat, shop=cat.shops[spec.shop], spec=spec, option=option, template=template,
        tier=tier, table_height_mm=table, seat_height_mm=seat,
    )


def _build_core(spec: DesignSpec, cat: Catalog) -> tuple[Assembly, Purchase]:
    ctx = _context(spec, cat)
    asm = generate(ctx)
    return asm, plan(asm, cat, ctx.shop)


def _material_summary(asm: Assembly, cat: Catalog) -> dict[str, str]:
    out = {}
    for role, m in asm.materials.items():
        if role == "top":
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
            asm, buy = _build_core(s, cat)
        except (MaterialError, DesignError) as e:
            quotes.append(TierQuote(tier.id, tier.label, tier.pitch, ok=False, reason=str(e)))
            continue
        fallbacks = []
        for role, m in asm.materials.items():
            wanted = tier.species.get(role, [])
            if wanted and m.species != wanted[0]:
                fallbacks.append(
                    f"{role.capitalize()}: no {cat.species_name(wanted[0]).lower()} in this size, "
                    f"uses {m.species_name.lower()}"
                )
        quotes.append(
            TierQuote(
                tier.id, tier.label, tier.pitch, ok=True, total=buy.totals["total"],
                materials=_material_summary(asm, cat), hardwood_share=_hardwood_share(asm, cat),
                fallbacks=fallbacks,
            )
        )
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
    leg_species = species_order("legs", ctx.tier, spec.species)
    sections = available_leg_sections(cat, ctx.shop, template.roles["legs"], leg_species[0]) if leg_species else []
    try:
        asm, buy = _build_core(spec, cat)
    except (MaterialError, DesignError) as e:
        return DesignResult(spec=spec, ok=False, errors=[str(e)], tiers=quotes, leg_sections=sections)
    return DesignResult(
        spec=spec, ok=True, errors=[], assembly=asm, purchase=buy, steps=manual(asm, cat, buy),
        tiers=quotes, leg_sections=sections,
    )


# ---- JSON for the API and `fc design --json` -------------------------------------------------


def _part_json(p) -> dict[str, Any]:
    m = p.material
    return {
        "id": p.id, "label": p.label, "role": p.role, "name": p.name,
        "stock": m.stock, "stock_item": m.stock_item, "species": m.species, "species_name": m.species_name,
        "length_mm": p.length_mm, "width_mm": p.width_mm, "thickness_mm": p.thickness_mm,
        "center": list(p.center), "size": list(p.size), "grain": p.grain, "explode": list(p.explode),
    }


def _joint_json(j) -> dict[str, Any]:
    return {
        "id": j.id, "kind": j.kind, "connection": j.connection, "parts": j.parts,
        "position": list(j.position), "direction": list(j.direction), "explode": list(j.explode),
        "hardware": [h.model_dump() for h in j.hardware],
        "params": {k: [list(e) for e in v] if k == "ends" else v for k, v in j.params.items()},
    }


def to_json(r: DesignResult, cat: Catalog) -> dict[str, Any]:
    out: dict[str, Any] = {
        "spec": r.spec.model_dump(),
        "ok": r.ok,
        "errors": r.errors,
        "tiers": [asdict(t) for t in r.tiers],
        "leg_sections": r.leg_sections,
    }
    if not r.ok or r.assembly is None or r.purchase is None:
        return out
    a, b = r.assembly, r.purchase
    option = cat.play_table_options[a.option]
    out.update(
        {
            "title": f"Play table {option.design.name if option.design else a.option}",
            "structure": a.structure,
            "dimensions": {"length_mm": a.length_mm, "width_mm": a.width_mm, "height_mm": a.height_mm},
            "seat_height_mm": a.seat_height_mm,
            "edge_radius_mm": option.design.edge_radius_mm if option.design else 0,
            "materials": {
                role: {
                    "species": m.species, "species_name": m.species_name, "stock": m.stock,
                    "stock_item": m.stock_item, "width_mm": m.width_mm, "thickness_mm": m.thickness_mm,
                }
                for role, m in a.materials.items()
            },
            "parts": [_part_json(p) for p in a.parts],
            "joints": [_joint_json(j) for j in a.joints],
            "measurements": [asdict(m) for m in a.measurements],
            "notes": a.notes,
            "purchase": {
                "shop": b.shop, "currency": b.currency, "retrieved": b.retrieved,
                "lines": [asdict(ln) for ln in b.lines],
                "pieces": [
                    {"sku": p.sku.sku, "name": p.sku.name, "parts": p.parts, "labels": p.labels,
                     "cuts": p.cuts, "offcut": p.offcut}
                    for p in b.pieces
                ],
                "cuts": b.cuts, "totals": b.totals, "unpriced": b.unpriced, "notes": b.notes,
            },
            "steps": [asdict(s) for s in (r.steps or [])],
        }
    )
    return out
