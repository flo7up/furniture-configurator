"""Load the YAML catalog and check that every cross-reference resolves."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .models import (
    Connection,
    FunctionalRule,
    Materials,
    PlayTableOption,
    SafetyRule,
    Shop,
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
    materials: Materials
    shops: dict[str, Shop]
    errors: list[str] = field(default_factory=list)

    @classmethod
    def load(cls, directory: Path = DEFAULT_DIR) -> Catalog:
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
            materials=Materials(**yaml.safe_load((d / "materials.yaml").read_text(encoding="utf-8"))),
            shops={
                shop.id: shop
                for shop in (
                    Shop(**yaml.safe_load(f.read_text(encoding="utf-8")))
                    for f in sorted((d / "shops").glob("*.yaml"))
                )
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
            if o.design:
                errors.extend(self._check_design(o))
        for c in self.connections.values():
            for h in c.hardware:
                if not self._exists(h.stock):
                    errors.append(f"{c.id}: hardware {h.component} has unknown stock {h.stock}")
        species = {s.id for s in self.materials.species}
        for t in self.materials.tiers:
            for role, names in t.species.items():
                for name in names:
                    if name not in species:
                        errors.append(f"tier {t.id}: unknown species {name} for {role}")
        if not self._exists(self.materials.finish.stock):
            errors.append(f"finish: unknown stock {self.materials.finish.stock}")
        for shop in self.shops.values():
            for item in shop.items:
                if not self._exists(item.stock):
                    errors.append(f"{shop.id} {item.sku}: unknown stock {item.stock}")
                if item.species and item.species not in species:
                    errors.append(f"{shop.id} {item.sku}: unknown species {item.species}")
        return errors

    def _check_design(self, o: PlayTableOption) -> list[str]:
        errors: list[str] = []
        d = o.design
        assert d is not None
        if d.generator not in o.structures:
            errors.append(f"{o.id}: generator {d.generator} is not one of the option's structures")
        for role, spec in d.roles.items():
            for ref in spec.stock:
                if ref not in o.stock_parts:
                    errors.append(f"{o.id}: role {role} uses {ref}, not in the option's stock_parts")
        for name, joint in d.joints.items():
            if joint.connection not in o.connections:
                errors.append(f"{o.id}: joint {name} uses {joint.connection}, not in the option's connections")
        for mark in d.size_marks:
            m = self.size_marks.get(mark)
            if m is None or m.table_height_mm is None:
                errors.append(f"{o.id}: size mark {mark} has no verified heights")
        return errors

    def species_name(self, species_id: str) -> str:
        for s in self.materials.species:
            if s.id == species_id:
                return s.name
        return species_id

    def heights(self, size_mark: int) -> tuple[int, int]:
        """Return (seat_height_mm, table_height_mm) for an EN 1729-1 size mark."""
        m = self.size_marks[size_mark]
        if m.seat_height_mm is None or m.table_height_mm is None:
            raise ValueError(f"Size mark {size_mark} has no verified heights yet")
        return m.seat_height_mm, m.table_height_mm
