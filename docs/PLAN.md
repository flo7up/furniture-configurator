# Build plan

Status (2026-12-12): M0, M1 and M2 done; first versions of M3 (shop list and board packing for two Swiss shops), M5 (build manual), M6 (web designer) and M8 (desk, bench, shelf) are in. M9, the chat design assistant, and M10, feedback and evals, have their first versions: the person describes what they want, a team of Claude agents builds it with the configurator's own tools, and every reply can be rated against criteria the owner edits. Next: M7 (first real build).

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
| `checks.py`, `catalog/checks.yaml` | Tip-over when leaning and sitting on the edge, knee room, top and shelf sag, sideways sway; loads and limits are catalog data | Done (M2); stock fit is checked in `materials.py` |
| `purchase.py` | Shop list across shops: 1D packing of timber with kerf, two-stage guillotine packing of board parts, hardware packs, oil by area | Done (M3); PDF for the cutting service still open |
| `geometry.py`, `drawings.py` | build123d model, GLB/STEP export, 1:1 drilling templates | M4 (the viewer draws parts as rounded boxes from the assembly for now) |
| `instructions.py` | Assembly steps per structure with 3D view hints | First version (M5) |
| `design.py`, `api.py`, `web/` | FastAPI backend, React + three.js (react-three-fiber) designer | First version (M6) |
| `assistant/` | Chat design assistant: tools for Claude over the core (`tools.py`), reviewer and specialists (`team.py`), the lead designer's streamed loop (`agent.py`) | First version (M9) |
| `preferences.py`, `catalog/preferences.yaml` | Build preferences (wooden joints, one store, no power tools, first build): pick a joint's alternative connection, report what changed and what stays; fittings the person picks (`spec.hardware`) win over them | First version |
| `generators/fronts.py` | Moving fronts: drawers on bought or wooden runners, travel stop, doors on cup hinges, flaps that open down (piano hinge, stays, magnet) or up (cup hinges, spring stays), movers for the 3D view | Drawers, doors and flaps done |
| `generators/st04_chest.py` | Storage bench: a dowelled box under a seat lid, lift-off on cleats or hinged on a piano hinge with toy-box lid supports, hand holes that vent the box | First version |
| `part_edits.py`, `catalog/part_edits.yaml` | Click a part in 3D: which inputs drive its size, wood and front, found by what-if builds; the edits, the group a change reaches, suggestions, and a checked and priced preview of each answer (`POST /api/part`, `/api/part/preview`) | First version |
| `generators/tray.py` | Play tray on a table top: rim strips, compartments at the ends, a lid in two halves on blocks, the table built lower under a lid; added after the style's generator | First version |
| `generators/custom.py`, `catalog/custom_parts.yaml` | Own parts the chat designs (boxes anchored to other parts, stock, fixings that can be made with the part in place, loads) and openings sawn through boards | First version |
| `evals/`, `quality_api.py` | Feedback store (`store.py`), owner-edited criteria (`criteria.py`), Claude grader (`grader.py`), regression suite (`suite.py`), `fc eval` (`cli.py`), `/api/quality` | First version (M10) |

## Milestones

Size: S = an evening, M = a weekend, L = several weekends.

