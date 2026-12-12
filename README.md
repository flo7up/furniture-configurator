# furniture-configurator

Parametric furniture configurator. Designs are composed from a catalog of furniture design patterns and built only from standard parts available at a Baumarkt or online shop. First product: a kids' play table.

## Quickstart

```bash
uv sync --extra dev
uv run fc validate          # load the catalog, check all cross-references
uv run fc list structures   # list a layer: structures | connections | parts | safety | options
uv run fc show ST-01        # show one entry
uv run pytest
```

## Layout

```
catalog/            Pattern library (source of truth), one YAML per layer
  structures.yaml       ST  how a piece stands up
  connections.yaml      CN  joints and shop-bought hardware
  stock_parts.yaml      CP  standard boards, timber, fittings, services
  safety_rules.yaml     SF  child-safety rules
  ergonomics.yaml       EN 1729-1 size marks + FR functional rules
  play_table_options.yaml  PT first play-table compositions
  repos.yaml            RP existing projects assessed for reuse
src/furniture_configurator/   models, catalog loader, CLI
scripts/import_sheet.py       regenerate catalog YAML from the research Sheet export (.xlsx)
docs/PLAN.md                  architecture, milestones, open decisions
docs/RESEARCH.md              sources and the research Sheet
tests/
```

## Hard rules

- Every part is a stock item (`CP-xx`) or a straight cut from one; tools limited to tiers T0/T1.
- A design that fails a safety (`SF`) or functional (`FR`) rule produces no build files.
- No "EN compliant" claims: thresholds are from secondary sources until the standards are bought.

See [docs/PLAN.md](docs/PLAN.md).
