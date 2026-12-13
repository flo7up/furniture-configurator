"""The room the 3D view shows a piece in, and whether the piece suits that room.

The room belongs to the person, not to the design: its size, floor and walls stay in their browser, and
nothing here changes the piece, its checks, its price or its build guide. `room_fit` answers the questions
a room raises before anyone saws: does the piece fit along the wall and under the ceiling, can a tall
cabinet that is put together lying down be tipped up under that ceiling, and is there floor left in front
to open its doors, pull out a chair or get into bed. Values come from catalog/room.yaml.

Frame: the room's width runs along the wall the piece stands at, its depth away from that wall. A piece's
length runs along that wall and its width away from it; a bed stands with its head end at the wall, so
its width runs along the wall and its length into the room.
"""
from __future__ import annotations

import math
from typing import Any

from pydantic import BaseModel, Field

from .catalog import Catalog

SIZE_KEYS = ("width_mm", "depth_mm", "height_mm")


class RoomSettings(BaseModel):
    """The room as the browser keeps it. Missing or unknown values fall back to room.yaml's defaults."""

    on: bool = True
    width_mm: float | None = None
    depth_mm: float | None = None
    height_mm: float | None = None
    place: str = Field(default="auto", max_length=16)  # auto: where this kind of piece usually stands
    floor: str | None = Field(default=None, max_length=24)
    walls: str | None = Field(default=None, max_length=24)


def _ids(cat: Catalog, key: str) -> list[str]:
    return [x["id"] for x in cat.room.get(key, [])]


def resolve(room: RoomSettings | dict[str, Any] | None, cat: Catalog) -> dict[str, Any]:
    """The room with every value filled in and kept inside the catalog's limits."""
    r = room if isinstance(room, RoomSettings) else RoomSettings(**(room or {}))
    d = cat.room.get("default", {})
    out: dict[str, Any] = {"on": r.on}
    for key in SIZE_KEYS:
        lo, hi = cat.room.get("limits", {}).get(key, (0, 100_000))
        value = getattr(r, key)
        if value is None or not math.isfinite(value):
            value = d.get(key, lo)
        out[key] = int(round(min(hi, max(lo, value)) / 10) * 10)  # whole centimetres
    out["place"] = r.place if r.place in _ids(cat, "places") else "auto"
    out["floor"] = r.floor if r.floor in _ids(cat, "floors") else d.get("floor")
    out["walls"] = r.walls if r.walls in _ids(cat, "walls") else d.get("walls")
    return out


def place_for(place: str, family: str, product: str, cat: Catalog) -> str:
    """Where the piece stands: the person's pick, else where this kind of piece usually stands."""
    if place not in _ids(cat, "places"):
        place = cat.room.get("place_by_product", {}).get(product) or cat.room.get("place_by_family", {}).get(
            family, "middle")
    if family == "wall" and place == "middle":  # a wall shelf hangs on a wall
        place = "wall"
    return place


def piece_box(result: dict[str, Any]) -> dict[str, float]:
    """Plan size (length along x, width along y) and top above the floor, from a design's parts."""
    dims = result.get("dimensions") or {}
    top = 0.0
    for p in result.get("parts", []):
        top = max(top, p["center"][2] + p["size"][2] / 2)
    return {
        "length_mm": float(dims.get("length_mm", 0)), "width_mm": float(dims.get("width_mm", 0)),
        "top_mm": top or float(dims.get("height_mm", 0)),
    }


def _cm(mm: float) -> str:
    return f"{mm / 10:.0f} cm"


PURPOSE = {
    "carcass": "to stand in front and open doors or drawers",
    "table": "to pull a chair out and sit down",
    "seat": "for the legs of whoever sits on it",
    "bed": "to get in and make the bed",
}


def room_fit(room: dict[str, Any], family: str, product: str, box: dict[str, float], cat: Catalog
             ) -> dict[str, Any]:
    """Whether a piece of plan size `box` (see piece_box) suits `room` (see resolve).

    Returns the place it stands, `fits` (False when it is longer than a wall or taller than the ceiling),
    the free floor round it and short notes, each pass, warn or fail.
    """
    fit = cat.room.get("fit", {})
    place = place_for(room.get("place", "auto"), family, product, cat)
    W, D, H = room["width_mm"], room["depth_mm"], room["height_mm"]
    L, B, top = box["length_mm"], box["width_mm"], box["top_mm"]
    along, out = (B, L) if family == "bed" else (L, B)
    notes: list[dict[str, str]] = []

    def note(status: str, text: str) -> None:
        notes.append({"status": status, "text": text})

    fits = True
    if along > W:
        fits = False
        note("fail", f"It is {_cm(along)} wide and the room only {_cm(W)}: it does not fit along the wall.")
    if out > D:
        fits = False
        note("fail", f"It reaches {_cm(out)} into the room, which is only {_cm(D)} deep.")
    gap = H - top
    if gap < 0:
        fits = False
        note("fail", f"It is {_cm(top)} tall and the ceiling is at {_cm(H)}: it does not fit under it.")
    elif gap < fit.get("ceiling_note_mm", 0):
        note("warn", f"Only {_cm(gap)} are left to the ceiling.")
    if gap >= 0 and family in fit.get("tip_up_families", []):
        sweep = math.hypot(top, out)
        if sweep + fit.get("tip_up_margin_mm", 0) > H:
            note("warn", f"Put it together standing up: tipped up from lying on its back, its corner sweeps "
                         f"{sweep / 1000:.2f} m, more than the {H / 1000:.2f} m ceiling.")

    if place == "middle":
        free = {"front_mm": (D - out) / 2, "back_mm": (D - out) / 2, "left_mm": (W - along) / 2,
                "right_mm": (W - along) / 2}
    elif place == "wall":
        free = {"front_mm": D - out, "left_mm": (W - along) / 2, "right_mm": (W - along) / 2}
    else:  # a corner: one side against the side wall
        side = "right_mm" if place == "left" else "left_mm"
        free = {"front_mm": D - out, side: W - along}
    free = {k: round(max(0.0, v)) for k, v in free.items()}

    need = fit.get("clearance_by_product", {}).get(product, fit.get("clearance_by_family", {}).get(family, 0))
    if fits and need > 0:
        purpose = PURPOSE.get(family, "to use it")
        if family == "bed":
            # beside the bed: the wider free side; a bed in a corner keeps one side to the wall
            sides = [v for k, v in free.items() if k in ("left_mm", "right_mm")]
            have, where = (max(sides) if sides else 0), "beside it"
        elif place == "middle":
            have, where = min(free.values()), "all round it"
        else:
            have, where = free["front_mm"], "in front"
        if have < need:
            note("warn", f"{_cm(have)} free {where}; about {_cm(need)} are needed {purpose}.")
        else:
            note("pass", f"{_cm(have)} free {where}, enough {purpose}.")
    if fits and gap >= fit.get("ceiling_note_mm", 0):
        note("pass", f"{_cm(gap)} to the ceiling.")
    worst = "fail" if not fits else "warn" if any(n["status"] == "warn" for n in notes) else "pass"
    return {"place": place, "fits": fits, "status": worst, "free_mm": free, "notes": notes}
