"""FastAPI backend for the web configurator. Run with `fc serve`.

GET  /api/catalog    everything the UI needs to draw its controls
POST /api/design     DesignSpec -> parts, joints, shopping list, cost tiers, build manual
POST /api/design/model  DesignSpec -> only what the 3D view draws (the pictures on the chat's choice cards)
POST /api/manual/pdf  the build manual as a PDF: the design, with the step drawings the browser made from
                     its 3D view (manual_pdf.py; the layout needs the api extra's reportlab)
POST /api/room/fit   the room the 3D view shows a piece in, and whether the piece fits it (room.py)
POST /api/part       a clicked part: what can change, suggestions (part_edits.inspect)
POST /api/part/preview  what one change to a part does, with every way to apply it (part_edits.preview)
GET  /api/assistant  whether the chat design assistant can run here, its model and agents
POST /api/chat       one chat turn with the design assistant, streamed as server-sent events; the
                     message can carry up to 4 reference images (see assistant/references.py)
/api/quality/...     ratings, criteria, generations and eval runs (see quality_api)
GET  /healthz        liveness probe
The built web app (web/dist) is served at / when present.

For a public deployment, guard.py adds an access code, a daily spend cap and a per-visitor chat limit
(FC_ACCESS_CODE, FC_DAILY_BUDGET_USD, FC_CHAT_PER_HOUR); all are off unless set.

Every chat turn is stored for rating in data/quality.sqlite3 (FC_DATA_DIR moves it; FC_RECORD=0 turns
recording off).
"""
from __future__ import annotations

import json
import os
import re
from collections.abc import AsyncIterator
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .assistant import references
from .catalog import Catalog
from .design import build, to_json
from .evals.store import Store, data_dir
from .fixes import suggest
from .guard import (
    LOCKED_REASON,
    ChatGuard,
    access_help_url,
    chat_locked,
    install_access_gate,
    verification_meta,
    with_verification_meta,
)
from .part_edits import PartError, inspect, preview
from .preferences import offered
from .probe import MAX_PROBES, probe
from .quality_api import quality_router
from .room import RoomSettings, resolve, room_fit
from .spec import INSIDE, DesignSpec, label, round_limits
from .steps import open_steps
from .steps import step as guided_step

WEB_DIST = Path(__file__).resolve().parents[2] / "web" / "dist"
MAX_MANUAL_BODY = 48_000_000  # bytes of one POST /api/manual/pdf: the design and its drawings as base64


# what the 3D view needs to draw a design (POST /api/design/model)
MODEL_KEYS = ("spec", "ok", "errors", "checks", "title", "product", "family", "dimensions", "seat_height_mm",
              "edge_radius_mm", "finish", "materials", "parts", "joints", "movers", "layout", "measurements")

INSIDE_LABELS = {"none": "Empty", "1": "1 shelf", "2": "2 shelves", "3": "3 shelves", "4": "4 shelves",
                 "rail": "Clothes rail"}


@lru_cache(maxsize=1)
def catalog() -> Catalog:
    return Catalog.load()


_STARTS: dict[int, dict[str, dict]] = {}


def product_starts(cat: Catalog) -> dict[str, dict]:
    """What each product starts as, for the gallery a new visit opens with: its first style at that style's own
    sizes, and the lowest total among the cost levels that pass every check. Worked out once per catalog."""
    known = _STARTS.get(id(cat))
    if known is not None:
        return known
    starts: dict[str, dict] = {}
    for o in cat.options.values():
        if o.design is None or o.product in starts:
            continue
        r = build(DesignSpec(option=o.id), cat)
        if r.assembly is None:
            continue
        totals = [t.total for t in r.tiers if t.ok and t.checks_ok and t.total is not None]
        starts[o.product] = {
            "option": o.id,
            "from_total": min(totals) if totals else None,
            "currency": r.purchase.currency if r.purchase else "CHF",
            "length_mm": r.assembly.length_mm, "width_mm": r.assembly.width_mm, "height_mm": r.assembly.height_mm,
        }
    _STARTS.clear()
    _STARTS[id(cat)] = starts
    return starts


