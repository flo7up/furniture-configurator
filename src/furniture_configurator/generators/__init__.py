"""Parametric generators, one per structure pattern (ST-xx)."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from ..assembly import Assembly
from ..catalog import Catalog
from ..models import DesignTemplate, PlayTableOption, Shop, Tier
from ..spec import DesignSpec


class DesignError(ValueError):
    """The inputs cannot be built from the catalog's parts; the message says why."""


@dataclass
class Context:
    cat: Catalog
    shop: Shop
    spec: DesignSpec
    option: PlayTableOption
    template: DesignTemplate
    tier: Tier
    table_height_mm: int
    seat_height_mm: int

    def connection_params(self, joint: str) -> dict:
        return self.cat.connections[self.template.joints[joint].connection].params


def _registry() -> dict[str, Callable[[Context], Assembly]]:
    from . import st01_frame, st02_direct_legs

    return {"ST-01": st01_frame.generate, "ST-02": st02_direct_legs.generate}


def generate(ctx: Context) -> Assembly:
    gen = _registry().get(ctx.template.generator)
    if gen is None:
        raise DesignError(f"No generator for {ctx.template.generator} yet")
    return gen(ctx)


CORNERS = (  # (label, sign x, sign y, description); front is -y
    ("1", -1, -1, "front left"),
    ("2", 1, -1, "front right"),
    ("3", 1, 1, "back right"),
    ("4", -1, 1, "back left"),
)
