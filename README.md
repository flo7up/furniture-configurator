# furniture-configurator

Parametric furniture configurator. Designs are composed from a catalog of furniture design patterns and built only from standard parts available at a Baumarkt or online shop. Products: play tables (plain, or with a rim, compartments and a lift-off lid), desks, benches (open or with storage under the seat) and shelves (open or with doors, drawers and flaps) in solid wood.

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

### Feedback and evals

Every chat reply is stored (the request, the reply, the design and every tool step) in `data/quality.sqlite3` on the machine that runs `fc serve`. Under each reply people can give a thumbs up or down, or "Rate in detail" against your criteria.

The owner opens **Quality** in the top bar (`/#/quality`):

- **Overview**: quality score from people and from Claude over 7, 30 or 90 days, share of good designs, and each criterion side by side.
- **Generations**: worst first; open one to see what the team did, rate it yourself, have Claude grade it, use it as an example of a good design, write a lesson ("For adults, desks are size mark 7 unless they say otherwise"), or add its brief to the eval suite. Examples and lessons go into the designer's instructions for every new chat.
- **Criteria**: what a good generation is. Name, question, scale, weight and what the lowest and highest points mean; saved as a new version in `evals/criteria.yaml`. Scores are recomputed with today's weights, so history stays comparable.
- **Eval runs**: runs the briefs in `evals/cases.yaml` through the designer, checks each result against the case's expectations and has Claude grade it; shows the score next to the run before and which cases newly fail.

```bash
uv run fc eval status            # have prompts, tools, examples or lessons changed since the last run?
uv run fc eval run --note "shorter replies"   # asks before spending API credits; --no-grade skips grading
uv run fc eval show              # the last run case by case, against the run before
uv run fc eval baseline          # save the last run as evals/baseline.json (checked by the tests)
```

- Owner: with no `FC_OWNER_KEY`, only requests from the same machine count as the owner. Set `FC_OWNER_KEY` when the server is reachable from other machines and enter the key once on the Quality page.
- `FC_RECORD=0` stores nothing and hides the rating controls; `FC_DATA_DIR` moves the database.
- `FC_AUTOGRADE=1` has Claude grade every new reply in the background (costs API credits; off by default). `FC_GRADER_MODEL` picks the grader's model.
- Conversations are stored on this machine only; nothing is sent anywhere except the Claude API calls the chat already makes.

## Layout

```
catalog/            Pattern library (source of truth), one YAML per layer
  structures.yaml       ST  how a piece stands up
  connections.yaml      CN  joints and shop-bought hardware (handles carry shape, finish and sizes)
  stock_parts.yaml      CP  standard boards, timber, fittings, services
  safety_rules.yaml     SF  child-safety rules
  ergonomics.yaml       EN 1729-1 size marks + FR functional rules
  products.yaml         the products (play table, desk, bench, shelf)
  *_options.yaml        styles per product, each with a `design` block for its generator
  checks.yaml           loads and limits for the checks engine
  preferences.yaml      build preferences (wooden joints, one store, no power tools, first build)
  part_edits.yaml       click-a-part pane: which inputs can drive a part, role names and why a group changes together
  custom_parts.yaml     own parts and openings the chat designs: stock, fixings, contact rules, opening sizes
  materials.yaml        species and the three cost levels (Essential, Select, Premium)
  shops/*.yaml          dated SKU and price tables (Hornbach CH, OBI CH)
  repos.yaml            RP existing projects assessed for reuse
src/furniture_configurator/   models, catalog loader, CLI
  generators/           parametric builders per structure (ST-01 frame, ST-02 direct legs, ST-04 shelf
                        and storage bench); fronts.py builds drawers, doors on cup hinges and flaps
                        (down or up) for any of them; tray.py adds a play tray (rim, compartments, lid)
                        to a table top; custom.py places the parts the chat designs itself and saws openings
  materials.py          pick a species and stock size per part for a cost level
  purchase.py           shopping list: timber packed onto stock lengths with saw kerf, boards, hardware packs, oil
  instructions.py       build manual steps with hints for the 3D step view
  checks.py             tip-over, knee and leg room, sag, sway, open-front, flap and lid checks, play tray
                        heights, lid weight and sag, own parts' loads and openings (limits in catalog/checks.yaml)
  preferences.py        build preferences and picked fittings: switch joints to the option's alternatives,
                        report what stays
  part_edits.py         click a part in 3D: its edits, the group a change reaches, suggestions, checked previews (/api/part)
  design.py, api.py     one design end to end; FastAPI app
  assistant/            chat design assistant: tools for Claude, reviewer and specialists, the lead designer's loop
  evals/                feedback store, criteria, Claude grader, regression suite, `fc eval`
  quality_api.py        /api/quality: ratings, criteria, generations, eval runs (owner only)
evals/                        criteria.yaml (what a good generation is), cases.yaml (regression briefs)
data/                         quality.sqlite3, generations and ratings (not in git)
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