def catalog_json(cat: Catalog) -> dict:
    starts = product_starts(cat)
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
                "id": o.id, "product": o.product, "family": cat.products[o.product].family, "name": d.name, "tagline": d.tagline, "concept": o.concept,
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
                           ("length_mm", "width_mm", "height_mm", "shelves", "leg_inset_mm", "leg_section_mm",
                            "top_shape", "corner_radius_mm", "drawer_width_mm", "drawer_height_mm",
                            "drawer_align", "drawer_insert", "compartments_mm", "tray", "tray_compartments",
                            "rim_height_mm", "columns", "inside", "wall", "mount_height_mm", "supports",
                            "shelf_load")},
                # plan shapes the top may take; a round top's diameter range
                "shapes": list(d.shapes),
                "round_limits": list(round_limits(d) or []) if "round" in d.shapes else [],
                "roles": {k: {"kind": r.kind, "tier_role": r.tier_role or k,
                              "thickness": list(r.thickness_choice_mm) if r.thickness_choice_mm else None}
                          for k, r in d.roles.items()},
                # what each compartment can have in front of it (SH-B), in the order to offer them
                "fronts": [{"id": k, "label": v.get("label", k), "pros": v.get("pros", ""), "cons": v.get("cons", "")}
                           for k, v in d.params.get("fronts", {}).get("kinds", {}).items()]
                if "fronts" in d.controls else [],
                # what may sit behind a pair of doors: loose shelves or a clothes rail
                "inside": [{"id": k, "label": INSIDE_LABELS[k]} for k in INSIDE] if "inside" in d.controls else [],
                # a play tray on the top (generators/tray.py): its kinds in the order to offer them, the rim heights
                "tray": {
                    "kinds": [{"id": k, "label": v.get("label", k), "pros": v.get("pros", ""), "cons": v.get("cons", "")}
                              for k, v in d.params.get("tray", {}).get("kinds", {}).items()],
                    "rim_heights_mm": list(d.params.get("tray", {}).get("rim_heights_mm", [])),
                } if "tray" in d.controls else None,
                # storage benches: lift_off or hinged, from the lid joint's connection
                "lid": cat.connections[d.joints["lid"].connection].params.get("lid_kind") if "lid" in d.joints else None,
                # fittings the user can pick per joint (handles, hinges, shelf pins, ...), first is the default
                "hardware": {k: [j.connection for j in offered(d, k)] for k in d.joints if len(offered(d, k)) > 1},
                # the steps of the guided path this style has something for (steps.yaml)
                "steps": open_steps(o.id, cat),
            }
        )
    products = [
        {"id": p.id, "name": p.name, "noun": p.noun, "blurb": p.blurb, "family": p.family,
         "pieces": p.pieces,
         "start": starts.get(p.id),
         "options": [o["id"] for o in options if o["product"] == p.id]}
        for p in cat.products.values()
    ]
    return {
        "products": [p for p in products if p["options"]],
        "options": options,
        "size_marks": [m.model_dump() for m in cat.size_marks.values()],
        "tiers": [t.model_dump() for t in cat.materials.tiers],
        "preferences": [
            {"id": p.id, "label": p.label, "short": p.short, "help": p.help} for p in cat.preferences.values()
        ],
        "species": [s.model_dump() for s in cat.materials.species],
        # the guided path: its steps in order (which of them a style has is on the option)
        "steps": [{"id": s["id"], "title": s["title"]} for s in cat.steps.get("steps", [])],
        # finishes to choose from; the first is the default
        "finishes": [{"id": f.id, "label": f.label, "blurb": f.blurb, "pros": f.pros, "cons": f.cons,
                      "colour": f.colour, "mixed": f.mixed} for f in cat.materials.finishes],
        "shops": [
            {"id": s.id, "shop": s.shop, "currency": s.currency, "retrieved": s.retrieved,
             "hardware_only": s.hardware_only}
            for s in cat.shops.values()
        ],
        "connections": {
            c.id: {"name": c.connection, "params": {k: v for k, v in c.params.items() if k != "holes"}}
            for c in cat.connections.values()
        },
        # where a table's drawers may sit, and the dividers any drawer may take (drawers.yaml)
        "drawers": {
            "aligns": [{"id": k, **v} for k, v in cat.drawer_options.get("aligns", {}).items()],
            "inserts": [{"id": k, "label": v["label"], "pros": v.get("pros", ""), "cons": v.get("cons", "")}
                        for k, v in cat.drawer_options.get("inserts", {}).items()],
            "sides": [{"id": k, "label": v["label"], "pros": v.get("pros", ""), "cons": v.get("cons", "")}
                      for k, v in cat.drawer_options.get("sides", {}).items()],
        },
        # wall pieces: the walls they can be fixed to (with the plug each takes) and what goes on the shelves
        "walls": [{"id": w["id"], "label": w["label"], "hint": w.get("hint", ""), "plug": w["plug"]["label"],
                   "load_n": w["load_n"]} for w in cat.walls.get("walls", [])],
        "shelf_loads": [{"id": x["id"], "label": x["label"], "kg_per_m": x["kg_per_m"], "hint": x.get("hint", "")}
                        for x in cat.walls.get("loads", [])],
        # the room the 3D view can show a piece in: sizes, floors, paints, places (room.yaml)
        "room": {k: cat.room.get(k) for k in ("default", "limits", "floors", "walls", "places",
                                                "place_by_product", "place_by_family")},
        "rules": {
            **{r.id: r.rule + ": " + r.threshold for r in cat.safety_rules.values()},
            **{r.id: r.rule + ": " + r.description for r in cat.functional_rules.values()},
        },
    }


