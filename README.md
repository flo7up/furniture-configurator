# furniture-configurator

Parametric furniture configurator. Designs are composed from a catalog of furniture design patterns and built only from standard parts available at a Baumarkt or online shop. First product: a kids' play table.

The web designer shows the table in 3D as you change it, prices it at three solid-wood cost levels, lists what to buy at the shop, and walks through the build step by step with a printable manual. Designs can be saved in the browser, shared as a link or downloaded as a file.

## Quickstart

```bash
uv sync --extra dev --extra api
uv run fc validate          # load the catalog, check all cross-references
uv run fc list structures   # list a layer: structures | connections | parts | safety | options
uv run fc show ST-01        # show one entry
uv run pytest
```

### Design a table

```bash
uv run fc design PT-A --size-mark 2 --top 800x600 --tier premium   # parts, joints, shopping list, cost levels
uv run fc design PT-B --tier essential --json                      # the same as JSON (what the web app reads)
uv run fc manual PT-A --size-mark 3                                # build manual as Markdown
```

### Web designer

```bash
cd web && npm install && npm run build && cd ..
uv run fc serve             # http://127.0.0.1:8000, serves the API and the built app
```

For frontend work run `uv run fc serve` and `cd web && npm run dev` side by side; Vite (port 5173) proxies `/api` to port 8000.

## Layout

```
catalog/            Pattern library (source of truth), one YAML per layer
  structures.yaml       ST  how a piece stands up
  connections.yaml      CN  joints and shop-bought hardware
  stock_parts.yaml      CP  standard boards, timber, fittings, services
  safety_rules.yaml     SF  child-safety rules
  ergonomics.yaml       EN 1729-1 size marks + FR functional rules
  play_table_options.yaml  PT first play-table compositions, each with a `design` block for its generator
  materials.yaml        species and the three cost levels (Essential, Select, Premium)
  shops/hornbach-ch.yaml  dated SKU and price table for one shop
  repos.yaml            RP existing projects assessed for reuse
src/furniture_configurator/   models, catalog loader, CLI
  generators/           parametric builders per structure (ST-01 frame, ST-02 direct legs)
  materials.py          pick a species and stock size per part for a cost level
  purchase.py           shopping list: timber packed onto stock lengths with saw kerf, boards, hardware packs, oil
  instructions.py       build manual steps with hints for the 3D step view
  design.py, api.py     one design end to end; FastAPI app
web/                          React + three.js designer (Vite)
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
