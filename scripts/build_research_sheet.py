"""Write the research Sheet (pattern library with sources) as .xlsx.

Usage: python scripts/build_research_sheet.py [out.xlsx]
"""
import sys

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.worksheet.table import Table, TableStyleInfo

HDR_FILL = PatternFill("solid", fgColor="F3F3F3")
wb = Workbook()

def add_sheet(name, headers, rows, widths, table_name, title=None, wrap_cols=None, first=False):
    ws = wb.active if first else wb.create_sheet()
    ws.title = name
    start = 1
    if title:
        ws.cell(row=1, column=1, value=title).font = Font(bold=True, size=12)
        start = 3
    for c, h in enumerate(headers, 1):
        cell = ws.cell(row=start, column=c, value=h)
        cell.fill = HDR_FILL
        cell.font = Font(bold=True)
    for r, row in enumerate(rows, start + 1):
        for c, v in enumerate(row, 1):
            cell = ws.cell(row=r, column=c, value=v)
            cell.alignment = Alignment(vertical="top", wrap_text=True)
    for i, w in enumerate(widths):
        ws.column_dimensions[chr(65 + i)].width = w
    end_col = chr(64 + len(headers))
    ref = f"A{start}:{end_col}{start + len(rows)}"
    t = Table(displayName=table_name, ref=ref)
    t.tableStyleInfo = TableStyleInfo(name="TableStyleLight1", showRowStripes=False)
    ws.add_table(t)
    ws.freeze_panes = ws.cell(row=start + 1, column=2)
    return ws

# ---------------- Overview ----------------
ov_headers = ["Layer", "ID prefix", "What it holds", "Entries"]
ov_rows = [
    ["Structures", "ST", "Load-bearing archetypes: how a piece stands up (frame, slab, box, trestle ...)", "=COUNTA(Structures!A2:A200)"],
    ["Connections", "CN", "Joints and hardware, limited to shop-bought fittings and simple drilling", "=COUNTA(Connections!A2:A200)"],
    ["Stock parts", "CP", "Standard boards, timber, fittings and services available at a Baumarkt or online shop", "=COUNTA('Stock parts'!A2:A200)"],
    ["Ergonomics", "EN / FR", "EN 1729-1 size marks (seat and table heights) plus functional rules", "=COUNTA(Ergonomics!A4:A11)"],
    ["Safety", "SF", "Child-safety rules: standard-derived thresholds and project rules", "=COUNTA(Safety!A2:A200)"],
    ["Repos", "RP", "Existing open-source projects and what to reuse", "=COUNTA(Repos!A2:A200)"],
    ["Play table v0", "PT", "First composition options for the kids' play table", "=COUNTA('Play table v0'!A4:A20)"],
    [None, None, None, None],
    ["Rule", "-", "Hard constraint: every part is either a stock item (CP) or a straight cut from one, made by the shop's cut-to-size service or a hand/jig saw", None],
    ["Tool tier T0", "-", "Shop cut-to-size + drill/driver only", None],
    ["Tool tier T1", "-", "T0 + jigsaw or handsaw, dowel jig, pocket-hole jig, router/sanding for round-overs, clamps", None],
    ["Tool tier T2", "-", "T1 + table saw / router joinery or biscuit jointer (avoid unless needed)", None],
    ["Tool tier T3", "-", "CNC or laser cutter - out of scope by the Baumarkt rule", None],
    ["Kid fit", "-", "High / Medium / Low: how well the pattern suits furniture children sit at, sit on or climb", None],
    ["Source type", "-", "'Standard-derived' = threshold from a cited source; 'Project rule' = our default, to validate", None],
    ["Schema", "-", "Configurator object = 1 Structure + n Connections (CN IDs) + n Stock parts (CP IDs) + 1 size mark, checked against all SF rules", None],
]
add_sheet("Overview", ov_headers, ov_rows, [18, 10, 90, 10], "OverviewTbl", first=True)

