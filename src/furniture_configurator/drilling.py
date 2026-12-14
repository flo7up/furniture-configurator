"""Drill plans and small dimensioned sketches for the build manual.

A Drill row says which holes (or saw kerfs) a step makes: in which parts, how many, how wide and how deep,
where, and at what angle. A Sketch is a small plan or face view made of simple shapes in millimetres
(x to the right, y down); the web app and the print manual draw it as SVG. Every size comes from the
catalog (a connection's `holes` and params) or the assembly, never from here.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Any

from .models import Connection


@dataclass
class Drill:
    what: str  # what the holes are for
    parts: str  # part marks, e.g. "L1–L4"
    count: int  # holes in all
    d_mm: float  # bit diameter; for a kerf, the saw cut's width
    depth_mm: float | None  # None: right through the part
    at: str  # where, measured from which edge
    angle: str = ""  # empty: square to the face
    kind: str = "hole"  # hole | kerf
    # where each hole is, for the 3D view (holes.py): one per hole counted, part + entry point + direction
    spots: list[dict[str, Any]] = field(default_factory=list)

    def text(self) -> str:
        """One line for the markdown manual and the chat assistant."""
        size = (f"{_n(self.d_mm)} mm wide, {_n(self.depth_mm or 0)} mm deep" if self.kind == "kerf"
                else f"Ø {_n(self.d_mm)} mm, " + (f"{_n(self.depth_mm)} mm deep" if self.depth_mm else "through"))
        angle = f", {self.angle}" if self.angle else ""
        return f"{self.what}: {self.count} x in {self.parts}, {size}{angle}; {self.at}"


@dataclass
class Sketch:
    title: str
    box: list[float]  # x, y, width, height of the view in mm
    shapes: list[dict[str, Any]] = field(default_factory=list)
    note: str = ""


def _n(v: float | None) -> str:
    if v is None:
        return ""
    return f"{v:g}" if abs(v - round(v)) > 0.05 else str(round(v))


def hole(cn: Connection, name: str) -> dict[str, Any]:
    """The catalog's hole entry of a connection by what it is for (`for:` in connections.yaml), or {}."""
    return next((h for h in cn.params.get("holes", []) if h.get("for") == name), {})


def labels(parts: list) -> str:
    """Part marks, a run of numbers shortened: L1, L2, L3, L4 -> L1–L4."""
    marks = sorted({p.label for p in parts}, key=lambda m: (re.sub(r"\d+.*$", "", m), _num(m), m))
    out: list[str] = []
    i = 0
    while i < len(marks):
        j = i
        pre = re.match(r"^([A-Za-z]+)(\d+)$", marks[i])
        while (pre and j + 1 < len(marks) and (nxt := re.match(r"^([A-Za-z]+)(\d+)$", marks[j + 1]))
               and nxt.group(1) == pre.group(1) and int(nxt.group(2)) == int(pre.group(2)) + (j + 1 - i)):
            j += 1
        out.append(f"{marks[i]}–{marks[j]}" if j - i >= 2 else ", ".join(marks[i:j + 1]))
        i = j + 1
    return ", ".join(out)


def _num(mark: str) -> int:
    m = re.search(r"\d+", mark)
    return int(m.group()) if m else 0


# ---- sketches --------------------------------------------------------------------------------------------

def _rot_rect(c: tuple[float, float], d: tuple[float, float], back: float, fwd: float, w: float) -> list[list[float]]:
    """A rectangle `w` wide along direction d (a unit vector), from `back` behind c to `fwd` in front of it."""
    nx, ny = -d[1], d[0]
    a = (c[0] - d[0] * back, c[1] - d[1] * back)
    b = (c[0] + d[0] * fwd, c[1] + d[1] * fwd)
    h = w / 2
    return [[round(x, 2), round(y, 2)] for x, y in (
        (a[0] + nx * h, a[1] + ny * h), (b[0] + nx * h, b[1] + ny * h),
        (b[0] - nx * h, b[1] - ny * h), (a[0] - nx * h, a[1] - ny * h))]


