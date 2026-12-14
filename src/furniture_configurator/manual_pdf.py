"""The build manual as a PDF, in the spirit of flat-pack manuals: few words, big drawings, counts up front.

Pages: a cover with the finished piece; what you need (tools, time, how to read the drawings); the wooden parts
with their marks and counts; the fittings, screws and dowels at true size with a ruler; then one page per step
with its drawing, the fittings it uses, the drill sizes and the short text; last the checks.

The drawings come from the web app's 3D view (web/src/three/ManualStudio.tsx) and are sent along as PNGs. Every
picture is optional: without them (the command line, or a browser without 3D) the manual keeps its text, lists
and pictograms. Laid out with ReportLab (BSD licence) in its built-in Helvetica.
"""

from __future__ import annotations

import base64
import io
import re
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from reportlab.lib.colors import Color, HexColor
from reportlab.lib.pagesizes import A4
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen.canvas import Canvas

from . import manual_icons as ic

PAGE_W, PAGE_H = A4
MARGIN = 14 * mm
CW = PAGE_W - 2 * MARGIN
TOP = 16 * mm  # first baseline area below the page's top edge
BOTTOM = 16 * mm  # space kept for the footer

INK = HexColor("#1f1f1c")
INK_2 = HexColor("#3d3c37")
MUTED = HexColor("#6f6d66")
RULE = HexColor("#d9d6cf")
PANEL = HexColor("#f5f3ee")
ACCENT = HexColor("#2f5d4e")
AMBER = HexColor("#b06f12")
AMBER_SOFT = HexColor("#f6d6a0")
PASS = HexColor("#3d7663")
WARN = HexColor("#b07a12")
FAIL = HexColor("#b8362b")

REG = "Helvetica"
BOLD = "Helvetica-Bold"

#: Limits for pictures sent by a browser.
MAX_PICTURE_BYTES = 6_000_000
MAX_PICTURES = 120
MAX_PIXELS = 4200 * 4200


@dataclass
class Detail:
    """A step's close-up of one joint: a square picture, where the joint is in the step's picture (shares of its
    width and height from the top left) and the corner of that picture kept free for the round inset."""

    png: bytes
    at: tuple[float, float]
    corner: str


@dataclass
class Pictures:
    """Line drawings from the 3D view: the cover, each step's (by step id) with its close-up, and each part
    group's (by part id)."""

    cover: bytes | None = None
    steps: dict[str, bytes] = field(default_factory=dict)
    details: dict[str, Detail] = field(default_factory=dict)
    parts: dict[str, bytes] = field(default_factory=dict)

    @classmethod
    def from_payload(cls, data: dict[str, Any] | None) -> Pictures:
        """From data URLs (or plain base64) as the web app sends them. Raises ValueError on a bad picture."""
        if not data:
            return cls()

        def group(key: str) -> dict[str, Any]:
            v = data.get(key)
            if v is None:
                return {}
            if not isinstance(v, dict):
                raise ValueError(f"Pictures: {key} must map ids to pictures")  # noqa: TRY004 (one error type for callers)
            return v

        if 1 + sum(len(group(k)) for k in ("steps", "details", "parts")) > MAX_PICTURES:
            raise ValueError("Too many pictures")
        details: dict[str, Detail] = {}
        for k, v in group("details").items():
            if not isinstance(v, dict):
                continue
            png = _picture(v.get("url"))
            at = v.get("at")
            corner = v.get("corner")
            if (png and isinstance(at, list | tuple) and len(at) == 2 and corner in ("tl", "tr", "bl", "br")
                    and all(isinstance(q, int | float) and -0.5 <= q <= 1.5 for q in at)):
                details[str(k)] = Detail(png, (float(at[0]), float(at[1])), corner)
        return cls(
            cover=_picture(data.get("cover")),
            steps={str(k): b for k, v in group("steps").items() if (b := _picture(v))},
            details=details,
            parts={str(k): b for k, v in group("parts").items() if (b := _picture(v))},
        )