| # | Milestone | Deliverable | Done when | Size |
|---|---|---|---|---|
| M0 | Foundation | Repo, catalog YAML from the Sheet, typed models, reference check, tests | `fc validate` passes | Done |
| M1 | Play-table vertical slice (CLI) | `fc design PT-A --size-mark 2 --top 800x600` prints parts, hardware and cut list | Output matches a hand calculation; every part maps to a `CP-xx` | M |
| M2 | Checks engine | Stability (static tip-over at the worst edge), knee clearance, heights per size mark, encodable SF rules, stock fit | Failing designs are blocked with a readable report; unit test per rule | Done |
| M3 | Cut plan + shop list | Guillotine packing (rectpack) onto stock boards incl. kerf; SKU table for Swiss shops; CSV/PDF for the cutting service | Plan fits the bought boards with offcut shown; dated SKU table | M |
| M4 | 3D + drawings | build123d model, GLB for the viewer, STEP, 1:1 drilling templates | Template printed at 100% matches the real part | L |
| M5 | Assembly instructions | Step list derived from joints and part order | A second person can build from it without help | M |
| M6 | Web configurator | FastAPI + 3D viewer; size-mark and dimension controls; live check results | Change a value, see model, BOM and checks update | L |
| M7 | First real build | Buy parts, build, load and tip test, record findings | Findings fed back into rules and parameters | M |
| M8 | More patterns | Desk (frame, slab), bench (frame, slab, storage), open shelf, shelf with fronts done; stools (ST-04 box, ST-16 flip cube) next | Each new pattern passes M2 checks and has a build | L |
| M9 | Chat design assistant | Chat-first UI; a lead designer (Claude) drives the toolbox; reviewer fixes failing checks; specialists pin notes to parts in 3D | Describe a piece in words, get a checked, priced design with a build guide | Done (first version) |
| M10 | Feedback and evals | Ratings per generated design (thumbs and per-criterion scores), criteria the owner edits (scale, weight), stored generations, quality over time, rubric grading by an agent, regression eval suite for prompt and tool changes | Every change to prompts or tools runs the eval suite and shows its score next to the last one | First version (runs are started by the owner; the Quality page flags prompt changes since the last run) |

### What the web designer does (2026-12-12)

