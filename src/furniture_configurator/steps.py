"""The guided path: the steps a person is led through, and the cards each step offers for their design.

catalog/steps.yaml says which steps there are and what each asks. This module turns a step into cards for
one design: it builds the design once per choice (a style, a preset, a cost level, a finish, a fitting),
exactly as the chat's choice cards are built, so a card carries the change, its price difference and its
checks, and the browser draws the person's own piece with it. No chat turn is needed for any of it.
"""
from __future__ import annotations

import hashlib
import json
from typing import Any

from pydantic import ValidationError

from .assistant.tools import DesignSession, SpecChanges, ToolError, choice_card, frame_alike
from .catalog import Catalog
from .design import build, to_json
from .models import DesignOption, DesignTemplate
from .preferences import offered
from .spec import DesignSpec, free_height

LAYOUT_FIELDS = {"fronts", "columns", "shelves", "inside"}  # a preset that sets one is a layout, not only a size


def _cm(mm: float) -> str:
    return f"{mm / 10:g}"


def _template(cat: Catalog, option_id: str) -> tuple[DesignOption, DesignTemplate]:
    option = cat.options.get(option_id)
    if option is None or option.design is None:
        raise ValueError(f"Unknown option {option_id}")
    return option, option.design


def _wanted(s: dict[str, Any], t: DesignTemplate) -> bool:
    """Whether the style has what a set is about."""
    field = s.get("field")
    if s.get("without") in t.controls or (s.get("needs") and s["needs"] not in t.controls):
        return False
    return field is None or field in t.controls


def _offers(s: dict[str, Any], cat: Catalog, option: DesignOption, t: DesignTemplate) -> bool:
    """Whether a set can have more than one card for this style, without building anything."""
    if not _wanted(s, t):
        return False
    kind = s["kind"]
    if kind == "styles":
        return sum(1 for o in cat.options.values() if o.product == option.product and o.design is not None) > 1
    if kind == "marks":
        return "size_mark" in t.controls and len(t.size_marks) > 1
    if kind == "presets":
        return len(t.presets) > 0
    if kind in ("count", "around"):
        lo, hi = t.limits.get(s["field"], (0, 0))
        return hi > lo
    if kind == "choice":
        return len((t.params.get(s["field"]) or {}).get("kinds", {})) > 1
    if kind == "switch":
        return True
    if kind == "tiers":
        return len(cat.materials.tiers) > 1
    if kind == "finishes":
        return len(cat.materials.finishes) > 1
    if kind == "shapes":
        return len(t.shapes) > 1
    if kind == "fittings":
        return s["joint"] in t.joints and len(offered(t, s["joint"])) > 1
    if kind == "drawer_sides":
        return "drawer_banks" in t.controls
    if kind == "thickness":
        return any(t.roles[r].thickness_choice_mm for r in s.get("roles", []) if r in t.roles)
    return False


def _choices(s: dict[str, Any], cat: Catalog, option: DesignOption, t: DesignTemplate,
             base: dict[str, Any]) -> list[dict[str, Any]]:
    """What a set offers for this design: a label, the change, and a line of detail or a reason."""
    spec = base["spec"]
    kind = s["kind"]
    out: list[dict[str, Any]] = []
    if kind == "styles":
        for o in cat.options.values():
            if o.product == option.product and o.design is not None:
                out.append({"label": o.design.name, "why": o.pros or "", "detail": o.design.tagline,
                            "changes": {"option": o.id}})
    elif kind == "marks":
        for mark in t.size_marks:
            over = t.height_overrides.get(mark)
            sm = cat.size_marks.get(mark)
            label = over.label if over and over.label else (sm.age_indication if sm else "")
            if label:
                # an age group's card brings its own height back (a height of one's own is left behind)
                changes = {"size_mark": mark, **({"height_mm": None} if free_height(t) else {})}
                out.append({"label": label, "changes": changes, "show": "height"})
    elif kind == "presets":
        for p in t.presets:
            changes = {k: v for k, v in p.items() if k != "label"}
            size = [changes.get("length_mm"), changes.get("width_mm"), changes.get("height_mm")]
            detail = " × ".join(_cm(v) for v in size if v) + " cm" if any(size) else ""
            out.append({"label": p["label"], "changes": changes, "detail": detail})
    elif kind == "count":
        lo, hi = t.limits[s["field"]]
        labels = {int(k): v for k, v in (s.get("labels") or {}).items()}
        for n in range(lo, hi + 1):
            out.append({"label": labels.get(n, str(n)), "changes": {s["field"]: n}})
    elif kind == "around":
        lo, hi = t.limits[s["field"]]
        now = spec.get(s["field"]) or t.defaults.get(s["field"]) or lo
        first = max(lo, min(now - 1, hi - 2))
        for n in range(first, min(hi, first + 3) + 1):
            out.append({"label": s["label"].format(n=n), "changes": {s["field"]: n}})
    elif kind == "choice":
        for kid, k in ((t.params.get(s["field"]) or {}).get("kinds") or {}).items():
            out.append({"label": k.get("label", kid), "why": k.get("pros", ""), "changes": {s["field"]: kid}})
    elif kind == "switch":
        labels = {str(k).lower(): v for k, v in (s.get("labels") or {}).items()}
        for value in (True, False):
            out.append({"label": labels.get(str(value).lower(), str(value)), "changes": {s["field"]: value}})
    elif kind == "tiers":
        for tier in cat.materials.tiers:
            out.append({"label": tier.label, "why": tier.pitch, "changes": {"tier": tier.id, "species": {}},
                        "show": "wood"})
    elif kind == "finishes":
        for f in cat.materials.finishes:
            out.append({"label": f.label, "why": f.pros, "changes": {"finish": f.id}})
    elif kind == "shapes":
        labels = s.get("labels") or {}
        for shape in t.shapes:
            changes: dict[str, Any] = {"top_shape": shape}
            if shape == "rounded" and not spec.get("corner_radius_mm"):
                changes["corner_radius_mm"] = t.defaults.get("corner_radius_mm")
            out.append({"label": labels.get(shape, shape.capitalize()), "changes": changes})
    elif kind == "drawer_sides":
        out += _drawer_sides(s, cat, t, spec)
    elif kind == "thickness":
        role, offer = _thickness_role(s, base)
        if role:
            now = offer["now"]
            others = {k: v for k, v in (spec.get("thickness") or {}).items() if k != role}
            for mm in offer["offered"]:
                why = "" if mm == now else s.get("thicker" if mm > now else "thinner", "")
                # the style's own board stays unchosen, so a later change of size or wood keeps to the style
                own = mm == now and offer.get("chosen") is None
                out.append({"label": f"{mm} mm", "why": why,
                            "changes": {"thickness": others if own else {**others, role: mm}}})
    elif kind == "fittings":
        joint = s["joint"]
        if any(j["kind"] == joint for j in base.get("joints", [])):
            for j in offered(t, joint):
                c = cat.connections.get(j.connection)
                if c is not None:
                    out.append({"label": c.short or c.connection, "why": c.pros or c.blurb,
                                "changes": {"hardware": {**(spec.get("hardware") or {}), joint: j.connection}}})
    return out


