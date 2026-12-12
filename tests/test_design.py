import pytest

from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.purchase import _ffd
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat():
    return Catalog.load()


def part(result, pid):
    return result.assembly.part(pid)


@pytest.mark.parametrize("mark", [1, 2, 3])
def test_frame_leg_and_apron_lengths_match_hand_calculation(cat, mark):
    # Spruce: top 28 mm (CP-02), legs 54x54 (CP-07), aprons 24x74 (CP-10); inset 15 mm.
    r = build(DesignSpec(option="PT-A", size_mark=mark, length_mm=800, width_mm=600, tier="essential"), cat)
    assert r.ok, r.errors
    _, table = cat.heights(mark)
    assert part(r, "leg-1").length_mm == table - 28
    assert part(r, "apron-1").length_mm == 800 - 2 * 15 - 2 * 54
    assert part(r, "apron-2").length_mm == 600 - 2 * 15 - 2 * 54
    assert part(r, "apron-1").width_mm == 74 and part(r, "apron-1").thickness_mm == 24
    top = part(r, "top")
    assert top.center[2] + top.size[2] / 2 == table


@pytest.mark.parametrize("mark", [1, 2, 3])
def test_direct_legs_leg_length(cat, mark):
    r = build(DesignSpec(option="PT-B", size_mark=mark, tier="essential"), cat)
    assert r.ok, r.errors
    plate_t = cat.connections["CN-08"].params["plate_thickness_mm"]
    _, table = cat.heights(mark)
    assert part(r, "leg-1").length_mm == table - 28 - plate_t


def test_every_part_maps_to_a_stock_item_of_the_option(cat):
    for option in ("PT-A", "PT-B", "DK-A", "DK-B", "BN-A", "BN-B", "SH-A"):
        for tier in ("essential", "select", "premium"):
            r = build(DesignSpec(option=option, tier=tier), cat)
            assert r.ok, (option, tier, r.errors)
            allowed = cat.options[option].stock_parts
            for p in r.assembly.parts:
                assert p.stock in allowed, (option, tier, p.id, p.stock)
                assert cat.stock_parts[p.stock].solid_wood is True


def test_hardware_counts(cat):
    a = build(DesignSpec(option="PT-A", length_mm=800, width_mm=600, tier="essential"), cat).assembly
    kinds = [j.kind for j in a.joints]
    assert kinds.count("leg_frame") == 4
    assert kinds.count("floor") == 4
    # clips: ceil(662/300)=3 per long apron, max(2, ceil(462/300))=2 per short apron
    assert kinds.count("top_fixing") == 10
    b = build(DesignSpec(option="PT-B", tier="essential"), cat).assembly
    assert [j.kind for j in b.joints].count("leg_top") == 4


def test_premium_frame_is_all_oak_and_dearer_than_essential(cat):
    r = build(DesignSpec(option="PT-A", tier="premium"), cat)
    assert {p.material.species for p in r.assembly.parts} == {"Eiche"}
    totals = {t.id: t.total for t in r.tiers}
    assert totals["essential"] < totals["select"] < totals["premium"]


def test_tier_falls_back_to_next_species_when_shop_lacks_size(cat):
    # No 27-28 mm oak top at Hornbach CH: premium direct-legs table falls back to beech.
    r = build(DesignSpec(option="PT-B", tier="premium"), cat)
    assert r.ok
    assert r.assembly.materials["top"].species == "Buche"
    assert r.assembly.materials["legs"].species == "Eiche"


def test_design_that_cannot_be_built_produces_no_outputs(cat):
    # No 27-28 mm oak board at Hornbach CH.
    r = build(DesignSpec(option="PT-B", species={"top": "Eiche"}), cat)
    assert not r.ok
    assert r.assembly is None and r.purchase is None and r.steps is None
    assert "no oak board" in r.errors[0]
    j = to_json(r, cat)
    assert "parts" not in j and "steps" not in j
    assert all(t["ok"] for t in j["tiers"])  # the tiers use their own species and still work


def test_out_of_range_inputs_are_rejected(cat):
    r = build(DesignSpec(option="PT-A", length_mm=2000), cat)
    assert not r.ok and "Length 2000 mm is outside" in r.errors[0]


def test_leg_inset_limit_keeps_the_mounting_plates_under_the_top(cat):
    r = build(DesignSpec(option="PT-B", leg_inset_mm=40, tier="essential"), cat)
    assert not r.ok and "outside" in r.errors[0]
    lo = cat.options["PT-B"].design.limits["leg_inset_mm"][0]
    assert build(DesignSpec(option="PT-B", leg_inset_mm=lo, tier="essential"), cat).ok


def test_ffd_respects_kerf():
    packed = _ffd([("a", 1000), ("b", 1000), ("c", 500)], 2500, 4)
    assert packed is not None and len(packed) == 2  # 1000+4+1000+4+500 = 2508 > 2500
    assert _ffd([("a", 3000)], 2500, 4) is None


def test_manual_numbers_come_from_the_design(cat):
    r = build(DesignSpec(option="PT-A", tier="essential"), cat)
    ids = [s.id for s in r.steps]
    assert ids[0] == "buy" and ids[-1] == "finish"
    text = " ".join(" ".join(s.items) for s in r.steps)
    assert "502 mm" in text  # leg cut length
    assert "SF-12" in text and "SF-13" in text
    assert "cap nut" in text and "not checked yet" not in text
    assert "Checked against project rules" in text
    shown = {p for s in r.steps for p in s.show}
    assert shown == {p.id for p in r.assembly.parts}


@pytest.mark.parametrize("option", ["PT-A", "PT-B", "DK-A", "DK-B", "BN-A", "BN-B", "SH-A"])
def test_every_design_has_a_manual_whose_steps_show_every_part(cat, option):
    r = build(DesignSpec(option=option), cat)
    assert r.ok, r.errors
    ids = [s.id for s in r.steps]
    assert ids[0] == "buy" and ids[-1] == "finish" and "oil" in ids
    assert {p for s in r.steps for p in s.show} == {p.id for p in r.assembly.parts}
    joints = {j.id for j in r.assembly.joints}
    assert all(j in joints for s in r.steps for j in s.joints)
