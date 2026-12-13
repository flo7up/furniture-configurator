# Solid wood designer

Describe a piece of furniture in plain words, and a team of Claude agents designs it in solid wood while you
watch it take shape in 3D. Every design is checked for tipping, sag, sway and knee room, priced at three
solid-wood cost levels, turned into a shopping list for Swiss DIY stores, and comes with a step-by-step build
guide and a printable manual. Every part is a standard board or length of timber from a Baumarkt, cut to size
by the store's saw service, so the pieces can be built at home with a drill and a saw.

![The design team builds a desk from one sentence in the chat](docs/images/chat.jpg)

Products: play tables (plain, round or oval, with a rim, compartments and a lift-off lid), desks, dining and
coffee tables, stools, benches (open or with storage under the seat), shelves (open or with doors, drawers
and flaps), cabinets in columns (sideboard, dresser, nightstand, wardrobe) and beds. The chat can also add
parts it designs itself, saw openings, place three, five or more legs, and work from a photo or a sketch.
When there is a choice to make (handles, finishes, leg layouts, drawer inserts and so on), it shows the
options as small cards with a picture of your own piece rendered in 3D; a tap puts one into the design and a
second tap takes it back.

Under the hood it is a parametric configurator: designs are composed from a catalog of furniture design
patterns (`catalog/*.yaml`), and the chat drives the same tools that the controls use, so everything it
builds can also be adjusted by hand. Designs can be saved in the browser, shared as a link or downloaded
as a file.

| | |
|---|---|
| ![Round play table on five legs, with the Adjust panel](docs/images/round-five-legs.jpg) | ![Desk with drawers at both ends, opened in 3D](docs/images/drawers-open.jpg) |
| Adjust by hand: a round play table on five legs | Drawers with dividers, opened in 3D |
| ![Finishes and three solid-wood cost levels](docs/images/cost-levels.jpg) | ![The build guide follows the step in the 3D view](docs/images/build-guide.jpg) |
| Finishes and three cost levels, priced from real shop listings | A build guide written for this exact design |

