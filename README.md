# furniture-configurator

Parametric furniture configurator. Designs are composed from a catalog of furniture design patterns and built only from standard parts available at a Baumarkt or online shop. Products: play tables, desks, benches and open shelves in solid wood.

Describe what you want to build in the chat, and a design team of Claude agents builds it with the configurator's own tools while you watch it in 3D: every design is checked for tipping, sag, sway and knee room, priced at three solid-wood cost levels, turned into a shopping list for Swiss DIY stores and a step-by-step build guide with a printable manual. The same controls are there to adjust it by hand. Designs can be saved in the browser, shared as a link or downloaded as a file.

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

### Chat design assistant

The chat needs Claude API credentials on the machine that runs `fc serve`:

```bash
ant auth login                      # or: export ANTHROPIC_API_KEY=...
uv run fc serve
```

- Model: `claude-opus-5-5` by default; set `FC_MODEL` to use another (and `FC_TEAM_MODEL` for the reviewer and specialists only).
- `FC_ASSISTANT=0` turns the chat off; the designer then opens with its controls.
- Server-side fallbacks are enabled: if the model declines a request, the API re-runs it on its recommended fallback model.
- Each message costs API tokens: the lead designer plus, when it asks for a review, up to three reviewer rounds and three specialists.
- Tests never call the API: `tests/test_assistant.py` answers every request from a local mock.

## Layout

```
catalog/            Pattern library (source of truth), one YAML per layer
  structures.yaml       ST  how a piece stands up
  connections.yaml      CN  joints and shop-bought hardware
  stock_parts.yaml      CP  standard boards, timber, fittings, services
  safety_rules.yaml     SF  child-safety rules
  ergonomics.yaml       EN 1729-1 size marks + FR functional rules
  products.yaml         the products (play table, desk, bench, shelf)
  *_options.yaml        styles per product, each with a `design` block for its generator
  checks.yaml           loads and limits for the checks engine
  materials.yaml        species and the three cost levels (Essential, Select, Premium)
  shops/*.yaml          dated SKU and price tables (Hornbach CH, OBI CH)
  repos.yaml            RP existing projects assessed for reuse
src/furniture_configurator/   models, catalog loader, CLI
  generators/           parametric builders per structure (ST-01 frame, ST-02 direct legs)
  materials.py          pick a species and stock size per part for a cost level
  purchase.py           shopping list: timber packed onto stock lengths with saw kerf, boards, hardware packs, oil
  instructions.py       build manual steps with hints for the 3D step view
  checks.py             tip-over, knee room, sag and sway checks (limits in catalog/checks.yaml)
  design.py, api.py     one design end to end; FastAPI app
  assistant/            chat design assistant: tools for Claude, reviewer and specialists, the lead designer's loop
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
