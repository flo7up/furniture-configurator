"""DesignSpec: the few inputs a user chooses, validated against the catalog."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from .catalog import Catalog
from .models import DesignTemplate, PlayTableOption

ROLES = ("top", "legs", "aprons")


class DesignSpec(BaseModel):
    """User inputs. Anything left out is taken from the option's defaults in the catalog."""

    model_config = ConfigDict(extra="forbid")

    option: str = "PT-A"
    size_mark: int | None = None
    length_mm: int | None = Field(default=None, description="Top length (along the grain)")
    width_mm: int | None = Field(default=None, description="Top depth")
    tier: str | None = Field(default=None, description="Material tier id from materials.yaml")
    species: dict[str, str] = Field(default_factory=dict, description="Per-role species override")
    leg_section_mm: int | None = None
    leg_inset_mm: int | None = None
    shop: str = "hornbach-ch"


def option_and_template(spec: DesignSpec, cat: Catalog) -> tuple[PlayTableOption, DesignTemplate]:
    option = cat.play_table_options.get(spec.option)
    if option is None:
        raise ValueError(f"Unknown option {spec.option}")
    if option.design is None:
        raise ValueError(f"{spec.option} has no generator yet")
    return option, option.design


def with_defaults(spec: DesignSpec, cat: Catalog) -> DesignSpec:
    """Fill every unset field from the option's catalog defaults."""
    _, t = option_and_template(spec, cat)
    d = t.defaults
    return spec.model_copy(
        update={
            "size_mark": spec.size_mark if spec.size_mark is not None else d["size_mark"],
            "length_mm": spec.length_mm if spec.length_mm is not None else d["length_mm"],
            "width_mm": spec.width_mm if spec.width_mm is not None else d["width_mm"],
            "tier": spec.tier if spec.tier is not None else d["tier"],
            "leg_inset_mm": spec.leg_inset_mm if spec.leg_inset_mm is not None else t.leg_inset_mm,
        }
    )


def validate(spec: DesignSpec, cat: Catalog) -> list[str]:
    """Return readable errors for inputs the catalog does not allow. Expects defaults filled in."""
    errors: list[str] = []
    try:
        option, t = option_and_template(spec, cat)
    except ValueError as e:
        return [str(e)]
    if spec.size_mark not in t.size_marks:
        errors.append(f"Size mark {spec.size_mark} is not offered for {option.id} (choose {t.size_marks})")
    for key, label in (("length_mm", "Length"), ("width_mm", "Depth"), ("leg_inset_mm", "Leg inset")):
        lo, hi = t.limits.get(key, (None, None))
        value = getattr(spec, key)
        if lo is not None and not lo <= value <= hi:
            errors.append(f"{label} {value} mm is outside {lo}-{hi} mm")
    if spec.width_mm is not None and spec.length_mm is not None and spec.width_mm > spec.length_mm:
        errors.append("Depth must not exceed length (the grain runs along the length)")
    if spec.tier not in {x.id for x in cat.materials.tiers}:
        errors.append(f"Unknown material tier {spec.tier}")
    known = {s.id for s in cat.materials.species}
    for role, sp in spec.species.items():
        if role not in t.roles:
            errors.append(f"{option.id} has no part role '{role}'")
        if sp not in known:
            errors.append(f"Unknown species {sp}")
    if spec.shop not in cat.shops:
        errors.append(f"Unknown shop {spec.shop}")
    return errors