class ChatImage(BaseModel):
    """A reference image, scaled down in the browser: base64 without the data: prefix."""

    media_type: Literal["image/jpeg", "image/png", "image/webp", "image/gif"]
    data: str = Field(max_length=references.b64_length(references.MAX_IMAGE_BYTES))
    thumb: str | None = Field(default=None, max_length=references.b64_length(references.MAX_THUMB_BYTES))


class ChatRequest(BaseModel):
    conversation_id: str | None = Field(default=None, max_length=64)
    message: str = Field(max_length=4000)
    spec: dict[str, Any] | None = None
    part: str | None = Field(default=None, max_length=64)  # the part selected in the 3D view
    images: list[ChatImage] = Field(default_factory=list, max_length=references.MAX_PER_MESSAGE)
    # choice cards the person tapped since the last reply ("Which handles?: Leather pull")
    picked: list[Annotated[str, Field(max_length=160)]] = Field(default_factory=list, max_length=8)
    room: RoomSettings | None = None  # the room the 3D view shows the piece in, if the person set one up


class ManualRequest(BaseModel):
    """A design, the name it goes by, and the drawings the browser made of it (manual_pdf.Pictures.from_payload:
    cover, steps, details and parts as PNG data URLs)."""

    spec: DesignSpec
    name: str = Field(default="", max_length=80)
    pictures: dict[str, Any] | None = None


class RoomFitRequest(BaseModel):
    """A piece's plan size and top above the floor, and the room to fit it into."""

    room: RoomSettings
    family: str = Field(max_length=24)
    product: str = Field(default="", max_length=40)
    length_mm: float = Field(ge=0, le=100_000)
    width_mm: float = Field(ge=0, le=100_000)
    top_mm: float = Field(ge=0, le=100_000)


class ProbeRequest(BaseModel):
    """A design and a few changes to try on it, each on its own."""

    spec: DesignSpec
    patches: list[dict[str, Any]] = Field(max_length=MAX_PROBES)


class PartRequest(BaseModel):
    spec: DesignSpec
    part: str = Field(max_length=64)


class PartPreviewRequest(PartRequest):
    edit: str | None = Field(default=None, max_length=32)
    value: int | float | str | None = None
    patch: dict[str, Any] | None = None  # a suggestion's change, checked against DesignSpec
    free: bool = False  # the value is one of its own for a setting offered as a few values (the edit's `free`)


def sse(event: dict) -> str:
    return f"data: {json.dumps(event)}\n\n"


def recording_on() -> bool:
    return os.environ.get("FC_RECORD", "").strip().lower() not in {"0", "off", "false", "no"}


class BuiltAssets(StaticFiles):
    """The built script and styles. Their file names carry a hash of their content, so a browser may keep them
    for good: a new release has new names."""

    async def get_response(self, path: str, scope: Any) -> Response:
        response = await super().get_response(path, scope)
        if response.status_code == 200:
            response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
        return response


