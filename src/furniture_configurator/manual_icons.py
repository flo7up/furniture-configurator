"""Pictograms for the PDF build manual: tools and fittings as simple line drawings, in the manual's own style.

Every icon is drawn in a box of 100 x 100 units (y up) that the caller places and scales. Fittings with known
sizes (screws, dowels, bolts) can also be drawn at true size in millimetres, so a reader can lay one on the page.
Which icon a tool or fitting gets is decided from its name (`tool_kind`, `fitting_kind`); anything not known
gets a neutral one.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable

from reportlab.lib.colors import Color, HexColor
from reportlab.lib.units import mm
from reportlab.pdfgen.canvas import Canvas

INK = HexColor("#1f1f1c")
METAL = HexColor("#e4e5e3")
METAL_DARK = HexColor("#9fa3a6")
WOOD = HexColor("#f1dfbf")
WOOD_DARK = HexColor("#dcc39a")
PAPER = HexColor("#ffffff")
FELT = HexColor("#b9b3aa")
ACCENT = HexColor("#2f5d4e")

Icon = Callable[[Canvas], None]


# ---- drawing helpers (100-unit box) -------------------------------------------------------------------------

def _style(c: Canvas, fill: Color | None, width: float = 3.2) -> None:
    c.setStrokeColor(INK)
    c.setLineWidth(width)
    c.setLineJoin(1)
    c.setLineCap(1)
    if fill is not None:
        c.setFillColor(fill)


def _poly(c: Canvas, pts: list[tuple[float, float]], fill: Color | None = None, close: bool = True,
          width: float = 3.2) -> None:
    _style(c, fill, width)
    p = c.beginPath()
    p.moveTo(*pts[0])
    for q in pts[1:]:
        p.lineTo(*q)
    if close:
        p.close()
    c.drawPath(p, stroke=1, fill=1 if (fill is not None and close) else 0)


def _rect(c: Canvas, x: float, y: float, w: float, h: float, fill: Color | None = None, r: float = 0,
          width: float = 3.2) -> None:
    _style(c, fill, width)
    if r:
        c.roundRect(x, y, w, h, r, stroke=1, fill=1 if fill is not None else 0)
    else:
        c.rect(x, y, w, h, stroke=1, fill=1 if fill is not None else 0)


def _circle(c: Canvas, x: float, y: float, r: float, fill: Color | None = None, width: float = 3.2) -> None:
    _style(c, fill, width)
    c.circle(x, y, r, stroke=1, fill=1 if fill is not None else 0)


def _ellipse(c: Canvas, x0: float, y0: float, x1: float, y1: float, fill: Color | None = None,
             width: float = 3.2) -> None:
    _style(c, fill, width)
    c.ellipse(x0, y0, x1, y1, stroke=1, fill=1 if fill is not None else 0)


def _line(c: Canvas, *pts: tuple[float, float], width: float = 3.2) -> None:
    _poly(c, list(pts), None, close=False, width=width)


def _rotated(c: Canvas, deg: float, fn: Icon, about: tuple[float, float] = (50, 50)) -> None:
    c.saveState()
    c.translate(*about)
    c.rotate(deg)
    c.translate(-about[0], -about[1])
    fn(c)
    c.restoreState()


def place(c: Canvas, icon: Icon, x: float, y: float, size: float) -> None:
    """Draw an icon in a square `size` points wide with its lower left corner at (x, y)."""
    c.saveState()
    c.translate(x, y)
    c.scale(size / 100, size / 100)
    icon(c)
    c.restoreState()


# ---- tools --------------------------------------------------------------------------------------------------

def tape_measure(c: Canvas) -> None:
    _rect(c, 10, 20, 62, 60, PAPER, r=14)
    _circle(c, 41, 50, 15, METAL)
    _circle(c, 41, 50, 4, INK)
    _rect(c, 70, 22, 22, 9, HexColor("#f2d16b"))
    _line(c, (92, 18), (92, 35))


def drill_driver(c: Canvas) -> None:
    _poly(c, [(30, 60), (54, 60), (48, 24), (28, 24)], METAL_DARK)
    _rect(c, 16, 10, 44, 15, METAL, r=4)
    _rect(c, 12, 58, 58, 26, METAL, r=8)
    _rect(c, 70, 63, 12, 16, METAL_DARK, r=2)
    _line(c, (82, 71), (97, 71), width=4)
    _line(c, (36, 50), (36, 40))


def drill_bit(c: Canvas) -> None:
    def bit(c: Canvas) -> None:
        _rect(c, 6, 45, 32, 10, METAL)
        _rect(c, 38, 43, 46, 14, METAL)
        for x in range(44, 84, 9):
            _line(c, (x, 43), (x + 6, 57), width=2.4)
        _poly(c, [(84, 43), (96, 50), (84, 57)], METAL)
    _rotated(c, 35, bit)


def forstner_bit(c: Canvas) -> None:
    def bit(c: Canvas) -> None:
        _rect(c, 6, 45, 48, 10, METAL)
        _rect(c, 54, 30, 14, 40, METAL)
        _line(c, (68, 50), (76, 50), width=4)
    _rotated(c, 35, bit)


def countersink(c: Canvas) -> None:
    def bit(c: Canvas) -> None:
        _rect(c, 6, 45, 50, 10, METAL)
        _poly(c, [(56, 34), (56, 66), (88, 50)], METAL)
        _line(c, (62, 42), (78, 50), width=2.4)
    _rotated(c, 35, bit)


def pencil(c: Canvas) -> None:
    def p(c: Canvas) -> None:
        _rect(c, 8, 42, 64, 16, HexColor("#f2d16b"))
        _poly(c, [(72, 42), (92, 50), (72, 58)], WOOD)
        _poly(c, [(86, 47.6), (92, 50), (86, 52.4)], INK)
        _rect(c, 8, 42, 10, 16, HexColor("#e8a7a0"))
    _rotated(c, 35, p)


def square(c: Canvas) -> None:
    _poly(c, [(18, 18), (88, 18), (88, 30), (32, 30), (32, 88), (18, 88)], METAL)
    _rect(c, 12, 30, 22, 58, WOOD_DARK)
    for x in range(42, 88, 10):
        _line(c, (x, 18), (x, 24), width=2)


def sanding_block(c: Canvas) -> None:
    _rect(c, 14, 40, 72, 30, WOOD, r=8)
    _rect(c, 10, 30, 80, 10, HexColor("#d9c7a6"), r=2)
    for x in range(16, 88, 8):
        c.setFillColor(INK)
        c.circle(x, 35, 1.2, stroke=0, fill=1)


def sandpaper(c: Canvas) -> None:
    _poly(c, [(18, 14), (82, 14), (82, 76), (68, 88), (18, 88)], HexColor("#e9d9b8"))
    _line(c, (68, 88), (68, 76), (82, 76), width=2.4)
    c.setFillColor(INK)
    for i in range(36):
        x = 24 + (i * 37) % 52
        y = 20 + (i * 53) % 52
        c.circle(x, y, 1.3, stroke=0, fill=1)


def cloth(c: Canvas) -> None:
    pts = [(14, 30), (30, 24), (50, 30), (70, 22), (88, 30), (84, 70), (66, 78), (46, 72), (28, 80), (12, 70)]
    _poly(c, pts, PAPER)
    _line(c, (26, 50), (40, 46), (56, 52), (72, 46), width=2.2)


def gloves(c: Canvas) -> None:
    pts = [(30, 12), (66, 12), (68, 40), (82, 56), (76, 62), (64, 52), (64, 84), (56, 86), (54, 62), (52, 90),
           (44, 90), (42, 62), (38, 86), (30, 84), (30, 58)]
    _poly(c, pts, HexColor("#cfe0d8"))
    _line(c, (30, 22), (66, 22), width=2.4)


def spirit_level(c: Canvas) -> None:
    _rect(c, 6, 38, 88, 24, HexColor("#f2d16b"), r=3)
    _rect(c, 40, 43, 20, 14, HexColor("#cfe8d8"), r=6)
    _circle(c, 50, 50, 4, PAPER, width=2)
    _line(c, (44, 43), (44, 57), width=2)
    _line(c, (56, 43), (56, 57), width=2)


def hammer(c: Canvas) -> None:
    _rect(c, 44, 8, 12, 64, WOOD, r=3)
    _poly(c, [(22, 70), (70, 70), (86, 80), (70, 90), (22, 90), (18, 80)], METAL)


def mallet(c: Canvas) -> None:
    _rect(c, 45, 8, 10, 58, WOOD, r=3)
    _rect(c, 18, 62, 64, 28, HexColor("#3c3c3a"), r=10)


def screwdriver(c: Canvas) -> None:
    def s(c: Canvas) -> None:
        _rect(c, 6, 40, 38, 20, HexColor("#e8a7a0"), r=8)
        _rect(c, 44, 47, 40, 6, METAL)
        _poly(c, [(84, 46), (94, 49), (94, 51), (84, 54)], METAL)
    _rotated(c, 35, s)


def clamp(c: Canvas) -> None:
    _rect(c, 18, 8, 9, 84, METAL)
    _rect(c, 27, 78, 46, 12, METAL_DARK)
    _rect(c, 27, 26, 42, 12, METAL_DARK)
    _line(c, (52, 38), (52, 60), width=4)
    _rect(c, 44, 60, 16, 6, METAL)
    _rect(c, 46, 12, 12, 14, WOOD, r=3)


def spanner(c: Canvas) -> None:
    def s(c: Canvas) -> None:
        _rect(c, 22, 44, 56, 12, METAL, r=4)
        _poly(c, [(76, 36), (92, 36), (96, 44), (86, 50), (96, 56), (92, 64), (76, 64), (70, 50)], METAL)
        _circle(c, 18, 50, 12, METAL)
        _circle(c, 18, 50, 5, PAPER)
    _rotated(c, 35, s)


def allen_key(c: Canvas) -> None:
    c.setLineWidth(11)
    c.setStrokeColor(INK)
    c.setLineCap(0)
    c.setLineJoin(1)
    p = c.beginPath()
    p.moveTo(22, 84)
    p.lineTo(22, 22)
    p.lineTo(84, 22)
    c.drawPath(p, stroke=1, fill=0)
    c.setLineWidth(5)
    c.setStrokeColor(METAL)
    c.drawPath(p, stroke=1, fill=0)


def tape_roll(c: Canvas) -> None:
    _circle(c, 44, 54, 32, HexColor("#efe6c8"))
    _circle(c, 44, 54, 16, PAPER)
    _poly(c, [(60, 26), (90, 18), (92, 28), (68, 36)], HexColor("#efe6c8"))


def saw(c: Canvas) -> None:
    pts = [(8, 44), (70, 30), (70, 58), (8, 52)]
    _poly(c, pts, METAL)
    teeth = [(8, 44)]
    for i in range(1, 12):
        x = 8 + i * 5.2
        y = 44 - i * 1.15
        teeth.append((x - 2.6, y - 3.5))
        teeth.append((x, y))
    _line(c, *teeth, width=2)
    _poly(c, [(68, 26), (92, 30), (94, 64), (68, 62)], WOOD)
    _rect(c, 75, 38, 10, 14, PAPER, r=4, width=2.4)


def nail_punch(c: Canvas) -> None:
    def s(c: Canvas) -> None:
        _poly(c, [(8, 42), (60, 42), (90, 48), (90, 52), (60, 58), (8, 58)], METAL)
        for x in (20, 28, 36):
            _line(c, (x, 42), (x, 58), width=2)
    _rotated(c, -55, s)


def ruler(c: Canvas) -> None:
    _rect(c, 6, 36, 88, 26, METAL)
    for i, x in enumerate(range(12, 92, 8)):
        _line(c, (x, 62), (x, 52 if i % 2 else 46), width=2)


def file_rasp(c: Canvas) -> None:
    def s(c: Canvas) -> None:
        _rect(c, 6, 42, 28, 16, WOOD, r=6)
        _poly(c, [(34, 44), (90, 46), (94, 50), (90, 54), (34, 56)], METAL)
        for x in range(40, 88, 6):
            _line(c, (x, 45), (x + 4, 55), width=1.6)
    _rotated(c, 35, s)


def vacuum(c: Canvas) -> None:
    _rect(c, 10, 14, 44, 40, HexColor("#cfe0d8"), r=14)
    _circle(c, 22, 14, 6, METAL)
    _circle(c, 44, 14, 6, METAL)
    _line(c, (54, 44), (70, 60), (72, 84), width=5)
    _rect(c, 64, 82, 26, 8, METAL)


def detector(c: Canvas) -> None:
    _rect(c, 22, 10, 40, 76, HexColor("#f2d16b"), r=12)
    _rect(c, 30, 52, 24, 20, HexColor("#cfe8d8"), r=3)
    _circle(c, 42, 30, 6, METAL)
    for r in (14, 22):
        c.setLineWidth(2.4)
        c.arc(62 - r, 70 - r, 62 + r, 70 + r, -40, 80)


def compass(c: Canvas) -> None:
    _circle(c, 50, 82, 7, METAL)
    _poly(c, [(46, 76), (24, 12), (30, 12), (50, 70)], METAL)
    _poly(c, [(54, 76), (76, 12), (70, 12), (50, 70)], METAL)
    _poly(c, [(70, 12), (76, 12), (73, 4)], INK)


def jig(c: Canvas) -> None:
    _rect(c, 14, 30, 72, 34, METAL, r=4)
    for x in (30, 50, 70):
        _circle(c, x, 47, 6, PAPER)
    _rect(c, 14, 20, 72, 10, WOOD)


def glue(c: Canvas) -> None:
    _poly(c, [(30, 10), (70, 10), (72, 64), (60, 72), (40, 72), (28, 64)], PAPER)
    _poly(c, [(44, 72), (56, 72), (52, 92), (48, 92)], HexColor("#f2d16b"))
    _rect(c, 34, 26, 32, 22, HexColor("#cfe0d8"), r=3)


def oil_can(c: Canvas) -> None:
    _rect(c, 22, 10, 56, 64, METAL, r=4)
    _ellipse(c, 22, 66, 78, 82, METAL_DARK)
    _rect(c, 30, 26, 40, 26, HexColor("#cfe0d8"), r=3)
    _line(c, (30, 39), (70, 39), width=2)


def toolbox(c: Canvas) -> None:
    _rect(c, 10, 14, 80, 52, HexColor("#e8a7a0"), r=6)
    _line(c, (10, 44), (90, 44))
    _poly(c, [(36, 66), (36, 80), (64, 80), (64, 66)], None, close=False)
    _rect(c, 44, 38, 12, 10, METAL, r=2)


def people(c: Canvas, n: int = 2) -> None:
    def person(x: float, s: float) -> None:
        _circle(c, x, 70 * s + (1 - s) * 30, 11 * s, PAPER)
        _poly(c, [(x - 18 * s, 10), (x - 16 * s, 46 * s + 6), (x, 56 * s + 4), (x + 16 * s, 46 * s + 6),
                  (x + 18 * s, 10)], PAPER)
    if n >= 2:
        person(34, 0.92)
        person(66, 0.92)
    else:
        person(50, 1)


def clock(c: Canvas) -> None:
    _circle(c, 50, 50, 38, PAPER)
    _line(c, (50, 50), (50, 76), width=4)
    _line(c, (50, 50), (68, 42), width=4)
    for k in range(12):
        a = k * math.pi / 6
        _line(c, (50 + 32 * math.cos(a), 50 + 32 * math.sin(a)), (50 + 36 * math.cos(a), 50 + 36 * math.sin(a)),
              width=2)


def boards(c: Canvas) -> None:
    _poly(c, [(10, 28), (62, 12), (90, 26), (38, 42)], WOOD)
    _poly(c, [(10, 28), (38, 42), (38, 50), (10, 36)], WOOD_DARK)
    _poly(c, [(38, 42), (90, 26), (90, 34), (38, 50)], WOOD_DARK)
    _poly(c, [(20, 58), (58, 46), (80, 58), (42, 70)], WOOD)
    _poly(c, [(20, 58), (42, 70), (42, 86), (20, 74)], WOOD_DARK)
    _poly(c, [(42, 70), (80, 58), (80, 74), (42, 86)], WOOD_DARK)


TOOL_RULES: list[tuple[str, Icon]] = [
    (r"tape measure", tape_measure),
    (r"hammer drill", drill_driver),
    (r"drill/driver|drill guide|drill stand", drill_driver),
    (r"forstner", forstner_bit),
    (r"countersink", countersink),
    (r"drill|bit", drill_bit),
    (r"pencil", pencil),
    (r"square", square),
    (r"sanding block", sanding_block),
    (r"sandpaper", sandpaper),
    (r"cloth", cloth),
    (r"glove", gloves),
    (r"spirit level|level", spirit_level),
    (r"mallet", mallet),
    (r"hammer", hammer),
    (r"screwdriver", screwdriver),
    (r"clamp", clamp),
    (r"spanner|wrench", spanner),
    (r"allen", allen_key),
    (r"masking tape|depth stop|tape", tape_roll),
    (r"saw|plane", saw),
    (r"punch", nail_punch),
    (r"ruler", ruler),
    (r"rasp|file", file_rasp),
    (r"vacuum", vacuum),
    (r"detector", detector),
    (r"compass|trammel", compass),
    (r"jig|template|centre point|center point", jig),
    (r"glue", glue),
]


def tool_icon(name: str) -> Icon:
    low = name.lower()
    for pattern, icon in TOOL_RULES:
        if re.search(pattern, low):
            return icon
    return toolbox


# ---- fittings -----------------------------------------------------------------------------------------------

def _dims(label: str) -> tuple[float, float] | None:
    """Diameter and length from a name: "Wood screw 4 x 16 mm", "Hanger bolt M8 x 50", "Beech dowel 8 x 35 mm"."""
    m = re.search(r"M?(\d+(?:[.,]\d+)?)\s*[x×]\s*(\d+(?:[.,]\d+)?)", label)
    if not m:
        return None
    return float(m.group(1).replace(",", ".")), float(m.group(2).replace(",", "."))


def screw_mm(c: Canvas, x: float, y: float, d: float, length: float, partial: bool = False, lw: float = 1) -> None:
    """A countersunk wood screw at true size, lying along +x with its head at x (points), centred on y."""
    u = mm
    head = 2 * d * u
    c.setStrokeColor(INK)
    c.setLineWidth(0.55 * lw)
    c.setLineJoin(1)
    c.setFillColor(METAL)
    hd = min(d * 0.55, length * 0.25) * u  # countersink depth
    L = length * u
    r = d / 2 * u
    p = c.beginPath()
    p.moveTo(x, y + head / 2)
    p.lineTo(x + hd, y + r)
    p.lineTo(x + L - r * 2.2, y + r)
    p.lineTo(x + L, y)
    p.lineTo(x + L - r * 2.2, y - r)
    p.lineTo(x + hd, y - r)
    p.lineTo(x, y - head / 2)
    p.close()
    c.drawPath(p, stroke=1, fill=1)
    start = x + hd + (L - hd) * (0.45 if partial else 0.08)
    pitch = max(0.9, d * 0.45) * u
    t = start
    c.setLineWidth(0.4 * lw)
    while t < x + L - r * 2.4:
        c.line(t, y + r, t + pitch * 0.6, y - r)
        t += pitch
    c.setLineWidth(0.7 * lw)
    c.line(x + head * 0.08, y - head * 0.22, x + head * 0.08, y + head * 0.22)


def dowel_mm(c: Canvas, x: float, y: float, d: float, length: float, lw: float = 1) -> None:
    u = mm
    L = length * u
    r = d / 2 * u
    ch = min(1.0 * u, r * 0.6)
    c.setStrokeColor(INK)
    c.setLineWidth(0.55 * lw)
    c.setFillColor(WOOD)
    p = c.beginPath()
    p.moveTo(x + ch, y + r)
    p.lineTo(x + L - ch, y + r)
    p.lineTo(x + L, y + r - ch)
    p.lineTo(x + L, y - r + ch)
    p.lineTo(x + L - ch, y - r)
    p.lineTo(x + ch, y - r)
    p.lineTo(x, y - r + ch)
    p.lineTo(x, y + r - ch)
    p.close()
    c.drawPath(p, stroke=1, fill=1)
    c.setLineWidth(0.35 * lw)
    for k in (-0.45, 0, 0.45):
        c.line(x + ch * 2, y + r * k, x + L - ch * 2, y + r * k)


def hanger_bolt_mm(c: Canvas, x: float, y: float, d: float, length: float, lw: float = 1) -> None:
    """Machine thread on the left (flat end), wood thread with a point on the right."""
    u = mm
    L = length * u
    r = d / 2 * u
    c.setStrokeColor(INK)
    c.setLineWidth(0.55 * lw)
    c.setFillColor(METAL)
    p = c.beginPath()
    p.moveTo(x, y + r)
    p.lineTo(x + L - r * 2.4, y + r)
    p.lineTo(x + L, y)
    p.lineTo(x + L - r * 2.4, y - r)
    p.lineTo(x, y - r)
    p.close()
    c.drawPath(p, stroke=1, fill=1)
    c.setLineWidth(0.35 * lw)
    half = L * 0.47
    t = x + 0.6 * u
    while t < x + half:
        c.line(t, y + r, t, y - r)
        t += 1.25 * u
    t = x + half + 1.5 * u
    while t < x + L - r * 2.6:
        c.line(t, y + r, t + 1.6 * u, y - r)
        t += 2.2 * u
    c.setLineWidth(0.6 * lw)
    c.line(x + half, y + r, x + half, y - r)


def _screw_icon(c: Canvas) -> None:
    _poly(c, [(10, 66), (22, 56), (78, 56), (94, 50), (78, 44), (22, 44), (10, 34)], METAL)
    for x in range(30, 76, 8):
        _line(c, (x, 56), (x + 5, 44), width=2)


def _bolt_icon(c: Canvas) -> None:
    _rect(c, 8, 36, 14, 28, METAL, r=4)
    _rect(c, 22, 44, 70, 12, METAL)
    for x in range(52, 90, 6):
        _line(c, (x, 56), (x, 44), width=1.8)
    _rect(c, 58, 14, 14, 22, METAL, r=6)
    _line(c, (65, 20), (65, 30), width=2)


def _hanger_icon(c: Canvas) -> None:
    hanger_bolt_mm(c, 6, 50, 20 / mm, 88 / mm, lw=5)


def cap_nut(c: Canvas) -> None:
    _rect(c, 24, 18, 52, 34, METAL)
    _line(c, (40, 18), (40, 52), width=2)
    _line(c, (60, 18), (60, 52), width=2)
    _style(c, METAL)
    p = c.beginPath()
    p.moveTo(28, 52)
    p.curveTo(28, 86, 72, 86, 72, 52)
    p.close()
    c.drawPath(p, stroke=1, fill=1)


def hex_nut(c: Canvas) -> None:
    pts = [(50 + 36 * math.cos(math.pi / 3 * k), 50 + 36 * math.sin(math.pi / 3 * k)) for k in range(6)]
    _poly(c, pts, METAL)
    _circle(c, 50, 50, 15, PAPER)


def washer(c: Canvas) -> None:
    _circle(c, 50, 50, 36, METAL)
    _circle(c, 50, 50, 15, PAPER)


def _dowel_icon(c: Canvas) -> None:
    dowel_mm(c, 8, 50, 22 / mm, 84 / mm, lw=5)


def shelf_pin(c: Canvas) -> None:
    _rect(c, 16, 42, 40, 16, METAL, r=3)
    _rect(c, 56, 34, 10, 32, METAL)
    _rect(c, 66, 38, 22, 24, METAL, r=3)


def corner_bracket(c: Canvas) -> None:
    _poly(c, [(8, 30), (30, 30), (70, 70), (70, 92), (58, 92), (58, 76), (24, 42), (8, 42)], METAL)
    _poly(c, [(30, 30), (92, 30), (92, 42), (40, 42)], METAL)
    _circle(c, 50, 52, 8, PAPER)
    for x, y in ((18, 36), (82, 36), (64, 84)):
        _circle(c, x, y, 3, PAPER, width=2)


def angle(c: Canvas) -> None:
    _poly(c, [(14, 22), (60, 22), (86, 40), (40, 40)], METAL)
    _poly(c, [(14, 22), (40, 40), (40, 84), (14, 66)], METAL)
    _rect(c, 22, 44, 8, 14, PAPER, r=4, width=2)
    _ellipse(c, 44, 26, 62, 34, PAPER, width=2)


def felt_glide(c: Canvas) -> None:
    _ellipse(c, 14, 30, 86, 54, FELT)
    _poly(c, [(14, 42), (14, 34), (86, 34), (86, 42)], FELT)
    _ellipse(c, 14, 22, 86, 46, FELT)
    _line(c, (50, 54), (50, 84), width=4)
    _ellipse(c, 40, 50, 60, 58, METAL)


def wall_plug(c: Canvas) -> None:
    _poly(c, [(10, 40), (80, 42), (92, 50), (80, 58), (10, 60)], HexColor("#e6e2da"))
    for x in range(22, 78, 9):
        _line(c, (x, 41), (x, 59), width=2)
    _rect(c, 4, 36, 8, 28, HexColor("#e6e2da"))


def cup_hinge(c: Canvas) -> None:
    _circle(c, 26, 50, 20, METAL)
    _circle(c, 26, 50, 12, PAPER)
    _poly(c, [(40, 44), (84, 44), (84, 56), (40, 56)], METAL)
    _rect(c, 64, 32, 26, 36, METAL_DARK, r=4)
    _circle(c, 77, 40, 3, PAPER, width=2)
    _circle(c, 77, 60, 3, PAPER, width=2)


def piano_hinge(c: Canvas) -> None:
    _rect(c, 6, 30, 88, 18, METAL)
    _rect(c, 6, 52, 88, 18, METAL)
    for x in range(6, 94, 11):
        _rect(c, x, 46, 11, 8, METAL_DARK, width=1.8)


def runner(c: Canvas) -> None:
    _poly(c, [(6, 36), (80, 36), (94, 44), (94, 58), (20, 58), (6, 50)], METAL)
    _line(c, (20, 50), (94, 50), width=2)
    for x in (24, 50, 76):
        _circle(c, x, 43, 3, PAPER, width=2)


def knob(c: Canvas) -> None:
    _style(c, WOOD)
    p = c.beginPath()
    p.moveTo(30, 40)
    p.curveTo(18, 70, 82, 70, 70, 40)
    p.close()
    c.drawPath(p, stroke=1, fill=1)
    _rect(c, 42, 20, 16, 22, WOOD)


def bar_handle(c: Canvas) -> None:
    _poly(c, [(12, 30), (22, 30), (22, 56), (78, 56), (78, 30), (88, 30), (88, 66), (12, 66)], METAL)


def lid_stay(c: Canvas) -> None:
    _line(c, (14, 18), (50, 60), (88, 30), width=8)
    _line(c, (14, 18), (50, 60), (88, 30), width=3)
    _circle(c, 50, 60, 6, METAL)
    _rect(c, 6, 10, 18, 14, METAL_DARK)


def tube(c: Canvas) -> None:
    _rect(c, 8, 40, 84, 20, METAL, r=10)
    _ellipse(c, 80, 40, 92, 60, PAPER, width=2)


def rail_socket(c: Canvas) -> None:
    _circle(c, 50, 50, 34, METAL)
    _circle(c, 50, 54, 12, PAPER)
    _rect(c, 38, 54, 24, 30, PAPER, width=0.1)
    for x, y in ((50, 26),):
        _circle(c, x, y, 3, PAPER, width=2)


def plate(c: Canvas) -> None:
    _rect(c, 16, 22, 68, 56, METAL, r=6)
    _circle(c, 50, 50, 9, PAPER)
    for x, y in ((26, 32), (74, 32), (26, 68), (74, 68)):
        _circle(c, x, y, 3, PAPER, width=2)


def rod(c: Canvas) -> None:
    _rect(c, 8, 44, 70, 12, METAL, r=4)
    _rect(c, 70, 38, 22, 24, HexColor("#e6e2da"), r=3)


def generic_fitting(c: Canvas) -> None:
    _poly(c, [(20, 30), (60, 18), (84, 32), (44, 44)], METAL)
    _poly(c, [(20, 30), (44, 44), (44, 74), (20, 60)], METAL_DARK)
    _poly(c, [(44, 44), (84, 32), (84, 62), (44, 74)], METAL)


FITTING_RULES: list[tuple[str, str, Icon]] = [
    (r"hanger bolt", "hanger", _hanger_icon),
    (r"connector bolt|cross dowel|bolt", "bolt", _bolt_icon),
    (r"cap nut", "capnut", cap_nut),
    (r"washer", "washer", washer),
    (r"\bnut\b", "nut", hex_nut),
    (r"screw", "screw", _screw_icon),
    (r"shelf pin|pin", "pin", shelf_pin),
    (r"dowel", "dowel", _dowel_icon),
    (r"corner bracket|bracket", "bracket", corner_bracket),
    (r"angle", "angle", angle),
    (r"glide", "glide", felt_glide),
    (r"plug", "plug", wall_plug),
    (r"cup hinge", "cuphinge", cup_hinge),
    (r"piano hinge|hinge", "pianohinge", piano_hinge),
    (r"runner|slide", "runner", runner),
    (r"knob", "knob", knob),
    (r"handle|pull|bar\b", "handle", bar_handle),
    (r"support.*position|lid support|stay", "stay", lid_stay),
    (r"shelf support", "rod", rod),
    (r"rail|tube", "tube", tube),
    (r"socket", "socket", rail_socket),
    (r"plate", "plate", plate),
    (r"glue", "glue", glue),
    (r"oil|wax|lacquer|paint|varnish|finish|öl|wachs|lack|lasur|farbe", "finish", oil_can),
]


def fitting_kind(label: str) -> tuple[str, Icon]:
    low = label.lower()
    for pattern, kind, icon in FITTING_RULES:
        if re.search(pattern, low):
            return kind, icon
    return "other", generic_fitting


def true_size(label: str) -> tuple[str, float, float] | None:
    """(kind, diameter, length) in mm for a fitting that can be drawn at true size, else None."""
    kind, _ = fitting_kind(label)
    if kind not in ("screw", "dowel", "hanger"):
        return None
    dims = _dims(label)
    if not dims:
        return None
    d, length = dims
    if not (1.5 <= d <= 14 and 6 <= length <= 140):
        return None
    return kind, d, length


def draw_true_size(c: Canvas, label: str, x: float, y: float) -> float:
    """Draw a fitting at true size, its left end at x, centred on y; returns its length in points (0: not drawn)."""
    ts = true_size(label)
    if not ts:
        return 0
    kind, d, length = ts
    if kind == "screw":
        screw_mm(c, x, y, d, length, partial="partial" in label.lower())
    elif kind == "dowel":
        dowel_mm(c, x, y, d, length)
    else:
        hanger_bolt_mm(c, x, y, d, length)
    return length * mm
