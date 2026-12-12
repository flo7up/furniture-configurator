# Build plan

Status (2026-12-12): M0 and M1 done. First versions of M3 (shop list), M5 (build manual) and M6 (web designer) pulled forward so the design can be seen and priced. Next: M2 checks engine, which then gates the build outputs.

## Goal

A configurator that turns a few inputs (furniture type, child size, dimensions) into a design that can be built from standard Baumarkt parts: parts list, cut list for the shop's cutting service, hardware list, drilling drawings, assembly steps and a 3D preview. Every design passes the child-safety and ergonomics checks before any output is produced. First product: a kids' play table.

## Hard rules

1. **Standard parts only.** Every part is a stock item (`CP-xx`) or a straight cut from one. Fabrication stays within tool tiers T0/T1 (shop cut-to-size, drill/driver, jigsaw, dowel or pocket jig). No CNC, no laser.
2. **Checks gate output.** A design that fails any `SF-xx` or `FR-xx` rule produces a failure report, not build files.
3. **Patterns are data, generators are code.** The catalog lives in `catalog/*.yaml`. Code reads IDs from it and never hard-codes part sizes or thresholds.
4. **No compliance claims.** Thresholds come from secondary sources until the standards are bought. Outputs say "checked against project rules", never "EN compliant".

## Architecture

```
catalog/*.yaml ──► DesignSpec ──► Generator (per ST pattern) ──► Assembly
 (ST CN CP SF FR)   (user inputs)                                 (parts + joints)
                                                                     │
                                         ┌───────────────────────────┤
                                         ▼                           ▼
                                   Checks engine               Outputs
                                   - stability (tip-over)      - BOM + shop list
                                   - ergonomics (FR, EN 1729)  - cut plan per stock board
                                   - safety (SF holes, gaps,   - 3D model (STEP/GLB)
                                     edges, zones)             - drilling drawings (PDF/SVG)
                                   - stock fit                 - assembly steps
```

### Core data model

| Object | Holds |
|---|---|
| `DesignSpec` | structure ID, size mark, outer dimensions, material choices, options (e.g. sit-on top) |
| `Part` | name, stock ref (`CP-xx`), length x width x thickness, grain direction, edge treatment, features (holes with Ø, depth, position) |
| `Joint` | connection ref (`CN-xx`), the parts it joins, position, hardware quantities |
| `Assembly` | parts + joints; the single object every check and output reads |
| `CheckResult` | rule ID, pass/fail, measured value, threshold, source |

### Modules (`src/furniture_configurator/`)

| Module | Purpose | Status |
|---|---|---|
| `models.py`, `catalog.py`, `cli.py` | Catalog models, loading, cross-reference check, CLI | Done |
| `spec.py`, `assembly.py` | DesignSpec, Part, Joint, Assembly | Done |
| `generators/st01_frame.py`, `st02_direct_legs.py` | Parametric builders for the first play-table options | Done |
| `joints/` | Per `CN-xx`: hardware count and drilling features | Replaced by data: `hardware` and `params` on each connection in `connections.yaml`; generators place joints |
| `materials.py` | Species and stock size per part for a cost level (`materials.yaml`) | Done |
| `checks/` | `stability.py`, `ergonomics.py`, `safety.py`, `stock_fit.py` | M2 (stock fit done inside `materials.py`) |
| `purchase.py` | Shop list: 1D first-fit-decreasing packing of timber with kerf, one board per top, hardware packs, oil by area | First version (M3) |
| `cutplan.py` | Guillotine packing onto stock boards for several board parts | M3 |
| `geometry.py`, `drawings.py` | build123d model, GLB/STEP export, 1:1 drilling templates | M4 (the viewer draws parts as rounded boxes from the assembly for now) |
| `instructions.py` | Assembly steps per structure with 3D view hints | First version (M5) |
| `design.py`, `api.py`, `web/` | FastAPI backend, React + three.js (react-three-fiber) designer | First version (M6) |

## Milestones

Size: S = an evening, M = a weekend, L = several weekends.

| # | Milestone | Deliverable | Done when | Size |
|---|---|---|---|---|
| M0 | Foundation | Repo, catalog YAML from the Sheet, typed models, reference check, tests | `fc validate` passes | Done |
| M1 | Play-table vertical slice (CLI) | `fc design PT-A --size-mark 2 --top 800x600` prints parts, hardware and cut list | Output matches a hand calculation; every part maps to a `CP-xx` | M |
| M2 | Checks engine | Stability (static tip-over at the worst edge), knee clearance, heights per size mark, encodable SF rules, stock fit | Failing designs are blocked with a readable report; unit test per rule | M |
| M3 | Cut plan + shop list | Guillotine packing (rectpack) onto stock boards incl. kerf; SKU table for Swiss shops; CSV/PDF for the cutting service | Plan fits the bought boards with offcut shown; dated SKU table | M |
| M4 | 3D + drawings | build123d model, GLB for the viewer, STEP, 1:1 drilling templates | Template printed at 100% matches the real part | L |
| M5 | Assembly instructions | Step list derived from joints and part order | A second person can build from it without help | M |
| M6 | Web configurator | FastAPI + 3D viewer; size-mark and dimension controls; live check results | Change a value, see model, BOM and checks update | L |
| M7 | First real build | Buy parts, build, load and tip test, record findings | Findings fed back into rules and parameters | M |
| M8 | More patterns | Stools and benches (ST-04 box, ST-16 flip cube), ST-03 slab-end bench table | Each new pattern passes M2 checks and has a build | L |