def _drawer_sides(s: dict[str, Any], cat: Catalog, t: DesignTemplate, spec: dict[str, Any]) -> list[dict[str, Any]]:
    """Where a table's drawers open: at the front only, at the back too (as many, placed alike) or at the ends
    too. Where front and back drawers on bought runners do not fit, the card offers them on wooden runners."""
    n = spec.get("drawers") or 0
    if not n and not spec.get("drawer_banks"):
        return []  # no drawers yet: the drawers question comes first
    sides = cat.drawer_options.get("sides", {})
    labels = s.get("labels") or {}
    wood = next((j.connection for j in offered(t, "drawer_runner")
                 if "lengths_mm" not in cat.connections[j.connection].params), None) if "drawer_runner" in t.joints else None
    hardware = spec.get("hardware") or {}
    back = {"drawer_banks": [{"side": "back", "count": max(n, 1), "align": spec.get("drawer_align")}]}
    out: list[dict[str, Any]] = [
        {"label": labels.get("front", "Front only"), "why": sides.get("front", {}).get("pros", ""),
         "changes": {"drawer_banks": []}},
        {"label": labels.get("back", "Front and back"), "why": sides.get("back", {}).get("pros", ""),
         "changes": back,
         # bought runners too long for half the depth: the same drawers on wooden strips cut to length
         "fallback": {**back, "hardware": {**hardware, "drawer_runner": wood}} if wood else None,
         "fallback_detail": "on wooden runners"},
        {"label": labels.get("ends", "At the ends too"), "why": sides.get("left", {}).get("pros", ""),
         "changes": {"drawer_banks": [{"side": "left", "count": 1}, {"side": "right", "count": 1}]}},
    ]
    return out


def _thickness_role(s: dict[str, Any], base: dict[str, Any]) -> tuple[str | None, dict[str, Any]]:
    """The board a thickness set is about: the first of its roles this design has more than one thickness for."""
    offers = base.get("thickness") or {}
    for role in s.get("roles", []):
        o = offers.get(role)
        if o and len(o["offered"]) > 1:
            return role, o
    return None, {}


def _question(s: dict[str, Any], cat: Catalog, base: dict[str, Any]) -> str:
    """A set's question; a thickness set names its board ("How thick should the shelves be?")."""
    q = s["question"]
    if s["kind"] != "thickness":
        return q
    role, _ = _thickness_role(s, base)
    names = cat.part_edits.get("roles", {}).get(role or "", {})
    many = sum(1 for p in base.get("parts", []) if p["role"] == role) > 1
    return q.format(part=names.get("many" if many else "one", (role or "").replace("_", " ")))


