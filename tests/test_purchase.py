import pytest

from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build
from furniture_configurator.models import Sku
from furniture_configurator.purchase import _pack_greedy, _pack_one_size
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat():
    return Catalog.load()


def _sku(n, l, w, price):
    return Sku(sku=n, stock="CP-01", name=n, species="Fichte", size_mm=(l, w, 18), price=price)


def _no_overlap(boards, kerf):
    for b in boards:
        bl, bw = b.size
        x = 0.0
        for s in b.strips:
            y = 0.0
            for _, l, w in s.items:
                assert l <= s.length and y + w <= bw + 1e-6
                y += w + kerf
            x += s.length + kerf
        assert x - kerf <= bl + 1e-6


def test_guillotine_packs_with_kerf_and_never_turns_parts():
    rects = [("a", 1000, 300), ("b", 1000, 300), ("c", 600, 200), ("d", 600, 200)]
    boards = _pack_one_size(rects, _sku("big", 2000, 620, 10), kerf=4)
    assert boards is not None and len(boards) == 1  # a+b side by side (604 wide), c+d side by side
    _no_overlap(boards, 4)
    # a part wider than the board does not fit, even if it would fit turned
    assert _pack_one_size([("x", 300, 700)], _sku("big", 2000, 620, 10), kerf=4) is None


def test_greedy_mixes_board_sizes_when_cheaper():
    skus = [_sku("small", 800, 200, 3.75), _sku("big", 2500, 1230, 134.9)]
    rects = [("rail", 760, 100)]
    boards = _pack_greedy(rects, skus, kerf=4)
    assert [b.sku.sku for b in boards] == ["small"]


def test_board_parts_of_one_species_and_thickness_share_boards(cat):
    r = build(DesignSpec(option="SH-A", tier="essential"), cat)
    pieces = r.purchase.pieces
    assert any(len(p.parts) > 1 for p in pieces)
    assert sorted(pid for p in pieces for pid in p.parts) == sorted(p.id for p in r.assembly.parts)


def test_missing_fitting_comes_from_the_fallback_shop(cat):
    r = build(DesignSpec(option="PT-A"), cat)
    b = r.purchase
    bracket = next(ln for ln in b.lines if "Tischbeineckverbinder" in ln.name)
    assert bracket.shop == "OBI CH" and bracket.qty == 4 and bracket.total == pytest.approx(4.0)
    assert b.shops == ["Hornbach CH", "OBI CH"]
    assert not b.unpriced
    assert sum(b.by_shop.values()) == pytest.approx(b.totals["total"])


def test_every_fitting_is_priced(cat):
    for option in ("PT-A", "PT-B", "DK-A", "DK-B", "BN-A", "BN-B", "SH-A"):
        r = build(DesignSpec(option=option), cat)
        assert r.ok, (option, r.errors)
        assert r.purchase.unpriced == [], (option, r.purchase.unpriced)


def test_screw_count_adds_every_connection(cat):
    r = build(DesignSpec(option="PT-A", tier="essential"), cat)
    # 4 brackets x 4 screws + 10 angles x 2 screws
    screws = next(ln for ln in r.purchase.lines if "4 x 16" in ln.name)
    assert screws.uses == "36 needed"