# ---------------- Structures ----------------
st_headers = ["ID", "Pattern", "How it works", "Load path / stability", "Typical furniture", "Stock parts", "Connections", "Tool tier", "Kid fit", "Strengths", "Weaknesses"]
st_rows = [
    ["ST-01", "Leg-and-apron frame (Zargentisch)", "Four legs joined by aprons (rails) under the top; top fastened with clips", "Top -> aprons -> legs; aprons resist racking", "Tables, desks, benches, stools", "CP-01, CP-02, CP-06, CP-07, CP-10", "CN-05, CN-07, CN-02, CN-11", "T1", "High", "Rigid, classic, knock-down possible, hardware hidden", "Apron depth eats knee room on low tables"],
    ["ST-02", "Direct-mount legs (no apron)", "Legs with M8 hanger bolts screwed into mounting plates under a thick top", "Bending moment concentrated at each plate", "Coffee tables, kids' tables, benches", "CP-02, CP-06, CP-18", "CN-08, CN-19", "T0", "Medium", "Fastest and cheapest build; full knee room", "Wobbles under side push; needs 27-28 mm top or added stretchers"],
    ["ST-03", "Slab ends (Wangen)", "Two side panels carry the top; a back panel or stretcher stops racking", "Top -> panels -> floor; stretcher for racking", "Desks, benches, tables with integrated bench", "CP-01, CP-02, CP-04", "CN-12, CN-04, CN-05, CN-09, CN-02", "T0", "High", "Closed sides, large flat parts suit shop cutting, easy to round off", "Heavier; side panels limit leg room at the ends"],
    ["ST-04", "Box / carcass", "Four to six panels form a closed box", "Shear walls; very stiff", "Storage, toy chest, stool-box, cube seat, bench with storage", "CP-01, CP-04, CP-05", "CN-12, CN-04, CN-01, CN-02, CN-18", "T0", "High", "Strong, doubles as storage, few parts", "Lids bring pinch and entrapment risks; check hole sizes"],
    ["ST-05", "Trestle + loose top", "Two independent H- or A-shaped supports linked by a stretcher; top laid on or clipped", "Top -> trestles; stretcher for racking", "Work tables, large craft tables", "CP-02, CP-06, CP-10", "CN-05, CN-01, CN-11", "T1", "Medium", "Easy to take apart and store", "Loose top must be secured against sliding and tipping"],
    ["ST-06", "Splayed legs / A-frame", "Legs angled out in one or two directions, footprint wider than top", "Wide base resists tipping", "Stools, picnic tables, easels", "CP-06, CP-07, CP-10", "CN-05, CN-13, CN-01", "T1", "High", "Very stable against tipping", "Angled cuts; splayed feet can trip"],
    ["ST-07", "Sled / runner base", "Legs joined at floor level by continuous runners", "Closed frame; load spread on runners", "Chairs, stools, benches", "CP-06, CP-10", "CN-05, CN-02", "T1", "Medium", "Stable on soft floors, no individual feet", "Slides when pushed; runner is a trip edge"],
    ["ST-08", "Pedestal / column", "Single central column on a cross or disc foot", "All load through one column; small tip margin at edges", "Bistro tables, side tables", "CP-07, CP-08, CP-04", "CN-06, CN-09", "T1", "Low", "Free leg room all round", "Tips when a child leans or sits on an edge"],
    ["ST-09", "Cantilever", "Seat or top carried from one side only", "Large bending moment at the root", "Wall desks, cantilever chairs", "CP-19", "CN-14, CN-15", "T1", "Low", "Light look", "Needs steel or engineered parts; poor fit for kids"],
    ["ST-10", "Slot-together (cross-lap)", "Panels with half-depth slots slide into each other", "Interlocking panels; friction holds", "Stools, shelves, quick tables", "CP-04, CP-05", "CN-13, CN-01", "T1", "Medium", "Tool-free assembly, flat-pack", "Slots loosen over time; add screws or locks"],
    ["ST-11", "Stretcher-braced frame", "Legs linked near the floor by H- or box stretchers (alone or with aprons)", "Stretchers resist racking without a deep apron", "Tables, stools, benches", "CP-06, CP-07, CP-10", "CN-05, CN-02, CN-03", "T1", "High", "Stiff while keeping knee room; stretcher can be a footrest", "Feet catch on stretchers"],
    ["ST-12", "Tube frame with clamp fittings", "Round tube cut to length, joined by cast fittings with set screws; panel top attached with flanges", "Rigid nodes; very strong", "Work tables, shelving, benches", "CP-19", "CN-14", "T0", "Medium", "Strong, reconfigurable, no woodworking", "Metal ends, set screws and weight need covering"],
    ["ST-13", "Modular cube grid", "Standard cubes on a fixed module, bolted or stacked", "Each cube a box; joined cubes act as a wall", "Shelving, seating, play landscapes", "CP-04, CP-05, CP-15", "CN-06, CN-12, CN-04", "T0", "High", "One part type, endless layouts, grows with the child", "Needs inter-cube locking and wall anchoring when tall"],
    ["ST-14", "Folding / hinged", "Parts rotate on hinges to fold flat", "Locked state must be as stiff as a fixed frame", "Wall tables, folding stools", "CP-04", "CN-18", "T1", "Low", "Saves space", "Shear and crush points (see SF-02, SF-03)"],
    ["ST-15", "Stacking / nesting", "Pieces stack on each other or slide into each other", "Must stay stable stacked", "Stools, side tables", "CP-04, CP-06", "CN-05, CN-01", "T1", "Medium", "Storage-friendly", "Stacks can be climbed and toppled"],
    ["ST-16", "Convertible / flip", "One object gives different seat or table heights depending on orientation", "Each orientation is its own stability case", "Cube chairs, flip stools, kid table-seat combos", "CP-04, CP-01", "CN-12, CN-02, CN-01", "T0", "High", "Grows across size marks; seat and table in one", "Every orientation must pass every check"],
]
add_sheet("Structures", st_headers, st_rows, [8, 26, 40, 30, 26, 22, 24, 8, 8, 30, 30], "Structures")

