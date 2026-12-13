from furniture_configurator.catalog import Catalog


def test_catalog_loads_and_references_resolve():
    cat = Catalog.load()
    assert len(cat.structures) == 17
    assert len(cat.connections) >= 39
    assert len(cat.stock_parts) >= 47
    assert set(cat.products) == {"play-table", "desk", "table", "bench", "stool", "shelf", "cabinet", "bed", "wall-shelf"}
    assert {o for o in cat.options if cat.options[o].design} >= {"PT-A", "PT-B", "DK-A", "DK-B", "BN-A", "BN-B", "BN-C", "BN-D", "SH-A", "SH-B"}
    assert cat.errors == []


def test_size_mark_heights():
    cat = Catalog.load()
    assert cat.heights(2) == (310, 530)
    assert cat.heights(3) == (350, 590)


def test_size_mark_0_has_no_verified_heights():
    cat = Catalog.load()
    try:
        cat.heights(0)
    except ValueError:
        return
    raise AssertionError("size mark 0 should not have heights until verified")


def test_size_marks_carry_a_rising_stature_band_for_the_size_figures():
    cat = Catalog.load()
    marks = sorted(cat.size_marks.values(), key=lambda m: m.size_mark)
    bands = [m.stature_mm for m in marks]
    assert all(b is not None and b[0] < b[1] for b in bands)
    assert [b[0] for b in bands] == sorted(b[0] for b in bands)
    assert [b[1] for b in bands] == sorted(b[1] for b in bands)


def test_play_table_options_use_kid_suitable_structures():
    cat = Catalog.load()
    for option in cat.play_table_options.values():
        for st in option.structures:
            assert cat.structures[st].kid_fit in {"High", "Medium"}, (option.id, st)


def test_desk_size_mark_7_uses_the_adult_desk_height():
    cat = Catalog.load()
    desk = cat.options["DK-A"].design
    assert cat.heights(7, desk) == (460, 740)
    assert cat.heights(7) == (510, 822)  # the size mark itself is unchanged


def test_every_species_has_the_properties_the_checks_need():
    cat = Catalog.load()
    for s in cat.materials.species:
        assert s.e_mpa and s.density_kg_m3 and s.fm_k_mpa, s.id


def test_hardware_only_shop_needs_no_cutting_service():
    cat = Catalog.load()
    assert cat.shops["obi-ch"].hardware_only and cat.shops["obi-ch"].cut_service is None
    assert cat.shops["hornbach-ch"].cut_service is not None
