"""Shopping list and cut plan from an Assembly and the shops' SKU tables.

Timber parts are packed onto stock lengths first-fit-decreasing with the saw kerf, trying each stock
length the shop offers and keeping the cheapest.

Board parts of the same species and thickness are packed together onto boards with a two-stage
guillotine plan, the way a panel saw works: cross-cut the board into strips, then rip each strip into
parts. The grain stays along a solid board's length, so its parts are never turned; plywood sheets
(drawer bottoms, dividers) have no grain to follow, so a part may be turned where that fits better. Two
plans are tried (all boards of one size, or the best board for the largest part left, again and again)
and the cheaper one wins.

Hardware the main shop does not stock is taken from the next shop that does (for example OBI CH for
corner brackets), and the line says which shop. With a build preference that keeps everything in one
store (`avoid: other_shop`), nothing comes from a second shop: such a line stays unpriced and says so.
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
    strips: list[dict] = field(default_factory=list)  # boards: [{length_mm, parts: [{id, label, x, y, l, w}]}]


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
    shop: str = ""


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
    shops: list[str] = field(default_factory=list)  # every shop on the list, main shop first
    by_shop: dict[str, float] = field(default_factory=dict)


# ---- timber: 1D first-fit-decreasing ---------------------------------------------------------------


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


# ---- boards: two-stage guillotine ------------------------------------------------------------------

Rect = tuple[str, float, float]  # part id, length (along the grain), width


@dataclass
class _Strip:
    length: float
    used_w: float
    items: list[Rect]


@dataclass
class _Board:
    sku: Sku
    turn: bool = False  # parts may be turned (plywood: no grain to follow)
    used_l: float = 0.0
    strips: list[_Strip] = field(default_factory=list)

    @property
    def size(self) -> tuple[float, float]:
        assert self.sku.size_mm is not None
        return self.sku.size_mm[0], self.sku.size_mm[1]

    def place(self, r: Rect, kerf: float, new_strips: bool = True) -> bool:
        if self._place(r, kerf, new_strips):
            return True
        return self.turn and self._place((r[0], r[2], r[1]), kerf, new_strips)

    def _place(self, r: Rect, kerf: float, new_strips: bool) -> bool:
        _, l, w = r
        bl, bw = self.size
        if l > bl or w > bw:
            return False
        for s in self.strips:
            if l <= s.length and s.used_w + kerf + w <= bw:
                s.items.append(r)
                s.used_w += kerf + w
                return True
        if not new_strips:
            return False
        need = l if not self.strips else self.used_l + kerf + l
        if need <= bl:
            self.strips.append(_Strip(length=l, used_w=w, items=[r]))
            self.used_l = need
            return True
        return False

    def area(self) -> float:
        return sum(item[1] * item[2] for s in self.strips for item in s.items)


def _fits(sku: Sku, r: Rect, turn: bool = False) -> bool:
    if not sku.size_mm:
        return False
    bl, bw = sku.size_mm[0], sku.size_mm[1]
    return (r[1] <= bl and r[2] <= bw) or (turn and r[2] <= bl and r[1] <= bw)


def _pack_one_size(rects: list[Rect], sku: Sku, kerf: float, turn: bool = False) -> list[_Board] | None:
    boards: list[_Board] = []
    for r in sorted(rects, key=lambda r: (-r[1], -r[2])):
        if not _fits(sku, r, turn):
            return None
        if any(b.place(r, kerf, new_strips=False) for b in boards):
            continue
        if any(b.place(r, kerf) for b in boards):
            continue
        b = _Board(sku, turn)
        b.place(r, kerf)
        boards.append(b)
    return boards


def _pack_greedy(rects: list[Rect], skus: list[Sku], kerf: float, turn: bool = False) -> list[_Board] | None:
    left = sorted(rects, key=lambda r: -(r[1] * r[2]))
    boards: list[_Board] = []
    while left:
        first = left[0]
        best: tuple[float, _Board] | None = None
        for sku in skus:
            if not _fits(sku, first, turn):
                continue
            b = _Board(sku, turn)
            b.place(first, kerf)
            for r in sorted(left[1:], key=lambda r: (-r[1], -r[2])):
                b.place(r, kerf)
            score = (sku.price if sku.price is not None else 1e6) / b.area()
            if best is None or score < best[0]:
                best = (score, b)
        if best is None:
            return None
        board = best[1]
        placed = {item[0] for s in board.strips for item in s.items}  # by id: a turned part swaps its sides
        left = [r for r in left if r[0] not in placed]
        boards.append(board)
    return boards


def _cost(boards: list[_Board]) -> tuple[float, int]:
    return sum(b.sku.price if b.sku.price is not None else 1e6 for b in boards), len(boards)


def _board_piece(b: _Board, labels: dict[str, str], kerf: float) -> StockPiece:
    bl, bw = b.size
    cuts = 0
    strips = []
    x = 0.0
    for i, s in enumerate(b.strips):
        last_strip = i == len(b.strips) - 1
        if not (last_strip and bl - b.used_l < 1):
            cuts += 1  # cross-cut that frees the strip
        y = 0.0
        placed = []
        for k, (pid, l, w) in enumerate(s.items):
            if not (k == len(s.items) - 1 and bw - s.used_w < 1):
                cuts += 1  # rip
            if l < s.length - 0.5:
                cuts += 1  # shorten to length
            placed.append({"id": pid, "label": labels[pid], "x": x, "y": y, "l": l, "w": w})
            y += w + kerf
        strips.append({"length_mm": s.length, "parts": placed})
        x += s.length + kerf
    rest = bl - b.used_l - (kerf if b.used_l else 0)
    ids = [item[0] for s in b.strips for item in s.items]
    offcut = f"{bl} x {bw} board, {round(max(0, rest))} mm of its length left" if rest > 1 else f"{bl} x {bw} board, used to its length"
    return StockPiece(
        sku=b.sku, parts=ids, labels=[labels[i] for i in ids], cuts=cuts, offcut=offcut, strips=strips,
    )


def _plan_boards(parts: list[Part], kerf: float, turn: bool = False) -> list[StockPiece]:
    skus: dict[str, Sku] = {}
    for p in parts:
        for s in p.material.skus:
            skus[s.sku] = s
    rects: list[Rect] = [(p.id, p.length_mm, p.width_mm) for p in parts]
    if turn:  # long side first: long strips take the big parts, and the narrow ones fill them up
        rects = [(i, max(l, w), min(l, w)) for i, l, w in rects]
    plans = [b for b in (_pack_one_size(rects, s, kerf, turn) for s in skus.values()) if b]
    greedy = _pack_greedy(rects, list(skus.values()), kerf, turn)
    if greedy:
        plans.append(greedy)
    if not plans:
        raise ValueError(f"No board is large enough for {parts[0].material.stock_item}")
    best = min(plans, key=_cost)
    labels = {p.id: p.label for p in parts}
    return [_board_piece(b, labels, kerf) for b in best]


# ---- shopping list ---------------------------------------------------------------------------------


def _hardware_sku(component: str, main: Shop, cat: Catalog, one_shop: bool = False) -> tuple[Shop, Sku] | None:
    """The main shop's article for a component, else the first other shop that stocks it."""
    others = sorted((s for s in cat.shops.values() if s.id != main.id), key=lambda s: (not s.hardware_only, s.id))
    for shop in (main, *([] if one_shop else others)):
        sku = next((s for s in shop.items if s.component == component), None)
        if sku is not None:
            return shop, sku
    return None