# ---------------- Connections ----------------
cn_headers = ["ID", "Connection", "Shop term (DE)", "Hardware / spec", "Drilling", "Strength", "Knock-down", "Tool tier", "Min. thickness", "Kid notes", "Source"]
cn_rows = [
    ["CN-01", "Butt joint + screws + glue", "Holzschraube, Holzleim D3", "Wood screws approx. 3.5-5 mm (typical), D3 wood glue", "Pilot hole and countersink", "Medium (weak into end grain)", "Only without glue", "T0", "15 mm", "Countersink and plug or cap screw heads", "Typical practice"],
    ["CN-02", "Dowel joint", "Holzdübel geriffelt", "Fluted beech dowels, e.g. 6/8/10 mm", "Dowel jig, depth just over half dowel length", "High with glue", "No", "T1", "15-18 mm", "Invisible, no hardware exposed", "OBI listing (6 mm dowels)"],
    ["CN-03", "Pocket-hole screw", "Taschenlochschraube", "Pocket-hole screws + jig", "Angled hole from jig", "Medium", "Partly", "T1", "15 mm", "Holes on hidden faces only", "Typical practice"],
    ["CN-04", "Cam lock connector", "Exzenterverbinder (e.g. Rastex 15)", "Ø15 cam housing + steel bolt (Einschraubdübel)", "Ø15 bore in face, Ø5 for bolt", "Medium", "Yes", "T1", "15 mm", "Can loosen; avoid as the only load path in seating", "OBI / Hornbach listings"],
    ["CN-05", "Connector bolt + cross dowel", "Verbindungsschraube M6 + Quermutterbolzen", "M6 bolt + barrel nut M6x10x13/16", "Through bore + 10 mm cross bore", "High", "Yes", "T1", "34 mm legs / 18 mm rails", "Preferred knock-down joint for legs and rails", "moebel.de / OBI listings"],
    ["CN-06", "Threaded insert + machine screw", "Einschraubmuffe M6/M8, Hülsenmutter", "Hex-drive inserts M4-M10; flat-head screws", "Bore per insert spec", "High, repeatable", "Yes", "T1", "18 mm", "Good for modules that are rebuilt often", "eBay / moebel.de listings"],
    ["CN-07", "Corner bracket + hanger bolt", "Tischbein-Eckbeschlag, Stockschraube M8", "Steel corner plate in apron kerf; M8 hanger bolt in leg", "Kerf in aprons; pilot for hanger bolt", "High", "Yes", "T1", "Legs 44 mm+", "Classic leg-apron corner; plate on the inside", "Typical practice"],
    ["CN-08", "Leg mounting plate", "Anschraubplatte (gerade / schräg)", "Plate with M8 thread; leg with hanger bolt or screw-on furniture leg", "Screws into top underside", "Medium (moment-limited)", "Yes", "T0", "27-28 mm top (project rule)", "Check wobble under side push", "Kaufland listing (screw-on legs)"],
    ["CN-09", "Angle bracket", "Stuhlwinkel / Winkelverbinder", "e.g. 50x50x15, 20x20x15 mm steel", "Pilot holes", "Medium", "Yes", "T0", "15 mm", "Inside only; edges need covering", "OBI (Hettich) listing"],
    ["CN-10", "Flat plate connector", "Verbindungsblech", "e.g. 15x40, 60x15 mm", "Pilot holes", "Low-medium", "Yes", "T0", "15 mm", "Underside only", "Hornbach / OBI (Hettich) listings"],
    ["CN-11", "Tabletop fastener", "Tischplattenhalter (Z-clip / figure-8)", "Clip lets a solid-wood top move with humidity", "Small recess in apron", "Low (holds, does not carry)", "Yes", "T1", "-", "Stops Leimholz tops from splitting", "Typical practice"],
    ["CN-12", "Confirmat screw", "Euroschraube / Confirmat", "Euro screws, e.g. 7x50", "Stepped drill", "Medium-high", "2-3 cycles", "T0", "15-19 mm panels", "Cover heads with caps not reachable by under-3s", "eBay listing"],
    ["CN-13", "Half-lap / cross-lap", "Überblattung / Kreuzschlitz", "Sawn notch half depth", "-", "Medium-high with screw", "Possible", "T1", "18 mm", "Sand notch edges smooth", "Typical practice"],
    ["CN-14", "Tube clamp fitting", "Rohrverbinder", "Cast fittings with set screw for round tube", "Tube cut to length", "High", "Yes", "T0", "-", "Cap tube ends, cover set screws", "Typical practice"],
    ["CN-15", "Aluminium system connector", "combitech connect (alfer)", "Plug-in connectors 90°/45° for 23.5 mm system profiles", "Drill alignment groove in profile", "Low-medium", "Yes", "T0", "-", "Light duty; not for seating loads (project rule)", "alfer product pages"],
    ["CN-16", "Biscuit / flat dowel", "Flachdübel", "Biscuits + biscuit jointer", "Slot cutter", "Medium", "No", "T2", "15 mm", "Alignment only", "Typical practice"],
    ["CN-17", "Edge / face lamination", "Verleimen", "Glue boards edge-to-edge or face-to-face (e.g. 2x18 mm for a 36 mm leg)", "Clamps", "High", "No", "T1", "-", "Thicker parts from standard stock", "Typical practice"],
    ["CN-18", "Hinge + lid stay", "Klavierband, Deckelstütze", "Piano hinge; lid stay that holds the lid in any position", "Pilot holes", "-", "Yes", "T0", "12 mm", "Mandatory lid stay for toy boxes; see SF-02", "Typical practice"],
    ["CN-19", "Floor interface", "Möbelgleiter, Stellfüße", "Felt or plastic glides; levelling feet", "Pilot hole / M8 insert", "-", "Yes", "T0", "-", "Levelers fix wobble; glides protect floor", "Typical practice"],
]
add_sheet("Connections", cn_headers, cn_rows, [8, 26, 28, 34, 24, 16, 12, 8, 14, 34, 26], "Connections")

