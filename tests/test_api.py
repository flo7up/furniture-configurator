import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from furniture_configurator.api import create_app


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


def test_catalog_lists_products_options_tiers_and_size_marks(client):
    j = client.get("/api/catalog").json()
    assert [p["id"] for p in j["products"]] == ["play-table", "desk", "table", "bench", "stool", "shelf", "cabinet", "bed",
                                              "wall-shelf"]
    assert {p["id"]: p["family"] for p in j["products"]} == {
        "play-table": "table", "desk": "table", "table": "table", "bench": "seat", "stool": "seat",
        "shelf": "carcass", "cabinet": "carcass", "bed": "bed", "wall-shelf": "wall"}
    assert {o["id"] for o in j["options"]} == {
        "PT-A", "PT-B", "DK-A", "DK-B", "TB-A", "BN-A", "BN-B", "BN-C", "BN-D", "SL-A", "SH-A", "SH-B",
        "CB-A", "CB-B", "CB-C", "CB-D", "BD-A", "WS-A", "WS-B"}
    assert [t["id"] for t in j["tiers"]] == ["essential", "select", "premium"]
    assert any(m["size_mark"] == 2 and m["table_height_mm"] == 530 for m in j["size_marks"])
    desk = next(o for o in j["options"] if o["id"] == "DK-A")
    assert desk["heights"]["7"] == {"seat_height_mm": 460, "table_height_mm": 740, "height_mm": 740, "label": "Adult"}
    bench = next(o for o in j["options"] if o["id"] == "BN-A")
    assert bench["heights"]["2"]["height_mm"] == 310 and bench["surface"]["label"] == "Seat"
    shelf = next(o for o in j["options"] if o["id"] == "SH-A")
    assert shelf["labels"]["length_mm"] == "Width" and "shelves" in shelf["controls"]
    # The 3D view sizes its fittings from the catalog, not from numbers in the frontend.
    assert j["connections"]["CN-11"]["params"]["angle_size_mm"] == [32, 32, 40]
    assert "holes" not in j["connections"]["CN-02"]["params"]


def test_design_returns_model_shopping_list_and_manual(client):
    j = client.post("/api/design", json={"option": "PT-A"}).json()
    assert j["ok"]
    assert len(j["parts"]) == 9
    # Glued boards and planed timber look different in 3D: the part says which it is.
    assert {p["stock_category"] for p in j["parts"]} == {"Board", "Timber"}
    assert j["purchase"]["currency"] == "CHF"
    assert j["purchase"]["totals"]["total"] > 0
    assert len(j["steps"]) >= 6
    assert {t["id"] for t in j["tiers"]} == {"essential", "select", "premium"}


def test_failing_design_returns_preview_and_checks_but_no_outputs(client):
    j = client.post("/api/design", json={"option": "PT-B", "sit_on": True}).json()
    assert not j["ok"] and j["preview"]
    assert j["parts"] and j["checks"]
    assert "purchase" not in j and "steps" not in j


def test_shelf_design(client):
    j = client.post("/api/design", json={"option": "SH-A", "height_mm": 1800, "shelves": 6}).json()
    assert j["ok"], j["errors"]
    assert j["title"] == "Open shelf" and j["dimensions"]["height_mm"] == 1800
    assert any(p["strips"] for p in j["purchase"]["pieces"])


def test_unknown_field_is_rejected(client):
    assert client.post("/api/design", json={"option": "PT-A", "colour": "red"}).status_code == 422


def test_large_answers_are_sent_compressed_and_the_chat_stream_is_not(client):
    r = client.get("/api/catalog", headers={"Accept-Encoding": "gzip"})
    assert r.status_code == 200
    assert r.headers.get("content-encoding") == "gzip"
    assert r.json()["products"]
    # the chat streams events: compressing would hold them back until the reply is complete
    r = client.post("/api/chat", json={"conversation_id": "t", "message": "hi", "spec": {"option": "PT-A"}},
                    headers={"Accept-Encoding": "gzip"})
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "content-encoding" not in r.headers
