import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from furniture_configurator.api import create_app


@pytest.fixture(scope="module")
def client():
    return TestClient(create_app())


def test_catalog_lists_options_tiers_and_size_marks(client):
    j = client.get("/api/catalog").json()
    assert {o["id"] for o in j["options"]} == {"PT-A", "PT-B"}
    assert [t["id"] for t in j["tiers"]] == ["essential", "select", "premium"]
    assert any(m["size_mark"] == 2 and m["table_height_mm"] == 530 for m in j["size_marks"])


def test_design_returns_model_shopping_list_and_manual(client):
    j = client.post("/api/design", json={"option": "PT-A"}).json()
    assert j["ok"]
    assert len(j["parts"]) == 9
    assert j["purchase"]["currency"] == "CHF"
    assert j["purchase"]["totals"]["total"] > 0
    assert len(j["steps"]) >= 6
    assert {t["id"] for t in j["tiers"]} == {"essential", "select", "premium"}


def test_unknown_field_is_rejected(client):
    assert client.post("/api/design", json={"option": "PT-A", "colour": "red"}).status_code == 422
