"""The part pane: what a click on a part in the 3D view offers to change, and what a change does.

`inspect` lists a clicked part's sizes that can change (each turned into the control of the style
that drives it), its wood, the settings that move it and a few suggestions. `preview` says what one
change does before it is applied: which parts change (and whether that is the whole group, such as
all four legs), the overall size, the price and the checks, with the other ways to apply it (only
this compartment or all of them, only the legs or the whole table).

A setting offered as a few values (the shop's rim strips, a height by age group) can also take a value of its own
within what can be built (`free` on the edit): a rim between the shop's strips is sawn down from the next higher
one, a table at a height of its own is checked against its age group.

Both work by building the design again with one input moved (a build takes a few milliseconds), so
they need no knowledge of the generators: a control drives a part's length when moving the control
changes that length. Which controls may stand in for a size, the order to prefer them and the names
and texts for groups are catalog data (catalog/part_edits.yaml).
"""
from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import cached_property
from typing import Any

from pydantic import ValidationError

from .assembly import Part
from .catalog import Catalog
from .design import DesignResult, build, thickness_offers
from .preferences import offered
from .spec import (
    DesignSpec,
    free_height,
    label,
    label_joint,
    option_and_template,
    pack_columns,
    per_column,
    round_limits,
    with_defaults,
)

MEASURES = ("length", "width", "thickness")
EPS = 0.5  # mm: smaller differences are rounding
DISCRETE = {"size_mark", "leg_section_mm", "shelves", "drawers"}
# drawer sizes at a table or desk, unset until changed: the value they came out as (st01_frame layout)
DRAWER_SIZES = {"drawer_width_mm": "front_width_mm", "drawer_height_mm": "front_height_mm"}
# ranges the generator works out for this piece (its layout analysis), narrower than the style's limits
PIECE_RANGES = {*DRAWER_SIZES, "rim_height_mm"}
MAX_CHANGES = 6  # change lines in one summary; the rest are counted
_NUMBER = re.compile(r"-?\d+(?:\.\d+)?")

SHAPE_NAMES = {"rectangle": "Rectangle", "rounded": "Rounded corners", "round": "Round", "oval": "Oval"}


class PartError(ValueError):
    """The part or the change cannot be looked at: an unknown part, or a design that cannot be built."""


@dataclass
class Variant:
    """The design with one patch applied."""

    patch: dict[str, Any]
    result: DesignResult
    parts: dict[str, Part]

    @property
    def built(self) -> bool:
        return self.result.assembly is not None

    @property
    def price(self) -> float | None:
        r = self.result
        return r.purchase.totals["total"] if r.ok and r.purchase else None


def _size(p: Part, m: str) -> float:
    return {"length": p.length_mm, "width": p.width_mm, "thickness": p.thickness_mm}[m]


def _mm(v: float) -> int:
    return round(v)


