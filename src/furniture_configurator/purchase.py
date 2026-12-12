"""Shopping list and naive cut plan from an Assembly and one shop's SKU table.

Timber parts are packed onto stock lengths first-fit-decreasing with the saw kerf, trying each stock
length the shop offers and keeping the cheapest. Board parts get one board each (the cheapest that
covers them with the grain along the length). Proper 2D packing comes with M3 (rectpack).
"""
from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field

from .assembly import Assembly, Part
from .catalog import Catalog
from .models import Shop, Sku


@dataclass
class StockPiece:
    """One bought board or length and the parts cut from it."""

    sku: Sku
    parts: list[str]  # part ids
    labels: list[str]
    cuts: int
    offcut: str  # human readable


@dataclass
class BuyLine:
    kind: str  # wood | hardware | finish
    stock: str
    name: str
    qty: int  # packs or pieces to buy
    unit_price: float | None
    total: float | None
    sku: str | None = None
    url: str = ""
    uses: str = ""
    note: str = ""


@dataclass
class Purchase:
    shop: str
    currency: str
    retrieved: str
    lines: list[BuyLine]
    pieces: list[StockPiece]
    cuts: int
    totals: dict[str, float]
    unpriced: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _ffd(lengths: list[tuple[str, float]], stock_len: float, kerf: float) -> list[list[tuple[str, float]]] | None:
    bins: list[tuple[float, list[tuple[str, float]]]] = []  # (used, items)
    for pid, ln in sorted(lengths, key=lambda x: -x[1]):
        if ln > stock_len:
            return None
        for i, (used, items) in enumerate(bins):
            if used + kerf + ln <= stock_len:
                bins[i] = (used + kerf + ln, items + [(pid, ln)])
                break
        else:
            bins.append((ln, [(pid, ln)]))
    return [items for _, items in bins]


def _plan_timber(parts: list[Part], kerf: float) -> list[StockPiece]:
    skus = parts[0].material.skus
    best: tuple[float, int, Sku, list] | None = None
    for sku in skus:
        assert sku.size_mm is not None
        packed = _ffd([(p.id, p.length_mm) for p in parts], sku.size_mm[0], kerf)
        if packed is None:
            continue
        cost = len(packed) * (sku.price if sku.price is not None else 1e6)
        key = (cost, len(packed))
        if best is None or key < best[:2]:
            best = (cost, len(packed), sku, packed)
    if best is None:
        raise ValueError(f"No stock length is long enough for {parts[0].material.stock_item}")
    _, _, sku, packed = best
    labels = {p.id: p.label for p in parts}
    pieces = []
    for items in packed:
        used = sum(ln for _, ln in items) + kerf * (len(items) - 1)
        rest = sku.size_mm[0] - used - kerf
        pieces.append(
            StockPiece(
                sku=sku,
                parts=[pid for pid, _ in items],
                labels=[labels[pid] for pid, _ in items],
                cuts=len(items) if rest > 0 else len(items) - 1,
                offcut=f"{max(0, round(rest))} mm left",
            )
        )
    return pieces


def _plan_board(part: Part) -> StockPiece:
    fits = [
        s for s in part.material.skus
        if s.size_mm and s.size_mm[0] >= part.length_mm and s.size_mm[1] >= part.width_mm
    ]
    sku = min(fits, key=lambda s: s.price if s.price is not None else 1e6)
    bl, bw, _ = sku.size_mm
    cuts = int(bl > part.length_mm) + int(bw > part.width_mm)
    offcut = "none" if cuts == 0 else f"{bl} x {bw} board, cut to {int(part.length_mm)} x {int(part.width_mm)}"
    return StockPiece(sku=sku, parts=[part.id], labels=[part.label], cuts=cuts, offcut=offcut)


def plan(asm: Assembly, cat: Catalog, shop: Shop) -> Purchase:
    kerf = shop.cut_service.kerf_mm
    pieces: list[StockPiece] = []
    by_material: dict[tuple, list[Part]] = defaultdict(list)
    for p in asm.parts:
        by_material[(p.role, p.material.stock, p.material.species, p.material.section)].append(p)
    for group in by_material.values():
        if cat.stock_parts[group[0].stock].category == "Board":
            pieces.extend(_plan_board(p) for p in group)
        else:
            pieces.extend(_plan_timber(group, kerf))

    lines: list[BuyLine] = []
    unpriced: list[str] = []
    counts: dict[str, list[StockPiece]] = defaultdict(list)
    for piece in pieces:
        counts[piece.sku.sku].append(piece)
    for group in counts.values():
        sku = group[0].sku
        qty = len(group)
        lines.append(
            BuyLine(
                kind="wood", stock=sku.stock, name=sku.name, qty=qty, unit_price=sku.price,
                total=None if sku.price is None else round(qty * sku.price, 2), sku=sku.sku, url=sku.url,
                uses=", ".join(lb for g in group for lb in g.labels), note=sku.note,
            )
        )

    needed: dict[tuple[str, str, str], int] = defaultdict(int)
    for j in asm.joints:
        for h in j.hardware:
            needed[(h.component, h.stock, h.display)] += h.qty
    for (component, stock, label), qty in needed.items():
        sku = next((s for s in shop.items if s.component == component), None)
        if sku is None:
            unpriced.append(f"{qty} x {label}")
            lines.append(
                BuyLine(
                    kind="hardware", stock=stock, name=label, qty=qty, unit_price=None, total=None,
                    uses=f"{qty} needed", note=f"Not priced yet ({cat.stock_parts[stock].item})",
                )
            )
            continue
        packs = math.ceil(qty / sku.pack)
        lines.append(
            BuyLine(
                kind="hardware", stock=stock, name=sku.name, qty=packs, unit_price=sku.price,
                total=None if sku.price is None else round(packs * sku.price, 2), sku=sku.sku, url=sku.url,
                uses=f"{qty} needed", note=sku.note,
            )
        )

    fin = cat.materials.finish
    area = sum(p.surface_m2 for p in asm.parts)
    oil = next((s for s in shop.items if s.component == fin.component), None)
    if oil and oil.coverage_m2_per_l and oil.volume_l:
        litres = area * fin.coats / oil.coverage_m2_per_l
        cans = max(1, math.ceil(litres / oil.volume_l))
        lines.append(
            BuyLine(
                kind="finish", stock=fin.stock, name=oil.name, qty=cans, unit_price=oil.price,
                total=None if oil.price is None else round(cans * oil.price, 2), sku=oil.sku, url=oil.url,
                uses=f"{area:.2f} m2, {fin.coats} coats (about {litres * 1000:.0f} ml)", note=oil.note,
            )
        )
    else:
        unpriced.append("finish")

    totals: dict[str, float] = defaultdict(float)
    for ln in lines:
        if ln.total is not None:
            totals[ln.kind] += ln.total
    totals = {k: round(v, 2) for k, v in totals.items()}
    totals["total"] = round(sum(totals.values()), 2)
    cuts = sum(p.cuts for p in pieces)
    notes = [shop.cut_service.note]
    return Purchase(
        shop=shop.shop, currency=shop.currency, retrieved=shop.retrieved, lines=lines, pieces=pieces,
        cuts=cuts, totals=totals, unpriced=unpriced, notes=notes,
    )