> **Status:** a working prototype. Thresholds come from secondary sources and prices are dated snapshots; see
> [Safety and limits](#safety-and-limits) before building anything.

## Quickstart

You need Python 3.10 or newer with [uv](https://docs.astral.sh/uv/), and Node.js 20.19 or newer for the web app.

```bash
git clone https://github.com/flo7up/furniture-configurator.git
cd furniture-configurator
uv sync --extra dev --extra api
cd web && npm install && npm run build && cd ..
uv run fc serve             # http://127.0.0.1:8000, serves the API and the built app
```

Without Claude credentials the designer opens with its controls, and the chat explains how to switch it on.

For frontend work run `uv run fc serve` and `cd web && npm run dev` side by side; Vite (port 5173) proxies
`/api` to port 8000.

### Command line

```bash
uv run fc validate          # load the catalog, check all cross-references
uv run fc list structures   # list a layer: structures | connections | parts | safety | options
uv run fc show ST-01        # show one entry
uv run fc design PT-A --size-mark 2 --top 800x600 --tier premium   # parts, joints, shopping list, cost levels
uv run fc design PT-B --tier essential --json                      # the same as JSON (what the web app reads)
uv run fc manual PT-A --size-mark 3                                # build manual as Markdown
uv run pytest
```

## Chat design assistant

The chat needs Claude on the machine that runs `fc serve`, either through the Claude API or through
Microsoft Foundry.

```bash
export ANTHROPIC_API_KEY=...        # or: ant auth login
uv run fc serve
```

For Microsoft Foundry, install the `azure` extra (`uv sync --extra api --extra azure`) and set
`ANTHROPIC_FOUNDRY_RESOURCE` to your Foundry resource name; credentials come from `ANTHROPIC_FOUNDRY_API_KEY`
or from Microsoft Entra ID (`az login`, or a managed identity in Azure). The model names are then deployment
names in that resource. See `src/furniture_configurator/provider.py`.

- Model: `claude-opus-5-5` by default; set `FC_MODEL` to use another (and `FC_TEAM_MODEL` for the reviewer
  and specialists only).
- `FC_ASSISTANT=0` turns the chat off; the designer then opens with its controls.
- On the Claude API, server-side fallbacks are enabled: if the model declines a request, the API re-runs it
  on its recommended fallback model.
- Each message costs API tokens: the lead designer plus, when it asks for a review, up to three reviewer
  rounds and three specialists (about US$0.15 to 0.20 for a design turn).
- Tests never call the API: `tests/test_assistant.py` answers every request from a local mock.

### Configuration

All settings are environment variables; none are needed for a local run.

| Variable | What it does |
|---|---|
| `ANTHROPIC_API_KEY` | Claude API key (or sign in with `ant auth login`) |
| `ANTHROPIC_FOUNDRY_RESOURCE`, `ANTHROPIC_FOUNDRY_BASE_URL`, `ANTHROPIC_FOUNDRY_API_KEY` | use Claude through Microsoft Foundry instead |
| `FC_MODEL`, `FC_TEAM_MODEL`, `FC_GRADER_MODEL` | models for the lead designer, the team and the grader |
| `FC_ASSISTANT=0` | turn the chat off |
| `FC_RECORD=0` | store no conversations and hide the rating controls |
| `FC_DATA_DIR` | where the quality database and the spend ledger live (default `data/`) |
| `FC_CRITERIA`, `FC_CASES` | other files for the eval criteria and cases |
| `FC_OWNER_KEY` | key for owner actions on the Quality page; set it whenever other machines can reach the server |
| `FC_AUTOGRADE=1` | have Claude grade every new reply in the background (costs API credits) |
| `FC_ACCESS_CODE` | visitors must enter this code first (for a public demo) |
| `FC_ACCESS_SCOPE=chat` | only the chat and the Quality page need the access code; the designer is open to everyone |
| `FC_ACCESS_HELP_URL` | where visitors can ask for an access code (a link next to the locked chat) |
| `FC_VERIFY_META` | site-ownership `<meta>` tags for the page, as `name=content` pairs separated by commas |
| `FC_DAILY_BUDGET_USD` | pause the chat for the rest of the UTC day once estimated Claude spend reaches it |
| `FC_CHAT_PER_HOUR` | chat turns per visitor per hour |
| `FC_TRUST_PROXY=1` | take the visitor's address from `X-Forwarded-For` behind a reverse proxy |

Keep keys and codes in your shell or your host's secret store; `.env` files are ignored by git.

### Hosting a demo

`Dockerfile` builds one container with the web app and the API on port 8000; mount persistent storage on
`/data`. [deploy/azure.md](deploy/azure.md) describes one way to run it on Azure Container Apps with Claude
through Microsoft Foundry, scaled to zero, behind an access code and a daily spend cap.

## Feedback and evals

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
  fixes.py              one-tap ways out of a failed check: single changes that are built and pass (/api/design/fixes)
  design.py, api.py     one design end to end; FastAPI app
  assistant/            chat design assistant: tools for Claude, reviewer and specialists, the lead designer's loop
  evals/                feedback store, criteria, Claude grader, regression suite, `fc eval`
  quality_api.py        /api/quality: ratings, criteria, generations, eval runs (owner only)
evals/                        criteria.yaml (what a good generation is), cases.yaml (regression briefs)
data/                         quality.sqlite3, generations and ratings (not in git)
web/                          React + three.js designer (Vite)
scripts/import_sheet.py       regenerate catalog YAML from the research Sheet export (.xlsx)
scripts/render_gallery.js     draw the start gallery's pictures (web/public/gallery) with the app's own 3D view
docs/PLAN.md                  architecture, milestones, open decisions
docs/RESEARCH.md              sources and the research Sheet
docs/images/                  screenshots for this README
deploy/                       container entry point and the Azure guide
tests/
```

## Hard rules

- Every part is a stock item (`CP-xx`) or a straight cut from one; tools limited to tiers T0/T1.
- A design that fails a safety (`SF`) or functional (`FR`) rule produces no build files.
- No "EN compliant" claims: thresholds are from secondary sources until the standards are bought.

See [docs/PLAN.md](docs/PLAN.md) for the architecture, milestones and open decisions.

## Safety and limits

- The checks are a design aid, not a certification. Every design is "checked against project rules"; the
  thresholds come from secondary sources (see [docs/RESEARCH.md](docs/RESEARCH.md)), not from the standards
  themselves. Have furniture for children checked by someone qualified, and build at your own risk.
- Prices and SKUs in `catalog/shops/` are dated snapshots of public listings and will drift. This project
  is not affiliated with or endorsed by Hornbach, OBI or any other store named in it; their names are used
  only to identify where a part can be bought.
- Answers from the design assistant come from a language model and can be wrong; the checks run on every
  design it makes, but read the build guide with care.

## Contributing

Issues and pull requests are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). To report a security problem,
see [SECURITY.md](SECURITY.md).

## License

[MIT](LICENSE)