def _built(session: DesignSession, changes: dict[str, Any]) -> dict[str, Any] | None:
    """The design with a card's change, or None where it cannot be built at all."""
    try:
        if "option" in changes:
            if changes["option"] == session.current()["spec"]["option"]:
                return session.current()
            result, _ = session.variant(SpecChanges(option=changes["option"]))
        else:
            data = {**session.current()["spec"], **changes}
            spec = DesignSpec(**{k: v for k, v in data.items() if v is not None})
            result = to_json(build(spec, session.cat, tiers=False), session.cat)  # a card needs no cost levels
    except (ToolError, ValidationError, ValueError):
        return None
    return result if result.get("parts") else None


def _shown(what: str, result: dict[str, Any], cat: Catalog) -> str:
    """A line under a card's name read from the built design: the height an age group gets, the wood of a level."""
    if what == "height":
        return f"{_cm(result['dimensions']['height_mm'])} cm high"
    names: list[str] = []
    for p in result.get("parts", []):
        name = cat.species_name(p["species"]) if p.get("species") else ""
        if name and name not in names:
            names.append(name)
    return " + ".join(names[:2])


def _cards(s: dict[str, Any], cat: Catalog, option: DesignOption, t: DesignTemplate, session: DesignSession,
           limit: int) -> list[dict[str, Any]]:
    base = session.current()
    cards: list[dict[str, Any]] = []
    seen: set[str] = set()
    for c in _choices(s, cat, option, t, base):
        result = _built(session, c["changes"])
        if (result is None or not result.get("ok")) and c.get("fallback"):
            second = _built(session, c["fallback"])
            if second is not None and second.get("ok"):
                result, c = second, {**c, "changes": c["fallback"], "detail": c.get("fallback_detail", "")}
        if result is None:
            continue
        card = choice_card(cat, base, result, c["label"], c.get("why", ""))
        key = json.dumps(card["patch"], sort_keys=True)
        if key in seen or (card["current"] and any(x["current"] for x in cards)):
            continue
        seen.add(key)
        card["detail"] = _shown(c["show"], result, cat) if c.get("show") else c.get("detail", "")
        cards.append(card)
    if len(cards) > limit:
        # keep the current choice in view: the cards nearest to it, in the catalog's order
        at = next((i for i, x in enumerate(cards) if x["current"]), 0)
        first = max(0, min(at - limit // 2, len(cards) - limit))
        cards = cards[first:first + limit]
    frame_alike(cards)
    for i, card in enumerate(cards):
        card["id"] = f"c{i + 1}"
    return cards


def open_steps(option_id: str, cat: Catalog) -> list[str]:
    """The steps of the path a style has something for, in order. The last, building it, is always there. A product
    with one style has no first step: there is no style to choose, so its path starts with the size."""
    option, t = _template(cat, option_id)
    steps = cat.steps.get("steps", [])
    return [
        st["id"] for i, st in enumerate(steps)
        if i == len(steps) - 1 or any(_offers(s, cat, option, t) for s in st.get("sets", []))
    ]


def outline(spec: DesignSpec, cat: Catalog) -> list[dict[str, Any]]:
    """The steps of the path for a design's style: id, title and whether the step has anything to offer."""
    has = open_steps(spec.option, cat)
    return [{"id": st["id"], "title": st["title"], "open": st["id"] in has} for st in cat.steps.get("steps", [])]


def step(spec: DesignSpec, cat: Catalog, step_id: str | None = None) -> dict[str, Any]:
    """One step of the path for this design: its question sets with their cards, and the outline of all steps.
    Without `step_id`, or with one the style has nothing for, the first step that offers something."""
    option, t = _template(cat, spec.option)
    steps = outline(spec, cat)
    known = {s["id"]: s for s in steps}
    if step_id not in known or not known[step_id]["open"]:
        step_id = next(s["id"] for s in steps if s["open"])
    data = next(s for s in cat.steps["steps"] if s["id"] == step_id)
    session = DesignSession(cat=cat, spec=spec)
    # the design as it stands, without its cost levels: a card compares one price, and each level is a build more
    session.result = to_json(build(spec, cat, tiers=False), cat)
    session.spec = DesignSpec(**{k: v for k, v in session.result["spec"].items() if v is not None})
    base = session.current()
    sets: list[dict[str, Any]] = []
    for s in data.get("sets", []):
        if not _offers(s, cat, option, t):
            continue
        cards = _cards(s, cat, option, t, session, int(s.get("max", cat.steps.get("max_cards", 4))))
        if len(cards) < 2:
            continue
        key = s.get("field") or s.get("joint") or s["kind"]
        question = _question(s, cat, base)
        if s["kind"] == "presets" and any(LAYOUT_FIELDS & set(p) for p in t.presets):
            question = s.get("question_layout", question)
        # the pictures belong to what the cards build: the same cards keep their id, and so their pictures
        digest = hashlib.sha1(json.dumps([[c["label"], c["spec"]] for c in cards], sort_keys=True).encode()).hexdigest()
        sets.append({"id": f"{step_id}.{key}.{digest[:10]}", "key": key, "question": question, "choices": cards})
    return {
        "steps": steps, "step": step_id, "title": data["title"], "intro": data.get("intro", ""),
        "hint": data.get("hint", "") if sets else "", "sets": sets,
        "piece": {"product": option.product, "style": t.name, "ok": bool(base["ok"])},
    }