def corner_sketch(cn: Connection, fit: dict[str, Any], leg: float, setback: float, apron_t: float,
                  apron_h: float) -> Sketch:
    """One leg corner seen from above with the top taken off: leg, the two aprons, the kerfs, the bracket
    with its screws, and the hanger bolt in its pilot hole at 45 degrees."""
    p = cn.params
    s, sb, at = leg, setback, apron_t
    reach = p.get("bracket_reach_mm", 50)
    kw, kd = p.get("kerf_width_mm", 3), p.get("kerf_depth_mm", 8)
    lip, t = p.get("bracket_lip_mm", 6), p.get("plate_thickness_mm", 1.5)
    tab = fit["tab_mm"]
    pilot = hole(cn, "hanger")
    pd, pdep = pilot.get("d_mm", p.get("pilot_bore_mm", 6)), fit["pilot_depth_mm"]
    out, bolt_len = fit["bolt_out_mm"], p.get("bolt_len_mm", 50)
    run = reach + 34  # how much apron the view shows past the leg
    inner = sb + at  # the aprons' inside faces
    shapes: list[dict[str, Any]] = [
        {"t": "rect", "x": 0, "y": 0, "w": s, "h": s, "c": "wood"},
        {"t": "rect", "x": s, "y": sb, "w": run, "h": at, "c": "wood2"},
        {"t": "rect", "x": sb, "y": s, "w": at, "h": run, "c": "wood2"},
        {"t": "rect", "x": s + reach - kw / 2, "y": inner - kd, "w": kw, "h": kd, "c": "cut"},
        {"t": "rect", "x": inner - kd, "y": s + reach - kw / 2, "w": kd, "h": kw, "c": "cut"},
    ]
    # the hanger bolt's pilot hole, then the bolt: from the leg's inside corner, 45 degrees into the leg
    d_in = (-math.sqrt(0.5), -math.sqrt(0.5))
    d_out = (math.sqrt(0.5), math.sqrt(0.5))
    shapes.append({"t": "poly", "pts": _rot_rect((s, s), d_in, 0, pdep, pd), "c": "hole"})
    shapes.append({"t": "poly", "pts": _rot_rect((s, s), d_out, bolt_len - out, out, 8), "c": "bolt"})
    # the bracket: lip in the kerf, arm on the apron face, plate across the corner, arm, lip
    yi = inner + t / 2
    corner = s + reach - tab
    shapes.append({"t": "path", "c": "steel", "w": t, "pts": [
        [s + reach, inner - lip], [s + reach, yi], [corner, yi], [yi, corner], [yi, s + reach], [inner - lip, s + reach]]})
    for k in range(1, 3):  # screws through the arms into the aprons
        x = s + reach - tab * k / 3
        shapes.append({"t": "rect", "x": x - 2, "y": inner - 14.5, "w": 4, "h": 14.5 + t, "c": "screw"})
        shapes.append({"t": "rect", "x": inner - 14.5, "y": x - 2, "w": 14.5 + t, "h": 4, "c": "screw"})
    # washer and cap nut on the far side of the plate, where the bolt comes through
    mid = (corner + yi) / 2
    m = (mid + d_out[0] * t / 2, mid + d_out[1] * t / 2)
    shapes.append({"t": "poly", "pts": _rot_rect(m, d_out, 0, 1.6, 17), "c": "steel"})
    m2 = (m[0] + d_out[0] * 1.6, m[1] + d_out[1] * 1.6)
    shapes.append({"t": "poly", "pts": _rot_rect(m2, d_out, 0, 9, 13), "c": "nut"})
    shapes.append({"t": "circle", "x": round(m2[0] + d_out[0] * 9, 2), "y": round(m2[1] + d_out[1] * 9, 2), "r": 6.5,
                   "c": "nut"})
    # dimensions and words
    shapes += [
        {"t": "dim", "a": [s, sb], "b": [s + reach, sb], "off": -(sb + 9), "text": _n(reach)},
        {"t": "dim", "a": [sb, s + reach], "b": [sb, s], "off": -(sb + 9), "text": _n(reach)},
        {"t": "text", "x": s / 2, "y": s / 2 + 2, "text": "Leg", "anchor": "middle"},
        {"t": "text", "x": s + reach + 6, "y": sb + at / 2 + 2, "text": "Apron", "anchor": "start"},
        {"t": "text", "x": s + reach + 4, "y": inner + 9, "text": f"Kerf {_n(kw)} × {_n(kd)} deep", "anchor": "start"},
        {"t": "text", "x": mid + 16, "y": mid + 21, "text": f"Ø {_n(pd)}, {_n(pdep)} deep, 45°", "anchor": "start"},
        {"t": "text", "x": mid + 16, "y": mid + 29, "text": f"bolt {_n(out)} out", "anchor": "start"},
    ]
    size = s + run
    return Sketch(
        title="One corner from above, top taken off",
        box=[-24, -24, size + 64, size + 30],
        shapes=shapes,
        note=(f"Kerfs {_n(reach)} mm from the apron ends; hanger bolt {_n(apron_h / 2)} mm below the leg's top end, "
              f"in the middle of the apron's height. All sizes in mm."),
    )


