from furniture_configurator.catalog import Catalog


def test_catalog_loads_and_references_resolve():
    cat = Catalog.load()
    assert len(cat.structures) == 16
    assert len(cat.connections) == 19
    assert len(cat.stock_parts) == 27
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


def test_play_table_options_use_kid_suitable_structures():
    cat = Catalog.load()
    for option in cat.play_table_options.values():
        for st in option.structures:
            assert cat.structures[st].kid_fit in {"High", "Medium"}, (option.id, st)
