"""Load the YAML catalog and check that every cross-reference resolves."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .models import (
    FRONT_KINDS,
    Connection,
    DesignOption,
    DesignTemplate,
    FunctionalRule,
    Materials,
    Preference,
    Product,
    SafetyRule,
    Shop,
    SizeMark,
    StockPart,
    Structure,
)

DEFAULT_DIR = Path(__file__).resolve().parents[2] / "catalog"


def _read(path: Path) -> dict:
    with path.open(encoding="utf-8") as f:
        return yaml.safe_load(f)


def _load(path: Path, key: str) -> list[dict]:
    return _read(path)[key]


@dataclass
class Catalog:
    structures: dict[str, Structure]
    connections: dict[str, Connection]
    stock_parts: dict[str, StockPart]
    safety_rules: dict[str, SafetyRule]
    size_marks: dict[int, SizeMark]
    functional_rules: dict[str, FunctionalRule]
    products: dict[str, Product]
    options: dict[str, DesignOption]  # every product's options, keyed by id (PT-A, DK-B, ...)
    materials: Materials
    shops: dict[str, Shop]
    checks: dict  # parameters of the checks engine (checks.yaml)
    preferences: dict[str, Preference] = field(default_factory=dict)  # build preferences, in catalog order
    joint_labels: dict[str, str] = field(default_factory=dict)
    part_edits: dict = field(default_factory=dict)  # the web designer's part pane (part_edits.yaml)
    custom_parts: dict = field(default_factory=dict)  # parts the assistant designs (custom_parts.yaml)
    drawer_options: dict = field(default_factory=dict)  # drawer positions and inserts (drawers.yaml)
    walls: dict = field(default_factory=dict)  # walls, wall-plug screws and shelf loads for wall pieces (walls.yaml)
    room: dict = field(default_factory=dict)  # the room the 3D view shows a piece in (room.yaml)
    steps: dict = field(default_factory=dict)  # the guided path of the web designer (steps.yaml)
    errors: list[str] = field(default_factory=list)

    @property
    def play_table_options(self) -> dict[str, DesignOption]:
        return {k: o for k, o in self.options.items() if o.product == "play-table"}

    @classmethod
    def load(cls, directory: Path = DEFAULT_DIR) -> Catalog:
        d = Path(directory)
        ergo = _read(d / "ergonomics.yaml")
        products = {p["id"]: Product(**p) for p in _load(d / "products.yaml", "products")}
        options: dict[str, DesignOption] = {}
        for product in products.values():
            for o in _load(d / product.options_file, "options"):
                options[o["id"]] = DesignOption(**{**o, "product": product.id})
        cat = cls(
            structures={s["id"]: Structure(**s) for s in _load(d / "structures.yaml", "structures")},
            connections={c["id"]: Connection(**c) for c in _load(d / "connections.yaml", "connections")},
            stock_parts={p["id"]: StockPart(**p) for p in _load(d / "stock_parts.yaml", "stock_parts")},
            safety_rules={r["id"]: SafetyRule(**r) for r in _load(d / "safety_rules.yaml", "safety_rules")},
            size_marks={m["size_mark"]: SizeMark(**m) for m in ergo["size_marks"]},
            functional_rules={r["id"]: FunctionalRule(**r) for r in ergo["functional_rules"]},
            products=products,
            options=options,
            materials=Materials(**_read(d / "materials.yaml")),
            shops={
                shop.id: shop
                for shop in (Shop(**_read(f)) for f in sorted((d / "shops").glob("*.yaml")))
            },
            checks=_read(d / "checks.yaml"),
        )
        prefs = _read(d / "preferences.yaml")
        cat.preferences = {p["id"]: Preference(**p) for p in prefs["preferences"]}
        cat.joint_labels = prefs.get("joint_labels", {})
        if (d / "part_edits.yaml").is_file():
            cat.part_edits = _read(d / "part_edits.yaml")
        if (d / "custom_parts.yaml").is_file():
            cat.custom_parts = _read(d / "custom_parts.yaml")
        if (d / "drawers.yaml").is_file():
            cat.drawer_options = _read(d / "drawers.yaml")
        if (d / "walls.yaml").is_file():
            cat.walls = _read(d / "walls.yaml")
        if (d / "room.yaml").is_file():
            cat.room = _read(d / "room.yaml")["room"]
        if (d / "steps.yaml").is_file():
            cat.steps = _read(d / "steps.yaml")
        cat.errors = cat.check_references()
        return cat

    def _exists(self, ref: str) -> bool:
        prefix = ref[:2]
        table = {
            "ST": self.structures,
            "CN": self.connections,
            "CP": self.stock_parts,
            "SF": self.safety_rules,
            "FR": self.functional_rules,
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
        for o in self.options.values():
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
        for sp in self.materials.species:
            if sp.e_mpa is None or sp.density_kg_m3 is None or sp.fm_k_mpa is None:
                errors.append(f"species {sp.id}: needs e_mpa, density_kg_m3 and fm_k_mpa for the checks")
        for t in self.materials.tiers:
            for role, names in t.species.items():
                for name in names:
                    if name not in species:
                        errors.append(f"tier {t.id}: unknown species {name} for {role}")
        controls = {"size_mark", "length_mm", "width_mm", "height_mm", "shelves", "leg_section_mm",
                    "leg_inset_mm", "drawers", "top_shape", "corner_radius_mm", "drawer_width_mm", "drawer_height_mm",
                    "columns"}
        for key in ("drivers", "settings"):
            for control in self.part_edits.get(key, []):
                if control not in controls:
                    errors.append(f"part_edits.yaml {key}: unknown control {control}")
        if not self._exists(self.materials.finish.stock):
            errors.append(f"finish: unknown stock {self.materials.finish.stock}")
        for f in self.materials.finishes:
            if not self._exists(f.stock):
                errors.append(f"finish {f.id}: unknown stock {f.stock}")
            if not any(i.component == f.component for shop in self.shops.values() for i in shop.items):
                errors.append(f"finish {f.id}: no shop lists the component {f.component}")
        for shop in self.shops.values():
            if not shop.hardware_only and shop.cut_service is None:
                errors.append(f"{shop.id}: a shop that sells wood needs a cut_service")
            for item in shop.items:
                if not self._exists(item.stock):
                    errors.append(f"{shop.id} {item.sku}: unknown stock {item.stock}")
                if item.species and item.species not in species:
                    errors.append(f"{shop.id} {item.sku}: unknown species {item.species}")
        errors.extend(self._check_checks())
        errors.extend(self._check_custom())
        errors.extend(self._check_walls())
        errors.extend(self._check_room())
        errors.extend(self._check_steps())
        return errors

    def wall(self, wall_id: str) -> dict:
        """A wall type from walls.yaml."""
        return next(w for w in self.walls.get("walls", []) if w["id"] == wall_id)

    def shelf_load(self, load_id: str) -> dict:
        """What goes on a wall piece's shelves, from walls.yaml."""
        return next(x for x in self.walls.get("loads", []) if x["id"] == load_id)

    def _check_walls(self) -> list[str]:
        """walls.yaml: every plug and screw is sold somewhere, and connections name only known walls."""
        errors: list[str] = []
        w = self.walls
        sold = {i.component for shop in self.shops.values() for i in shop.items if i.component}
        ids = {x["id"] for x in w.get("walls", [])}
        for wall in w.get("walls", []):
            if wall["plug"]["component"] not in sold:
                errors.append(f"walls.yaml {wall['id']}: no shop sells the plug {wall['plug']['component']}")
            if not any(sc["d_mm"] == wall["screw_d_mm"] for sc in w.get("screws", [])):
                errors.append(f"walls.yaml {wall['id']}: no screw {wall['screw_d_mm']} mm across in screws")
        for sc in w.get("screws", []):
            if sc["component"] not in sold:
                errors.append(f"walls.yaml screws: no shop sells {sc['component']}")
        for c in self.connections.values():
            for ref in c.params.get("walls", []):
                if ref not in ids:
                    errors.append(f"{c.id}: params.walls names an unknown wall {ref}")
        return errors

    def _check_room(self) -> list[str]:
        """room.yaml: defaults inside the limits, known floors, paints, places, species and families."""
        r = self.room
        if not r:
            return []
        errors: list[str] = []
        species = {s.id for s in self.materials.species}
        floors = {f["id"] for f in r.get("floors", [])}
        walls = {w["id"] for w in r.get("walls", [])}
        places = {p["id"] for p in r.get("places", [])}
        families = {p.family for p in self.products.values()} | {"wall"}  # wall: shelves that hang on the wall
        d = r.get("default", {})
        for key, (lo, hi) in r.get("limits", {}).items():
            if not lo < hi or not lo <= d.get(key, lo) <= hi:
                errors.append(f"room.yaml: default {key} {d.get(key)} outside {lo}..{hi}")
        if d.get("floor") not in floors:
            errors.append(f"room.yaml: default floor {d.get('floor')} is not a floor")
        if d.get("walls") not in walls:
            errors.append(f"room.yaml: default walls {d.get('walls')} is not a paint")
        for f in r.get("floors", []):
            if f.get("kind") == "planks" and f.get("species") not in species:
                errors.append(f"room.yaml: floor {f['id']} has unknown species {f.get('species')}")
        for key in ("place_by_product", "place_by_family"):
            for k, v in r.get(key, {}).items():
                if v not in places:
                    errors.append(f"room.yaml: {key} {k}: unknown place {v}")
        fit = r.get("fit", {})
        for k in [*fit.get("clearance_by_family", {}), *fit.get("tip_up_families", []), *r.get("place_by_family", {})]:
            if k not in families:
                errors.append(f"room.yaml: unknown family {k}")
        return errors

    def _check_steps(self) -> list[str]:
        """steps.yaml: known kinds, and fields and joints that some style really has."""
        steps = self.steps.get("steps", [])
        if not self.steps:
            return []
        errors: list[str] = []
        kinds = {"styles", "marks", "presets", "count", "around", "choice", "switch", "tiers", "finishes",
                 "shapes", "fittings", "drawer_sides", "thickness"}
        needs_field = {"count", "around", "choice", "switch"}
        designs = [o.design for o in self.options.values() if o.design is not None]
        controls = {c for d in designs for c in d.controls}
        joints = {j for d in designs for j in d.joints}
        ids = [st.get("id") for st in steps]
        if len(steps) < 2 or len(set(ids)) != len(ids) or not all(ids):
            errors.append("steps.yaml: at least two steps, each with its own id")
        for st in steps:
            where = f"steps.yaml {st.get('id')}"
            if not st.get("title"):
                errors.append(f"{where}: no title")
            for s in st.get("sets", []):
                kind = s.get("kind")
                if kind not in kinds:
                    errors.append(f"{where}: unknown kind {kind}")
                    continue
                if not s.get("question"):
                    errors.append(f"{where} {kind}: no question")
                if kind in needs_field and s.get("field") not in controls:
                    errors.append(f"{where} {kind}: no style has the control {s.get('field')}")
                if kind in ("count", "around") and not any(s.get("field") in d.limits for d in designs):
                    errors.append(f"{where} {kind}: no style has limits for {s.get('field')}")
                if kind == "around" and "{n}" not in s.get("label", ""):
                    errors.append(f"{where} {kind}: label needs {{n}}")
                if kind == "fittings" and s.get("joint") not in joints:
                    errors.append(f"{where} fittings: no style has the joint {s.get('joint')}")
                if kind == "thickness" and not any(d.roles[r].thickness_choice_mm for d in designs
                                                   for r in s.get("roles", []) if r in d.roles):
                    errors.append(f"{where} thickness: no style lets any of {s.get('roles')} take another thickness")
                for key in ("needs", "without"):
                    if s.get(key) and s[key] not in controls:
                        errors.append(f"{where} {kind}: {key} names an unknown control {s[key]}")
        return errors

    def _check_custom(self) -> list[str]:
        """custom_parts.yaml: stock, connections and components it names must exist."""
        errors: list[str] = []
        c = self.custom_parts
        if not c:
            return errors
        for kind, m in c.get("materials", {}).items():
            for ref in m.get("stock", []):
                if ref not in self.stock_parts:
                    errors.append(f"custom_parts.materials.{kind}: unknown stock {ref}")
        for cid, conn in c.get("connections", {}).items():
            if cid not in self.connections:
                errors.append(f"custom_parts.connections: unknown connection {cid}")
                continue
            components = {h.component for h in self.connections[cid].hardware}
            if conn.get("unit") and conn["unit"] not in components:
                errors.append(f"custom_parts.connections.{cid}: {cid} has no component {conn['unit']}")
        return errors

    def _check_checks(self) -> list[str]:
        errors: list[str] = []
        c = self.checks
        for key, entry in c.items():
            if isinstance(entry, dict) and "rule" in entry and not self._exists(entry["rule"]):
                errors.append(f"checks.{key}: unknown rule {entry['rule']}")
        for ref in c.get("sit_on", {}).get("blocked_connections", []):
            if not self._exists(ref):
                errors.append(f"checks.sit_on: unknown connection {ref}")
        for ref in c.get("sway", {}).get("joint_stiffness_knm_per_rad", {}):
            if not self._exists(ref):
                errors.append(f"checks.sway: unknown connection {ref}")
        for ref in c.get("rough_stock", {}).get("stock", []):
            if not self._exists(ref):
                errors.append(f"checks.rough_stock: unknown stock {ref}")
        for key in ("lean", "sit_on", "knee_room", "top_sag", "shelf_sag", "sway", "storage", "edges",
                    "holes", "screws", "finish", "rough_stock", "age", "drawer_tip", "moving_gaps"):
            if key not in c:
                errors.append(f"checks: missing section {key}")
        for product, edges in (c.get("knee_room", {}).get("sitting_edges") or {}).items():
            if product not in self.products:
                errors.append(f"checks.knee_room.sitting_edges: unknown product {product}")
            for e in edges:
                if e not in ("front", "back", "left", "right"):
                    errors.append(f"checks.knee_room.sitting_edges: {product} has an unknown edge {e}")
        return errors

    def _check_design(self, o: DesignOption) -> list[str]:
        errors: list[str] = []
        d = o.design
        assert d is not None
        if d.generator not in o.structures:
            errors.append(f"{o.id}: generator {d.generator} is not one of the option's structures")
        tier_roles = {r for t in self.materials.tiers for r in t.species}
        for role, spec in d.roles.items():
            for ref in spec.stock:
                if ref not in o.stock_parts:
                    errors.append(f"{o.id}: role {role} uses {ref}, not in the option's stock_parts")
            if not spec.species and (spec.tier_role or role) not in tier_roles:
                errors.append(f"{o.id}: role {role} has no species in the material tiers (set tier_role)")
        for name in d.alternatives:
            if name not in d.joints:
                errors.append(f"{o.id}: alternatives for unknown joint {name}")
        joints = [(name, j) for name, j in d.joints.items()]
        joints += [(name, j) for name, alts in d.alternatives.items() for j in alts]
        for name, joint in joints:
            if joint.connection not in o.connections:
                errors.append(f"{o.id}: joint {name} uses {joint.connection}, not in the option's connections")
                continue
            if name not in self.joint_labels:
                errors.append(f"{o.id}: joint {name} has no label in preferences.yaml joint_labels")
            components = {h.component for h in self.connections[joint.connection].hardware}
            for comp in joint.qty:
                if comp not in components:
                    errors.append(f"{o.id}: joint {name} overrides {comp}, which {joint.connection} does not use")
        if d.height_from != "free" and not d.size_marks:
            errors.append(f"{o.id}: needs size marks to take its height from")
        for mark in d.size_marks:
            try:
                self.heights(mark, d)
            except (KeyError, ValueError):
                errors.append(f"{o.id}: size mark {mark} has no verified heights")
        for mark in d.height_overrides:
            if mark not in d.size_marks:
                errors.append(f"{o.id}: height override for size mark {mark}, which it does not offer")
        for control in d.controls:
            if control not in {"size_mark", "length_mm", "width_mm", "height_mm", "shelves",
                               "leg_section_mm", "leg_inset_mm", "sit_on", "drawers", "fronts",
                               "top_shape", "corner_radius_mm", "drawer_width_mm", "drawer_height_mm",
                               "drawer_align", "drawer_insert", "drawer_depth_mm", "drawer_banks",
                               "compartments_mm", "tray", "tray_compartments",
                               "rim_height_mm", "columns", "inside", "headboard", "finish", "wall",
                               "mount_height_mm", "supports", "shelf_load"}:
                errors.append(f"{o.id}: unknown control {control}")
        if "tray" in d.controls:
            # a play tray (generators/tray.py) needs its kinds, its part roles and its two joints
            kinds = d.params.get("tray", {}).get("kinds", {})
            if set(kinds) != {"none", "rim", "lid"}:
                errors.append(f"{o.id}: params.tray.kinds must be none, rim and lid")
            for role in ("rim", "lid", "lid_blocks"):
                if role not in d.roles:
                    errors.append(f"{o.id}: a play tray needs the role {role}")
            for joint in ("tray_fixing", "tray_lid"):
                if joint not in d.joints:
                    errors.append(f"{o.id}: a play tray needs the joint {joint}")
        if ("top_shape" in d.controls) != bool(d.shapes):
            errors.append(f"{o.id}: the top_shape control and the shapes list go together")
        if "columns" in d.controls:
            if "columns" not in d.limits:
                errors.append(f"{o.id}: the columns control needs a columns limit")
            if "divider" not in d.joints:
                errors.append(f"{o.id}: columns need the joint divider")
        if "inside" in d.controls:
            if "fronts" not in d.controls:
                errors.append(f"{o.id}: shelves behind doors need the fronts control")
            if "clothes_rail" not in d.joints:
                errors.append(f"{o.id}: the inside control needs the joint clothes_rail")
        if "fronts" in d.controls:
            kinds = d.params.get("fronts", {}).get("kinds", {})
            if "open" not in kinds:
                errors.append(f"{o.id}: params.fronts.kinds needs 'open'")
            for kind, k in kinds.items():
                if kind not in FRONT_KINDS:
                    errors.append(f"{o.id}: unknown front kind {kind} (known: {', '.join(FRONT_KINDS)})")
                if k.get("joint") and k["joint"] not in d.joints:
                    errors.append(f"{o.id}: front {kind} uses joint {k['joint']}, which the design does not define")
            if "shelves" not in d.limits:
                errors.append(f"{o.id}: fronts go in compartments, so the design needs a shelves limit")
            for f in d.defaults.get("fronts", []):
                if f not in kinds:
                    errors.append(f"{o.id}: default front {f} is not one of its kinds")
        names = self.part_edits.get("roles", {})
        for role in d.roles:
            if self.part_edits and role not in names:
                errors.append(f"{o.id}: role {role} has no name in part_edits.yaml roles")
        return errors

    def species_name(self, species_id: str) -> str:
        for s in self.materials.species:
            if s.id == species_id:
                return s.name
        return species_id

    def species(self, species_id: str):
        return next(s for s in self.materials.species if s.id == species_id)

    def heights(self, size_mark: int, template: DesignTemplate | None = None) -> tuple[int, int]:
        """Return (seat_height_mm, table_height_mm) for a size mark, with the product's override if any."""
        if template is not None and size_mark in template.height_overrides:
            h = template.height_overrides[size_mark]
            return h.seat_height_mm, h.table_height_mm
        m = self.size_marks[size_mark]
        if m.seat_height_mm is None or m.table_height_mm is None:
            raise ValueError(f"Size mark {size_mark} has no verified heights yet")
        return m.seat_height_mm, m.table_height_mm