def dowel_sketch(cn: Connection, apron_t: float, apron_h: float, heights: list[float],
                 leg: tuple[float, float] | None = None) -> Sketch:
    """The dowel holes on an apron end (and, for square frames, on the leg face it meets).

    leg = (leg width, hole line from the leg's outer face) adds the leg's inside face beside the apron end."""
    d = hole(cn, "dowels").get("d_mm", cn.params.get("dowel_d_mm", 8))
    at, ah = apron_t, apron_h
    heights = [round(h) for h in heights]  # the manual's text gives whole millimetres too
    shapes: list[dict[str, Any]] = [
        {"t": "rect", "x": 0, "y": 0, "w": at, "h": ah, "c": "wood2"},
        {"t": "text", "x": at / 2, "y": ah + 11, "text": "Apron end", "anchor": "middle"},
    ]
    for h in heights:
        shapes.append({"t": "circle", "x": at / 2, "y": h, "r": d / 2, "c": "hole"})
    prev = 0
    for h in heights:
        shapes.append({"t": "dim", "a": [0, h], "b": [0, prev], "off": -8, "text": _n(h - prev)})
        prev = h
    shapes.append({"t": "dim", "a": [0, 0], "b": [at / 2, 0], "off": -6, "text": _n(round(at / 2, 1))})
    width = at
    if leg:
        s, line = leg
        x0 = at + 34
        tall = ah + 24
        shapes += [
            {"t": "rect", "x": x0, "y": 0, "w": s, "h": tall, "c": "wood"},
            {"t": "path", "c": "centre", "w": 0.5, "pts": [[x0, ah], [x0 + s, ah]]},
            {"t": "text", "x": x0 + s / 2, "y": tall + 11, "text": "Leg, inside face", "anchor": "middle"},
            {"t": "text", "x": x0 + s + 3, "y": 6, "text": "top end", "anchor": "start"},
        ]
        for h in heights:
            shapes.append({"t": "circle", "x": x0 + line, "y": h, "r": d / 2, "c": "hole"})
        shapes.append({"t": "dim", "a": [x0, 0], "b": [x0 + line, 0], "off": -6, "text": _n(round(line, 1))})
        width = x0 + s + 24
    return Sketch(
        title="Where the dowel holes go",
        box=[-24, -20, width + 34, ah + (24 if leg else 0) + 40],
        shapes=shapes,
        note=f"Holes Ø {_n(d)} mm, measured from the top edge (the edge that meets the top). All sizes in mm.",
    )


def wall_sketch(length: float, outlines: list[list[float]], holes: list[dict[str, Any]], hole_d: float,
                title: str = "Where the holes go in the wall") -> Sketch:
    """The wall seen from the front: the piece's outline (x from its left end, z above the floor), every hole in
    the wall, a level line through each row of holes with its height above the floor, and the holes' distances
    from the left end along the bottom.

    outlines: [x0, z0, x1, z1] rectangles; holes: {x_mm, z_mm, what}."""
    if not holes:
        return Sketch(title=title, box=[0, 0, 1, 1])
    z_hi = max([o[3] for o in outlines] + [h["z_mm"] for h in holes])
    z_lo = min([o[1] for o in outlines] + [h["z_mm"] for h in holes])
    span = max(length, z_hi - z_lo)
    u = span / 100  # one hundredth of the drawing: offsets and the smallest hole scale with it
    y = lambda z: z_hi - z
    shapes: list[dict[str, Any]] = []
    for x0, z0, x1, z1 in outlines:
        shapes.append({"t": "rect", "x": x0, "y": y(z1), "w": x1 - x0, "h": z1 - z0, "c": "wood"})
    rows = sorted({round(h["z_mm"]) for h in holes}, reverse=True)
    for z in rows:
        shapes.append({"t": "path", "c": "centre", "w": 0.4 * u, "pts": [[-6 * u, y(z)], [length + 6 * u, y(z)]]})
        shapes.append({"t": "text", "x": length + 8 * u, "y": y(z) + 1.4 * u, "text": _n(z), "anchor": "start"})
    r = max(hole_d / 2, 1.2 * u)
    for h in holes:
        shapes.append({"t": "circle", "x": h["x_mm"], "y": y(h["z_mm"]), "r": r, "c": "hole"})
    xs = sorted({round(h["x_mm"]) for h in holes})
    bottom = y(z_lo) + 7 * u
    prev = 0.0
    for x in xs + [length]:
        if x - prev > 0.5:
            shapes.append({"t": "dim", "a": [prev, bottom], "b": [x, bottom], "off": 5 * u, "text": _n(x - prev)})
        prev = x
    return Sketch(
        title=title,
        box=[-12 * u, -8 * u, length + 34 * u, (z_hi - z_lo) + 28 * u],
        shapes=shapes,
        note=(f"Seen from the front. Right: each level line's height above the floor. Bottom: distances from the "
              f"left end of the piece. Holes Ø {_n(hole_d)} mm. All sizes in mm."),
    )
