"""Wall fixings of a hung piece (ST-17): the plug and screw a wall takes, and how hard each fixing is loaded.

The generator uses it to pick the fewest fixings that pass, the checks FR-12 (wall fixings), SF-18 (a child
hanging on the front edge) and FR-06 (board sag between and beyond the fixings) to report them.

Statics, kept simple and on the safe side:

- A board on rods or brackets carries its own weight and its load in the middle of its depth. Each fixing carries
  the board over its share of the length (half the way to each neighbour, the overhang for the outer ones).
- A rod is a cantilever out of the wall: its bending moment is compared with the listing's load at the lever the
  project reads it at. A bracket is compared with its listing load; its top wall screw is pulled out by the lever
  of the load about the bottom end of the leg, and both screws share the weight.
- A box hangs on fixings at the top and bears with its bottom edge on the wall: the fixings are pulled out by
  the weight times its lever over the height between them and the bottom edge, and share the weight.
- The resultant of pull-out and shear on one plug is compared with the plug's recommended load in that wall
  (fischer tables, valid for any direction, safety factor included).
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass

from .catalog import Catalog
from .models import Connection, HardwareReq


@dataclass
class Hang:
    """One group of fixings and what it carries: a board, or the whole box."""

    name: str
    part: str  # the part a child would hang on (a board, the box's bottom shelf)
    weight_n: float  # own weight and the load on it
    lever_mm: float  # where that weight acts, out from the wall
    front_mm: float  # front edge out from the wall
    front_z_mm: float  # front edge above the floor
    share: float  # the largest share of the weight one fixing carries
    count: int  # fixings that carry it
    pivot_mm: float = 0.0  # box: height of the fixings above the bottom edge bearing on the wall


def wall(cat: Catalog, wall_id: str) -> dict:
    return cat.wall(wall_id)


def screw_for(cat: Catalog, w: dict, fixture_mm: float) -> dict | None:
    """The shortest screw of the wall's diameter that passes the fixture and fills the plug (fischer rule): at
    least fixture + plug + one screw diameter in a DuoPower, fixture + 55 mm in a cavity anchor."""
    if w.get("cavity"):
        need = fixture_mm + w.get("screw_extra_mm", 55)
    else:
        need = fixture_mm + w["plug"]["length_mm"] + w["screw_d_mm"]
    fits = [s for s in cat.walls.get("screws", []) if s["d_mm"] == w["screw_d_mm"] and s["length_mm"] >= need]
    return min(fits, key=lambda s: s["length_mm"]) if fits else None


def hole_depth(w: dict, screw_mm: float, fixture_mm: float) -> float | None:
    """Depth of the plug hole in the wall: 10 mm more than the plug, deeper when the screw reaches further.
    None for a cavity anchor: the hole goes through the board."""
    if w.get("cavity"):
        return None
    return max(w["plug"]["length_mm"] + 10, screw_mm - fixture_mm + 5)


def fixing_hardware(cat: Catalog, w: dict, fixture_mm: float, count: int = 1) -> list[HardwareReq]:
    """Plug and screw for `count` holes in this wall, through a fixture `fixture_mm` thick."""
    plug = w["plug"]
    out = [HardwareReq(component=plug["component"], label=plug["label"], stock=plug["stock"], qty=count)]
    sc = screw_for(cat, w, fixture_mm)
    if sc is not None:
        out.append(HardwareReq(component=sc["component"], label=sc["label"], stock=sc["stock"], qty=count,
                               length_mm=sc["length_mm"]))
    return out


def allowed(conn: Connection, wall_id: str) -> bool:
    walls = conn.params.get("walls")
    return not walls or wall_id in walls


def spacing(length: float, count: int, share: float, end_min: float) -> tuple[float, float]:
    """(spacing, overhang) of `count` fixings under a board `length` long: the board reaches past the outer ones
    `share` of their spacing, at least `end_min`."""
    if count < 2:
        return 0.0, length / 2
    s = length / (count - 1 + 2 * share)
    o = share * s
    if o < end_min:
        o = end_min
        s = (length - 2 * o) / (count - 1)
    return s, o


def bracket_size(conn: Connection, depth: float) -> dict | None:
    """The smallest bracket whose arm reaches `min_reach` of the board's depth without sticking out at the front."""
    p = conn.params
    fits = [b for b in p["sizes"] if p.get("min_reach", 0.66) * depth <= b["depth_mm"] <= depth]
    return min(fits, key=lambda b: b["depth_mm"]) if fits else None