# ---------------- Stock parts ----------------
cp_headers = ["ID", "Category", "Item (shop term)", "Standard sizes (mm)", "Material / grade", "Used in", "Notes", "Source"]
cp_rows = [
    ["CP-01", "Board", "Leimholzplatte 18 mm", "800 / 1200 / 2000 long x 200 / 400 / 600 wide x 18", "Fichte, Kiefer, Buche; B/C or A/B; D3 glue", "Tops of small tables, aprons, panels", "Common default thickness", "Hornbach DE / AT listings"],
    ["CP-02", "Board", "Leimholzplatte 27-28 mm", "800x600x28, 1200x200x28; Eiche 1200x600x27", "Fichte A/B, Eiche", "Tops for direct-mount legs, thick panels", "Enough screw depth for leg plates", "Hornbach DE listings"],
    ["CP-03", "Board", "Massivholzplatte 28 mm large", "2500x1230x28", "Fichte, sanded", "Large tops, cut-to-size source", "Cut in store", "Hornbach AT listing"],
    ["CP-04", "Sheet", "Multiplexplatte Birke", "2500x1250 or 2440x1220; 9/12/15/18/21/24 (30) mm", "Birch or eucalyptus/birch, BB/BB, phenolic glue", "Panels, boxes, slab ends, cubes", "Cut-to-size service at Hornbach / Bauhaus / toom", "zeg-holz, Hornbach, toom, OBI"],
    ["CP-05", "Sheet", "Fixmaß Multiplex", "1200x600x12", "Birch BB/WG", "Small boxes, cube sides", "No cutting needed for some parts", "Hornbach DE listing"],
    ["CP-06", "Timber", "Kantholz gehobelt 44x44", "44x44 x 2500 / 3000", "Fichte/Tanne, 4 sides planed, chamfered", "Legs and stretchers of small furniture", "Smallest sensible leg section", "Hornbach AT, Bauhaus listings"],
    ["CP-07", "Timber", "Kantholz gehobelt 54x54", "54x54 x 2500", "Fichte, planed", "Legs for tables kids sit on", "", "Hornbach DE listing"],
    ["CP-08", "Timber", "Kantholz gehobelt 70x70 / 74x74", "70x70 x 2000; 74x74 x 2500", "Fichte, planed", "Heavy legs, pedestal columns", "", "Hornbach DE / AT listings"],
    ["CP-09", "Timber", "Rahmenholz gehobelt 34x34 / 45x45", "34x34 x 1000; 45x45 x 2400", "Fichte/Tanne, Fichte/Kiefer", "Stretchers, light frames", "", "OBI, Hornbach AT listings"],
    ["CP-10", "Timber", "Kantholz / Latte gehobelt (flat)", "24x44, 24x74, 34x54, 44x74, 24x94 x 2500-3000", "Fichte, planed", "Aprons, rails, slats, runners", "", "Hornbach DE / AT listings"],
    ["CP-11", "Timber", "Rahmenholz sägerau", "38x58 x 2000 / 2500", "Fichte, rough sawn", "Hidden structure only", "Not on reachable surfaces (splinters) - see SF-11", "Bauhaus listing"],
    ["CP-12", "Dowel", "Holzdübel geriffelt", "Ø6 / 8 / 10", "Beech", "CN-02", "", "OBI listing"],
    ["CP-13", "Fitting", "Exzenterverbinder + Einschraubdübel", "Ø15 cam, Ø5 bolt bore; series for 12-15 mm and thicker panels", "Zinc die-cast / steel", "CN-04", "", "OBI / Hornbach (Hettich) listings"],
    ["CP-14", "Fitting", "Verbindungsschraube + Quermutterbolzen", "M6; barrel nuts M6x10x13 / 16", "Steel, zinc-plated", "CN-05", "", "moebel.de (HEXATON), OBI listings"],
    ["CP-15", "Fitting", "Einschraubmuffe / Hülsenmutter", "M4-M10 inserts; M6 sleeve nuts, Ø15 flat head", "Steel", "CN-06", "", "eBay, moebel.de listings"],
    ["CP-16", "Fitting", "Stuhlwinkel / Verbindungsblech", "50x50x15, 20x20x15; 15x40, 60x15", "Steel", "CN-09, CN-10", "", "OBI / Hornbach (Hettich) listings"],
    ["CP-17", "Fitting", "Euroschraube (Confirmat)", "e.g. 7x50", "Steel", "CN-12", "", "eBay listing"],
    ["CP-18", "Legs", "Möbelfüße / Tischbeine + Anschraubplatte", "e.g. 150 mm conical beech sets; longer legs with M8", "Beech, metal", "ST-02, CN-08", "Kid-table heights need 400-600 mm legs: check availability", "Kaufland listing"],
    ["CP-19", "Profile", "Aluminium system profiles + connectors", "23.5 mm system; 7.5 mm model system", "Aluminium, PA connectors", "ST-09, ST-12, CN-15", "Light duty", "alfer product pages"],
    ["CP-20", "Consumable", "Holzleim D3", "-", "PVAc, water resistant", "CN-01, CN-02, CN-17", "", "OBI listing"],
    ["CP-21", "Consumable", "Kid-safe finish", "-", "Oil or lacquer declared to EN 71-3", "All visible surfaces", "Project rule - see SF-13", "Project rule"],
    ["CP-22", "Consumable", "Möbelgleiter / Stellfüße", "Felt / plastic; M8 levelers", "-", "CN-19", "", "Typical practice"],
    ["CP-23", "Service", "Zuschnitt (cut-to-size)", "Straight cuts from sheets and timber", "-", "All CP boards and timber", "Configurator output = cut list per shop", "Bauhaus, Hornbach, toom pages"],
]
add_sheet("Stock parts", cp_headers, cp_rows, [8, 12, 34, 38, 32, 28, 34, 30], "StockParts")

