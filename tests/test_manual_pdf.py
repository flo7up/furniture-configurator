"""The PDF build manual (manual_pdf.py, manual_icons.py, POST /api/manual/pdf)."""
import base64
import io
import re

import pytest

pytest.importorskip("reportlab")
from PIL import Image

from furniture_configurator import manual_icons as ic
from furniture_configurator.catalog import Catalog
from furniture_configurator.design import build, to_json
from furniture_configurator.manual_pdf import MAX_PICTURES, Pictures, clean, manual_pdf
from furniture_configurator.spec import DesignSpec


@pytest.fixture(scope="module")
def cat():
    return Catalog.load()


def png(w: int = 40, h: int = 30, colour=(240, 200, 150)) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (w, h), colour).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def pages(pdf: bytes) -> int:
    return len(re.findall(rb"/Type\s*/Page\b", pdf))


def result(cat, **spec):
    return to_json(build(DesignSpec(**spec), cat, tiers=False), cat)


def test_every_buildable_option_gets_a_manual(cat):
    built = 0
    for option in cat.options:
        r = result(cat, option=option)
        if not r["ok"]:
            continue
        pdf = manual_pdf(r)
        assert pdf.startswith(b"%PDF"), option
        # cover, tools, parts, fittings, at least one page per step, checks
        assert pages(pdf) >= 4 + len(r["steps"]), option
        built += 1
    assert built >= 15


def test_a_design_that_fails_a_check_gets_no_manual(cat):
    r = result(cat, option="PT-B", sit_on=True)
    assert not r["ok"]
    with pytest.raises(ValueError, match="fails a check"):
        manual_pdf(r)


def test_pictures_go_into_the_pdf(cat):
    r = result(cat, option="PT-A")
    step = r["steps"][2]["id"]
    plain = manual_pdf(r)
    pics = Pictures.from_payload({
        "cover": png(160, 115),
        "steps": {s["id"]: png(140, 100) for s in r["steps"]},
        "details": {step: {"url": png(72, 72), "at": [0.4, 0.5], "corner": "tr"}},
        "parts": {p["id"]: png(64, 46) for p in r["parts"]},
    })
    assert pics.cover and len(pics.steps) == len(r["steps"]) and step in pics.details
    drawn = manual_pdf(r, "Kids' table", pics)
    assert drawn.startswith(b"%PDF")
    assert drawn.count(b"/Subtype /Image") > plain.count(b"/Subtype /Image")
    assert b"Kids' table" in drawn


def test_pictures_are_checked(cat):
    assert Pictures.from_payload(None) == Pictures()
    with pytest.raises(ValueError, match="base64"):
        Pictures.from_payload({"cover": "data:image/png;base64,***"})
    with pytest.raises(ValueError, match="PNG or JPEG"):
        Pictures.from_payload({"cover": base64.b64encode(b"GIF89a....").decode()})
    with pytest.raises(ValueError, match="cannot be read"):
        Pictures.from_payload({"cover": base64.b64encode(b"\x89PNG\r\n\x1a\nbroken").decode()})
    with pytest.raises(ValueError, match="Too many"):
        Pictures.from_payload({"steps": {str(i): png() for i in range(MAX_PICTURES + 1)}})
    with pytest.raises(ValueError, match="map ids"):
        Pictures.from_payload({"steps": [png()]})
    # a close-up without a place or with an unknown corner is left out, not an error
    p = Pictures.from_payload({"details": {"a": {"url": png(), "at": [0.5], "corner": "tr"},
                                           "b": {"url": png(), "at": [0.5, 0.5], "corner": "middle"}}})
    assert p.details == {}


def test_text_drops_rule_numbers_and_characters_the_font_lacks():
    assert clean("Tip-over when leaning (SF-04)") == "Tip-over when leaning"
    assert clean("SF-12: Finger-safe holes") == "Finger-safe holes"
    assert "?" not in clean("2 × 4 mm → 45° – done")
    assert clean("Öl für Buche") == "Öl für Buche"


def test_fittings_get_their_own_pictures_and_screws_their_true_size():
    assert ic.fitting_kind("Wood screw 4 x 16 mm")[0] == "screw"
    assert ic.fitting_kind("Remmers Hartwachsöl farblos 375 ml")[0] == "finish"
    assert ic.fitting_kind("Felt glide 25 mm")[0] != "other"
    assert ic.true_size("Wood screw 4 x 16 mm") == ("screw", 4.0, 16.0)
    assert ic.true_size("Hanger bolt M8 x 50")[1:] == (8.0, 50.0)
    assert ic.true_size("Corner bracket") is None
    assert ic.tool_icon("Drill/driver") is not ic.toolbox
    assert ic.tool_icon("Something new") is ic.toolbox


@pytest.fixture(scope="module")
def client():
    pytest.importorskip("fastapi")
    from fastapi.testclient import TestClient

    from furniture_configurator.api import create_app

    return TestClient(create_app())


def test_api_returns_the_pdf_as_a_download(client):
    r = client.post("/api/manual/pdf", json={"spec": {"option": "SH-A"}, "name": "Kinderregal",
                                             "pictures": {"cover": png(160, 115)}})
    assert r.status_code == 200
    assert r.headers["content-type"] == "application/pdf"
    assert r.headers["content-disposition"] == 'attachment; filename="kinderregal-build-manual.pdf"'
    assert r.content.startswith(b"%PDF") and b"Kinderregal" in r.content


def test_api_refuses_failing_designs_bad_pictures_and_huge_bodies(client):
    r = client.post("/api/manual/pdf", json={"spec": {"option": "PT-B", "sit_on": True}})
    assert r.status_code == 422
    r = client.post("/api/manual/pdf", json={"spec": {"option": "PT-A"}, "pictures": {"cover": "nope!"}})
    assert r.status_code == 400
    r = client.post("/api/manual/pdf", content=b"{}", headers={"content-type": "application/json",
                                                              "content-length": str(10**9)})
    assert r.status_code == 413