def _picture(value: Any) -> bytes | None:
    if not value or not isinstance(value, str):
        return None
    raw = value.split(",", 1)[1] if value.startswith("data:") else value
    if len(raw) > MAX_PICTURE_BYTES * 4 // 3 + 8:
        raise ValueError("A picture is too large")
    try:
        b = base64.b64decode(raw, validate=True)
    except ValueError as e:
        raise ValueError("A picture is not valid base64") from e
    if not b.startswith((b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff")):
        raise ValueError("Pictures must be PNG or JPEG")
    from PIL import Image

    try:
        with Image.open(io.BytesIO(b)) as im:
            w, h = im.size
    except OSError as e:
        raise ValueError("A picture cannot be read") from e
    if w * h > MAX_PIXELS:
        raise ValueError("A picture has too many pixels")
    return b


# ---- text ---------------------------------------------------------------------------------------------------

_SWAP = {
    "≈": "~", "→": "->", "←": "<-", "≤": "<=", "≥": ">=", "−": "-", "⌀": "Ø",
    "✓": "", "✔": "", " ": " ", " ": " ", " ": " ", "‑": "-", "′": "'",
    "″": '"',
}


def clean(s: Any) -> str:
    """Plain text for the PDF: no rule numbers (a builder has no use for "SF-04"), and only characters the
    built-in fonts can draw."""
    t = str(s or "")
    t = re.sub(r"\s*\((?:SF|FR)-\d+\)", "", t)
    t = re.sub(r"\b(?:SF|FR)-\d+:\s*", "", t)
    for a, b in _SWAP.items():
        t = t.replace(a, b)
    return t.encode("cp1252", errors="replace").decode("cp1252")


def wrap(text: str, font: str, size: float, width: float) -> list[str]:
    """Lines of `text` that fit `width` points."""
    out: list[str] = []
    for para in clean(text).split("\n"):
        words = para.split(" ")
        line = ""
        for w in words:
            trial = f"{line} {w}" if line else w
            if stringWidth(trial, font, size) <= width or not line:
                line = trial
                # a single word wider than the line: break it
                while stringWidth(line, font, size) > width and len(line) > 1:
                    cut = len(line)
                    while cut > 1 and stringWidth(line[:cut], font, size) > width:
                        cut -= 1
                    out.append(line[:cut])
                    line = line[cut:]
            else:
                out.append(line)
                line = w
        out.append(line)
    return out


class Page:
    """Drawing on one page with y measured down from the top edge, in points."""

    def __init__(self, c: Canvas) -> None:
        self.c = c

    def text(self, x: float, y: float, s: str, font: str = REG, size: float = 9, color: Color = INK,
             align: str = "left", space: float = 0) -> None:
        c = self.c
        c.setFillColor(color)
        c.setFont(font, size)
        s = clean(s)
        yy = PAGE_H - y
        if align == "right":
            c.drawRightString(x, yy, s, charSpace=space)
        elif align == "center":
            c.drawCentredString(x, yy, s, charSpace=space)
        else:
            c.drawString(x, yy, s, charSpace=space)

    def para(self, x: float, y: float, s: str, width: float, font: str = REG, size: float = 9,
             color: Color = INK, leading: float | None = None, max_lines: int = 0) -> float:
        """Wrapped text from baseline y; returns the y below the last line."""
        lead = leading or size * 1.32
        lines = wrap(s, font, size, width)
        if max_lines and len(lines) > max_lines:
            lines = lines[:max_lines]
            lines[-1] = lines[-1].rstrip(" .,;") + "…"
        for line in lines:
            self.text(x, y, line, font, size, color)
            y += lead
        return y

    def rule(self, x0: float, y: float, x1: float, color: Color = RULE, width: float = 0.6) -> None:
        self.c.setStrokeColor(color)
        self.c.setLineWidth(width)
        self.c.line(x0, PAGE_H - y, x1, PAGE_H - y)

    def box(self, x: float, y: float, w: float, h: float, fill: Color | None = None, stroke: Color | None = RULE,
            r: float = 3 * mm, width: float = 0.7) -> None:
        c = self.c
        if fill is not None:
            c.setFillColor(fill)
        if stroke is not None:
            c.setStrokeColor(stroke)
            c.setLineWidth(width)
        c.roundRect(x, PAGE_H - y - h, w, h, r, stroke=1 if stroke is not None else 0,
                    fill=1 if fill is not None else 0)

    def icon(self, icon: ic.Icon, x: float, y: float, size: float) -> None:
        """An icon with its top left corner at (x, y)."""
        ic.place(self.c, icon, x, PAGE_H - y - size, size)

    def image(self, data: bytes, x: float, y: float, w: float, h: float) -> tuple[float, float, float, float]:
        """A picture fitted into the box (centred, aspect kept); returns where it went (x, y, w, h)."""
        img = _reader(data)
        iw, ih = img.getSize()
        s = min(w / iw, h / ih)
        dw, dh = iw * s, ih * s
        dx = x + (w - dw) / 2
        dy = y + (h - dh) / 2
        self.c.drawImage(img, dx, PAGE_H - dy - dh, dw, dh)
        return dx, dy, dw, dh


def _reader(data: bytes) -> ImageReader:
    """A picture without its alpha channel (the drawings are opaque: a mask only makes the PDF bigger)."""
    from PIL import Image

    im = Image.open(io.BytesIO(data))
    if im.width * im.height > MAX_PIXELS:
        raise ValueError("A picture has too many pixels")
    if im.mode != "RGB":
        im = im.convert("RGB")
    return ImageReader(im)


def inset(p: Page, d: Detail, box: tuple[float, float, float, float]) -> None:
    """The close-up as a round inset in its corner of the step's picture, with a line to the joint it shows."""
    bx, by, bw, bh = box
    size = 0.42 * bh
    margin = 0.025 * bh
    x = bx + margin if d.corner.endswith("l") else bx + bw - margin - size
    y = by + margin if d.corner.startswith("t") else by + bh - margin - size
    cx, cy = x + size / 2, PAGE_H - (y + size / 2)
    ax, ay = bx + d.at[0] * bw, PAGE_H - (by + d.at[1] * bh)
    c = p.c
    # the line from the joint to the circle's edge, under the circle
    dx, dy = ax - cx, ay - cy
    dist = (dx * dx + dy * dy) ** 0.5 or 1
    ex, ey = cx + dx / dist * size / 2, cy + dy / dist * size / 2
    c.setStrokeColor(INK)
    c.setLineWidth(0.9)
    if dist > size / 2 + 3 * mm:
        c.line(ex, ey, ax, ay)
    c.setFillColor(HexColor("#ffffff"))
    c.circle(ax, ay, 2.6 * mm, stroke=1, fill=0)
    c.saveState()
    path = c.beginPath()
    path.circle(cx, cy, size / 2)
    c.clipPath(path, stroke=0, fill=0)
    c.setFillColor(HexColor("#ffffff"))
    c.rect(x, PAGE_H - y - size, size, size, stroke=0, fill=1)
    c.drawImage(_reader(d.png), x, PAGE_H - y - size, size, size)
    c.restoreState()
    c.setStrokeColor(INK)
    c.setLineWidth(1.3)
    c.circle(cx, cy, size / 2, stroke=1, fill=0)


def heading(p: Page, title: str, sub: str = "", y: float = TOP + 6 * mm) -> float:
    p.text(MARGIN, y, title, BOLD, 19)
    y += 7.5 * mm
    if sub:
        y = p.para(MARGIN, y, sub, CW, REG, 9.5, MUTED) + 1 * mm
    return y + 2 * mm


def count_badge(p: Page, x: float, y: float, n: int | str, size: float = 13) -> float:
    """"4x" in bold, baseline at y; returns its width."""
    s = f"{n}x" if isinstance(n, int) else str(n)
    p.text(x, y, s, BOLD, size)
    return stringWidth(s, BOLD, size)


# ---- what the design needs ----------------------------------------------------------------------------------

def _n(v: float) -> str:
    return f"{v:g}" if abs(v - round(v)) > 0.05 else str(round(v))


def fittings(r: dict[str, Any]) -> list[dict[str, Any]]:
    """Every fitting the joints use, counted once each (a step that fits a bolt and a later one that uses it
    would count it twice), in the order they first appear."""
    out: dict[str, dict[str, Any]] = {}
    for j in r.get("joints", []):
        for h in j.get("hardware", []):
            key = h.get("component") or h.get("label")
            e = out.setdefault(key, {"label": h.get("label") or key, "qty": 0})
            e["qty"] += int(h.get("qty") or 0)
    return [e for e in out.values() if e["qty"] > 0]


def consumables(r: dict[str, Any]) -> list[dict[str, Any]]:
    """Glue and finish: no count, but they belong on the fittings page."""
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for s in r.get("steps", []):
        for h in s.get("hardware", []):
            if re.match(r"^\d+ x ", h):
                continue
            if h not in seen:
                seen.add(h)
                out.append({"label": h, "qty": None, "note": ""})
    for line in r.get("purchase", {}).get("lines", []):
        if line.get("kind") == "finish":
            out.append({"label": line["name"], "qty": None, "note": line.get("uses", ""), "kind": "finish"})
    return out


def step_fittings(step: dict[str, Any]) -> list[tuple[int | None, str]]:
    out: list[tuple[int | None, str]] = []
    for h in step.get("hardware", []):
        m = re.match(r"^(\d+) x (.+)$", h)
        out.append((int(m.group(1)), m.group(2)) if m else (None, h))
    return out


def two_people(step: dict[str, Any]) -> bool:
    text = " ".join([step.get("summary", ""), *step.get("items", [])]).lower()
    return bool(re.search(r"\btwo people\b|\b2 people\b|\bwith a helper\b|\bsecond person\b", text))


def part_groups(parts: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """Parts of the same shape and stock, as the web app groups them for the parts page (manual.ts)."""
    groups: dict[str, list[dict[str, Any]]] = {}
    for p in parts:
        size = "x".join(str(round(v)) for v in sorted(p["size"]))
        outline = p.get("outline")
        key = "|".join([size, p.get("stock", ""), repr(outline) if outline else "",
                        ",".join(str(v) for v in p.get("end_cuts_deg") or [])])
        groups.setdefault(key, []).append(p)
    return list(groups.values())


_MARK = re.compile(r"^([A-Za-z]+)(\d+)([A-Za-z]*)$")


def marks(labels: list[str]) -> str:
    """L1, L2, L3, L4 -> L1–L4, and F1L, F2L, F3L -> F1L–F3L (runs of one letter and ending)."""
    def key(m: str) -> tuple[str, str, int, str]:
        g = _MARK.match(m)
        return (g.group(1), g.group(3), int(g.group(2)), m) if g else (m, "", 0, m)

    ms = sorted(set(labels), key=key)
    out: list[str] = []
    i = 0
    while i < len(ms):
        j = i
        a = _MARK.match(ms[i])
        while a and j + 1 < len(ms):
            b = _MARK.match(ms[j + 1])
            if (not b or b.group(1) != a.group(1) or b.group(3) != a.group(3)
                    or int(b.group(2)) != int(a.group(2)) + (j + 1 - i)):
                break
            j += 1
        out.append(f"{ms[i]}\u2013{ms[j]}" if j - i >= 2 else ", ".join(ms[i:j + 1]))
        i = j + 1
    return ", ".join(out)


def has_picture(step: dict[str, Any]) -> bool:
    """A step with parts to show (not the shopping before any part is in hand); as manual.ts `pictureless`."""
    return not (not step.get("focus") and float(step.get("explode") or 0) >= 0.99)


# ---- pages --------------------------------------------------------------------------------------------------

PageFn = Callable[[Page], None]


def _dims_line(r: dict[str, Any]) -> str:
    d = r.get("dimensions", {})
    fam = r.get("family")
    if fam == "carcass":
        return f"{d.get('length_mm')} mm wide · {d.get('width_mm')} mm deep · {d.get('height_mm')} mm high"
    return f"{d.get('length_mm')} x {d.get('width_mm')} mm · {d.get('height_mm')} mm high"


def _materials_line(r: dict[str, Any]) -> str:
    species = []
    for m in r.get("materials", {}).values():
        n = m.get("species_name", "")
        if n and n not in species:
            species.append(n)
    wood = "Solid " + " and ".join(s.lower() for s in species) if species else ""
    finish = (r.get("finish") or {}).get("label", "")
    return " · ".join(x for x in (wood, finish.lower() if finish else "") if x)


def cover_page(r: dict[str, Any], name: str, pics: Pictures) -> PageFn:
    def draw(p: Page) -> None:
        y = TOP + 4 * mm
        p.text(MARGIN, y, "BUILD MANUAL", BOLD, 8.5, ACCENT, space=1.6)
        y += 11 * mm
        for line in wrap(name or r.get("title", ""), BOLD, 26, CW)[:2]:
            p.text(MARGIN, y, line, BOLD, 26)
            y += 10 * mm
        p.text(MARGIN, y - 2 * mm, _dims_line(r), REG, 11, INK_2)
        p.text(MARGIN, y + 3.5 * mm, _materials_line(r), REG, 9.5, MUTED)
        top = y + 9 * mm
        box_h = 150 * mm
        if pics.cover:
            p.image(pics.cover, MARGIN, top, CW, box_h)
        else:
            p.box(MARGIN, top, CW, box_h, fill=PANEL, stroke=None)
            p.icon(ic.boards, PAGE_W / 2 - 22 * mm, top + box_h / 2 - 22 * mm, 44 * mm)
        # facts
        fy = top + box_h + 8 * mm
        effort = r.get("effort") or {}
        steps = r.get("steps", [])
        people = 2 if any(two_people(s) for s in steps) else 1
        n_fit = sum(f["qty"] for f in fittings(r))
        facts = [
            (ic.clock, f"{_n(effort['work_h'])} h" if effort else "–",
             f"of work, plus {_n(effort['drying_h'])} h drying" if effort else "of work"),
            (lambda c: ic.people(c, people), f"{people}", "people for some steps" if people > 1 else "person"),
            (ic.boards, f"{len(r.get('parts', []))}", "wooden parts"),
            (ic.corner_bracket, f"{n_fit}", "fittings"),
        ]
        w = (CW - 3 * 4 * mm) / 4
        for i, (icon, big, small) in enumerate(facts):
            x = MARGIN + i * (w + 4 * mm)
            p.box(x, fy, w, 24 * mm, fill=PANEL, stroke=None)
            p.icon(icon, x + 3 * mm, fy + 5 * mm, 14 * mm)
            p.text(x + 19 * mm, fy + 10.5 * mm, big, BOLD, 16)
            p.para(x + 19 * mm, fy + 15.5 * mm, small, w - 21 * mm, REG, 7.5, MUTED, max_lines=2)
        checks = r.get("checks", [])
        n_pass = sum(1 for c in checks if c.get("status") == "pass")
        n_warn = sum(1 for c in checks if c.get("status") == "warn")
        cy = fy + 32 * mm
        if checks:
            msg = (f"Checked against project rules: all {n_pass} checks pass." if not n_warn else
                   f"Checked against project rules: {n_pass} checks pass, {n_warn} to watch (see the last page).")
            p.text(MARGIN, cy, msg, BOLD, 9, ACCENT)
        p.para(MARGIN, cy + 5 * mm, "Made for this exact design: every size, part and drawing in this manual "
               "belongs to it. Read each step before you start it.", CW, REG, 8.5, MUTED)
    return draw


def legend(p: Page, y: float) -> float:
    """How to read the drawings."""
    p.text(MARGIN, y, "How to read the drawings", BOLD, 11)
    y += 4 * mm
    items: list[tuple[Callable[[Page, float, float], None], str]] = []

    def swatch(fill: Color) -> Callable[[Page, float, float], None]:
        def f(pg: Page, x: float, yy: float) -> None:
            pg.box(x, yy, 10 * mm, 7 * mm, fill=fill, stroke=INK, r=1 * mm, width=0.9)
        return f

    def arrow(pg: Page, x: float, yy: float) -> None:
        c = pg.c
        c.setStrokeColor(AMBER)
        c.setFillColor(AMBER)
        c.setLineWidth(1.6)
        c.line(x, PAGE_H - yy - 3.5 * mm, x + 7 * mm, PAGE_H - yy - 3.5 * mm)
        path = c.beginPath()
        path.moveTo(x + 10 * mm, PAGE_H - yy - 3.5 * mm)
        path.lineTo(x + 7 * mm, PAGE_H - yy - 2 * mm)
        path.lineTo(x + 7 * mm, PAGE_H - yy - 5 * mm)
        path.close()
        c.drawPath(path, stroke=0, fill=1)

    def tag(pg: Page, x: float, yy: float) -> None:
        pg.box(x, yy + 0.5 * mm, 10 * mm, 6 * mm, fill=HexColor("#ffffff"), stroke=INK, r=3 * mm, width=0.9)
        pg.text(x + 5 * mm, yy + 4.8 * mm, "L1", BOLD, 7.5, align="center")

    def ring(pg: Page, x: float, yy: float) -> None:
        c = pg.c
        c.setStrokeColor(AMBER)
        c.setLineWidth(1.1)
        cx, cy = x + 5 * mm, PAGE_H - yy - 3.5 * mm
        c.circle(cx, cy, 2 * mm, stroke=1, fill=0)
        c.line(cx - 3 * mm, cy, cx + 3 * mm, cy)
        c.line(cx, cy - 3 * mm, cx, cy + 3 * mm)

    def count(pg: Page, x: float, yy: float) -> None:
        pg.text(x, yy + 5.5 * mm, "4x", BOLD, 12)

    items = [
        (swatch(AMBER_SOFT), "Tinted: the parts this step works on."),
        (swatch(HexColor("#ffffff")), "White: parts already in place."),
        (arrow, "Arrow: move the part this way into its place."),
        (tag, "Mark: the letter you pencil on the part."),
        (ring, "Ring: drill here (size beside it)."),
        (count, "How many you need in this step."),
    ]
    col = CW / 2
    for i, (draw, text) in enumerate(items):
        x = MARGIN + (i % 2) * col
        yy = y + (i // 2) * 10 * mm
        draw(p, x, yy)
        p.para(x + 13 * mm, yy + 4.8 * mm, text, col - 16 * mm, REG, 8.5, INK_2)
    return y + ((len(items) + 1) // 2) * 10 * mm + 2 * mm


def tools_page(r: dict[str, Any]) -> PageFn:
    def draw(p: Page) -> None:
        effort = r.get("effort") or {}
        y = heading(p, "Before you start", "Tools for the whole build, the time it takes, and how to read the "
                    "drawings.")
        tools = effort.get("tools") or sorted({t for s in r.get("steps", []) for t in s.get("tools", [])})
        cols = 5
        w = (CW - (cols - 1) * 3 * mm) / cols
        h = 27 * mm
        for i, t in enumerate(tools):
            x = MARGIN + (i % cols) * (w + 3 * mm)
            yy = y + (i // cols) * (h + 3 * mm)
            p.box(x, yy, w, h, fill=PANEL, stroke=None)
            p.icon(ic.tool_icon(t), x + w / 2 - 6.5 * mm, yy + 2.5 * mm, 13 * mm)
            p.para(x + 2 * mm, yy + 19 * mm, t, w - 4 * mm, REG, 7.5, INK_2, leading=9, max_lines=2)
        y += ((len(tools) + cols - 1) // cols) * (h + 3 * mm) + 6 * mm
        # time and helpers
        steps = r.get("steps", [])
        notes = []
        if effort:
            notes.append(f"About {_n(effort['work_h'])} h of work, plus about {_n(effort['drying_h'])} h for the "
                         f"finish to dry. {effort.get('note', '')}")
        if any(two_people(s) for s in steps):
            notes.append("Some steps need two people: look for the two-person sign beside the step's title.")
        notes += [
            "Work on a blanket or a sheet of cardboard so the faces stay clean.",
            "Check you have every part and fitting before you begin: the next pages list them with their counts.",
            "Keep screws, dowels and other small fittings away from small children while you work.",
        ]
        p.text(MARGIN, y, "Good to know", BOLD, 11)
        y += 5 * mm
        for n in notes:
            p.c.setFillColor(ACCENT)
            p.c.circle(MARGIN + 1.2 * mm, PAGE_H - y + 1.1 * mm, 0.8 * mm, stroke=0, fill=1)
            y = p.para(MARGIN + 4 * mm, y, n, CW - 4 * mm, REG, 9, INK_2) + 1.2 * mm
        y += 5 * mm
        legend(p, y)
    return draw


def parts_pages(r: dict[str, Any], pics: Pictures) -> list[PageFn]:
    groups = part_groups(r.get("parts", []))
    cols = 3
    gap = 4 * mm
    w = (CW - (cols - 1) * gap) / cols
    h = 60 * mm
    head_h = 26 * mm
    rows = int((PAGE_H - TOP - head_h - BOTTOM - 4 * mm) // (h + gap))
    per = rows * cols
    pages: list[PageFn] = []
    for start in range(0, len(groups), per):
        chunk = groups[start:start + per]
        first = start == 0

        def draw(p: Page, chunk: list[list[dict[str, Any]]] = chunk, first: bool = first) -> None:
            y = heading(p, "Wooden parts" if first else "Wooden parts, continued",
                        "Pencil each part's mark on a face that stays hidden. Check the sizes when you collect "
                        "the wood." if first else "")
            if not first:
                y = TOP + 16 * mm
            for i, g in enumerate(chunk):
                x = MARGIN + (i % cols) * (w + gap)
                yy = y + (i // cols) * (h + gap)
                p.box(x, yy, w, h, stroke=RULE)
                part = g[0]
                pic = next((pics.parts[q["id"]] for q in g if q["id"] in pics.parts), None)
                if pic:
                    p.image(pic, x + 2 * mm, yy + 2 * mm, w - 4 * mm, 34 * mm)
                else:
                    p.icon(ic.boards, x + w / 2 - 12 * mm, yy + 7 * mm, 24 * mm)
                ty = yy + 42 * mm
                cw_ = count_badge(p, x + 3 * mm, ty, len(g), 14)
                room = w - 8 * mm - cw_
                text = marks([q["label"] for q in g])
                size = 10.5
                while size > 7 and stringWidth(text, BOLD, size) > room:
                    size -= 0.5
                while len(text) > 4 and stringWidth(text, BOLD, size) > room:
                    text = text[:-2].rstrip(", ") + "\u2026"
                p.text(x + 5 * mm + cw_, ty, text, BOLD, size, ACCENT)
                name = part.get("name", "").split(",")[0]
                p.para(x + 3 * mm, ty + 5 * mm, name, w - 6 * mm, REG, 8.5, INK, max_lines=1)
                size = f"{_n(part['length_mm'])} x {_n(part['width_mm'])} x {_n(part['thickness_mm'])} mm"
                p.text(x + 3 * mm, ty + 9.5 * mm, size, BOLD, 8.5, INK_2)
                wood = f"{part.get('species_name', '')} · {(part.get('stock_category') or '').lower()}".strip(" ·")
                p.text(x + 3 * mm, ty + 13.5 * mm, wood, REG, 7.5, MUTED)
        pages.append(draw)
    return pages


def _fitting_card(p: Page, x: float, y: float, w: float, h: float, label: str, qty: int | None,
                  note: str = "", finish: bool = False) -> None:
    p.box(x, y, w, h, stroke=RULE)
    art = h - 17 * mm
    drawn = 0.0
    if ic.true_size(label):
        _, _, length = ic.true_size(label) or ("", 0, 0)
        if length * mm <= w - 8 * mm:
            lx = x + (w - length * mm) / 2
            drawn = ic.draw_true_size(p.c, label, lx, PAGE_H - (y + 3 * mm + art / 2))
            p.box(x + w - 10 * mm, y + 2 * mm, 8 * mm, 4.5 * mm, fill=ACCENT, stroke=None, r=1.2 * mm)
            p.text(x + w - 6 * mm, y + 5.4 * mm, "1:1", BOLD, 6.5, HexColor("#ffffff"), align="center")
    if not drawn:
        icon = ic.oil_can if finish else ic.fitting_kind(label)[1]
        s = min(art - 2 * mm, 18 * mm)
        p.icon(icon, x + w / 2 - s / 2, y + 3 * mm + (art - s) / 2, s)
    ty = y + art + 6 * mm
    off = 0.0
    if qty:
        off = count_badge(p, x + 3 * mm, ty, qty, 13) + 2 * mm
    p.para(x + 3 * mm + off, ty, label, w - 6 * mm - off, BOLD if not qty else REG, 8, INK, leading=9.5,
           max_lines=2)
    if note:
        p.para(x + 3 * mm, ty + 9.5 * mm, note, w - 6 * mm, REG, 7, MUTED, leading=8.5, max_lines=1)


def ruler(p: Page, y: float, length_mm: int = 170) -> None:
    """A true-size millimetre ruler (print at 100 % for it to match)."""
    c = p.c
    x0 = MARGIN
    base = PAGE_H - y
    c.setStrokeColor(INK)
    c.setLineWidth(0.5)
    c.line(x0, base, x0 + length_mm * mm, base)
    for k in range(length_mm + 1):
        hgt = 4 * mm if k % 10 == 0 else 2.6 * mm if k % 5 == 0 else 1.5 * mm
        c.setLineWidth(0.5 if k % 10 == 0 else 0.3)
        c.line(x0 + k * mm, base, x0 + k * mm, base + hgt)
        if k % 10 == 0:
            p.text(x0 + k * mm, y - 5 * mm, str(k), REG, 6.5, INK_2, align="center")
    p.text(x0 + length_mm * mm + 2 * mm, y - 0.6 * mm, "mm", REG, 7, MUTED)


def fittings_pages(r: dict[str, Any]) -> list[PageFn]:
    items = [(f["label"], f["qty"], "") for f in fittings(r)]
    items += [(f["label"], None, f["note"]) for f in consumables(r)]
    finishes = {f["label"] for f in consumables(r) if f.get("kind") == "finish"}
    cols = 4
    gap = 3.5 * mm
    w = (CW - (cols - 1) * gap) / cols
    h = 40 * mm
    head_h = 26 * mm
    ruler_h = 22 * mm
    rows = int((PAGE_H - TOP - head_h - BOTTOM - ruler_h) // (h + gap))
    per = max(cols, rows * cols)
    pages: list[PageFn] = []
    for start in range(0, max(1, len(items)), per):
        chunk = items[start:start + per]
        first = start == 0
        last = start + per >= len(items)

        def draw(p: Page, chunk: list[tuple[str, int | None, str]] = chunk, first: bool = first,
                 last: bool = last) -> None:
            y = heading(p, "Fittings" if first else "Fittings, continued",
                        "Everything that holds the piece together, counted for the whole build. Screws, dowels "
                        "and bolts marked 1:1 are drawn at true size." if first else "")
            if not first:
                y = TOP + 16 * mm
            for i, (label, qty, note) in enumerate(chunk):
                x = MARGIN + (i % cols) * (w + gap)
                yy = y + (i // cols) * (h + gap)
                _fitting_card(p, x, yy, w, h, label, qty, note, finish=label in finishes)
            if last:
                ry = PAGE_H - BOTTOM - 8 * mm
                p.text(MARGIN, ry - 11 * mm, "Lay a screw on the ruler to check its length (print at 100 %, "
                       "no fit to page).", REG, 8, MUTED)
                ruler(p, ry)
        pages.append(draw)
    return pages


def shopping_block(p: Page, r: dict[str, Any], y: float, max_y: float) -> float:
    """The shopping list as a table; returns the y below it."""
    pur = r.get("purchase") or {}
    lines = pur.get("lines", [])
    cur = pur.get("currency", "")
    multi = len(pur.get("shops", [])) > 1
    col_q, col_item, col_price = MARGIN, MARGIN + 10 * mm, MARGIN + CW
    item_w = CW - 10 * mm - 24 * mm
    p.text(col_q, y, "Qty", BOLD, 7.5, MUTED)
    p.text(col_item, y, "Item", BOLD, 7.5, MUTED)
    p.text(col_price, y, f"Price ({cur})", BOLD, 7.5, MUTED, align="right")
    y += 2 * mm
    p.rule(MARGIN, y, MARGIN + CW)
    y += 4.2 * mm
    for line in lines:
        if y > max_y:
            p.text(col_item, y, f"… and {len(lines) - lines.index(line)} more lines in the app's shopping list.",
                   REG, 8, MUTED)
            y += 5 * mm
            break
        p.text(col_q, y, f"{line['qty']}x", BOLD, 8.5)
        sub = " · ".join(x for x in (
            f"Art. {line['sku']}" if line.get("sku") else "", line.get("shop", "") if multi else "",
            f"for {line['uses']}" if line.get("uses") else "") if x)
        y2 = p.para(col_item, y, line["name"], item_w, REG, 8.5, INK, leading=10.5, max_lines=2)
        if sub:
            y2 = p.para(col_item, y2 - 0.6 * mm, sub, item_w, REG, 7, MUTED, leading=8.5, max_lines=1)
        total = line.get("total")
        p.text(col_price, y, f"{total:.2f}" if total is not None else "–", REG, 8.5, align="right")
        y = y2 + 1.2 * mm
        p.rule(MARGIN, y - 3.2 * mm, MARGIN + CW, color=HexColor("#ece9e2"), width=0.4)
    tot = (pur.get("totals") or {}).get("total")
    if multi:
        for shop, t in (pur.get("by_shop") or {}).items():
            p.text(col_item, y, f"Subtotal {shop}", REG, 8.5, INK_2)
            p.text(col_price, y, f"{t:.2f}", REG, 8.5, INK_2, align="right")
            y += 4.6 * mm
    if tot is not None:
        p.text(col_item, y, "Total (priced items)", BOLD, 9)
        p.text(col_price, y, f"{cur} {tot:.2f}", BOLD, 9, align="right")
        y += 5 * mm
    if pur.get("retrieved"):
        p.text(MARGIN, y, f"Indicative prices from {pur['retrieved']}; check in store.", REG, 7.5, MUTED)
        y += 5 * mm
    return y


# ---- steps --------------------------------------------------------------------------------------------------

def _drill_text(d: dict[str, Any]) -> tuple[str, str]:
    if d.get("kind") == "kerf":
        size = f"Kerf {_n(d['d_mm'])} mm wide · {_n(d.get('depth_mm') or 0)} mm deep"
    else:
        size = f"Ø {_n(d['d_mm'])} mm · " + (f"{_n(d['depth_mm'])} mm deep" if d.get("depth_mm") else "through")
    if d.get("angle"):
        size += f" · {d['angle']}"
    rest = f"{d['count']}x in {d['parts']}: {d['what']}; {d['at']}"
    return size, rest


def _sketch(p: Page, sk: dict[str, Any], x: float, y: float, w: float, h: float) -> None:
    """A dimensioned drawing from drilling.Sketch (mm, y down) fitted into the box."""
    bx, by, bw, bh = sk["box"]
    s = min(w / bw, (h - 7 * mm) / bh)
    ox = x + (w - bw * s) / 2
    oy = y + 1 * mm

    def P(px: float, py: float) -> tuple[float, float]:
        return ox + (px - bx) * s, PAGE_H - (oy + (py - by) * s)

    fills = {"wood": "#f3e3c6", "wood2": "#e8d2ab", "cut": "#3b322b", "hole": "#ffffff", "steel": "#c3c8cc",
             "screw": "#6d747b", "bolt": "#d3d7da", "nut": "#9aa1a8"}
    strokes = {"steel": "#5f6870", "centre": "#a19a8e", "line": "#3d3c37"}
    c = p.c
    fs = max(5.5, min(7.5, bw * s * 0.045))
    for sh in sk.get("shapes", []):
        t = sh.get("t")
        c.setLineWidth(0.5)
        c.setStrokeColor(HexColor("#6f675c"))
        c.setDash()
        if t == "rect":
            c.setFillColor(HexColor(fills.get(sh["c"], "#dddddd")))
            x0, y0 = P(sh["x"], sh["y"] + sh["h"])
            c.rect(x0, y0, sh["w"] * s, sh["h"] * s, stroke=0 if sh["c"] == "cut" else 1, fill=1)
        elif t in ("poly", "path"):
            pts = [P(*q) for q in sh["pts"]]
            path = c.beginPath()
            path.moveTo(*pts[0])
            for q in pts[1:]:
                path.lineTo(*q)
            if t == "poly":
                path.close()
                c.setFillColor(HexColor(fills.get(sh["c"], "#dddddd")))
                if sh["c"] == "hole":
                    c.setStrokeColor(INK_2)
                    c.setDash(2, 1.2)
                c.drawPath(path, stroke=1, fill=1)
            else:
                c.setStrokeColor(HexColor(strokes.get(sh["c"], "#6f675c")))
                c.setLineWidth(max(sh.get("w", 1) * s * 1.3, 1.1))
                if sh["c"] == "centre":
                    c.setDash(3, 1.6)
                c.drawPath(path, stroke=1, fill=0)
        elif t == "circle":
            cx, cy = P(sh["x"], sh["y"])
            c.setFillColor(HexColor(fills.get(sh["c"], "#dddddd")))
            c.setStrokeColor(INK_2)
            c.circle(cx, cy, sh["r"] * s, stroke=1, fill=1)
        elif t == "dim":
            ax, ay = sh["a"]
            bx2, by2 = sh["b"]
            dx, dy = bx2 - ax, by2 - ay
            ln = (dx * dx + dy * dy) ** 0.5 or 1
            nx, ny = -dy / ln, dx / ln
            off = sh["off"]
            A = (ax + nx * off, ay + ny * off)
            B = (bx2 + nx * off, by2 + ny * off)
            c.setStrokeColor(HexColor("#8a8378"))
            c.setLineWidth(0.4)
            c.setDash(1.5, 1)
            c.line(*P(ax, ay), *P(*A))
            c.line(*P(bx2, by2), *P(*B))
            c.setDash()
            c.line(*P(*A), *P(*B))
            mx, my = (A[0] + B[0]) / 2 + nx * (1 if off >= 0 else -1) * fs / s * 0.6, (A[1] + B[1]) / 2 + ny * (
                1 if off >= 0 else -1) * fs / s * 0.6
            tx, ty = P(mx, my)
            c.setFillColor(HexColor("#5c564d"))
            c.setFont(BOLD, fs)
            c.drawCentredString(tx, ty - fs * 0.35, clean(sh["text"]))
        elif t == "text":
            tx, ty = P(sh["x"], sh["y"])
            c.setFillColor(INK_2)
            c.setFont(REG, fs)
            a = sh.get("anchor", "start")
            txt = clean(sh["text"])
            if a == "middle":
                c.drawCentredString(tx, ty, txt)
            elif a == "end":
                c.drawRightString(tx, ty, txt)
            else:
                c.drawString(tx, ty, txt)
    c.setDash()
    p.para(x, y + h - 4 * mm, sk.get("title", "") + (f" · {sk['note']}" if sk.get("note") else ""), w, REG, 7,
           MUTED, leading=8.5, max_lines=2)


def _fitting_strip(p: Page, items: list[tuple[int | None, str]], y: float) -> float:
    """The fittings a step uses, in a box across the top: picture, count, name. Returns the y below."""
    if not items:
        return y
    per_row = 4
    cell = CW / per_row
    rows = (len(items) + per_row - 1) // per_row
    h = rows * 18 * mm + 2 * mm
    p.box(MARGIN, y, CW, h, fill=PANEL, stroke=None)
    for i, (qty, label) in enumerate(items):
        x = MARGIN + (i % per_row) * cell
        yy = y + 2 * mm + (i // per_row) * 18 * mm
        _, icon = ic.fitting_kind(label)
        p.icon(icon, x + 2.5 * mm, yy + 1.5 * mm, 13 * mm)
        tx = x + 17 * mm
        if qty:
            p.text(tx, yy + 7 * mm, f"{qty}x", BOLD, 13)
            p.para(tx, yy + 11.5 * mm, label, cell - 19 * mm, REG, 7, INK_2, leading=8.2, max_lines=2)
        else:
            p.para(tx, yy + 8 * mm, label, cell - 19 * mm, REG, 7.5, INK_2, leading=8.8, max_lines=3)
    return y + h + 4 * mm


def _step_header(p: Page, n: int, step: dict[str, Any], cont: bool) -> float:
    y = TOP
    p.box(MARGIN, y, 15 * mm, 15 * mm, fill=INK, stroke=None, r=2.5 * mm)
    p.text(MARGIN + 7.5 * mm, y + 10.6 * mm, str(n), BOLD, 21, HexColor("#ffffff"), align="center")
    tx = MARGIN + 19 * mm
    tw = CW - 19 * mm - (16 * mm if two_people(step) else 0)
    title = step.get("title", "") + (" (continued)" if cont else "")
    yy = p.para(tx, y + 5.6 * mm, title, tw, BOLD, 14.5, INK, leading=16, max_lines=2)
    if not cont and step.get("summary"):
        yy = p.para(tx, yy + 0.6 * mm, step["summary"], tw, REG, 9, MUTED, leading=11.5, max_lines=3)
    if two_people(step):
        p.icon(lambda c: ic.people(c, 2), MARGIN + CW - 13 * mm, y, 13 * mm)
        p.text(MARGIN + CW - 6.5 * mm, y + 16.5 * mm, "2 people", BOLD, 6.5, INK_2, align="center")
    return max(y + 17 * mm, yy) + 3 * mm


def _items_height(items: list[str], width: float) -> float:
    h = 0.0
    for it in items:
        h += len(wrap(it, REG, 9, width - 6 * mm)) * 11.6 + 1.6 * mm
    return h


def _tools_height(tools: list[str]) -> float:
    return 12 * mm if tools else 0


def _drill_height(rows: list[dict[str, Any]]) -> float:
    h = 0.0
    for d in rows:
        _, rest = _drill_text(d)
        h += 5.5 * mm + len(wrap(rest, REG, 7.5, CW - 14 * mm)) * 9.5 + 1.5 * mm
    return h + (2 * mm if rows else 0)


def step_pages(n: int, step: dict[str, Any], r: dict[str, Any], pics: Pictures) -> list[PageFn]:
    """One page for a step, or two when its text does not fit under the drawing."""
    pic = pics.steps.get(step["id"])
    items = step.get("items", [])
    drill = step.get("drill") or []
    sketches = step.get("sketches") or []
    tools = step.get("tools", [])
    fit = step_fittings(step)
    is_buy = not has_picture(step)
    if is_buy:
        items = [i for i in items if not i.lower().startswith("also buy")]

    def body(p: Page, y: float, items: list[str], with_extras: bool) -> float:
        if with_extras and drill:
            for d in drill:
                size, rest = _drill_text(d)
                p.icon(ic.drill_bit, MARGIN, y - 1 * mm, 8 * mm)
                p.text(MARGIN + 10 * mm, y + 3.5 * mm, size, BOLD, 9, INK)
                y = p.para(MARGIN + 10 * mm, y + 7.8 * mm, rest, CW - 14 * mm, REG, 7.5, MUTED, leading=9.5)
                y += 1.5 * mm
            y += 2 * mm
        if with_extras and sketches:
            sw = min(62 * mm, (CW - (len(sketches) - 1) * 4 * mm) / len(sketches))
            for i, sk in enumerate(sketches[:3]):
                _sketch(p, sk, MARGIN + i * (sw + 4 * mm), y, sw, 50 * mm)
            y += 52 * mm
        for k, it in enumerate(items):
            p.text(MARGIN, y + 3.2 * mm, f"{k + 1}", BOLD, 9, ACCENT)
            y = p.para(MARGIN + 6 * mm, y + 3.2 * mm, it, CW - 6 * mm, REG, 9, INK, leading=11.6) - 3.2 * mm
            y += 1.6 * mm
        return y

    def tools_row(p: Page) -> None:
        if not tools:
            return
        y = PAGE_H - BOTTOM - 10 * mm
        p.rule(MARGIN, y - 2 * mm, MARGIN + CW)
        x = MARGIN
        p.text(x, y + 4.4 * mm, "Tools", BOLD, 7.5, MUTED)
        x += 11 * mm
        for t in tools:
            w = stringWidth(clean(t), REG, 7.5) + 9 * mm
            if x + w > MARGIN + CW:
                break
            p.icon(ic.tool_icon(t), x, y, 7 * mm)
            p.text(x + 8 * mm, y + 4.4 * mm, t, REG, 7.5, INK_2)
            x += w + 2 * mm

    def first(p: Page) -> None:
        y = _step_header(p, n, step, False)
        y = _fitting_strip(p, fit, y)
        bottom = PAGE_H - BOTTOM - _tools_height(tools) - 2 * mm
        if is_buy:
            y = shopping_block(p, r, y + 2 * mm, bottom - 30 * mm) + 3 * mm
            body(p, y, items[:0] if overflow else items, False)
            tools_row(p)
            return
        if pic:
            box = p.image(pic, MARGIN, y, CW, pic_h)
            if step["id"] in pics.details:
                inset(p, pics.details[step["id"]], box)
            y += pic_h + 3 * mm
        body(p, y, [] if overflow else items, not extras_later)
        tools_row(p)

    def second(p: Page) -> None:
        y = _step_header(p, n, step, True)
        body(p, y, items, extras_later)
        tools_row(p)

    # how much room the text needs, and whether it fits under the drawing
    header_guess = 30 * mm + (len(fit) + 3) // 4 * 18 * mm + (6 * mm if fit else 0)
    room = PAGE_H - TOP - BOTTOM - _tools_height(tools) - header_guess
    text_h = _items_height(items, CW)
    extras_h = _drill_height(drill) + (52 * mm if sketches else 0)
    full_pic = CW * 1000 / 1400
    if is_buy:
        overflow = False
        extras_later = False
        pic_h = 0.0
        return [first]
    min_pic = 95 * mm
    if not pic:
        pic_h = 0.0
        overflow = text_h + extras_h > room
        extras_later = overflow and extras_h + text_h > room
    else:
        avail = room - text_h - extras_h
        if avail >= min_pic:
            pic_h, overflow, extras_later = min(full_pic, avail), False, False
        elif room - extras_h >= min_pic:
            pic_h, overflow, extras_later = min(full_pic, room - extras_h), True, False
        else:
            pic_h, overflow, extras_later = min(full_pic, room), True, True
    return [first, second] if overflow else [first]


def checks_page(r: dict[str, Any]) -> PageFn:
    def draw(p: Page) -> None:
        y = heading(p, "Checked against project rules", "Simple hand calculations and the project's child-safety "
                    "rules for this design; not tested to a standard. Not a certified product.")
        colours = {"pass": PASS, "warn": WARN, "fail": FAIL, "info": MUTED}
        words = {"pass": "Pass", "warn": "Watch", "fail": "Fails", "info": "Note"}
        for ch in r.get("checks", []):
            if y > PAGE_H - BOTTOM - 14 * mm:
                break
            st = ch.get("status", "info")
            p.box(MARGIN, y, 14 * mm, 5 * mm, fill=colours.get(st, MUTED), stroke=None, r=1.4 * mm)
            p.text(MARGIN + 7 * mm, y + 3.6 * mm, words.get(st, st), BOLD, 7, HexColor("#ffffff"), align="center")
            p.text(MARGIN + 17 * mm, y + 3.6 * mm, ch.get("title", ""), BOLD, 9)
            text = ch.get("summary", "") + (f" {ch['fix']}" if st == "warn" and ch.get("fix") else "")
            y = p.para(MARGIN + 17 * mm, y + 8 * mm, text, CW - 17 * mm, REG, 8, INK_2, leading=10) + 2.5 * mm
    return draw


# ---- the document -------------------------------------------------------------------------------------------

def manual_pdf(r: dict[str, Any], name: str = "", pictures: Pictures | None = None) -> bytes:
    """The PDF for a built design (`design.to_json` of a result that passed every check)."""
    if not r.get("ok") or not r.get("steps"):
        raise ValueError("A design that fails a check has no build manual")
    pics = pictures or Pictures()
    title = clean(name or r.get("title", "Build manual"))
    pages: list[PageFn] = [cover_page(r, title, pics), tools_page(r)]
    pages += parts_pages(r, pics)
    pages += fittings_pages(r)
    for i, s in enumerate(r.get("steps", [])):
        pages += step_pages(i + 1, s, r, pics)
    if r.get("checks"):
        pages.append(checks_page(r))

    buf = io.BytesIO()
    c = Canvas(buf, pagesize=A4, pageCompression=1)
    c.setTitle(f"{title} · Build manual")
    c.setAuthor("Solid wood furniture configurator")
    c.setSubject("Build manual")
    total = len(pages)
    for k, fn in enumerate(pages):
        p = Page(c)
        fn(p)
        if k:
            p.rule(MARGIN, PAGE_H - 10 * mm, MARGIN + CW)
            p.text(MARGIN, PAGE_H - 6 * mm, f"{title} · Build manual", REG, 7, MUTED)
            p.text(MARGIN + CW, PAGE_H - 6 * mm, f"{k + 1} / {total}", REG, 7, MUTED, align="right")
        c.showPage()
    c.save()
    return buf.getvalue()
