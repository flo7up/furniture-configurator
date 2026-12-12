"""DesignSpec: the few inputs a user chooses, validated against the catalog."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .catalog import Catalog
from .models import DesignOption, DesignTemplate


class DesignSpec(BaseModel):
    """User inputs. Anything left out is taken from the option's defaults in the catalog."""

    model_config = ConfigDict(extra="forbid")

    option: str = "PT-A"
    size_mark: int | None = None
    length_mm: int | None = Field(default=None, description="Top length (along the grain); shelf width")
    width_mm: int | None = Field(default=None, description="Top depth; shelf depth")
    height_mm: int | None = Field(default=None, description="Overall height, for products not sized by size mark")
    shelves: int | None = Field(default=None, description="Shelf boards, fixed top and bottom included")
    sit_on: bool = Field(default=False, description="Children may sit on the top (checked as a seat, SF-10)")
    tier: str | None = Field(default=None, description="Material tier id from materials.yaml")
    species: dict[str, str] = Field(default_factory=dict, description="Per-role species override")
    leg_section_mm: int | None = None
    leg_inset_mm: int | None = None
    drawers: int | None = Field(default=None, description="Drawers under the top, side by side at the front")
    drawer_travel_mm: int | None = Field(
        default=None,
        description="How far the drawers open; unset = as far as the runners allow while the tip check passes",
    )
    fronts: list[str] | None = Field(
        default=None,
        description="One front per compartment, top to bottom: open, doors, drawer, flap_down or flap_up",
    )
    hardware: dict[str, str] = Field(
        default_factory=dict,
        description="Hardware picked per joint, e.g. {'knob': 'CN-33'}: the joint's own connection or one of its alternatives",
    )
    prefs: list[str] = Field(
        default_factory=list, description="Build preferences from preferences.yaml (wood, one_shop, hand_tools, beginner)",
    )
    shop: str = "hornbach-ch"


def option_and_template(spec: DesignSpec, cat: Catalog) -> tuple[DesignOption, DesignTemplate]:
    option = cat.options.get(spec.option)
    if option is None:
        raise ValueError(f"Unknown option {spec.option}")
    if option.design is None:
        raise ValueError(f"{spec.option} has no generator yet")
    return option, option.design


def with_defaults(spec: DesignSpec, cat: Catalog) -> DesignSpec:
    """Fill every unset field from the option's catalog defaults."""
    _, t = option_and_template(spec, cat)
    d = t.defaults

    def pick(name: str, fallback=None):
        value = getattr(spec, name)
        return value if value is not None else d.get(name, fallback)

    fronts = spec.fronts  # kept for an option without fronts, so validate() can name the problem
    if "fronts" in t.controls:
        # one per compartment; when the shelf count changes, the list keeps its bottom end (drawers stay low)
        fronts = list(spec.fronts if spec.fronts is not None else d.get("fronts", []))
        n = (pick("shelves") or 2) - 1
        fronts = (["open"] * max(0, n - len(fronts)) + fronts)[-n:] if n > 0 else []

    return spec.model_copy(
        update={
            "fronts": fronts,
            "size_mark": pick("size_mark") if t.size_marks else None,
            "length_mm": pick("length_mm"),
            "width_mm": pick("width_mm"),
            "height_mm": pick("height_mm") if t.height_from == "free" else None,
            "shelves": pick("shelves") if "shelves" in t.limits else None,
            "drawers": (
                pick("drawers", 0) if "drawers" in t.limits
                else fronts.count("drawer") if "fronts" in t.controls else (spec.drawers or None)
            ),
            "tier": pick("tier"),
            # catalog order, no repeats; unknown ids stay so validate() can name them
            "prefs": [p for p in cat.preferences if p in spec.prefs] + [p for p in spec.prefs if p not in cat.preferences],
            "leg_inset_mm": spec.leg_inset_mm if spec.leg_inset_mm is not None else t.leg_inset_mm,
            # a bench is always checked as a seat; other products only when the user says so
            "sit_on": True if t.height_from == "seat" else spec.sit_on,
        }
    )