# ---------------- Ergonomics ----------------
en_headers = ["Size mark", "Colour", "Age indication", "Seat height (mm)", "Table height (mm)", "Table minus seat (mm)", "Source"]
en_rows = [
    [0, "White", "Under 4 years", None, None, None, "Size mark and colour: SATRA. Heights not in sources found - check EN 1729-1"],
    [1, "Orange", "3-4 years", 260, 460, "=IF(D5=\"\",\"\",E5-D5)", "Officeboffins EN 1729 guide; SATRA"],
    [2, "Violet", "4-5 years", 310, 530, "=IF(D6=\"\",\"\",E6-D6)", "Officeboffins EN 1729 guide; SATRA"],
    [3, "Yellow", "6-7 years", 350, 590, "=IF(D7=\"\",\"\",E7-D7)", "Officeboffins EN 1729 guide; SATRA"],
    [4, "Red", "8-10 years", 380, 640, "=IF(D8=\"\",\"\",E8-D8)", "Officeboffins EN 1729 guide; SATRA"],
    [5, "Green", "11-13 years", 430, 710, "=IF(D9=\"\",\"\",E9-D9)", "Officeboffins EN 1729 guide; SATRA"],
    [6, "Blue", "14-18 years", 460, 760, "=IF(D10=\"\",\"\",E10-D10)", "Officeboffins EN 1729 guide; SATRA"],
    [7, "Brown", "18+ years", 510, 822, "=IF(D11=\"\",\"\",E11-D11)", "VS sizing chart (51 cm seat; 32 3/8 in table)"],
]
ws = add_sheet("Ergonomics", en_headers, en_rows, [10, 10, 16, 16, 16, 18, 60], "SizeMarks",
               title="EN 1729-1 size marks - chosen by the child's popliteal height and stature, not age")