def plan(asm: Assembly, cat: Catalog, shop: Shop, prefs: list[str] | None = None,
         finish: str | None = None) -> Purchase:
    assert shop.cut_service is not None
    one_shop = any(cat.preferences[p].avoid == "other_shop" for p in prefs or [] if p in cat.preferences)
    cut = shop.cut_service
    kerf = cut.kerf_mm
    pieces: list[StockPiece] = []
    by_material: dict[tuple, list[Part]] = defaultdict(list)
    for p in asm.parts:
        category = cat.stock_parts[p.stock].category
        board = category in ("Board", "Sheet")  # both cut two-dimensionally
        key = ("board", category, p.material.species, p.material.thickness_mm) if board else (
            "timber", p.role, p.material.stock, p.material.species, p.material.section)
        by_material[key].append(p)
    for key, group in by_material.items():
        pieces.extend(_plan_boards(group, kerf, turn=key[1] == "Sheet") if key[0] == "board"
                      else _plan_timber(group, kerf))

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
                uses=", ".join(lb for g in group for lb in g.labels), note=sku.note, shop=shop.shop,
            )
        )

    needed: dict[tuple[str, str, str], int] = defaultdict(int)
    for j in asm.joints:
        for h in j.hardware:
            needed[(h.component, h.stock, h.display)] += h.qty
    for (component, stock, label), qty in needed.items():
        found = _hardware_sku(component, shop, cat, one_shop)
        if found is None:
            unpriced.append(f"{qty} x {label}")
            elsewhere = one_shop and _hardware_sku(component, shop, cat) is not None
            note = (
                f"Not stocked at {shop.shop}: ask there for an equivalent ({cat.stock_parts[stock].item})"
                if elsewhere else f"Not priced yet ({cat.stock_parts[stock].item})"
            )
            lines.append(
                BuyLine(
                    kind="hardware", stock=stock, name=label, qty=qty, unit_price=None, total=None,
                    uses=f"{qty} needed", note=note, shop=shop.shop if elsewhere else "",
                )
            )
            continue
        where, sku = found
        packs = math.ceil(qty / sku.pack)
        lines.append(
            BuyLine(
                kind="hardware", stock=stock, name=sku.name, qty=packs, unit_price=sku.price,
                total=None if sku.price is None else round(packs * sku.price, 2), sku=sku.sku, url=sku.url,
                uses=f"{qty} needed", note=sku.note, shop=where.shop,
            )
        )

    fin = cat.materials.chosen_finish(finish)
    area = sum(p.surface_m2 for p in asm.parts)
    found = _hardware_sku(fin.component, shop, cat, one_shop)
    oil = found[1] if found else None
    if found and oil and oil.coverage_m2_per_l and oil.volume_l:
        litres = area * fin.coats / oil.coverage_m2_per_l
        cans = max(1, math.ceil(litres / oil.volume_l))
        lines.append(
            BuyLine(
                kind="finish", stock=fin.stock, name=oil.name, qty=cans, unit_price=oil.price,
                total=None if oil.price is None else round(cans * oil.price, 2), sku=oil.sku, url=oil.url,
                uses=f"{area:.2f} m2, {fin.coats} coats (about {litres * 1000:.0f} ml)",
                note=" ".join(x for x in (
                    "Have this tone mixed at the colour centre; the price is the ready-mixed can's."
                    if getattr(fin, "mixed", False) else "", oil.note) if x),
                shop=found[0].shop,
            )
        )
    else:
        unpriced.append("finish")

    totals: dict[str, float] = defaultdict(float)
    by_shop: dict[str, float] = defaultdict(float)
    for ln in lines:
        if ln.total is not None:
            totals[ln.kind] += ln.total
            by_shop[ln.shop] += ln.total
    totals = {k: round(v, 2) for k, v in totals.items()}
    totals["total"] = round(sum(totals.values()), 2)
    shops = [shop.shop] + sorted({ln.shop for ln in lines if ln.shop and ln.shop != shop.shop})

    notes = [cut.note] if cut.note else []
    if cut.min_piece_mm:
        lo_l, lo_w = cut.min_piece_mm
        small = []
        for p in asm.parts:
            board = cat.stock_parts[p.stock].category in ("Board", "Sheet")  # both cut two-dimensionally
            if p.length_mm < lo_l or (board and p.width_mm < lo_w):
                small.append(p.label)
        if small:
            notes.append(
                f"{', '.join(small)} {'is' if len(small) == 1 else 'are'} smaller than the shop saw's smallest piece "
                f"({lo_l} x {lo_w} mm): have the longer piece cut, then saw {'it' if len(small) == 1 else 'them'} "
                "to size at home with a hand saw and a square."
            )
    if len(shops) > 1:
        extra = ", ".join(s for s in shops[1:])
        notes.append(f"{shop.shop} does not stock every fitting; the rest comes from {extra}.")
    return Purchase(
        shop=shop.shop, currency=shop.currency, retrieved=shop.retrieved, lines=lines, pieces=pieces,
        cuts=sum(p.cuts for p in pieces), totals=totals, unpriced=unpriced, notes=notes, shops=shops,
        by_shop={k: round(v, 2) for k, v in by_shop.items()},
    )
