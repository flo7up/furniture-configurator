"""Pick a stock profile (species, CP item, cross-section) for each part role from what the shop sells."""
from __future__ import annotations

from dataclasses import dataclass, field

from .catalog import Catalog
from .models import RoleSpec, Shop, Sku, Tier


@dataclass
class Material:
    """The stock profile one part role is cut from, and the SKUs that carry it."""

    role: str
    species: str
    species_name: str
    stock: str
    stock_item: str
    width_mm: int  # timber: face width; boards: max board width offered
    thickness_mm: int
    skus: list[Sku] = field(default_factory=list)

    @property
    def section(self) -> tuple[int, int]:
        return self.width_mm, self.thickness_mm


class MaterialError(ValueError):
    pass


def species_order(role: str, tier: Tier, override: dict[str, str], tier_role: str | None = None) -> list[str]:
    """Species to try for a part role: the user's override, else the tier's list (roles may borrow one)."""
    if role in override:
        return [override[role]]
    return tier.species.get(tier_role or role, [])


def _in(value: int, bounds: tuple[int, int] | None) -> bool:
    return bounds is None or bounds[0] <= value <= bounds[1]


def _material(cat: Catalog, role: str, species: str, skus: list[Sku]) -> Material:
    first = skus[0]
    assert first.size_mm is not None
    return Material(
        role=role,
        species=species,
        species_name=cat.species_name(species),
        stock=first.stock,
        stock_item=cat.stock_parts[first.stock].item,
        width_mm=max(s.size_mm[1] for s in skus if s.size_mm),
        thickness_mm=first.size_mm[2],
        skus=skus,
    )


def resolve_board(
    cat: Catalog, shop: Shop, role: str, spec: RoleSpec, species: list[str], length: int, width: int
) -> Material:
    """Cheapest board profile whose boards cover length x width with the grain along the length."""
    for sp in species:
        fits = [
            s
            for s in shop.items
            if s.stock in spec.stock
            and s.species == sp
            and s.size_mm
            and _in(s.size_mm[2], spec.thickness_mm)
            and s.size_mm[0] >= length
            and s.size_mm[1] >= width
        ]
        if fits:
            want = spec.preferred_thickness_mm
            if want is None:
                best = min(fits, key=lambda s: s.price or 1e9)
            else:  # a thickness the person chose: that one, else the nearest this wood is sold in
                best = min(fits, key=lambda s: (abs(s.size_mm[2] - want), s.price or 1e9))
            thickness = best.size_mm[2]
            # Keep every board of this profile, smaller ones too: the cut plan may put several parts on one.
            same = [
                s for s in shop.items
                if s.stock == best.stock and s.species == sp and s.size_mm and s.size_mm[2] == thickness
            ]
            m = _material(cat, role, sp, same)
            m.width_mm = max(s.size_mm[1] for s in fits)
            return m
    names = " or ".join(cat.species_name(s).lower() for s in species)
    lo, hi = spec.thickness_mm or (0, 0)
    largest = [
        f"{s.size_mm[0]}x{s.size_mm[1]}x{s.size_mm[2]}"
        for s in shop.items
        if s.stock in spec.stock and s.species in species and s.size_mm and _in(s.size_mm[2], spec.thickness_mm)
    ]
    hint = f" Largest offered: {', '.join(largest)}." if largest else " None is offered in that thickness."
    raise MaterialError(
        f"{shop.shop} has no {names} board {lo}-{hi} mm thick that covers {length} x {width} mm.{hint}"
    )


def resolve_timber(
    cat: Catalog,
    shop: Shop,
    role: str,
    spec: RoleSpec,
    species: list[str],
    min_length: int,
    square: bool,
    preferred: int | None = None,
    max_thickness: int | None = None,
    min_width: int | None = None,
) -> Material:
    """Timber profile for legs (square) or aprons (on edge: width = height, thickness across). With min_width,
    only profiles at least that wide (on edge: that high), to be sawn down to it."""
    for sp in species:
        fits = []
        for s in shop.items:
            if s.stock not in spec.stock or s.species != sp or not s.size_mm or s.size_mm[0] < min_length:
                continue
            _, w, t = s.size_mm
            if square:
                if w != t or not _in(w, spec.section_mm):
                    continue
            else:
                if not _in(w, spec.height_mm) or not _in(t, spec.thickness_mm):
                    continue
                if max_thickness is not None and t > max_thickness:
                    continue
                if min_width is not None and w < min_width:
                    continue
            fits.append(s)
        if not fits:
            continue
        sections = sorted({(s.size_mm[1], s.size_mm[2]) for s in fits})
        if preferred is not None:
            section = min(sections, key=lambda wt: (abs(wt[0] - preferred), -wt[0]))
        else:
            # cheapest per metre
            section = min(
                sections,
                key=lambda wt: min((s.price or 1e9) / s.size_mm[0] for s in fits if s.size_mm[1:] == wt),
            )
        return _material(cat, role, sp, [s for s in fits if (s.size_mm[1], s.size_mm[2]) == section])
    names = " or ".join(cat.species_name(s).lower() for s in species)
    what = "square timber" if square else "timber for aprons"
    raise MaterialError(f"{shop.shop} has no {names} {what} that fits this design.")


def available_leg_sections(cat: Catalog, shop: Shop, spec: RoleSpec, species: str) -> list[int]:
    return sorted(
        {
            s.size_mm[1]
            for s in shop.items
            if s.stock in spec.stock
            and s.species == species
            and s.size_mm
            and s.size_mm[1] == s.size_mm[2]
            and _in(s.size_mm[1], spec.section_mm)
        }
    )


def solid_boards(cat: Catalog) -> list[str]:
    """The stock items a board of a chosen thickness may come from: every solid-wood board (no sheets)."""
    return [p.id for p in cat.stock_parts.values() if p.category == "Board" and p.solid_wood]


def board_thicknesses(cat: Catalog, shop: Shop, species: str, bounds: tuple[int, int],
                      length: float = 0, width: float = 0) -> list[int]:
    """The thicknesses the shop sells solid boards of one wood in, within `bounds`, that cover length x width."""
    stock = set(solid_boards(cat))
    return sorted({
        s.size_mm[2] for s in shop.items
        if s.stock in stock and s.species == species and s.size_mm and _in(s.size_mm[2], bounds)
        and s.size_mm[0] >= length and s.size_mm[1] >= width
    })
