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
from .spec import DesignSpec

WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"


@lru_cache(maxsize=1)
def catalog() -> Catalog:
    return Catalog.load()


def catalog_json(cat: Catalog) -> dict:
    options = []
    for o in cat.play_table_options.values():
        if o.design is None:
            continue
        d = o.design
        st = cat.structures[d.generator]
        options.append(
            {
                "id": o.id, "name": d.name, "tagline": d.tagline, "concept": o.concept,
                "pros": o.pros, "cons": o.cons, "tool_tier": o.tool_tier,
                "structure": {"id": st.id, "pattern": st.pattern},
                "defaults": {**d.defaults, "leg_inset_mm": d.leg_inset_mm},
                "limits": {k: list(v) for k, v in d.limits.items()},
                "size_marks": d.size_marks,
                "roles": list(d.roles),
            }
        )
    return {
        "options": options,
        "size_marks": [m.model_dump() for m in cat.size_marks.values()],
        "tiers": [t.model_dump() for t in cat.materials.tiers],
        "species": [s.model_dump() for s in cat.materials.species],
        "shops": [
            {"id": s.id, "shop": s.shop, "currency": s.currency, "retrieved": s.retrieved}
            for s in cat.shops.values()
        ],
        "rules": {
            **{r.id: r.rule + ": " + r.threshold for r in cat.safety_rules.values()},
            **{r.id: r.rule + ": " + r.description for r in cat.functional_rules.values()},
        },
    }


def create_app() -> FastAPI:
    app = FastAPI(title="Furniture configurator", version="0.2.0")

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
