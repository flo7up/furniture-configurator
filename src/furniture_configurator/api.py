"""FastAPI backend for the web configurator. Run with `fc serve`.

GET  /api/catalog   everything the UI needs to draw its controls
POST /api/design    DesignSpec -> parts, joints, shopping list, cost tiers, build manual
The built web app (web/dist) is served at / when present.
"""
from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .catalog import Catalog
from .design import build, to_json
from .spec import DesignSpec, label

WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


@lru_cache(maxsize=1)
def catalog() -> Catalog:
    return Catalog.load()


def catalog_json(cat: Catalog) -> dict:
    options = []
    for o in cat.options.values():
        if o.design is None:
            continue
        d = o.design
        st = cat.structures[d.generator]
        heights = {}
        for mark in d.size_marks:
            seat, table = cat.heights(mark, d)
            over = d.height_overrides.get(mark)
            heights[str(mark)] = {
                "seat_height_mm": seat, "table_height_mm": table,
                "height_mm": seat if d.height_from == "seat" else table,
                "label": over.label if over else "",
            }
        options.append(
            {
                "id": o.id, "product": o.product, "name": d.name, "tagline": d.tagline, "concept": o.concept,
                "pros": o.pros, "cons": o.cons, "tool_tier": o.tool_tier,
                "structure": {"id": st.id, "pattern": st.pattern},
                "defaults": {**d.defaults, "leg_inset_mm": d.leg_inset_mm},
                "limits": {k: list(v) for k, v in d.limits.items()},
                "size_marks": d.size_marks,
                "heights": heights,
                "height_from": d.height_from,
                "surface": d.surface.model_dump(),
                "controls": d.controls,
                "presets": d.presets,
                "labels": {k: label(d, k) for k in
                           ("length_mm", "width_mm", "height_mm", "shelves", "leg_inset_mm", "leg_section_mm")},
                "roles": {k: {"kind": r.kind, "tier_role": r.tier_role or k} for k, r in d.roles.items()},
            }
        )
    products = [
        {"id": p.id, "name": p.name, "noun": p.noun, "blurb": p.blurb,
         "options": [o["id"] for o in options if o["product"] == p.id]}
        for p in cat.products.values()
    ]
    return {
        "products": [p for p in products if p["options"]],
        "options": options,
        "size_marks": [m.model_dump() for m in cat.size_marks.values()],
        "tiers": [t.model_dump() for t in cat.materials.tiers],
        "species": [s.model_dump() for s in cat.materials.species],
        "shops": [
            {"id": s.id, "shop": s.shop, "currency": s.currency, "retrieved": s.retrieved,
             "hardware_only": s.hardware_only}
            for s in cat.shops.values()
        ],
        "connections": {
            c.id: {"name": c.connection, "params": {k: v for k, v in c.params.items() if k != "holes"}}
            for c in cat.connections.values()
        },
        "rules": {
            **{r.id: r.rule + ": " + r.threshold for r in cat.safety_rules.values()},
            **{r.id: r.rule + ": " + r.description for r in cat.functional_rules.values()},
        },
    }


def create_app() -> FastAPI:
    app = FastAPI(title="Furniture configurator", version="0.3.0")

    @app.get("/api/catalog")
    def get_catalog() -> dict:
        return catalog_json(catalog())

    @app.post("/api/design")
    def post_design(spec: DesignSpec) -> dict:
        cat = catalog()
        return to_json(build(spec, cat), cat)

    if WEB_DIST.is_dir():
        app.mount("/assets", StaticFiles(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            target = (WEB_DIST / path).resolve()
            if path and target.is_file() and WEB_DIST in target.parents:
                return FileResponse(target)
            return FileResponse(WEB_DIST / "index.html")

    return app


app = create_app()
