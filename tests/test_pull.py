"""What the handles in the 3D view rely on: a size of the piece follows its setting one to one, and a value along
the way can be tried without building everything about the design."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from furniture_configurator.api import create_app
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import DesignSpec, build, to_json
from furniture_configurator.probe import MAX_PROBES, probe


@pytest.fixture(scope="module")
def cat() -> Catalog:
    return Catalog.load()


@pytest.fixture(scope="module")
def client() -> TestClient:
    return TestClient(create_app())


def offered() -> list[str]:
    cat = Catalog.load()
    return [o.id for o in cat.options.values() if o.design is not None]


def box(d: dict) -> list[float]:
    """The outside of the piece as built, without what stands out of it (knobs, own parts)."""
    moving = {p for m in d["movers"] for p in m["parts"]}
    still = [p for p in d["parts"] if p["id"] not in moving]
    return [
        max(p["center"][k] + p["size"][k] / 2 for p in still) - min(p["center"][k] - p["size"][k] / 2 for p in still)
        for k in (0, 1)
    ]


@pytest.mark.parametrize("oid", offered())
def test_a_side_handle_stays_on_the_side_it_pulls(cat: Catalog, oid: str) -> None:
    """The handles assume that a piece grows to both sides of its middle by as much as its size grows."""
    before = to_json(build(DesignSpec(option=oid), cat, tiers=False), cat)
    for axis, field in enumerate(("length_mm", "width_mm")):
        if field not in cat.options[oid].design.controls:
            continue
        now = before["spec"][field]
        lo, hi = cat.options[oid].design.limits[field]
        for step in (50, -50, 100, -100):
            if not lo <= now + step <= hi:
                continue
            after = to_json(build(DesignSpec(**{"option": oid, field: now + step}), cat, tiers=False), cat)
            if "parts" not in after:
                continue  # it cannot be built there: the handle says so
            assert box(after)[axis] - box(before)[axis] == pytest.approx(step, abs=1), f"{oid} {field} {step:+}"
            break
        else:
            pytest.fail(f"{oid}: no other {field} can be built")


def test_a_probe_says_how_the_piece_comes_out(cat: Catalog) -> None:
    out = probe(DesignSpec(option="SH-A"), [{}, {"length_mm": 1800}, {"length_mm": 99999}], cat)
    assert out[0]["verdict"] in ("pass", "warn")
    assert out[1]["verdict"] == "fail", "a shelf this wide sags"
    assert out[2] == {"verdict": "error", "total": None}
    whole = to_json(build(DesignSpec(option="SH-A"), cat, tiers=False), cat)
    assert out[0]["total"] == whole["purchase"]["totals"]["total"]


def test_a_design_can_be_asked_for_without_its_cost_levels(client: TestClient) -> None:
    whole = client.post("/api/design", json={"option": "PT-A"}).json()
    quick = client.post("/api/design?tiers=false", json={"option": "PT-A"}).json()
    assert whole["tiers"] and not quick["tiers"]
    assert {**whole, "tiers": []} == {**quick, "tiers": []}, "all else is the same design"


def test_the_probe_agrees_with_the_design(cat: Catalog, client: TestClient) -> None:
    patches = [{"height_mm": h} for h in (400, 600, 1200, 1800, 2000)]
    r = client.post("/api/design/probe", json={"spec": {"option": "SH-A"}, "patches": patches})
    assert r.status_code == 200
    for patch, got in zip(patches, r.json()["probes"], strict=True):
        d = client.post("/api/design", json={"option": "SH-A", **patch}).json()
        want = "error" if "parts" not in d else {c["status"] for c in d["checks"]}
        assert got["verdict"] == ("error" if want == "error" else "fail" if "fail" in want else "warn" if "warn" in want else "pass")


def test_a_probe_takes_only_so_many_values(client: TestClient) -> None:
    spec = {"option": "SH-A"}
    assert client.post("/api/design/probe", json={"spec": spec, "patches": [{}] * (MAX_PROBES + 1)}).status_code == 422


def test_a_value_that_is_no_design_is_an_error_not_a_crash(client: TestClient) -> None:
    r = client.post("/api/design/probe", json={"spec": {"option": "SH-A"}, "patches": [{"length_mm": "wide"}, {"nonsense": 1}]})
    assert r.status_code == 200
    assert r.json()["probes"][0]["verdict"] == "error"
    r = client.post("/api/design/probe", json={"spec": {"option": "nope"}, "patches": [{}]})
    assert r.json()["probes"][0]["verdict"] == "error"


def test_the_layout_says_how_far_a_row_of_drawers_can_go(cat: Catalog) -> None:
    """The handle that moves the drawers goes exactly as far as the drawers do."""
    def at(align: str, **kw: object) -> tuple[float, float]:
        d = to_json(build(DesignSpec(option="PT-A", drawer_align=align, **kw), cat, tiers=False), cat)
        x = next(p["center"][0] for p in d["parts"] if p["id"] == "drawer-1-front")
        return x, d["layout"]["sides"]["front"]["room_mm"]

    for kw in ({"length_mm": 800, "drawers": 1, "drawer_width_mm": 220},
               {"length_mm": 1400, "drawers": 1, "drawer_width_mm": 494},
               {"length_mm": 1200, "drawers": 2, "drawer_width_mm": 250}):
        left, room = at("left", **kw)
        right, _ = at("right", **kw)
        assert right - left == pytest.approx(room, abs=1)