def label(t: DesignTemplate, key: str) -> str:
    defaults = {
        "length_mm": "Length", "width_mm": "Depth", "height_mm": "Height", "shelves": "Shelves",
        "leg_inset_mm": "Leg inset", "leg_section_mm": "Leg section", "size_mark": "Size mark",
        "drawers": "Drawers", "drawer_travel_mm": "Drawer travel", "fronts": "Fronts",
    }
    return t.labels.get(key, defaults.get(key, key))


def label_joint(cat: Catalog, joint: str) -> str:
    return cat.joint_labels.get(joint, joint.replace("_", " ").capitalize())


def validate(spec: DesignSpec, cat: Catalog) -> list[str]:
    """Return readable errors for inputs the catalog does not allow. Expects defaults filled in."""
    errors: list[str] = []
    try:
        option, t = option_and_template(spec, cat)
    except ValueError as e:
        return [str(e)]
    if t.size_marks and spec.size_mark not in t.size_marks:
        errors.append(f"Size mark {spec.size_mark} is not offered for {option.id} (choose {t.size_marks})")
    for key in ("length_mm", "width_mm", "height_mm", "leg_inset_mm", "shelves", "drawers"):
        lo, hi = t.limits.get(key, (None, None))
        value = getattr(spec, key)
        if lo is None or value is None:
            continue
        if not lo <= value <= hi:
            unit = "" if key in ("shelves", "drawers") else " mm"
            errors.append(f"{label(t, key)} {value}{unit} is outside {lo}-{hi}{unit}")
    if spec.width_mm is not None and spec.length_mm is not None and spec.width_mm > spec.length_mm:
        errors.append(
            f"{label(t, 'width_mm')} must not exceed {label(t, 'length_mm').lower()} "
            "(the grain runs along the length)"
        )
    kinds = t.params.get("fronts", {}).get("kinds", {}) if "fronts" in t.controls else {}
    if not kinds and any(f != "open" for f in spec.fronts or []):
        errors.append(f"The {t.name} style ({option.id}) has no fronts; choose the style with fronts")
    for f in spec.fronts or []:
        if kinds and f not in kinds:
            errors.append(f"Unknown front {f} (choose from {', '.join(kinds)})")
    if spec.drawers and "drawers" not in t.limits and not kinds:
        errors.append(f"The {t.name} style ({option.id}) cannot take drawers yet")
    if not spec.drawers and spec.drawer_travel_mm is not None:
        errors.append(f"{option.id} has no drawers, so it has no drawer travel")
    if spec.drawer_travel_mm is not None and spec.drawer_travel_mm <= 0:
        errors.append("Drawer travel must be more than 0 mm")
    if spec.sit_on and t.height_from == "free":
        errors.append(f"{option.id} is not a seat or table, so it cannot be checked for sitting on")
    if spec.tier not in {x.id for x in cat.materials.tiers}:
        errors.append(f"Unknown material tier {spec.tier}")
    known = {s.id for s in cat.materials.species}
    for role, sp in spec.species.items():
        if role not in t.roles:
            errors.append(f"{option.id} has no part role '{role}'")
        if sp not in known:
            errors.append(f"Unknown species {sp}")
    for joint, cn in spec.hardware.items():
        if joint not in t.joints:
            errors.append(f"{option.id} has no joint '{joint}' to pick hardware for")
            continue
        offered = [t.joints[joint].connection, *(a.connection for a in t.alternatives.get(joint, []))]
        if cn not in offered:
            names = ", ".join(f"{c} ({cat.connections[c].short or cat.connections[c].connection})" for c in offered)
            errors.append(f"{cn} is not offered for {label_joint(cat, joint).lower()} (choose from {names})")
    for p in spec.prefs:
        if p not in cat.preferences:
            errors.append(f"Unknown build preference {p} (choose from {', '.join(cat.preferences)})")
    shop = cat.shops.get(spec.shop)
    if shop is None:
        errors.append(f"Unknown shop {spec.shop}")
    elif shop.hardware_only:
        errors.append(f"{shop.shop} sells no wood; choose a main shop")
    return errors