class Session:
    """One design and one clicked part, with every variant built so far."""

    def __init__(self, spec: DesignSpec | dict[str, Any], part: str, cat: Catalog):
        self.cat = cat
        self.cfg: dict[str, Any] = cat.part_edits
        try:
            raw = spec if isinstance(spec, DesignSpec) else DesignSpec(**spec)
            self.spec = with_defaults(raw, cat)
            self.option, self.t = option_and_template(self.spec, cat)
        except ValueError as e:
            raise PartError(str(e)) from e
        self._cache: dict[str, Variant] = {}
        self.base = self.variant({})
        if not self.base.built:
            raise PartError("This design can't be built, so its parts can't be changed one by one: "
                            + "; ".join(self.base.result.errors))
        if part not in self.base.parts:
            raise PartError(f"There is no part {part} in this design")
        self.part = self.base.parts[part]
        self.role = self.part.role
        # an own part (designed for this piece) changes on its own; generated parts change with their role
        self.own = next((c for c in self.spec.custom if f"x-{c.id}" == part), None) if self.part.custom else None
        self.siblings = [part] if self.part.custom else [p.id for p in self.base.parts.values() if p.role == self.role]
        product = cat.products.get(self.option.product)
        self.noun = product.noun if product else "piece"

    # ---- building variants -------------------------------------------------------------------------

    def variant(self, patch: dict[str, Any]) -> Variant:
        key = json.dumps(patch, sort_keys=True)
        if key not in self._cache:
            try:
                spec = DesignSpec.model_validate({**self.spec.model_dump(), **patch})
            except ValidationError as e:
                raise PartError(f"Not a valid change: {e.errors()[0]['msg']}") from e
            r = build(spec, self.cat, tiers=False)
            parts = {p.id: p for p in r.assembly.parts} if r.assembly else {}
            self._cache[key] = Variant(patch, r, parts)
        return self._cache[key]

    @cached_property
    def layout(self) -> dict[str, Any]:
        """What the drawer controls may offer for this piece (the generator's analysis)."""
        a = self.base.result.assembly
        return a.analysis.get("layout", {}) if a else {}

    def current(self, control: str) -> Any:
        if control == "leg_section_mm" and self.spec.leg_section_mm is None:
            legs = self.base.result.assembly.materials.get("legs") if self.base.result.assembly else None
            return legs.width_mm if legs else None
        if control in DRAWER_SIZES and getattr(self.spec, control) is None:
            return self.layout.get(DRAWER_SIZES[control])  # as wide as fits; as high as the aprons
        if control == "height_mm" and self.spec.height_mm is None and self.spec.size_mark is not None:
            seat, table = self.cat.heights(self.spec.size_mark, self.t)  # the age group's height
            return seat if self.t.height_from == "seat" else table
        return getattr(self.spec, control)

    def limits(self, control: str) -> tuple[int, int] | None:
        if control in PIECE_RANGES:  # what fits this piece, not the style's widest
            r = self.layout.get(control)
            return (int(r[0]), int(r[1])) if r and r[1] else None
        lim = self.t.limits.get(control)
        return (int(lim[0]), int(lim[1])) if lim else None

    def values(self, control: str) -> list[Any]:
        """Values to try: every choice of a discrete control, one probe for a range."""
        if control == "size_mark":
            return list(self.t.size_marks)
        if control == "leg_section_mm":
            return list(self.base.result.leg_sections)
        lim = self.limits(control)
        if lim is None:
            return []
        lo, hi = lim
        if control in DISCRETE:
            return list(range(lo, hi + 1))
        v = self.current(control)
        probe = max(5, min(int(self.cfg.get("probe_mm", 50)), (hi - lo) // 4))
        return [v + probe if v + probe <= hi else v - probe]

    def patch(self, control: str, value: Any) -> dict[str, Any]:
        patch: dict[str, Any] = {control: value}
        if control == "drawers":
            patch["drawer_travel_mm"] = None
        if control == "size_mark" and self.spec.height_mm is not None and free_height(self.t):
            patch["height_mm"] = None  # an age group brings its own height back
        return patch

    def free_measure(self, control: str, m: str) -> dict[str, Any] | None:
        """A part size set through a control that takes any value (a leg's length through the table's height):
        the range the part can take, its size now, the size when it is one of its own (`value`, else None), and
        how to get there (kept on the edit as `_free`)."""
        lim = self.t.limits.get(control)
        now = self.current(control)
        if not lim or now is None:
            return None
        lo, hi = int(lim[0]), int(lim[1])
        probe = now + 50 if now + 50 <= hi else now - 50
        v = self.variant({control: probe})
        p = v.parts.get(self.part.id)
        if p is None or probe == now:
            return None
        size = _size(self.part, m)
        slope = (_size(p, m) - size) / (probe - now)
        if abs(slope) < 1e-6:
            return None
        ends = sorted((size + (lo - now) * slope, size + (hi - now) * slope))
        return {
            "min": math.ceil(ends[0] - EPS), "max": math.floor(ends[1] + EPS), "step": 1, "unit": "mm",
            "value": _mm(size) if getattr(self.spec, control) is not None else None, "now": _mm(size),
            "_free": {"control": control, "measure": m, "slope": slope, "limits": (lo, hi)},
        }

    def effect(self, v: Variant) -> dict[str, Any]:
        """How the clicked part differs in a variant: new sizes, and whether it moved or went."""
        if not v.built:
            return {"error": True}
        p = v.parts.get(self.part.id)
        if p is None:
            return {"gone": True}
        out: dict[str, Any] = {m: _size(p, m) for m in MEASURES if abs(_size(p, m) - _size(self.part, m)) > EPS}
        if any(abs(a - b) > EPS for a, b in zip(p.center, self.part.center, strict=True)):
            out["moved"] = True
        return out

    # ---- names ----------------------------------------------------------------------------------------

    def names(self, role: str) -> tuple[str, str]:
        n = self.cfg.get("roles", {}).get(role, {})
        return n.get("one", role), n.get("many", role)

    def count_label(self, role: str, n: int, total: int) -> str:
        one, many = self.names(role)
        if n == 1:
            return one
        return f"{'all ' if n == total else ''}{n} {many}"

    def why(self, edit: str | None) -> str:
        r = self.cfg.get("roles", {}).get(self.role, {})
        return r.get(f"why_{edit}") or r.get("why") or self.cfg.get("group_why", "")

    def measure_label(self, m: str, p: Part | None = None) -> str:
        """A size as a home builder names it: height for anything upright, else the piece's own words."""
        p = p or self.part
        if m == "thickness":
            return "Thickness"
        axis = _axes(p)[m]
        if axis == 2:
            return "Height"
        if p.length_mm >= 3 * p.width_mm:
            return "Length" if m == "length" else "Width"
        return label(self.t, "length_mm") if axis == 0 else label(self.t, "width_mm")

    def age(self, mark: int) -> str:
        over = self.t.height_overrides.get(mark)
        if over and over.label:
            return over.label
        return "age " + self.cat.size_marks[mark].age_indication.replace(" years", "")

    # ---- edits ----------------------------------------------------------------------------------------

    @cached_property
    def edits(self) -> list[dict[str, Any]]:
        edits = self._measure_edits()
        used = {e["control"] for e in edits}
        edits += self._setting_edits(used)
        edits += self._shape_edits()
        edits += self._front_edit()
        edits += self._drawer_edits()
        edits += self._tray_edits()
        edits += self._hardware_edits()
        edits.append(self._species_edit())
        edits += self._thickness_edit()
        edits += self._own_edit()
        return edits

    def shape_patch(self, shape: str) -> dict[str, Any]:
        """The top in another plan shape; a round one keeps its length as the diameter where the style allows."""
        patch: dict[str, Any] = {"top_shape": shape}
        if shape == "round":
            lim = round_limits(self.t)
            d = self.spec.length_mm or 0
            if lim:
                d = min(max(d, lim[0]), lim[1])
            patch.update({"length_mm": d, "width_mm": d})
        return patch

    def _shape_edits(self) -> list[dict[str, Any]]:
        """The top's plan shape, and the corner radius of a rounded one."""
        if not self.t.shapes or self.part.id != "top":
            return []
        now = self.spec.top_shape or "rectangle"
        out = [{
            "id": "top_shape", "label": label(self.t, "top_shape"), "kind": "choice", "control": "top_shape",
            "measure": None, "value": now, "value_label": SHAPE_NAMES.get(now, now),
            "choices": [self._choice(sh, SHAPE_NAMES.get(sh, sh), self.shape_patch(sh)) for sh in self.t.shapes],
            "note": "The shop cuts a rectangle; the build guide shows how to saw the shape.", "group": False,
        }]
        if now == "rounded":
            lo, hi = self.limits("corner_radius_mm") or (10, 400)
            hi = min(hi, int(min(self.spec.length_mm or hi, self.spec.width_mm or hi) // 2))
            out.append({
                "id": "corner_radius_mm", "label": label(self.t, "corner_radius_mm"), "kind": "number",
                "control": "corner_radius_mm", "measure": None, "value": self.spec.corner_radius_mm, "unit": "mm",
                "min": lo, "max": hi, "step": 10, "note": "", "group": False,
            })
        return out

    def own_patch(self, **changes: Any) -> dict[str, Any]:
        """The spec's own parts with this one changed, or left out (remove=True, with openings cut into it)."""
        assert self.own is not None
        remove = changes.pop("remove", False)
        custom = [c.model_dump() for c in self.spec.custom if c.id != self.own.id or not remove]
        for c in custom:
            if c["id"] == self.own.id:
                c.update(changes)
        patch: dict[str, Any] = {"custom": custom}
        if remove:
            patch["cutouts"] = [c.model_dump() for c in self.spec.cutouts if c.part != self.part.id]
        return patch

    def _own_edit(self) -> list[dict[str, Any]]:
        """An own part can be taken out again (with whatever only it held)."""
        if self.own is None:
            return []
        return [{
            "id": "own", "label": "Designed for this " + self.noun, "kind": "choice", "control": "custom",
            "measure": None, "value": "keep", "value_label": "Keep",
            "choices": [self._choice("keep", "Keep", {}), self._choice("remove", "Take it out", self.own_patch(remove=True))],
            "note": "Ask the design team to change its shape or how it is fixed.", "group": False,
        }]

    def _choice(self, value: Any, label_: str, patch: dict[str, Any], note: str = "") -> dict[str, Any]:
        v = self.variant(patch)
        base = self.base.price
        return {
            "value": value, "label": label_, "note": note, "patch": patch, "ok": v.built,
            "reason": "" if v.built else "; ".join(v.result.errors),
            "delta": None if v.price is None or base is None else round(v.price - base, 2),
            "verdict": verdict(v),
        }

    def _measure_edits(self) -> list[dict[str, Any]]:
        drivers = [c for c in self.cfg.get("drivers", []) if c in self.t.controls]
        tried = {c: [(val, self.variant(self.patch(c, val))) for val in self.values(c)] for c in drivers}
        edits: list[dict[str, Any]] = []
        done: set[str] = set()
        for m in MEASURES:
            if m in done:
                continue
            for c in drivers:
                moves = [(val, v) for val, v in tried[c] if m in self.effect(v)]
                if not moves:
                    continue
                if c in DISCRETE:
                    edits.append(self._discrete_measure(c, m, tried[c], done))
                elif self._linear(c, m, *moves[0]):
                    edits.append(self._range_measure(c, m, *moves[0]))
                    done.add(m)
                else:
                    continue
                break
        return edits

    def _discrete_measure(self, c: str, m: str, tried: list[tuple[Any, Variant]], done: set[str]) -> dict[str, Any]:
        """A size set by choosing a control value: the age for a leg's length, the section for its width."""
        driven = [x for x in MEASURES if any(x in self.effect(v) for _, v in tried)]
        section = len(driven) > 1
        done.update(driven if section else [m])
        now = self.current(c)
        choices = []
        for val, v in tried:
            p = v.parts.get(self.part.id)
            if p is None:
                size = ""
            elif section:
                size = " × ".join(str(_mm(_size(p, x))) for x in driven) + " mm"
            else:
                size = f"{_mm(_size(p, m))} mm"
            note = self.age(val) if c == "size_mark" else ""
            choices.append(self._choice(val, size or str(val), self.patch(c, val), note))
        if section:
            value_label = " × ".join(str(_mm(_size(self.part, x))) for x in driven) + " mm"
        else:
            value_label = f"{_mm(_size(self.part, m))} mm"
        note = ""
        free = None
        if c == "size_mark":
            what = "seat" if self.t.height_from == "seat" else "table"
            note = f"Follows the {what} height for the age."
            if free_height(self.t) and not section:
                free = self.free_measure("height_mm", m)
                if free and free["value"] is not None:
                    note = f"A {what} height of its own; checked against the age group."
        edit = {
            "id": "section" if section else m, "label": "Section" if section else self.measure_label(m),
            "kind": "choice", "control": c, "measure": None if section else m, "value": now,
            "value_label": value_label, "choices": choices, "note": note, "group": len(self.siblings) > 1,
        }
        if free:
            edit["_free"] = free.pop("_free")
            edit["free"] = free
        return edit

    def _linear(self, c: str, m: str, probe: Any, v: Variant) -> bool:
        """Whether the part follows the control in a straight line: the same slope at a second probe."""
        now = self.current(c)
        lo, hi = self.limits(c) or (now, now)
        other = now - (probe - now)
        if not lo <= other <= hi:
            other = now + 2 * (probe - now)
        if not lo <= other <= hi or other == now:
            return True
        p1, p2 = v.parts.get(self.part.id), self.variant({c: other}).parts.get(self.part.id)
        if p1 is None or p2 is None:
            return False
        k1 = (_size(p1, m) - _size(self.part, m)) / (probe - now)
        k2 = (_size(p2, m) - _size(self.part, m)) / (other - now)
        return abs(k1 - k2) <= 0.05 * max(abs(k1), abs(k2)) + 1e-3

    def _range_measure(self, c: str, m: str, probe: Any, v: Variant) -> dict[str, Any]:
        """A size set by a length control, scaled: a longer apron is a longer table."""
        now = self.current(c)
        size = _size(self.part, m)
        slope = (_size(v.parts[self.part.id], m) - size) / (probe - now)
        lo, hi = self.limits(c) or (now, now)
        ends = sorted((size + (lo - now) * slope, size + (hi - now) * slope))
        own = abs(slope - 1) < 1e-6 and abs(size - now) <= EPS
        return {
            "id": m, "label": label(self.t, c) if c in DRAWER_SIZES else self.measure_label(m), "kind": "number",
            "control": c, "measure": m,
            "value": _mm(size), "unit": "mm", "min": _mm(ends[0]), "max": _mm(ends[1]), "step": 1,
            "slope": slope,
            "note": "" if own else f"Changes the {self.noun}'s {label(self.t, c).lower()}.",
            "group": len(self.siblings) > 1,
        }

    def _setting_edits(self, used: set[str]) -> list[dict[str, Any]]:
        out = []
        for c in self.cfg.get("settings", []):
            if c not in self.t.controls or c in used or self.limits(c) is None:
                continue
            if c == "drawers" and self.drawer and self.drawer_side != "front":
                continue  # a drawer on another side offers the count of its own side (_drawer_edits)
            tried = [(val, self.variant(self.patch(c, val))) for val in self.values(c)]
            if not any(self.effect(v) and not self.effect(v).get("error") for _, v in tried):
                continue
            lo, hi = self.limits(c)  # type: ignore[misc]
            if c in DISCRETE:
                out.append({
                    "id": c, "label": label(self.t, c), "kind": "choice", "control": c, "measure": None,
                    "value": self.current(c), "value_label": str(self.current(c)),
                    "choices": [self._choice(val, "None" if val == 0 and c == "drawers" else str(val), self.patch(c, val))
                                for val, _ in tried],
                    "note": "", "group": False,
                })
            else:
                out.append({
                    "id": c, "label": label(self.t, c), "kind": "number", "control": c, "measure": None,
                    "value": self.current(c), "unit": "mm", "min": lo, "max": hi, "step": 5, "note": "",
                    "group": len(self.siblings) > 1,
                })
        return out

    @cached_property
    def compartment(self) -> int | None:
        """The compartment whose front this part belongs to: the one that loses it when left open."""
        if "fronts" not in self.t.controls:
            return None
        for i, f in enumerate(self.fronts_all):
            if f == "open":
                continue
            v = self.variant(self.front_patch([i], "open"))
            if v.built and self.part.id not in v.parts:
                return i
        return None

    @cached_property
    def rows_cols(self) -> tuple[int, int]:
        return max(0, (self.spec.shelves or 2) - 1), self.spec.columns or 1

    @cached_property
    def fronts_all(self) -> list[str]:
        """A front for every compartment: column after column from the left, each top to bottom."""
        rows, cols = self.rows_cols
        return [f for c in per_column(self.spec.fronts, rows, cols, "open") for f in c]

    def front_patch(self, indices: list[int], kind: str) -> dict[str, Any]:
        rows, cols = self.rows_cols
        flat = [kind if i in indices else f for i, f in enumerate(self.fronts_all)]
        return {"fronts": pack_columns([flat[j * rows:(j + 1) * rows] for j in range(cols)]) if rows else [],
                "drawer_travel_mm": None}

    def compartment_name(self, i: int) -> str:
        rows, cols = self.rows_cols
        if cols == 1 or not rows:
            return f"compartment {i + 1}"
        return f"compartment {i % rows + 1} in column {i // rows + 1}"

    def _front_edit(self) -> list[dict[str, Any]]:
        i = self.compartment
        if i is None:
            return []
        kinds = self.t.params.get("fronts", {}).get("kinds", {})
        return [{
            "id": "front", "label": self.compartment_name(i).capitalize(), "kind": "choice", "control": "fronts",
            "measure": None, "value": self.fronts_all[i], "index": i,
            "choices": [self._choice(k, v.get("label", k), self.front_patch([i], k)) | _pros_cons(v)
                        for k, v in kinds.items()],
            "note": "", "group": False,
        }]

    @cached_property
    def drawer(self) -> bool:
        """Whether the clicked part is part of a drawer (it slides out with one)."""
        a = self.base.result.assembly
        return bool(a) and any(m.kind == "slide" and not m.params.get("lift_off") and self.part.id in m.parts
                                for m in a.movers)

    @cached_property
    def drawer_side(self) -> str:
        """The side of the frame the clicked drawer opens from, by the way it slides."""
        a = self.base.result.assembly
        m = next((m for m in a.movers if m.kind == "slide" and self.part.id in m.parts), None) if a else None
        if m is None:
            return "front"
        x, y = m.axis[0], m.axis[1]
        if abs(x) > abs(y):
            return "right" if x > 0 else "left"
        return "back" if y > 0 else "front"

    def bank_patch(self, side: str, **change: Any) -> dict[str, Any]:
        """The drawers on another side than the front with one of their settings changed."""
        banks = [b.model_dump() | (change if b.side == side else {}) for b in self.spec.drawer_banks]
        return {"drawer_banks": banks}

    def _drawer_edits(self) -> list[dict[str, Any]]:
        """Where a table's drawers sit and the dividers in every drawer, with their pros and cons. A drawer at the
        back or at an end changes the drawers on its own side."""
        if not self.drawer:
            return []
        out = []
        dopt = self.cat.drawer_options
        side = self.drawer_side
        bank = next((b for b in self.spec.drawer_banks if b.side == side), None)
        n = bank.count if bank else (self.spec.drawers or 0) if side == "front" else 0
        if "drawer_align" in self.t.controls and n:
            now = (bank.align if bank else self.spec.drawer_align) or "center"
            # on an end, left and right mean towards the front and towards the back
            ends = {"left": "Towards the front", "right": "Towards the back"} if side in ("left", "right") else {}

            def patch(k: str) -> dict[str, Any]:
                return self.bank_patch(side, align=k) if bank else {"drawer_align": k}

            where = dopt.get("sides", {}).get(side, {}).get("label", side).lower()
            out.append({
                "id": "drawer_align",
                "label": label(self.t, "drawer_align") + ("" if side == "front" else f", {where}"),
                "kind": "choice", "control": "drawer_banks" if bank else "drawer_align", "measure": None,
                "value": now, "value_label": ends.get(now) or dopt["aligns"][now]["label"],
                "choices": [
                    self._choice(k, ends.get(k) or v["label"], patch(k)) | ({} if ends else _pros_cons(v))
                    for k, v in dopt.get("aligns", {}).items() if n >= v.get("min_drawers", 1)
                ],
                "note": "", "group": n > 1,
            })
        if bank:
            hi = self.t.limits.get("drawers", (0, 3))[1]
            where = dopt.get("sides", {}).get(side, {}).get("label", side)
            others = [b.model_dump() for b in self.spec.drawer_banks if b.side != side]
            out.append({
                "id": "drawer_count", "label": f"Drawers, {where.lower()}", "kind": "choice",
                "control": "drawer_banks", "measure": None, "value": bank.count, "value_label": str(bank.count),
                "choices": [self._choice(k, "None" if k == 0 else str(k),
                                         {"drawer_banks": others} if k == 0 else self.bank_patch(side, count=k))
                            for k in range(int(hi) + 1)],
                "note": "", "group": False,
            })
        if "drawer_insert" in self.t.controls:
            now = self.spec.drawer_insert or "none"
            out.append({
                "id": "drawer_insert", "label": label(self.t, "drawer_insert"), "kind": "choice",
                "control": "drawer_insert", "measure": None, "value": now,
                "value_label": dopt["inserts"][now]["label"],
                "choices": [self._choice(k, v["label"], {"drawer_insert": k}) | _pros_cons(v)
                            for k, v in dopt.get("inserts", {}).items()],
                "note": "Loose plywood dividers in every drawer; they lift out for cleaning.", "group": False,
            })
        return out

    def _tray_edits(self) -> list[dict[str, Any]]:
        """The play tray on a table top (generators/tray.py), offered on the top and on every part of the tray:
        plain, a rim or a rim with a lid, with their pros and cons; the compartments at the ends; the rim height."""
        if "tray" not in self.t.controls or self.role not in ("top", "rim", "lid", "lid_blocks"):
            return []
        tp = self.t.params.get("tray", {})
        kinds = tp.get("kinds", {})
        now = self.spec.tray or "none"
        out = [{
            "id": "tray", "label": label(self.t, "tray"), "kind": "choice", "control": "tray", "measure": None,
            "value": now, "value_label": kinds.get(now, {}).get("label", now),
            "choices": [self._choice(k, v.get("label", k), {"tray": k}) | _pros_cons(v) for k, v in kinds.items()],
            "note": "", "group": False,
        }]
        if now == "none":
            return out
        lo, hi = self.t.limits.get("tray_compartments", (0, 6))
        n = self.spec.tray_compartments or 0
        out.append({
            "id": "tray_compartments", "label": label(self.t, "tray_compartments"), "kind": "choice",
            "control": "tray_compartments", "measure": None, "value": n, "value_label": "None" if n == 0 else str(n),
            "choices": [self._choice(v, "None" if v == 0 else str(v), {"tray_compartments": v})
                        for v in range(int(lo), int(hi) + 1)],
            "note": "At the ends of the tray, the left end first.", "group": False,
        })
        heights = list(tp.get("rim_heights_mm", []))
        if heights:
            rh = self.spec.rim_height_mm or heights[0]
            tray = self.base.result.assembly.analysis.get("tray", {}) if self.base.result.assembly else {}
            stocked = tray.get("rim_stocked_mm") or []
            rim = self.base.result.assembly.materials.get("rim") if self.base.result.assembly else None
            wood = f"{rim.species_name.lower()} " if rim else ""
            note = (f"The shop's {wood}strips are {' and '.join(str(h) for h in stocked)} mm high; any other height "
                    "is sawn down from the next higher one." if stocked else "")
            edit: dict[str, Any] = {
                "id": "rim_height_mm", "label": label(self.t, "rim_height_mm"), "kind": "choice",
                "control": "rim_height_mm", "measure": None, "value": rh, "value_label": f"{rh} mm",
                "choices": [self._choice(h, f"{h} mm", {"rim_height_mm": h}) for h in heights],
                "note": note, "group": False,
            }
            lim = self.limits("rim_height_mm")
            if lim and lim[1] > lim[0]:
                edit["free"] = {"min": lim[0], "max": lim[1], "step": 1, "unit": "mm",
                                "value": None if rh in heights else rh, "now": rh}
                edit["_free"] = {"control": "rim_height_mm", "measure": None, "slope": None, "limits": lim}
            out.append(edit)
        return out

    # ---- fittings ------------------------------------------------------------------------------------

    def hw_names(self, kind: str) -> tuple[str, str]:
        n = self.cfg.get("hardware", {}).get(kind, {})
        return n.get("one", kind.replace("_", " ")), n.get("many", kind.replace("_", " "))

    def per_front(self, kind: str) -> bool:
        return bool(self.cfg.get("hardware", {}).get(kind, {}).get("per_front"))

    def hw_count(self, v: Variant, kind: str) -> int:
        """How many fittings of this kind the piece has, or for handles the fronts that carry one."""
        a = v.result.assembly
        if a is None:
            return 0
        joints = [j for j in a.joints if j.kind == kind]
        return len({pid for j in joints for pid in j.parts}) if self.per_front(kind) else len(joints)

    def hw_count_label(self, kind: str, n: int) -> str:
        one, many = self.hw_names(kind)
        if n == 1:
            return f"the {one}"
        return f"the {many} on all {n} fronts" if self.per_front(kind) else f"all {n} {many}"

    def hw_scope(self, kind: str, n: int) -> str:
        """The short badge beside the setting: all 4 fronts, all 4 hinges."""
        return f"all {n} fronts" if self.per_front(kind) else f"all {n} {self.hw_names(kind)[1]}"

    def hardware_patch(self, kind: str, connection: str) -> dict[str, Any]:
        return {"hardware": {**self.spec.hardware, kind: connection}}

    def _hardware_edits(self) -> list[dict[str, Any]]:
        """A choice of fitting for each joint on this part that offers one: handles, hinges, shelf pins,
        runners, corner joints. The pick holds for every such fitting on the piece."""
        a = self.base.result.assembly
        out: list[dict[str, Any]] = []
        if a is None:
            return out
        for kind in dict.fromkeys(j.kind for j in a.joints if self.part.id in j.parts):
            if kind not in self.t.joints or len(offered(self.t, kind)) < 2:
                continue
            now = next(j.connection for j in a.joints if j.kind == kind)
            n = self.hw_count(self.base, kind)
            choices = []
            for js in offered(self.t, kind):
                c = self.cat.connections[js.connection]
                ch = self._choice(c.id, c.short or c.connection, self.hardware_patch(kind, c.id))
                ch["blurb"] = c.blurb
                ch["pros"], ch["cons"] = c.pros, c.cons
                if c.params.get("shape"):
                    ch["shape"], ch["finish"] = c.params["shape"], c.params.get("finish", "wood")
                choices.append(ch)
            cfg = self.cfg.get("hardware", {}).get(kind, {})
            out.append({
                "id": f"hardware:{kind}", "label": cfg.get("label", label_joint(self.cat, kind)), "kind": "choice",
                "control": "hardware", "measure": None, "value": now, "joint": kind,
                "value_label": self.cat.connections[now].short or self.cat.connections[now].connection,
                "choices": choices, "note": self.cat.connections[now].blurb, "group": n > 1,
                "scope": self.hw_scope(kind, n) if n > 1 else "",
            })
        return out

    def species_patch(self, roles: list[str], species: str) -> dict[str, Any]:
        return {"species": {**self.spec.species, **dict.fromkeys(roles, species)}}

    def _species_edit(self) -> dict[str, Any]:
        if self.own is not None:
            return self._own_species_edit()
        choices = [
            self._choice(s.id, s.name, self.species_patch([self.role], s.id), "hardwood" if s.hardwood else "softwood")
            for s in self.cat.materials.species
        ]
        reset = None
        if self.role in self.spec.species:
            patch = {"species": {k: v for k, v in self.spec.species.items() if k != self.role}}
            p = self.variant(patch).parts.get(self.part.id)
            reset = {"label": f"Back to the cost level ({p.material.species_name.lower()})" if p else "Back to the cost level",
                     "patch": patch}
        return {
            "id": "species", "label": "Wood", "kind": "choice", "control": "species", "measure": None,
            "value": self.part.material.species, "value_label": self.part.material.species_name,
            "choices": choices, "reset": reset, "note": "", "group": len(self.siblings) > 1,
        }

    def _own_species_edit(self) -> dict[str, Any]:
        """An own part's wood: set on the part itself, so it changes alone."""
        assert self.own is not None
        choices = [self._choice(s.id, s.name, self.own_patch(species=s.id), "hardwood" if s.hardwood else "softwood")
                   for s in self.cat.materials.species]
        reset = None
        if self.own.species:
            patch = self.own_patch(species=None)
            p = self.variant(patch).parts.get(self.part.id)
            reset = {"label": f"Like the rest ({p.material.species_name.lower()})" if p else "Like the rest",
                     "patch": patch}
        return {
            "id": "species", "label": "Wood", "kind": "choice", "control": "species", "measure": None,
            "value": self.part.material.species, "value_label": self.part.material.species_name,
            "choices": choices, "reset": reset, "note": "", "group": False,
        }

    # ---- board thickness ------------------------------------------------------------------------------

    @cached_property
    def offers(self) -> dict[str, dict[str, Any]]:
        """Board thicknesses a person may choose, per role (design.thickness_offers)."""
        return thickness_offers(self.base.result, self.cat)

    def thickness_patch(self, roles: list[str], mm: int) -> dict[str, Any]:
        return {"thickness": {**self.spec.thickness, **dict.fromkeys(roles, mm)}}

    def _thickness_edit(self) -> list[dict[str, Any]]:
        """The thickness of a board: one the shop sells this wood in, in a board that covers the part."""
        off = self.offers.get(self.role)
        if self.own is not None or off is None or not [t for t in off["offered"] if t != off["now"]]:
            return []
        now = int(self.part.thickness_mm)
        wood = self.part.material.species_name.lower()
        choices = [self._choice(mm, f"{mm} mm", self.thickness_patch([self.role], mm)) for mm in off["offered"]]
        for ch in choices:  # a board a fitting rules out (hidden rods need 26 mm or more) comes out otherwise
            v = self.variant(ch["patch"])
            q = v.parts.get(self.part.id)
            if ch["ok"] and q is not None and round(q.thickness_mm) != ch["value"]:
                why = next((c.summary for c in v.result.checks if c.rule == "FR-13" and c.status != "pass"), "")
                m = re.search(r"but (.+?), so it is", why)
                why = m.group(1) if m else f"it comes out {q.thickness_mm:g} mm"
                ch["ok"], ch["reason"] = False, why[:1].upper() + why[1:]
        reset = None
        if self.role in self.spec.thickness:
            patch = {"thickness": {k: v for k, v in self.spec.thickness.items() if k != self.role}}
            q = self.variant(patch).parts.get(self.part.id)
            reset = {"label": f"As the style has it ({q.thickness_mm:g} mm)" if q else "As the style has it",
                     "patch": patch}
        sizes = [str(t) for t in off["offered"]]
        sold = ", ".join(sizes[:-1]) + " or " + sizes[-1] if len(sizes) > 1 else sizes[0]
        return [{
            "id": "thickness", "label": "Thickness", "kind": "choice", "control": "thickness", "measure": None,
            "value": now, "value_label": f"{now} mm", "choices": choices, "reset": reset,
            "note": f"The shop sells {wood} {sold} mm thick in this size; screws, drill depths and checks follow.",
            "group": len(self.siblings) > 1,
        }]

    def edit(self, edit_id: str) -> dict[str, Any]:
        for e in self.edits:
            if e["id"] == edit_id:
                return e
        raise PartError(f"The {self.names(self.role)[0]} has no setting {edit_id}")

    # ---- a change, from an edit -----------------------------------------------------------------------

    def patch_for(self, edit_id: str, value: Any, free: bool = False) -> dict[str, Any]:
        """The change an edit's value makes. `free`: a value of its own for a setting offered as a few values
        (a rim height between the shop's strips), never one of its choices."""
        e = self.edit(edit_id)
        if e["kind"] == "choice":
            if not free:
                if value == "" and e.get("reset"):  # back to the cost level / the style's thickness
                    return e["reset"]["patch"]
                for ch in e["choices"]:
                    if ch["value"] == value or str(ch["value"]) == str(value):
                        return ch["patch"]
            if free and e.get("free"):
                return self._free_patch(e, value)
            if free:
                raise PartError(f"{e['label']} takes only its choices")
            raise PartError(f"{value} is not a choice for {e['label'].lower()}")
        try:
            target = float(value)
        except (TypeError, ValueError) as err:
            raise PartError(f"{e['label']} needs a number") from err
        c = e["control"]
        lo, hi = self.limits(c) or (self.current(c), self.current(c))
        if not e["measure"]:  # a setting may be narrower than the style's limits (a corner radius)
            lo, hi = e.get("min", lo), e.get("max", hi)
        step = int(self.cfg.get("step_mm", 10)) if e["measure"] else int(e.get("step", 5))

        def snap(x: float) -> int:
            return int(min(hi, max(lo, round(x / step) * step)))

        if not e["measure"]:
            return {c: snap(target)}
        return {c: self._solve(c, e["measure"], e["slope"], target, snap)}

    def _free_patch(self, e: dict[str, Any], value: Any) -> dict[str, Any]:
        """A value of its own for a setting offered as a few values, kept within what can be built."""
        try:
            target = float(value)
        except (TypeError, ValueError) as err:
            raise PartError(f"{e['label']} needs a number") from err
        f, x = e["free"], e["_free"]
        target = min(f["max"], max(f["min"], target))
        c, (lo, hi) = x["control"], x["limits"]

        def snap(v: float) -> int:
            return int(min(hi, max(lo, round(v))))

        if x["measure"]:  # a part size: the control value that gives it
            return {c: self._solve(c, x["measure"], x["slope"], target, snap)}
        return {c: snap(target)}

    def _solve(self, c: str, m: str, slope: float, target: float, snap: Any) -> int:
        """The control value that gives the part `target` mm, refined once with the slope measured there."""
        now = self.current(c)
        size = _size(self.part, m)
        val = snap(now + (target - size) / slope)
        p = self.variant({c: val}).parts.get(self.part.id)
        if p is not None and val != now and abs(_size(p, m) - target) > EPS:
            k = (_size(p, m) - size) / (val - now)
            if abs(k) > 1e-6:
                val = snap(now + (target - size) / k)
        return val

    # ---- what a change does ---------------------------------------------------------------------------

    def detail(self, key: tuple[Any, ...], p: Part) -> str:
        """One change line's text: what happened to a group of parts."""
        if key[1] in ("added", "removed"):
            return key[1]
        if key[1] == "moved":
            return f"moved {key[2]} mm"
        _, sizes, wood = key
        bits = []
        if len(sizes) == 1:
            m, a, b = sizes[0]
            bits.append(f"{self.measure_label(m, p).lower()} {a} → {b} mm")
        elif sizes:
            bits.append(" × ".join(str(a) for _, a, _ in sizes) + " → " + " × ".join(str(b) for _, _, b in sizes) + " mm")
        if wood:
            bits.append(f"{wood[0].lower()} → {wood[1].lower()}")
        return ", ".join(bits)

    def summary(self, v: Variant, edit: str | None = None) -> dict[str, Any]:
        base = self.base
        groups: dict[tuple[Any, ...], list[str]] = {}
        for pid, p in base.parts.items():
            q = v.parts.get(pid)
            if q is None:
                groups.setdefault((p.role, "removed"), []).append(pid)
                continue
            sizes = tuple((m, _mm(_size(p, m)), _mm(_size(q, m))) for m in MEASURES
                          if abs(_size(p, m) - _size(q, m)) > EPS)
            wood = (p.material.species_name, q.material.species_name) if p.material.species != q.material.species else None
            if sizes or wood:
                groups.setdefault((p.role, sizes, wood), []).append(pid)
            elif p.role == self.role:
                # the clicked part's own group also counts when it only moves (legs set further in)
                shift = max(abs(a - b) for a, b in zip(p.center, q.center, strict=True))
                if shift > EPS:
                    groups.setdefault((p.role, "moved", _mm(shift)), []).append(pid)
        for pid, q in v.parts.items():
            if pid not in base.parts:
                groups.setdefault((q.role, "added"), []).append(pid)

        totals = {role: sum(1 for p in base.parts.values() if p.role == role) for role in {k[0] for k in groups}}
        changes = []
        a, b = base.result.assembly, v.result.assembly
        hw_kind = edit.split(":", 1)[1] if edit and edit.startswith("hardware:") else None
        if a and b:
            for kind in dict.fromkeys(j.kind for j in a.joints):
                was = [j for j in a.joints if j.kind == kind]
                now = [j for j in b.joints if j.kind == kind]
                if not now or {j.connection for j in was} == {j.connection for j in now}:
                    continue
                c0, c1 = self.cat.connections[was[0].connection], self.cat.connections[now[0].connection]
                who = self.hw_count_label(kind, self.hw_count(v, kind))
                on = sorted({pid for j in now for pid in j.parts if pid in base.parts
                             and base.parts[pid].role == self.role} or {pid for j in now for pid in j.parts if pid in base.parts})
                changes.append({"label": who[:1].upper() + who[1:],
                                "detail": f"{(c0.short or c0.connection).lower()} → {(c1.short or c1.connection).lower()}",
                                "parts": on, "role": f"hardware:{kind}"})
        for key, ids in groups.items():
            role = key[0]
            parts = base.parts if key[1] != "added" else v.parts
            if len(ids) <= 2:
                who = " and ".join(parts[i].name for i in ids)
            else:
                who = self.count_label(role, len(ids), totals.get(role, 0))
            changes.append({"label": who[:1].upper() + who[1:], "detail": self.detail(key, parts[ids[0]]),
                            "parts": ids, "role": role})
        # the fitting that was picked, then the clicked part's own group, then by size of the change
        changes.sort(key=lambda c: (c["role"] != f"hardware:{hw_kind}", self.part.id not in c["parts"],
                                    c["role"] != self.role, -len(c["parts"])))
        # the parts that change the way the clicked part does: the group a change applies to
        mine = next((len(ids) for ids in groups.values() if self.part.id in ids), 0)

        dims = []
        if a and b:
            for key, name in (("length_mm", label(self.t, "length_mm")), ("width_mm", label(self.t, "width_mm")),
                              ("height_mm", "Height")):
                x, y = getattr(a, key), getattr(b, key)
                if abs(x - y) > EPS:
                    dims.append(f"{name} {_mm(x)} → {_mm(y)} mm")

        before = {c.rule + c.title: c for c in base.result.checks}
        failing = [c.title for c in v.result.checks if c.status == "fail"]
        newly = [c.title for c in v.result.checks
                 if c.status == "fail" and (c.rule + c.title not in before or before[c.rule + c.title].status != "fail")]
        after_keys = {c.rule + c.title: c for c in v.result.checks}
        fixed = [c.title for k, c in before.items()
                 if c.status == "fail" and k in after_keys and after_keys[k].status != "fail"]
        moved = []
        for c in v.result.checks:
            old = before.get(c.rule + c.title)
            if old and c.status != "info" and old.measured and c.measured and old.measured != c.measured:
                share = _change(old.measured, c.measured)
                if share > 0:
                    moved.append((share, {"title": c.title, "from": old.measured, "to": c.measured}))
        moved = [m for _, m in sorted(moved, key=lambda x: -x[0])]

        group = mine >= 2 and edit != "front"  # a front belongs to its compartment, not to the other fronts
        group_label = self.count_label(self.role, mine, len(self.siblings)) if group else ""
        why = self.why(edit) if group else ""
        if hw_kind:
            n = self.hw_count(v if v.built else base, hw_kind)
            group = n >= 2
            group_label = self.hw_count_label(hw_kind, n) if group else ""
            why = self.cfg.get("hardware", {}).get(hw_kind, {}).get("why", "") if group else ""
        if not v.built:
            title = "This can't be built"
        elif not changes:
            title = "Nothing changes"
        elif group:
            title = f"Apply to {group_label}?"
        else:
            title = "Apply this change?"
        currency = base.result.purchase.currency if base.result.purchase else "CHF"
        return {
            "title": title,
            "why": why,
            "group": group,
            "group_label": group_label,
            "changes": changes[:MAX_CHANGES],
            "more": max(0, len(changes) - MAX_CHANGES),
            "focus": sorted({pid for c in changes for pid in c["parts"] if pid in base.parts}),
            "dims": dims,
            "price": {"before": base.price, "after": v.price, "currency": currency,
                      "delta": None if v.price is None or base.price is None else round(v.price - base.price, 2)},
            "checks": {"verdict": verdict(v), "failing": failing, "newly_failing": newly, "fixed": fixed,
                       "moved": moved[:2]},
            "errors": [] if v.built else v.result.errors,
        }

    def way(self, scope: str, label_: str, patch: dict[str, Any], edit: str | None) -> dict[str, Any]:
        s = self.summary(self.variant(patch), edit)
        if not label_:
            gl = s["group_label"].removeprefix("the ")  # "the handles on all 4 fronts" -> "Handles on ..."
            label_ = gl[:1].upper() + gl[1:] if s["group"] else "Apply"
        return {"scope": scope, "label": label_, "patch": patch, "summary": s}

    def options(self, patch: dict[str, Any], edit: str | None, value: Any) -> list[dict[str, Any]]:
        """Every way to apply a change: as asked, and the wider or narrower scope where there is one."""
        if edit == "front" and self.compartment is not None:
            i = self.compartment
            now = self.fronts_all[i]
            same = [j for j, f in enumerate(self.fronts_all) if f == now and j != i]
            if same and value != now:
                kinds = self.t.params.get("fronts", {}).get("kinds", {})
                what = kinds.get(now, {}).get("label", now).lower()
                return [
                    self.way("part", f"Only {self.compartment_name(i)}", patch, edit),
                    self.way("group", f"{'Both' if len(same) == 1 else f'All {len(same) + 1}'} compartments with {what}",
                             self.front_patch([i, *same], str(value)), edit),
                ]
        out = [self.way("main", "", patch, edit)]
        species = (patch.get("species") or {}).get(self.role)
        if edit in (None, "species") and species and set(patch) == {"species"}:
            roles = [r for r in self.t.roles if r != self.role and self._takes(r, species)]
            if roles:
                out.append(self.way("all", f"The whole {self.noun}", self.species_patch([self.role, *roles], species),
                                       edit))
        mm = (patch.get("thickness") or {}).get(self.role)
        if edit in (None, "thickness") and mm is not None and set(patch) == {"thickness"}:
            # the other boards that are sold in this thickness too: every board of the piece alike
            roles = [r for r, o in self.offers.items() if r != self.role and mm in o["offered"] and o["now"] != mm]
            if roles:
                out.append(self.way("all", f"Every board of the {self.noun}", self.thickness_patch([self.role, *roles], mm),
                                    edit))
        return out

    def _takes(self, role: str, species: str) -> bool:
        """Whether a role can be made in a species (stocked in a size that fits) and is not already."""
        a = self.base.result.assembly
        if a is None or role not in a.materials or a.materials[role].species == species:
            return False
        v = self.variant(self.species_patch([role], species))
        return v.built and v.result.assembly is not None and v.result.assembly.materials[role].species == species

    # ---- suggestions ----------------------------------------------------------------------------------

    def _range_fixes(self) -> list[tuple[str, str, str, Any, dict[str, Any]]]:
        """For a design that fails: the nearest value of each length control, either way, that passes."""
        out = []
        for e in self.edits:
            c = e["control"]
            if e["kind"] != "number" or self.limits(c) is None:
                continue
            lo, hi = self.limits(c)  # type: ignore[misc]
            now = self.current(c)
            step = int(self.cfg.get("probe_mm", 50)) if e["measure"] else int(e.get("step", 5))
            for sign in (-1, 1):
                val = now + sign * step
                while lo <= val <= hi:
                    if self.variant({c: val}).result.ok:
                        name = f"{self.noun.capitalize()} {label(self.t, c).lower()}"
                        out.append(("range", f"{name} {val} mm", e["id"], None, {c: val}))
                        break
                    val += sign * step
        return out

    def suggestions(self) -> list[dict[str, Any]]:
        """A few changes worth making to this part, each built and checked: fixes first, else sturdier
        legs, a hardwood and a cheaper variant."""
        base = self.base
        one, many = self.names(self.role)
        noun = many if len(self.siblings) > 1 else one
        if self.part.custom:  # an own part goes by its own name: "Oak toy shelf"
            noun = self.part.name[:1].lower() + self.part.name[1:]
        cands: list[tuple[str, str, str, Any, dict[str, Any]]] = []  # (kind, title, edit, value, patch)
        for e in self.edits:
            if e["id"] == "species":
                for ch in e["choices"]:
                    if ch["value"] != e["value"] and ch["ok"]:
                        cands.append(("wood", f"{ch['label']} {noun}", "species", ch["value"], ch["patch"]))
            elif e["id"] in ("section", "thickness"):
                for ch in e["choices"]:
                    if ch["ok"] and ch["value"] != e["value"]:
                        word = "Thicker" if (ch["value"] or 0) > (e["value"] or 0) else "Thinner"
                        cands.append(("section", f"{word} {noun}, {ch['label']}", e["id"], ch["value"], ch["patch"]))
            elif e["kind"] == "choice" and e["id"] not in ("front", "own"):
                for ch in e["choices"]:
                    if ch["ok"] and ch["value"] != e["value"]:
                        title = f"{e['label']}: {ch['label']}" + (f" ({ch['note']})" if ch["note"] else "")
                        cands.append(("other", title, e["id"], ch["value"], ch["patch"]))
        limit = int(self.cfg.get("suggestions", 3))
        price = base.price
        picked: list[tuple[str, tuple[str, str, str, Any, dict[str, Any]]]] = []

        failing = [c for c in base.result.checks if c.status == "fail"]
        if failing:
            cands += self._range_fixes()
            fixes = [c for c in cands if self.variant(c[4]).result.ok]
            fixes.sort(key=lambda c: self.variant(c[4]).price or 0)
            names = " and ".join(c.title.lower() for c in failing)
            picked = [(f"Passes the {names} check", c) for c in fixes[:limit]]
        else:
            ok = [c for c in cands if c[0] in ("wood", "section") and self.variant(c[4]).result.ok]
            cost = {id(c): self.variant(c[4]).price or 0.0 for c in ok}
            currency = base.result.purchase.currency if base.result.purchase else "CHF"
            share = float(self.cfg.get("save_min_share", 0.02))
            cheaper = sorted((c for c in ok if price and cost[id(c)] <= price * (1 - share)), key=lambda c: cost[id(c)])
            thicker = [c for c in ok if c[0] == "section" and c[1].startswith("Thicker") and c not in cheaper[:1]]
            if thicker:
                picked.append(("Sturdier", thicker[0]))
            species = {sp.id: sp for sp in self.cat.materials.species}
            if not species[self.part.material.species].hardwood:
                hard = sorted((c for c in ok if c[0] == "wood" and species[c[3]].hardwood and c not in cheaper[:1]),
                              key=lambda c: cost[id(c)])
                if hard:
                    picked.append((species[hard[0][3]].note, hard[0]))
            if cheaper:
                c = cheaper[0]
                note = f" {species[c[3]].note.split(';')[0]}." if c[0] == "wood" else ""
                picked.append((f"Saves {currency} {price - cost[id(c)]:.2f}." + note, c))
        out = []
        for reason, (kind, title, edit, value, patch) in picked[:limit]:
            out.append({"id": f"{edit}:{value}", "title": title, "reason": reason, "edit": edit, "value": value,
                        "patch": patch, "summary": self.summary(self.variant(patch), edit)})
        return out


def _axes(p: Part) -> dict[str, int]:
    """Which axis (x, y, z) each of a part's sizes lies along."""
    out: dict[str, int] = {}
    free = [0, 1, 2]
    for m in MEASURES:
        a = min(free, key=lambda i: abs(p.size[i] - _size(p, m)))
        out[m] = a
        free.remove(a)
    return out


def _change(before: str, after: str) -> float:
    """How much a check's leading figure moved, as a share (0 when it reads the same)."""
    a, b = _NUMBER.search(before), _NUMBER.search(after)
    if not a or not b:
        return 0.0
    x, y = float(a.group()), float(b.group())
    return abs(y - x) / max(abs(x), 1e-6)


def _pros_cons(entry: dict[str, Any]) -> dict[str, str]:
    return {"pros": entry.get("pros", ""), "cons": entry.get("cons", "")}


def verdict(v: Variant) -> str:
    if not v.built:
        return "error"
    statuses = {c.status for c in v.result.checks}
    return "fail" if "fail" in statuses else "warn" if "warn" in statuses else "pass"


def _part_info(s: Session) -> dict[str, Any]:
    p = s.part
    one, many = s.names(s.role)
    return {
        "id": p.id, "name": p.name, "label": p.label, "role": p.role,
        "species": p.material.species, "species_name": p.material.species_name, "stock_item": p.material.stock_item,
        "length_mm": _mm(p.length_mm), "width_mm": _mm(p.width_mm), "thickness_mm": _mm(p.thickness_mm),
        "group": {"one": one, "many": many, "count": len(s.siblings), "ids": s.siblings,
                  "index": s.siblings.index(p.id) + 1},
        "own": p.custom,
    }


def inspect(spec: DesignSpec | dict[str, Any], part: str, cat: Catalog) -> dict[str, Any]:
    """What the part pane shows for a clicked part."""
    s = Session(spec, part, cat)
    base = s.base
    return {
        "part": _part_info(s),
        "edits": [{k: v for k, v in e.items() if k != "slope" and not k.startswith("_")} for e in s.edits],
        "suggestions": s.suggestions(),
        "price": base.price,
        "currency": base.result.purchase.currency if base.result.purchase else "CHF",
        "verdict": verdict(base),
    }


def preview(spec: DesignSpec | dict[str, Any], part: str, cat: Catalog, *, edit: str | None = None,
            value: Any = None, patch: dict[str, Any] | None = None, free: bool = False) -> dict[str, Any]:
    """What one change does, with every way to apply it. Give an edit and a value, or a patch. `free`: the value
    is one of its own for a setting offered as a few values (the edit's `free` range), not one of its choices."""
    s = Session(spec, part, cat)
    if patch is None:
        if edit is None:
            raise PartError("Say what to change: an edit and a value, or a patch")
        patch = s.patch_for(edit, value, free=free)
    options = s.options(patch, edit, value)
    first = options[0]["summary"]
    title, why = first["title"], first["why"]
    if edit == "front" and len(options) > 1:
        title = f"{options[0]['label']}, or {options[1]['label'][:1].lower()}{options[1]['label'][1:]}?"
        why = "Compartments with the same front can change together."
    return {"part": part, "edit": edit, "title": title, "why": why, "options": options}