def create_app(assistant: Any = None, store: Store | None = None) -> FastAPI:
    """The app. `assistant` replaces the design assistant (tests pass one with a mocked client) and
    `store` the quality store (tests pass one in a temporary folder)."""
    app = FastAPI(title="Furniture configurator", version="0.5.0")
    state: dict[str, Any] = {"assistant": assistant, "store": store}
    guard = ChatGuard(data_dir())
    install_access_gate(app)
    # The web app is one large script and the catalog a long list: sent compressed they are about a third of
    # the size, which is most of the wait on a phone. The chat's event stream is left as it is (the middleware
    # skips text/event-stream), so replies keep arriving word by word.
    app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)

    @app.middleware("http")
    async def limit_chat_body(request: Request, call_next: Any) -> Any:
        # Refuse an oversized chat message before reading it; the browser scales images down well below this.
        if request.url.path == "/api/chat":
            length = request.headers.get("content-length", "")
            if length.isdigit() and int(length) > references.MAX_CHAT_BODY:
                return JSONResponse({"detail": "The message is too large. Attach fewer or smaller images."},
                                    status_code=413)
        if request.url.path == "/api/manual/pdf":
            length = request.headers.get("content-length", "")
            if length.isdigit() and int(length) > MAX_MANUAL_BODY:
                return JSONResponse({"detail": "The drawings are too large for one manual."}, status_code=413)
        return await call_next(request)

    if assistant is not None and hasattr(assistant, "on_usage"):
        assistant.on_usage = guard.record

    def get_store() -> Store | None:
        if state["store"] is None and recording_on():
            state["store"] = Store.default()
            state["store"].mark_stale_runs()
        return state["store"]

    def get_assistant() -> Any:
        if state["assistant"] is None:
            from .assistant import Assistant

            state["assistant"] = Assistant(catalog(), store=get_store())
            state["assistant"].on_usage = guard.record
        return state["assistant"]

    def assistant_ready() -> tuple[bool, str]:
        if state["assistant"] is not None:
            return True, ""
        try:
            from .assistant import status
        except ImportError:
            return False, "Install the api extra to use the design assistant."
        info = status()
        return info["available"], info["reason"]

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict:
        return {"ok": True}

    @app.get("/api/catalog")
    def get_catalog() -> dict:
        return catalog_json(catalog())

    @app.post("/api/design")
    def post_design(spec: DesignSpec, tiers: bool = True) -> dict:
        """The design, built and checked. `tiers=false` leaves out the other cost levels, each of which is a build
        of its own: the web designer asks so while a handle in the 3D view is pulled."""
        cat = catalog()
        return to_json(build(spec, cat, tiers=tiers), cat)

    @app.post("/api/design/model")
    def post_design_model(spec: DesignSpec) -> dict:
        """Only what the 3D view draws (parts, joints, movers), for the pictures on the chat's choice cards."""
        cat = catalog()
        r = to_json(build(spec, cat, tiers=False), cat)
        return {k: r[k] for k in MODEL_KEYS if k in r}

    @app.post("/api/design/fixes")
    def post_design_fixes(spec: DesignSpec) -> dict:
        """Single changes that make a failing design pass every check (fixes.suggest), for one-tap fixes."""
        return {"fixes": suggest(spec, catalog())}

    @app.post("/api/design/probe")
    def post_design_probe(req: ProbeRequest) -> dict:
        """How the design comes out with each change (probe.probe): how far a handle in the 3D view can be pulled
        before a check fails or the piece cannot be built."""
        return {"probes": probe(req.spec, req.patches, catalog())}

    @app.post("/api/design/steps")
    def post_design_steps(spec: DesignSpec, step: str | None = None) -> dict:
        """One step of the guided path for this design (steps.step): the outline of all steps and this step's
        question sets, each a row of choice cards built from the catalog. No chat turn is involved."""
        try:
            return guided_step(spec, catalog(), step)
        except ValueError as e:  # a style the catalog does not have
            raise HTTPException(404, str(e)) from e

    @app.post("/api/manual/pdf")
    def post_manual_pdf(req: ManualRequest) -> Response:
        """The build manual as an A4 PDF: cover, tools, parts, fittings at full size, one or more pages per step
        with the browser's drawings, and the checks. A design that fails a check gets none."""
        try:
            from .manual_pdf import Pictures, manual_pdf
        except ImportError as e:  # reportlab comes with the api extra
            raise HTTPException(501, "Install the api extra for PDF manuals.") from e
        cat = catalog()
        r = to_json(build(req.spec, cat, tiers=False), cat)
        if not r.get("ok") or not r.get("steps"):
            raise HTTPException(422, "This design fails a check, so it has no build manual yet.")
        try:
            pictures = Pictures.from_payload(req.pictures)
        except ValueError as e:
            raise HTTPException(400, str(e)) from e
        try:
            pdf = manual_pdf(r, req.name, pictures)
        except (ValueError, OSError) as e:  # a picture that only fails when it is decoded
            raise HTTPException(400, "A drawing could not be read.") from e
        name = re.sub(r"[^a-z0-9]+", "-", (req.name or r.get("title") or "design").lower()).strip("-") or "design"
        return Response(pdf, media_type="application/pdf",
                        headers={"Content-Disposition": f'attachment; filename="{name[:60]}-build-manual.pdf"'})

    @app.post("/api/room/fit")
    def post_room_fit(req: RoomFitRequest) -> dict:
        """The room with its values filled in, and whether the piece suits it (room.room_fit)."""
        cat = catalog()
        room = resolve(req.room, cat)
        box = {"length_mm": req.length_mm, "width_mm": req.width_mm, "top_mm": req.top_mm}
        return {"room": room, "fit": room_fit(room, req.family, req.product, box, cat)}

    @app.post("/api/part")
    def post_part(req: PartRequest) -> dict:
        try:
            return inspect(req.spec, req.part, catalog())
        except PartError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.post("/api/part/preview")
    def post_part_preview(req: PartPreviewRequest) -> dict:
        try:
            return preview(req.spec, req.part, catalog(), edit=req.edit, value=req.value, patch=req.patch,
                           free=req.free)
        except PartError as e:
            raise HTTPException(status_code=400, detail=str(e)) from e

    @app.get("/api/assistant")
    def get_assistant_status(request: Request) -> dict:
        try:
            from .assistant import status
        except ImportError:
            return {"available": False, "model": None, "agents": [],
                    "reason": "Install the api extra to use the design assistant."}
        info = status()
        if state["assistant"] is not None:
            info = {**info, "available": True, "reason": "", "model": state["assistant"].model}
        if info["available"] and chat_locked(request):
            # FC_ACCESS_SCOPE=chat: the designer is open, the chat waits for the access code.
            info = {**info, "available": False, "locked": True, "reason": LOCKED_REASON,
                    "access_help": access_help_url()}
        return {**info, "budget": guard.budget.status()}

    @app.post("/api/chat")
    async def post_chat(req: ChatRequest, request: Request) -> StreamingResponse:
        images = [i.model_dump() for i in req.images]
        try:
            references.check(images)
            refusal = guard.refuse(request)  # a refused image does not count against the visitor's hourly limit
        except references.ImageError as e:
            refusal = str(e)

        async def events() -> AsyncIterator[str]:
            if refusal:
                yield sse({"type": "error", "message": refusal})
                yield sse({"type": "done"})
                return
            try:
                from .assistant import status

                if state["assistant"] is None and not (info := status())["available"]:
                    yield sse({"type": "error", "message": info["reason"]})
                    yield sse({"type": "done"})
                    return
                chat = get_assistant().chat(req.conversation_id, req.message, req.spec, part=req.part,
                                            images=images, picked=req.picked,
                                            room=req.room.model_dump() if req.room else None)
                async for event in chat:
                    yield sse(event)
            except ImportError:
                yield sse({"type": "error", "message": "Install the api extra to use the design assistant."})
                yield sse({"type": "done"})

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    app.include_router(quality_router(get_store, get_assistant, assistant_ready))

    if WEB_DIST.is_dir():
        app.mount("/assets", BuiltAssets(directory=WEB_DIST / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str) -> FileResponse:
            target = (WEB_DIST / path).resolve()
            if path and target.is_file() and WEB_DIST in target.parents and target.name != "index.html":
                # pictures and icons beside the page: they change with a release at most
                return FileResponse(target, headers={"Cache-Control": "public, max-age=3600"})
            # the page itself is always asked for again, so a new release is picked up on the next visit
            fresh = {"Cache-Control": "no-cache"}
            if verification_meta():
                return HTMLResponse(with_verification_meta((WEB_DIST / "index.html").read_text()), headers=fresh)
            return FileResponse(WEB_DIST / "index.html", headers=fresh)

    return app


app = create_app()