### What the first web version does (2026-12-12)

- **Live 3D preview** of the exact parts the generator produces: solid-wood textures per species, assembled and exploded views, dimension lines, a stool at the matching seat height, hover for part size and stock.
- **Cost levels.** Every design is priced at Essential (spruce), Select (beech top, spruce base) and Premium (oak where stocked). A level that cannot be built from stock is shown as unavailable with the reason; a level that falls back to another species says so.
- **Shopping list** per shop with article numbers and dated indicative prices (`catalog/shops/hornbach-ch.yaml`), CSV export and a cut list for the shop's cutting service. Items without a mapped article are listed without a price.
- **Build guide** with one 3D view per step and a printable manual (browser print to PDF).
- **Saving.** Autosaved draft, named designs in the browser with thumbnails, share links that carry the whole design, design files to download and import.
- **Not yet:** the M2 checks. The guide says so and builds the project's SF rules into the step text; it does not claim the design passed checks.

### M1 detail (done)

1. `spec.py`: `DesignSpec` with validation against the catalog (structure exists, size mark has heights).
2. `assembly.py`: `Part`, `Joint`, `Assembly`; parts carry `CP-xx` refs.
3. `generators/st01_frame.py` (PT-A): legs `CP-07`, aprons `CP-10`, top `CP-02`; leg length = table height − top thickness; apron length from top size, leg inset and leg section.
4. `generators/st02_direct_legs.py` (PT-B): top `CP-02`, legs `CP-06`, plates `CP-18`.
5. `joints/cn05.py`, `cn07.py`, `cn08.py`, `cn11.py`: hardware per joint.
6. `fc design` command printing parts, hardware and a naive cut list.
7. Tests: leg length and apron length for size marks 1-3; hardware counts.

### Stability check (M2) approach

Static tipping about the leg line nearest the load: tipping moment of the load applied at the top's edge vs. restoring moment of the table's own weight about the same line. Load cases: child leaning on the edge (sit-at) and child sitting on the edge (sit-on). Load values are parameters until taken from EN 1729-2 / EN 17191 test methods.

## Reuse

| Project | How we use it | Licence note |
|---|---|---|
| build123d | Geometry, STEP/STL export | Apache 2.0 |
| rectpack | Cut plan (Guillotine variant matches panel-saw cuts) | Check before release |
| COMPAS Timber | Model: choose joints by topology (L, T, X) | Check; ideas only |
| FreeCAD Woodworking | Desktop check of exported STEP files | MIT; external tool |
| OpenCutList, Boxes.py | UX and parameter ideas only | GPL; no code reuse |

Keep the core free of GPL dependencies so the licence decision stays open.

## Open decisions

1. **Sit at or sit on?** Do children sit at the table on stools/benches, or also sit and climb on the top? Sitting on the top turns it into a seat for load and tip checks and rules out PT-B.
2. **Target size mark(s).** Sets heights and which options make sense (PT-D covers several).
3. **Shops.** Which Swiss shops to map first (Hornbach, Jumbo, Bauhaus, OBI) for SKUs and cut service. Hornbach CH is mapped first (prices retrieved 2026-12-12); corner brackets, tabletop clips and screws still need articles, and the cut service's kerf and minimum piece size are assumptions.
4. **Standards.** Buy EN 17191, EN 1729-1/-2 and CEN/TR 17202 to replace secondary-source thresholds and get test loads.
5. **Source of truth.** Proposed: YAML in this repo; the Sheet becomes a view regenerated from it.
6. **Licence and visibility** of the repo.

## Risks

| Risk | Mitigation |
|---|---|
| Thresholds from secondary sources | Rule 4; buy standards before M7 |
| Shop assortments change | SKU table dated and versioned; parts referenced by generic `CP-xx`, not SKU |
| Knock-down joints loosen | Prefer CN-05/CN-06 in load paths (SF-14); re-tighten note in instructions |
| Solid-wood tops move with humidity | CN-11 clips on ST-01; slotted holes on mounting plates |
| Size mark 0 heights unknown | `Catalog.heights(0)` raises until verified |