- **Chat first.** The person describes what they want ("a desk for two monitors, 140 cm wide"); the design team builds it while they watch. The 3D view sits beside the chat; the controls (Adjust, Checks, Wood & price, Build) open on demand. Without Claude API credentials on the server, the chat explains how to set them up and the controls open instead.
- **The design team.** A lead designer (Claude Opus 5.5, streamed) works the design through five tools: `list_options`, `update_design`, `get_design_details`, `show_in_3d` and `review_with_team` (plus non-strict tools for finishes, legs, the play tray, own parts, openings and choice cards). The review runs a reviewer that fixes failing checks in up to three rounds, then structure, materials and build-guide specialists in parallel; each pins notes to parts in the 3D view in its own colour. Every step shows live in the chat's work log and on the stage. Agents change the design only through the same validated inputs the controls use, so the catalog and the checks stay in charge.
- **Live 3D preview** of the exact parts the generator produces: GPU-generated wood per species (growth rings, rays, pores, knots, end grain), assembled and exploded views, camera presets, dimension lines, a matching stool or table as a ghost, hover for part size and stock. Three view modes keep the picture calm: **View** (the piece alone, the default; a tap on a part opens its pane), **Sizes** (dimension lines and knee room) and **Plan** (everything, with figures for scale and part details after the mouse rests on a part, placed beside the part rather than over it).
- **Checks gate output.** Tip-over, knee room, sag and sway are checked against the project's rules for every design; a failing design shows what fails and how to fix it, and gets no shopping list or build guide.
- **Cost levels.** Every design is priced at Essential (spruce), Select (beech top, spruce base) and Premium (oak where stocked). A level that cannot be built from stock is shown as unavailable with the reason.
- **Shopping list** across Hornbach CH and OBI CH with article numbers and dated indicative prices, CSV export and a cut list for the cutting service.
- **Build guide** with one 3D view per step and a printable manual (browser print to PDF).
- **Saving.** Autosaved draft, named designs in the browser with thumbnails, share links that carry the whole design, design files to download and import.
- **Drawers** under the top of frame tables and desks (0 to 3): bought ball-bearing runners or wooden strips, an open-drawer tip check (FR-07) and a travel stop sized automatically when a full opening could tip the piece.
- **How you build.** Four switches: wooden joints instead of metal fittings, everything from one store, no power tools, first build. Each design option lists alternative connections per joint in its catalog block (`design.alternatives`); the preferences pick among them (an earlier preference outweighs all later ones), and the result names every joint that changed and every joint that stayed, with the reason (`keep_note`). Example, frame play table with a drawer and wooden joints: glued dowels instead of corner brackets, a dowelled drawer ladder instead of steel angles, beech runner strips instead of metal runners; the slotted angles under the top stay because a solid top must move. The build guide follows: glued frame and ladder steps, tool names for hand tools, and a "Before you start" step with tips.
- **Size figures** (child, adult, chair, cat) beside the piece for scale.
- **Shelf with fronts** (SH-B): one front per compartment, top to bottom: open, doors, drawer, flap that opens down, flap that opens up. Doors hang inset on 35 mm cup hinges (one door up to 600 mm wide, two above; 2 to 4 hinges by height). A flap that opens down is a small desk on a piano hinge cut to length, two stays and a magnetic catch; a flap that opens up hangs on cup hinges with one or two spring stays. Shelves around a front are glued in, the rest stay loose on pins. Checks: SF-03 (a flap that opens up must hold in any position below 1000 mm, otherwise it fails; an unbraked flap that opens down is a warning) and FR-08 (flap weight plus 5 kg within the stays' rating); the open-front tip check passes because the shelf is anchored. The build guide fits runner halves and hinge plates while the sides lie flat, then hangs doors, flaps and drawers after the frame stands.
- **Storage bench** (BN-C with a lift-off lid, BN-D with a hinged lid): a box of glued, dowelled panels under the seat, at the seat height of the size mark. The lift-off lid sits on two beech cleats that keep it in place; the hinged lid hangs on a piano hinge cut to length with a pair of toy-box lid supports that hold it in any position. Each end has a hand hole near the top that is also the air opening. Check SF-16 (from ASTM F834 and Minnesota Rules 2630.3200, secondary sources): a box big enough to climb in (from 0.031 m³ and 152 mm inside) has no catch or lock, a hinged lid must hold in any position, a lift-off lid weighs at most 5 kg (project value), and at least two openings of 1290 mm² in total, 254 mm apart, sit in the top quarter of the walls. Toy-box lid supports are not stocked at Hornbach CH or OBI CH, so the shopping list names them as an unpriced line with what to look for.
- **The chat reaches every feature.** `list_options` shows every control of a style, including the fronts and the lid, so Claude can add drawers, doors, flaps and lids and set the build preferences. The regression suite has cases for drawers under a play table (German brief), switching a slab table to the frame style for drawers, a desk with two drawers, a shelf with doors and a drawer, a fold-down desk, a storage bench and wooden-only joints (`drawers`, `fronts_include`, `prefs_include` expectations).
- **Click a part to change it.** Clicking a part in 3D opens a pane beside the model (a sheet over the lower half on phones). It names the part ("Leg, front left · 1 of 4 legs · Spruce · 502 × 54 × 54 mm"), offers up to three suggestions (a thicker section, a harder wood, the cheapest wood or section; fixes first when the design fails), and lists what can be changed: the measures of the part, settings such as leg inset, the wood, and for a front the front type. The server finds these by what-if builds: it moves each input of the style and sees which parts change, so a leg's height comes from the size mark and an apron's length from the top's length; nothing about parts is hard-coded beyond the role names and reasons in `catalog/part_edits.yaml`. A change is never applied silently: it is previewed with what else changes, the checks and the price, and when it reaches more than the clicked part the pane asks first ("Apply to all 4 legs? A table stands level only when all its legs are the same length."), with the group drawn in green in 3D. Wood offers the role or the whole piece; a front offers this compartment or all compartments with the same front. Applied changes can be undone for 15 seconds. The chat knows the selected part: "make this thicker" refers to it, and the pane has a button to ask the design team about it.
- **Fittings.** The person picks the handles, hinges, shelf pins and runners (`spec.hardware`, joint kind to connection id). Handles on drawers, doors and flaps: wooden knob, black knob, wooden bar handle, black or steel bar handle, leather pull, or a 30 mm finger hole drilled with a Forstner bit (no hardware). Each is a connection with a `shape` (knob, bar, pull, hole), finish and sizes in `catalog/connections.yaml`, bought at Hornbach CH; the generator checks that it fits its front (a bar on a low door is refused with the way out), draws it in 3D and the build guide says how to mark and drill it. Bars run along a drawer, one per drawer where knobs would be two, and upright on doors. Doors can hang on soft-close hinges (Sensys with cross plates); loose shelves can sit on wooden pins in only the holes they use. The choices are the option's `design.alternatives`, so build preferences use them too; a pick beats a preference and the report says "You picked it yourself". The designer has a Fittings section, the part pane offers the fitting of a clicked front ("Apply to all 4 handles? One handle style on every front keeps the piece calm, and one drilling template fits them all."), and the chat sets them through `update_design.hardware` (`auto` hands a joint back).

- **Shaped tops.** Tops and seats can be rectangular, have rounded corners, or be round or oval where the style lists the shape (`design.shapes` in the option YAML): the play tables, the frame bench and, with rounded corners only, the desks (a round or oval desk tips when an adult leans on its edge). Legs and end panels move in to stay under the curve (on a round frame table they sit on the inscribed rectangle), the checks use the real outline (lean, sag, face area for oil and price), the 3D view draws the curve, and the build guide adds a step that marks and saws it (jigsaw, sanding block). Round tops take one diameter (`round_limits`); the summary bar and dimension lines show "Ø".
- **Parts the design team designs itself.** Beyond the styles' inputs, the chat can add own parts (`spec.custom`, `generators/custom.py`): a board or a length of timber from stock, placed as a box whose sides are anchored to faces of other parts, so a shelf between the legs follows the legs when the table grows. Each part snaps to a stocked board or section, takes the wood of the part it is most like, gets fixings and hardware from `catalog/custom_parts.yaml`, its own build step ("Fit the toy shelf"), shopping-list line, price and 3D drawing, and is checked for what it carries (books and toys, a lean or a seated child: sag and stress as a beam between its supports, with wood across the grain at 1/30 of its stiffness along it). An own part goes into the finished piece, so it only gets fixings that can be made with it in place: dowels where it is lowered onto what it rests on or pushed onto the one face it meets, steel angles in the hidden corners where it sits between parts; dowels that would have to go in from two sides are refused with the reason. A part that floats, runs into another part or the way of a drawer is refused with the reason; one that no longer fits after a size change is left out and named in the checks. Under tables and desks, the leg room check (FR-01) warns when an own part takes the shins' and feet's space at an edge people sit at (depth scaled from OSHA's 60 cm for adults by body height; desks: the front, play tables: every side).
- **Openings.** Cable outlets, hand holes and holes a toy tub hangs in are sawn through fixed boards (`spec.cutouts`): round ones up to 120 mm with a hole saw, larger and rectangular ones with a jigsaw and a 10 mm corner radius. They keep 40 mm of wood to the edge and to each other and are refused where they would cut into a part fixed under the board or a fitting. Openings 89-230 mm across warn under SF-17 (a child's head could pass through but not back) unless a tub fills them; the top's sag check loses the opening's width.
- **The chat improvises.** When a wish is outside what the styles offer, the lead designer builds the closest buildable version (a shape, an own part, an opening, another style), says how it differs, and records the wish (`note_wish`). The owner sees the wishes on the Quality page ("Wishes the designer could only come close to") as ideas for what to add next.
- **More say in the design.** Drawers under tables and desks take a front width, a front taller than the aprons (the drawer then hangs below the frame and takes knee room in the middle) and a position: centred, left, right or one at each end so the middle stays free for knees (`drawer_width_mm`, `drawer_height_mm`, `drawer_align`; the result's `layout` gives the ranges that fit). Loose plywood dividers go in every drawer (`drawer_insert`, `catalog/drawers.yaml`), cut from the bottom sheet with half-lap slots where they cross; plywood parts may be turned on the sheet. Shelves take a height per compartment (`compartments_mm`, top to bottom, 0 shares out the rest). New fittings: shelf pins with a lock (CN-40), roller runners with partial extension (CN-41, cheaper, they open part way) and anti-tip straps instead of a steel angle (CN-42, bridge a skirting board). Fronts, fittings, drawer positions and dividers carry short pros and cons (`pros`/`cons` in the catalog), shown folded away in the designer and the part pane and given to the chat by `list_options`.
- **Play tray** (PT-A, rectangle top; inspired by 3-in-1 play tables, not copied). `tray`: plain; a rim of 40 or 55 mm (or any height between 25 and 60 mm, see values of one's own) beech or spruce strips standing on the top (CP-51) that keeps pencils, marbles and puzzle pieces on the table; or the rim plus a lid in two halves (top board, 18-20 mm) that rests on it, held in place by a beech block under each outer corner, so the table is flat again and an unfinished puzzle stays underneath. `tray_compartments` (0-6) puts 150 mm rows of compartments at the ends, left end first, as long as 300 mm stay free to play and each compartment keeps 80 mm front to back (the result's `layout.tray_compartments_max` says how many fit). The top is solid wood, so the strips follow CN-43: screwed from below through the top before it goes on the frame; strips along the grain glued their full length; strips across the grain (the ends and the compartment walls) glued and screwed only in the middle, their other screws under a 4.3 x 15 fender washer in 9 mm holes; the walls stop 3 mm short of the rim and the corners only butt, so the top can still move. With a lid the table is built lower by half the rim and the lid, so the play surface and the lid top sit either side of the size mark's table height, unless the knee room needs the height. Checks (FR-09, project values in `checks.yaml` `play_tray`): both surfaces within about half a size step of the size mark's table (warn), each lid half at most 4 kg so a child lifts it alone (warn), and the lid's free inner edge carries a lean or a seated child between the rim ends and walls (FR-03 sag and stress, fail). The designer has a "Play top" section (compartments and rim height folded away), the part pane offers it on the top and on every tray part, the build guide adds "Glue and screw the rim" and "Fit the blocks under the lid halves", and the chat sets it with `set_play_top` (not strict, like `add_opening`, so the strict grammar does not grow). Not yet: legs that grow with the child.
- **Values of one's own.** A setting the part pane offers as a few values also takes any value within what can be built: a "Custom" chip beside the choices opens a field and a slider, and the change is checked and priced before it is applied like any other (`free` on the edit, sent back with `free: true` to `POST /api/part/preview`). A rim height between the shop's strips (`rim_height_mm`, limits 25-60 mm) is sawn down from the next higher strip of its wood and priced as that strip; the range runs from what the screws through the top need to the highest strip the shop has (`layout.rim_height_mm`), and the build guide adds the sawing. A table, desk, bench or stool sized by age takes a height of its own (`height_mm` in the style's limits but not its controls); unset, the age group's height holds, and picking an age group (pane, panel, guided path or chat) brings that age's height back. FR-04 (`checks.yaml` `own_height`) warns when the height is nearer another age group's than its own (half a size step either side); knee room (FR-01) still decides how low a table can go. In the pane the leg's length is typed and the table height follows. Sizes typed into the pane are kept to the millimetre. Leg sections stay the stocked ones: sawing a square leg down needs more than the T0/T1 tools.
- **Pulled in 3D.** Round handles on the piece change it where it stands (`web/src/grips.ts` says where each sits, which way it goes and what a value means; no size is written there, every range comes from the style's limits or the result's `layout`). The whole piece has handles for its length, depth and height, a wall piece for how high it hangs; a tapped shelf, drawer, leg, end panel or tray rim has its own. While one is pulled the piece is built again for every stop that is reached (`web/src/pull.ts`: one request at a time, always for the newest value, without the other cost levels), and a label at the hand gives the size, the price and the checks. `POST /api/design/probe` tries up to 24 values at once (`probe.py`), so the way is green where every check passes and thin red where one fails or the piece cannot be built. The handle likes to stop at the style's own sizes and at the heights by age. The design itself changes when the handle is let go: one step to undo. Escape calls it off; let go where nothing can be built, the handle goes back to the nearest value where it can. A tap on a handle opens the size to type, the arrow keys move it a step. The handles are plain buttons over the canvas (`role="slider"`), so a pull never turns the view. View shows them only while the mouse is over the piece; Sizes, Plan and the guided Size step show them all the time.
- **Motion in 3D.** Assembled, Open and Exploded are one view switch. Opening, the fronts move one after another (top to bottom, then left to right); a play button loops them open and shut. Flap stays and lid supports are linkages (`params.links` on the hinge joint): one end screwed to the cabinet, the other following the front, a folding stay bending at its knee until it is straight, a spring stay sliding out. The chat can show the piece open (`show_in_3d.opened`).
- **Choices as cards.** When the person has a choice to make (handles, a finish, how many legs, drawer inserts, a play tray), the lead designer offers 2 to 4 options with `offer_choices` (not strict) instead of picking one. Each option is a call of a design tool (`update_design`, `set_finish`, `set_legs`, `set_play_top`, `set_storage`, `set_bed`) that the server builds, checks and prices without changing the design; options that cannot be built or change nothing are left out with the reason. The chat shows them as small cards: a picture of the person's own piece with that option, rendered in the browser with the same wood shaders as the stage (`web/src/three/Thumbs.tsx`, from `POST /api/design/model`) and framed on what the option changes (a close-up of a drawer front for handles, the whole piece for a finish, the doors opened for hinges), its name and its price difference. A tap puts the option into the design (a patch of the spec; dicts such as `hardware` merge key by key) and a second tap takes it back; the next message tells the designer what was tapped (`<cards_picked>`).

### M9 detail: the design assistant

- Messages API with a manual tool loop on the server (not a hosted agent): every tool runs in-process on the design this browser has open, and each step streams to the browser as server-sent events (`POST /api/chat`). `GET /api/assistant` says whether credentials are present.
- Model `claude-opus-5-5` (override with `FC_MODEL`; `FC_TEAM_MODEL` for the team). Lead at effort medium with prompt caching; team members at effort low with structured outputs (JSON schema). Server-side fallbacks (`fallbacks: "default"`) re-run a declined request on another model; refusals end the turn without changing the design.
- Tool inputs stream eagerly and are validated against their schemas before anything runs; a cut-off input is never executed.
- Conversations live in server memory (most recent 200), so a restart starts fresh chats. Tests use a local mock of the API only (`tests/test_assistant.py`).

### M10 detail: feedback and evals

- Every assistant turn is stored in SQLite (`data/quality.sqlite3`, stdlib `sqlite3`, WAL): brief, reply, design summary, tool steps, tokens, model and the prompt version. `FC_RECORD=0` turns it off; `FC_DATA_DIR` moves it.
- Criteria are data (`evals/criteria.yaml`): id, name, question, scale (2 to 10 points), weight, low and high anchors, and whether Claude grades it. Ratings keep their points and scale; scores are normalised to 0-100 per criterion and weighted on read, so a change of weights re-scores history consistently. Saving makes a new version.
- Ratings: thumbs, per-criterion points and a comment, one per rater per reply (a browser id for people, `owner` for the owner, the model for Claude).
- Grader: one Messages API call with structured output (a reason before the points for every graded criterion), effort medium, server-side fallbacks. Calibration: the owner's own detailed ratings are shown to it as examples. `FC_AUTOGRADE=1` grades every new turn in the background.
- Feeding back: replies marked as examples and the owner's lessons are appended to the lead designer's system prompt. The prompt version is a hash of the system prompt, tools, team prompts, models and efforts, plus the guidance revision, so any of those changes shows as "changed since the last run".
- Regression suite (`evals/cases.yaml`): a brief, an optional starting design and expectations (product, option, buildable, size ranges, size mark, cost level, maximum price, unchanged, number of drawers, fronts, build preferences). A case passes when every expectation holds and the grade reaches the pass score. Runs go through a separate assistant instance, three cases at a time, from the Quality page or `fc eval run`; each run is compared with the one before (score change, newly failing and passing cases). `fc eval baseline` writes `evals/baseline.json`, which a test checks when present.
- Owner access: `/api/quality` endpoints that read stored chats or spend credits need the owner: the `X-Owner-Key` header when `FC_OWNER_KEY` is set, otherwise a direct request from the same machine.
- Tests use the local API mock only (`tests/test_evals.py`); no test spends credits.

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