r = 14
ws.cell(row=r, column=1, value="Functional rules (project rules - parameters to calibrate)").font = Font(bold=True)
fr = [
    ["FR-01", "Knee clearance", "Table height - top thickness - apron depth must exceed seat height + thigh clearance of the size mark"],
    ["FR-02", "Leg position", "Legs at corners or inset so the top's overhang cannot tip the table when a child leans on an edge"],
    ["FR-03", "Top thickness vs span", "Choose top thickness from free span between supports; 18 mm only with aprons, 27-28 mm for direct-mount legs"],
    ["FR-04", "Seat-table pairing", "Seat and table come from the same size mark (Table minus seat column)"],
]
for i, row in enumerate(fr, r + 1):
    for c, v in enumerate(row, 1):
        cell = ws.cell(row=i, column=c, value=v)
        cell.alignment = Alignment(vertical="top", wrap_text=(c == 3))
ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=3)

# ---------------- Safety ----------------
sf_headers = ["ID", "Rule", "Threshold", "Applies to", "Type", "Source"]
sf_rows = [
    ["SF-01", "Static holes (finger entrapment)", "No accessible holes 8-12 mm in diameter unless under 10 mm deep", "All accessible parts", "Standard-derived", "CATAS summary of CEN/TR 17202"],
    ["SF-02", "Gaps between moving parts", "Not between 8 and 18 mm (fingers); 25 mm minimum where thumbs can enter", "Hinges, lids, folding parts", "Standard-derived", "CATAS summary of CEN/TR 17202"],
    ["SF-03", "Folding shear / crush", "Allowed only where the user controls the movement and can stop at once", "ST-14, CN-18", "Standard-derived", "CATAS summary of CEN/TR 17202"],
    ["SF-04", "Edges and corners", "Rounded or chamfered, burr-free (source gives no number); project default radius to be set", "All accessible edges", "Standard-derived + project rule", "CATAS"],
    ["SF-05", "Accessible zones", "Tables: 500 mm in from edges where users sit, 200 mm from other edges; seats: 120 mm from sides and front", "Where SF-01..04 apply", "Standard-derived", "CATAS"],
    ["SF-06", "Storage reach", "Parts under 1000 mm above any surface a child can stand on count as reachable", "ST-04, ST-13", "Standard-derived", "CATAS citing EN 1176-1"],
    ["SF-07", "Age scope of finger rules", "CEN/TR 17202 covers adults and children over 36 months; under 36 months see CEN/TR 13387 series", "Target-age choice", "Standard-derived", "BSI (PD CEN/TR 17202)"],
    ["SF-08", "Children's seating", "EN 17191:2021 - seating for children who walk and sit by themselves; floor-placed, domestic and non-domestic, indoor and outdoor; seating function only", "Benches, stools, seat surfaces", "Standard-derived", "BSI / EVS pages on EN 17191"],
    ["SF-09", "Educational furniture", "EN 1729-2 (2023, A1 Nov 2026) adds early-years requirements, a corner stability test and extra rules for size marks 0-3", "If used in kindergartens or schools", "Standard-derived", "SATRA; ANSI preview"],
    ["SF-10", "Sit-on tops", "If children may sit or stand on a tabletop, check it as a seat for load and tip-over", "Play table", "Project rule", "Project rule"],
    ["SF-11", "No rough timber", "No rough-sawn or splintering surfaces within reach; sand smooth", "CP-11", "Project rule", "Project rule"],
    ["SF-12", "Hardware cover", "No protruding screw tips or heads; covers must not become small detachable parts for under-3s", "All CN", "Project rule", "Project rule"],
    ["SF-13", "Finish", "Paint, oil or lacquer declared to EN 71-3", "All visible surfaces", "Project rule", "Project rule"],
    ["SF-14", "Load-bearing knock-down joints", "Prefer CN-05 / CN-06 over cam locks in seating; plan a re-tighten check", "Seating, sit-on tops", "Project rule", "Project rule"],
]
add_sheet("Safety", sf_headers, sf_rows, [8, 26, 60, 24, 20, 30], "Safety")