def beam_sag(q_n_mm: float, e_mpa: float, depth: float, thick: float, span: float, overhang: float = 0.0
             ) -> tuple[float, float, str]:
    """(sag, limit factor in mm per mm of length, where) of a board under an even load: the span between two
    fixings as simply supported (5 q L^4 / 384 EI) and an overhang as a cantilever (q a^4 / 8 EI), each against
    the limit per metre of its length (twice the overhang, as for a span).
    Returns the worse of the two as (sag, reference length, 'span' or 'overhang')."""
    i = depth * thick**3 / 12
    span_sag = 5 * q_n_mm * span**4 / (384 * e_mpa * i) if span > 0 else 0.0
    tip = q_n_mm * overhang**4 / (8 * e_mpa * i) if overhang > 0 else 0.0
    if overhang > 0 and (span <= 0 or tip / (2 * overhang) > span_sag / span):
        return tip, 2 * overhang, "overhang"
    return span_sag, span, "span"


def rows(cat: Catalog, mount: dict, hangs: list[dict], extra_n: float = 0.0, child: str | None = None
         ) -> list[dict]:
    """How hard the fixings are loaded, one row per kind of limit (rod, bracket, hanger, plug), worst hang first.

    `extra_n` hangs on the front edge of the hang `child` (a part id) on top of its load (SF-18). Each row:
    what, hang, value, limit (same unit), ratio, unit.
    """
    g = cat.checks.get("gravity_m_s2", 9.81)
    conn = cat.connections[mount["connection"]]
    p = conn.params
    w = cat.wall(mount["wall"])
    out: list[dict] = []
    for h in (Hang(**x) for x in hangs):
        f = extra_n if child is None or child == h.part else 0.0
        # one fixing: its share of the weight, and of a child hanging at the front between two fixings (the
        # worst spot, over an overhang, puts more on the nearest: 1 + the overhang share)
        child_share = f * (1 + mount.get("overhang_share", 0.0)) if h.count > 1 and mount["kind"] in ("rods", "brackets") else f / max(1, h.count)
        v = h.weight_n * h.share + child_share
        m = h.weight_n * h.share * h.lever_mm + child_share * h.front_mm  # N mm about the wall
        if mount["kind"] == "rods":
            cap = p["rated_kg"] * g * p["rated_lever_mm"]
            out.append({"what": "rod", "hang": h.name, "value": m / 1000, "limit": cap / 1000, "ratio": m / cap,
                        "unit": "N m", "count": h.count})
        elif mount["kind"] == "brackets":
            b = mount["bracket"]
            cap = b["kg"] * g
            out.append({"what": "bracket", "hang": h.name, "value": v, "limit": cap, "ratio": v / cap, "unit": "N",
                        "count": h.count})
            arm = b["height_mm"] - p.get("hole_from_end_mm", 25)
            screws = p.get("wall_screws", 2)
            pull = m / arm
            res = math.hypot(pull, v / screws)
            out.append({"what": "plug", "hang": h.name, "value": res, "limit": w["load_n"], "ratio": res / w["load_n"],
                        "unit": "N", "count": h.count * screws, "pull_n": pull, "shear_n": v / screws})
        else:  # a box on a cleat or hangers: pulled out about its bottom edge
            n = max(1, h.count)
            total_m = h.weight_n * h.lever_mm + f * h.front_mm
            pull = total_m / max(1.0, h.pivot_mm) / n
            shear = (h.weight_n + f) / n
            if mount["kind"] == "hangers":
                cap = p["rated_kg"] * g
                out.append({"what": "hanger", "hang": h.name, "value": shear, "limit": cap, "ratio": shear / cap,
                            "unit": "N", "count": n})
            res = math.hypot(pull, shear)
            out.append({"what": "plug", "hang": h.name, "value": res, "limit": w["load_n"], "ratio": res / w["load_n"],
                        "unit": "N", "count": n, "pull_n": pull, "shear_n": shear})
    worst: dict[str, dict] = {}
    for r in out:
        if r["what"] not in worst or r["ratio"] > worst[r["what"]]["ratio"]:
            worst[r["what"]] = r
    return sorted(worst.values(), key=lambda r: -r["ratio"])


def hang_dict(h: Hang) -> dict:
    return asdict(h)
