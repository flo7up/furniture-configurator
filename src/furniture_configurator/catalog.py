"""Load the YAML catalog and check that every cross-reference resolves."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .models import (
    Connection,
    FunctionalRule,
    PlayTableOption,
    SafetyRule,
    SizeMark,
    StockPart,
    Structure,
)

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "catalog"


def _load(path: Path, key: str) -> list[dict]:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)[key]


@dataclass
class Catalog:
    structures: dict[str, Structure]
    connections: dict[str, Connection]
    stock_parts: dict[str, StockPart]
    safety_rules: dict[str, SafetyRule]
    size_marks: dict[int, SizeMark]
    functional_rules: dict[str, FunctionalRule]
    play_table_options: dict[str, PlayTableOption]
    errors: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, directory: Path = DEFAULT_DIR) -> "Catalog":
        d = Path(directory)
        ergo = yaml.safe_load((d / "ergonomics.yaml").read_text(encoding="utf-8"))
        cat = cls(
            structures={s["id"]: Structure(**s) for s in _load(d / "structures.yaml", "structures")},
            connections={c["id"]: Connection(**c) for c in _load(d / "connections.yaml", "connections")},
            stock_parts={p["id"]: StockPart(**p) for p in _load(d / "stock_parts.yaml", "stock_parts")},
            safety_rules={r["id"]: SafetyRule(**r) for r in _load(d / "safety_rules.yaml", "safety_rules")},
            size_marks={m["size_mark"]: SizeMark(**m) for m in ergo["size_marks"]},
            functional_rules={r["id"]: FunctionalRule(**r) for r in ergo["functional_rules"]},
            play_table_options={
                o["id"]: PlayTableOption(**o) for o in _load(d / "play_table_options.yaml", "options")
            },
        )
        cat.errors = cat.check_references()
        return cat

    def _exists(self, ref: str) -> bool:
        prefix = ref[:2]
        table = {
            "ST": self.structures,
            "CN": self.connections,
            "CP": self.stock_parts,
            "SF": self.safety_rules,
        }.get(prefix)
        return table is not None and ref in table

    def check_references(self) -> list[str]:
        errors: list[str] = []
        for s in self.structures.values():
            for ref in [*s.stock_parts, *s.connections]:
                if not self._exists(ref):
                    errors.append(f"{s.id}: unknown reference {ref}")
        for p in self.stock_parts.values():
            for ref in p.used_in:
                if not self._exists(ref):
                    errors.append(f"{p.id}: unknown reference {ref}")
        for o in self.play_table_options.values():
            for ref in [*o.structures, *o.connections, *o.stock_parts]:
                if not self._exists(ref):
                    errors.append(f"{o.id}: unknown reference {ref}")
            if o.size_mark not in self.size_marks:
                errors.append(f"{o.id}: unknown size mark {o.size_mark}")
        return errors

    def heights(self, size_mark: int) -> tuple[int, int]:
        """Return (seat_height_mm, table_height_mm) for an EN 1729-1 size mark."""
        m = self.size_marks[size_mark]
        if m.seat_height_mm is None or m.table_height_mm is None:
            raise ValueError(f"Size mark {size_mark} has no verified heights yet")
        return m.seat_height_mm, m.table_height_mm