# ---------------- Repos ----------------
rp_headers = ["ID", "Project", "What it is", "License", "Use for us", "Verdict", "Link"]
rp_rows = [
    ["RP-01", "build123d", "Python parametric BREP CAD on Open Cascade, derived from CadQuery; STEP/STL export", "Apache 2.0", "Geometry of parts, drill holes, exploded views", "Use (core)", "https://github.com/gumyr/build123d"],
    ["RP-02", "rectpack", "2D bin packing heuristics: MaxRects, Skyline, Guillotine", "Check", "Cut plan of parts onto stock boards; Guillotine matches panel-saw cuts", "Use", "https://github.com/secnot/rectpack"],
    ["RP-03", "COMPAS Timber (ETH Zurich)", "Timber frame design; joints chosen by topology (L, T, X)", "Check", "Model joint rules by topology for CN selection", "Borrow model", "https://github.com/gramaziokohler/compas_timber"],
    ["RP-04", "FreeCAD Woodworking workbench", "Cabinet design and cut lists on the FreeCAD kernel", "MIT (FreeCAD: LGPL)", "Desktop check of generated designs", "Reference", "https://github.com/dprojects/Woodworking"],
    ["RP-05", "OpenCutList", "SketchUp extension: cut lists, cutting diagrams, labels, cost and weight", "Copyleft (GPL)", "UX reference for BOM and cut list output", "Reference", "https://github.com/lairdubois/lairdubois-opencutlist-sketchup-extension"],
    ["RP-06", "Boxes.py", "Parametric laser-cut generators; finger and dovetail joints, kerf compensation", "GPL-3.0", "Parameter UI and joint-generator patterns; needs laser/CNC", "Borrow ideas", "https://github.com/florianfesti/boxes"],
    ["RP-07", "O-LAP", "JavaScript framework for parametric furniture designs in the browser", "Check", "Web configurator architecture reference", "Reference", "https://github.com/O-LAP/home"],
    ["RP-08", "Fabrication-aware flat-pack design", "Research tool: parameterized component library; finger-finger, finger-hole, slot-slot joints; designs in YAML", "CC BY (paper)", "Schema idea: components + typed connections in YAML", "Borrow schema", "https://arxiv.org/abs/2104.05052"],
    ["RP-09", "PartNet / StructureNet", "Hierarchical part annotations for 26,671 shapes incl. chairs, tables, cabinets", "Research data", "Part hierarchy for the taxonomy", "Borrow taxonomy", "https://partnet.cs.stanford.edu"],
    ["RP-10", "Tsugite", "Research prototype for interactive wood-joint design for 3-axis CNC", "Check", "None under the Baumarkt rule", "Skip", "https://github.com/marialarsson/tsugite"],
    ["RP-11", "Opendesk archive", "CNC plywood furniture; mix of CC-BY, CC0 and CC-BY-NC; official downloads restricted", "Mixed", "Design reference only", "Reference", "https://github.com/airfoof/Opendesk"],
    ["RP-12", "50 Digital Wood Joints", "Frame, board and carcass joints for CNC by Jochen Gros", "CC BY-NC-SA 3.0", "Joint reference", "Reference", "https://www.archdaily.com/797107/50-downloadable-digital-joints-for-woodworking"],
    ["RP-13", "standesk", "Parametric desk milled from one 2.5x1.25 m sheet", "Check", "Example of a parametric single-sheet design", "Reference", "https://github.com/jsphpl/standesk"],
    ["RP-14", "Enzo Mari, Autoprogettazione (1974)", "19 furniture designs from standard boards and nails", "Book", "Precedent for standard-parts-only design", "Concept", "https://en.wikipedia.org/wiki/Enzo_Mari"],
]
add_sheet("Repos", rp_headers, rp_rows, [8, 28, 46, 16, 40, 14, 50], "Repos")

