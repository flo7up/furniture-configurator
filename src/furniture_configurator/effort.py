"""How long a build takes and which tools it needs: a rough estimate from catalog values (checks.yaml build_time).

It counts sanding and finishing by surface, a few minutes per step, and each joint by its connection plus its
screws and fittings. Drying time is listed apart, since nobody works during it.
"""
from __future__ import annotations

from typing import Any

from .assembly import Assembly
from .catalog import Catalog


def tools_needed(steps: list) -> list[str]:
    """Every tool the steps name, once, in the order they are first needed."""
    seen: dict[str, str] = {}
    for s in steps:
        for t in s.tools:
            seen.setdefault(t.strip().lower(), t.strip())
    return list(seen.values())


def estimate(asm: Assembly, cat: Catalog, steps: list, finish_id: str | None = None) -> dict[str, Any] | None:
    c = cat.checks.get("build_time")
    if not c:
        return None
    fin = cat.materials.chosen_finish(finish_id)
    paint = bool(getattr(fin, "colour", None))
    primer = bool(getattr(fin, "primer", False))
    area = sum(p.surface_m2 for p in asm.parts)
    sanding = area * c["sand_min_per_m2"]
    finishing = area * (c["finish_min_per_m2_per_coat"] * fin.coats + (c["primer_min_per_m2"] if primer else 0))
    by_cn = c.get("joint_min_by_connection", {})
    joints = sum(
        by_cn.get(j.connection, c["joint_min"])
        + c.get("piece_min", 0) * sum(h.qty for h in j.hardware if not h.consumable)
        for j in asm.joints
    )
    shaped = sum(1 for p in asm.parts if p.outline is not None) * c.get("shaped_part_min", 0)
    handling = len(steps) * c["step_min"]
    minutes = sanding + finishing + joints + shaped + handling
    dry = c.get("drying_h_per_coat", {})
    drying = (fin.coats + (1 if primer else 0)) * dry.get("paint" if paint else "oil", 8)
    return {
        "work_h": max(0.5, round(minutes / 30) / 2),  # to the half hour
        "drying_h": drying,
        "tools": tools_needed(steps),
        "parts": {"sanding_min": round(sanding), "finishing_min": round(finishing), "joints_min": round(joints + shaped),
                  "steps_min": round(handling)},
        "note": "A rough estimate for a first build, without the trip to the shop.",
    }