# ---------------- Play table v0 ----------------
pt_headers = ["Option", "Concept", "Structure", "Connections", "Stock parts", "Size mark", "Table height (mm)", "Seat height (mm)", "Tool tier", "Pros", "Cons"]
look_t = "=IFERROR(VLOOKUP(F{r},Ergonomics!$A$4:$E$11,5,FALSE),\"\")"
look_s = "=IFERROR(VLOOKUP(F{r},Ergonomics!$A$4:$E$11,4,FALSE),\"\")"
pt_raw = [
    ["PT-A", "Classic: framed table + matching stools", "ST-01 + ST-11", "CN-05, CN-07, CN-11", "CP-02 top 800x600x28, CP-07 legs, CP-10 aprons", 2, "T1", "Rigid, no exposed hardware, knock-down", "Most cutting and drilling"],
    ["PT-B", "Fast: thick top on screw-in legs", "ST-02", "CN-08, CN-19", "CP-02 top 800x600x28, CP-06 legs cut to length, CP-18 mounting plates", 2, "T0", "One afternoon, cheapest", "Side wobble; weakest if kids sit on top"],
    ["PT-C", "Bench table: slab ends with box benches", "ST-03 + ST-04", "CN-12, CN-05, CN-02", "CP-04 Multiplex 21 mm, cut to size", 2, "T0", "Sit at and sit on; benches store toys", "Heavier; more panels"],
    ["PT-D", "Grow-along flip cube", "ST-16", "CN-12, CN-02", "CP-04 Multiplex 18 mm", 1, "T0", "One object serves several size marks", "Each orientation needs its own check"],
]
pt_rows = []
for i, row in enumerate(pt_raw):
    r = 4 + i
    pt_rows.append(row[:6] + [look_t.format(r=r), look_s.format(r=r)] + row[6:])
add_sheet("Play table v0", pt_headers, pt_rows, [8, 34, 16, 20, 40, 10, 16, 16, 8, 32, 32], "PlayTable",
          title="Play table - first composition options (change Size mark to update heights)")

wb.save(sys.argv[1] if len(sys.argv) > 1 else "pattern-library.xlsx")
print("ok")
