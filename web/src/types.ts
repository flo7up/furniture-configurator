// Shapes returned by the Python API (src/furniture_configurator/api.py and design.to_json).

export type Vec3 = [number, number, number];
export type Axis = "x" | "y" | "z";

export interface DesignSpec {
  option: string;
  size_mark?: number | null;
  length_mm?: number | null;
  width_mm?: number | null;
  height_mm?: number | null;
  shelves?: number | null;
  sit_on?: boolean;
  tier?: string | null;
  species?: Record<string, string>;
  /** Board thickness per part role in mm, chosen from what the shop sells that wood in (e.g. { top: 40 }). */
  thickness?: Record<string, number>;
  leg_section_mm?: number | null;
  leg_inset_mm?: number | null;
  drawers?: number | null;
  drawer_travel_mm?: number | null;
  /** Table and desk drawers: front width and height (unset: as wide as fits, as high as the aprons). */
  drawer_width_mm?: number | null;
  drawer_height_mm?: number | null;
  /** Where a table's drawers sit along the front. */
  drawer_align?: DrawerAlign | null;
  /** Loose dividers in every drawer. */
  drawer_insert?: DrawerInsert | null;
  /** How far the front drawers reach in (unset: as far as fits; half way when drawers open from the back too). */
  drawer_depth_mm?: number | null;
  /** Drawers opening from the back and the ends of a table's or desk's frame. */
  drawer_banks?: DrawerBank[];
  /** One per compartment, top to bottom: one column's list for all columns, or every column in a row. */
  fronts?: string[] | null;
  /** Carcass columns side by side, with upright dividers between them. */
  columns?: number | null;
  /** Behind doors, laid out like fronts: none, 1..4 loose shelves, or rail (a clothes rail). */
  inside?: string[] | null;
  /** A bed's headboard. */
  headboard?: boolean | null;
  /** The finish on the wood (oil, hardwax, lacquer, paint); unset = bare wood. */
  finish?: string | null;
  /** Clear height of each shelf compartment, top to bottom; 0 shares out what is left. */
  compartments_mm?: number[] | null;
  /** A play tray on a table top: a rim, compartments at the ends, a lid in two halves. */
  tray?: TrayKind | null;
  tray_compartments?: number | null;
  rim_height_mm?: number | null;
  /** Fittings the user picked: joint kind (knob, door_hinge, loose_shelf, ...) to connection id. */
  hardware?: Record<string, string>;
  prefs?: string[];
  /** Plan shape of the top; a round top's length is its diameter. */
  top_shape?: TopShape | null;
  corner_radius_mm?: number | null;
  /** Parts the design assistant designed for this piece (anchored boxes; see generators/custom.py). */
  custom?: Record<string, unknown>[];
  /** Openings sawn through boards. */
  cutouts?: CutoutSpec[];
  /** Where the legs stand (unset: one in each corner); set by the design assistant's set_legs tool. */
  legs?: LegLayout | null;
  /** Wall shelves: the wall it is fixed to (walls.yaml id), its lowest edge above the floor, how many fixings
   * carry it (unset: the fewest that pass) and what goes on it. */
  wall?: string | null;
  mount_height_mm?: number | null;
  supports?: number | null;
  shelf_load?: string | null;
  shop?: string;
}

/** Legs other than one in each corner: a ring, pairs along the long sides, or free positions. */
export interface LegLayout {
  pattern: "corners" | "ring" | "sides" | "free";
  count?: number | null;
  start_deg?: number | null;
  positions_mm?: [number, number][];
}

/** Drawers on one more side of a frame: the back, or the left or right end (as seen from the front). */
export type DrawerSide = "back" | "left" | "right";

export interface DrawerBank {
  side: DrawerSide;
  count: number;
  width_mm?: number | null;
  /** Left and right as seen from the front; on an end, left is towards the front. */
  align?: DrawerAlign | null;
  depth_mm?: number | null;
}

/** What one side's drawers may be and what they came out as (generators/frame_drawers.py). */
export interface DrawerSideLayout {
  count: number;
  drawer_width_mm: [number, number];
  front_width_mm: number | null;
  drawer_align: DrawerAlign;
  /** How far the row of drawers can go from one end of its side to the other. */
  room_mm?: number;
  depth_mm: number | null;
  depth_range_mm: [number, number];
}

export type TopShape = "rectangle" | "rounded" | "round" | "oval";
export type DrawerAlign = "center" | "left" | "right" | "sides";
export type DrawerInsert = "none" | "two" | "three" | "grid";
export type TrayKind = "none" | "rim" | "lid";

/** A choice offered with what speaks for and against it (drawers.yaml, front kinds, fittings). */
export interface ProsCons {
  pros?: string;
  cons?: string;
}

/** What the drawer and compartment controls may offer for the design (generators' analysis.layout). */
export interface Layout {
  drawer_width_mm?: [number, number];
  drawer_height_mm?: [number, number];
  front_width_mm?: number | null;
  front_height_mm?: number;
  drawer_align?: DrawerAlign;
  /** Drawers per side of the frame (front, back, left, right), with cross rails and shared bearers. */
  sides?: Partial<Record<"front" | DrawerSide, DrawerSideLayout>>;
  rails?: string[];
  shared_bearers?: string[];
  compartments_mm?: number[];
  compartments_set?: number[];
  compartments_total_mm?: number;
  min_gap_mm?: number;
  /** The most compartments a play tray can have on this top. */
  tray_compartments_max?: number;
  /** The lowest and the highest rim a play tray can have on this top. */
  rim_height_mm?: [number, number];
  /** A bed's mattress on the slats (mm, API frame): drawn in 3D, not built. */
  mattress?: { center: number[]; size: number[] };
  /** A carcass in columns: how many, the clear width of one, and fronts and contents per column. */
  columns?: number;
  column_width_mm?: number;
  fronts?: string[][];
  inside?: string[][];
}

export interface CutoutSpec {
  id: string;
  part: string;
  shape: "round" | "rect";
  u: number;
  v: number;
  length_mm: number;
  width_mm?: number | null;
  corner_radius_mm?: number | null;
  label?: string;
}

export type Control =
  | "size_mark" | "length_mm" | "width_mm" | "height_mm" | "shelves" | "leg_section_mm" | "leg_inset_mm" | "sit_on"
  | "drawers" | "fronts" | "top_shape" | "corner_radius_mm"
  | "drawer_width_mm" | "drawer_height_mm" | "drawer_align" | "drawer_insert" | "drawer_depth_mm" | "drawer_banks"
  | "compartments_mm"
  | "tray" | "tray_compartments" | "rim_height_mm" | "columns" | "inside" | "headboard" | "finish"
  | "wall" | "mount_height_mm" | "supports" | "shelf_load";

export interface Preset {
  label: string;
  length_mm?: number;
  width_mm?: number;
  height_mm?: number;
  shelves?: number;
  leg_inset_mm?: number;
  fronts?: string[];
  columns?: number;
  inside?: string[];
  compartments_mm?: number[];
  top_shape?: TopShape;
  headboard?: boolean;
}

export type Family = "table" | "seat" | "carcass" | "bed" | "wall";

export interface OptionInfo {
  id: string;
  product: string;
  /** What the piece is used as; decides what the designer shows around it. */
  family: Family;
  name: string;
  tagline: string;
  concept: string;
  pros: string;
  cons: string;
  tool_tier: string;
  structure: { id: string; pattern: string };
  defaults: {
    size_mark?: number; length_mm: number; width_mm: number; height_mm?: number; shelves?: number;
    tier: string; leg_inset_mm: number; drawers?: number; fronts?: string[]; top_shape?: TopShape;
    corner_radius_mm?: number; tray?: TrayKind; tray_compartments?: number; rim_height_mm?: number;
    columns?: number; inside?: string[]; compartments_mm?: number[]; headboard?: boolean; finish?: string;
    wall?: string; mount_height_mm?: number; shelf_load?: string;
  };
  limits: Record<string, [number, number]>;
  size_marks: number[];
  heights: Record<string, { seat_height_mm: number; table_height_mm: number; height_mm: number; label: string }>;
  height_from: "table" | "seat" | "free";
  surface: { label: string; mark: string };
  controls: Control[];
  presets: Preset[];
  labels: Record<string, string>;
  /** thickness: the range a person may choose the board thickness in (null: the thickness follows the wood). */
  roles: Record<string, { kind: string | null; tier_role: string; thickness: [number, number] | null }>;
  /** The steps of the guided path this style has something for (ids of CatalogInfo.steps). */
  steps?: string[];
  /** What a compartment can have in front of it, in the order to offer them. */
  fronts?: ({ id: string; label: string } & ProsCons)[];
  /** What may sit behind a pair of doors: loose shelves or a clothes rail. */
  inside?: { id: string; label: string }[];
  /** Storage benches: how the seat lid opens. */
  lid?: "lift_off" | "hinged" | null;
  /** Plan shapes the top may take (empty: rectangle only). */
  shapes?: TopShape[];
  /** Diameter range of a round top. */
  round_limits?: [number, number] | [];
  /** Fittings the user can pick, per joint kind: connection ids, the default first. */
  hardware?: Record<string, string[]>;
  /** A play tray on the top: its kinds in the order to offer them, and the rim heights. */
  tray?: { kinds: ({ id: TrayKind; label: string } & ProsCons)[]; rim_heights_mm: number[] } | null;
}

export interface ProductInfo {
  id: string;
  name: string;
  noun: string;
  blurb: string;
  family: Family;
  /** The styles are different pieces (sideboard, wardrobe): choosing one starts from its own sizes. */
  pieces?: boolean;
  /** What the product starts as: its first style at its own sizes, and the lowest total that passes every check. */
  start?: {
    option: string; from_total: number | null; currency: string;
    length_mm: number; width_mm: number; height_mm: number;
  } | null;
  options: string[];
}

export interface SizeMark {
  size_mark: number;
  colour: string;
  age_indication: string;
  seat_height_mm: number | null;
  table_height_mm: number | null;
  stature_mm?: [number, number] | null;
}

export interface TierInfo {
  id: string;
  label: string;
  pitch: string;
  species: Record<string, string[]>;
}

export interface SpeciesInfo {
  id: string;
  name: string;
  hardwood: boolean;
  note: string;
}

export interface PreferenceInfo {
  id: string;
  label: string;
  short: string;
  help: string;
}

/** What the build preferences did: joints that changed, and joints that stayed with the reason. */
export interface PreferenceReport {
  active: string[];
  changes: { joint: string; label: string; was: string; now: string; was_name: string; now_name: string; because: string[] }[];
  kept: { joint: string; label: string; connection: string; name: string; against: string[]; note: string }[];
}

export interface CatalogInfo {
  products: ProductInfo[];
  options: OptionInfo[];
  size_marks: SizeMark[];
  tiers: TierInfo[];
  preferences?: PreferenceInfo[];
  species: SpeciesInfo[];
  /** The guided path: its steps in order. */
  steps?: { id: string; title: string }[];
  /** Finishes to choose from; the first is the default. */
  finishes?: ({ id: string; label: string; blurb: string; colour: string | null; mixed: boolean } & ProsCons)[];
  shops: { id: string; shop: string; currency: string; retrieved: string; hardware_only: boolean }[];
  connections: Record<string, { name: string; params: Record<string, unknown> }>;
  rules: Record<string, string>;
  /** Wall shelves: the walls they can be fixed to, and what goes on the shelves. */
  walls?: { id: string; label: string; hint: string; plug: string; load_n: number }[];
  shelf_loads?: { id: string; label: string; kg_per_m: number; hint: string }[];
  /** Where a table's drawers may sit, and the dividers any drawer may take (drawers.yaml). */
  drawers?: {
    aligns: ({ id: DrawerAlign; label: string; min_drawers?: number } & ProsCons)[];
    inserts: ({ id: DrawerInsert; label: string } & ProsCons)[];
    /** The sides of a frame drawers can open from. */
    sides?: ({ id: "front" | DrawerSide; label: string } & ProsCons)[];
  };
  /** The room the 3D view can show a piece in (room.yaml). */
  room?: RoomInfo;
}

export type RoomPlaceId = "wall" | "left" | "right" | "middle";

export interface RoomInfo {
  default: { width_mm: number; depth_mm: number; height_mm: number; floor: string; walls: string };
  limits: { width_mm: [number, number]; depth_mm: [number, number]; height_mm: [number, number] };
  floors: { id: string; label: string; kind: "planks" | "tiles" | "screed" | "carpet"; species?: string; colour?: string }[];
  walls: { id: string; label: string; colour: string }[];
  places: { id: RoomPlaceId; label: string }[];
  place_by_product: Record<string, RoomPlaceId>;
  place_by_family: Record<string, RoomPlaceId>;
}

/** The room as this browser keeps it; place "auto" stands the piece where such a piece usually stands. */
export interface RoomSettings {
  on: boolean;
  width_mm: number;
  depth_mm: number;
  height_mm: number;
  place: RoomPlaceId | "auto";
  floor: string;
  walls: string;
}

export interface RoomFitNote {
  status: "pass" | "warn" | "fail";
  text: string;
}

/** Whether a piece suits the room (POST /api/room/fit). */
export interface RoomFit {
  place: RoomPlaceId;
  fits: boolean;
  status: "pass" | "warn" | "fail";
  free_mm: Partial<Record<"front_mm" | "back_mm" | "left_mm" | "right_mm", number>>;
  notes: RoomFitNote[];
}

/** A joint of the design that offers a choice of fitting (handles, hinges, shelf pins, ...). */
export interface HardwareChoice {
  joint: string;
  label: string;
  /** The connection id in use now. */
  value: string;
  /** True when the user picked it, false when the cost level or a build preference chose it. */
  picked: boolean;
  count: number;
  options: ({ id: string; name: string; blurb: string; tool_tier: string; metal: boolean } & ProsCons)[];
}

export interface PartData {
  id: string;
  label: string;
  role: string;
  kind?: string;
  name: string;
  stock: string;
  stock_item: string;
  stock_category?: string;
  species: string;
  species_name: string;
  length_mm: number;
  width_mm: number;
  thickness_mm: number;
  center: Vec3;
  size: Vec3;
  grain: Axis;
  explode: Vec3;
  /** World axes of the part's length (grain), width and thickness. */
  axes?: [Axis, Axis, Axis];
  /** A board that is not a plain rectangle, or has openings. */
  outline?: Outline;
  /** Designed for this piece by the assistant. */
  custom?: boolean;
  /** Turned about the vertical axis, degrees counter-clockwise seen from above (size is before the turn). */
  yaw_deg?: number;
  /** Plan angle of the saw cut at each end, degrees (0: square). */
  end_cuts_deg?: [number, number];
}

export interface Outline {
  shape: TopShape;
  corner_radius_mm: number;
  /** Openings: u along the length, v across the width, from the board's centre (mm). */
  cutouts: { id: string; shape: "round" | "rect"; u: number; v: number; length_mm: number; width_mm: number;
             corner_radius_mm: number; label: string }[];
}

export interface JointData {
  id: string;
  kind: string;
  connection: string;
  parts: string[];
  position: Vec3;
  direction: Vec3;
  explode: Vec3;
  hardware: { component: string; label: string; stock: string; qty: number; length_mm?: number | null }[];
  params: Record<string, unknown>;
}

export interface MoverData {
  id: string;
  kind: "slide" | "hinge";
  label: string;
  parts: string[];
  joints: string[];
  axis: Vec3; // unit direction (API frame: z up, front is -y)
  travel_mm: number;
  origin: Vec3;
  angle_deg: number;
  params: Record<string, unknown>;
}

export interface BuyLine {
  kind: "wood" | "hardware" | "finish";
  stock: string;
  name: string;
  qty: number;
  unit_price: number | null;
  total: number | null;
  sku: string | null;
  url: string;
  uses: string;
  note: string;
  shop: string;
}

export interface TierQuote {
  id: string;
  label: string;
  pitch: string;
  ok: boolean;
  total: number | null;
  materials: Record<string, string>;
  hardwood_share: number;
  reason: string;
  fallbacks: string[];
  checks_ok: boolean;
  failed: string[];
  warnings: string[];
}

export type CheckStatus = "pass" | "warn" | "fail" | "info";

export interface CheckResult {
  rule: string;
  title: string;
  status: CheckStatus;
  summary: string;
  measured: string;
  limit: string;
  basis: string;
  source: string;
  fix: string;
  focus: string[];
}

export interface Step {
  id: string;
  title: string;
  summary: string;
  items: string[];
  tools: string[];
  rules: string[];
  hardware: string[];
  show: string[];
  focus: string[];
  joints: string[];
  explode: number;
  /** The holes and saw kerfs this step makes. */
  drill?: DrillRow[];
  /** Small dimensioned drawings (mm, x right, y down). */
  sketches?: Sketch[];
  /** How the piece lies while this step's parts go on: on its legs, upside down, on its left side, on the wall. */
  pose?: "upright" | "upside_down" | "on_side" | "hung";
  /** The buying step as data: each board with what is cut from it, and what else to buy. The first `cuts.length`
   *  items say the same in words, and so do those that start with "Also buy". */
  cuts?: { board: string; left: string; parts: { marks: string; count: number; size: string }[] }[];
  buys?: { name: string; qty: number; shop: string; note: string }[];
}

export interface DrillRow {
  what: string;
  parts: string;
  count: number;
  d_mm: number;
  depth_mm: number | null; // null: right through
  at: string;
  angle: string;
  kind: "hole" | "kerf";
  /** Where each hole is, one per hole counted (none for a bevel). */
  spots?: DrillSpot[];
}

/** One hole of a drill row: API frame (mm, z up, front is -y). */
export interface DrillSpot {
  /** The part it goes into; "" for the wall behind a wall piece. */
  part: string;
  joint: string;
  /** Where the bit goes in. */
  at: Vec3;
  /** Unit direction into the part. */
  dir: Vec3;
  /** A dowel hole's own depth (it can differ from the row's catalog depth). */
  depth_mm?: number;
  /** A saw kerf: the direction and length of the cut along the face. */
  along?: Vec3;
  len_mm?: number;
}

export type SketchShape =
  | { t: "rect"; x: number; y: number; w: number; h: number; c: string }
  | { t: "poly"; pts: number[][]; c: string }
  | { t: "path"; pts: number[][]; c: string; w: number }
  | { t: "circle"; x: number; y: number; r: number; c: string }
  | { t: "dim"; a: number[]; b: number[]; off: number; text: string }
  | { t: "text"; x: number; y: number; text: string; anchor: "start" | "middle" | "end" };

export interface Sketch {
  title: string;
  box: number[];
  shapes: SketchShape[];
  note: string;
}

export interface Measurement {
  id: string;
  label: string;
  value_mm: number;
  note: string;
}

export interface MaterialInfo {
  species: string;
  species_name: string;
  stock: string;
  stock_item: string;
  width_mm: number;
  thickness_mm: number;
}

export interface CutStrip {
  length_mm: number;
  parts: { id: string; label: string; x: number; y: number; l: number; w: number }[];
}

export interface Piece {
  sku: string;
  name: string;
  size_mm: number[];
  parts: string[];
  labels: string[];
  cuts: number;
  offcut: string;
  strips: CutStrip[];
}

export interface Purchase {
  shop: string;
  currency: string;
  retrieved: string;
  lines: BuyLine[];
  pieces: Piece[];
  cuts: number;
  totals: Record<string, number>;
  unpriced: string[];
  notes: string[];
  shops: string[];
  by_shop: Record<string, number>;
}

export interface DesignResult {
  spec: Required<Omit<DesignSpec, "species" | "thickness">> & {
    species: Record<string, string>;
    thickness: Record<string, number>;
  };
  ok: boolean;
  errors: string[];
  tiers: TierQuote[];
  leg_sections: number[];
  checks: CheckResult[];
  preferences?: PreferenceReport;
  title?: string;
  product?: string;
  family?: Family;
  /** Hours of work, drying time and the tools the build needs (a rough estimate). */
  effort?: { work_h: number; drying_h: number; tools: string[]; note: string } | null;
  /** The finish on the wood; a colour paints over the grain in 3D. */
  finish?: { id: string; label: string; colour: string | null };
  preview?: boolean;
  structure?: string;
  dimensions?: { length_mm: number; width_mm: number; height_mm: number };
  seat_height_mm?: number;
  edge_radius_mm?: number;
  materials?: Record<string, MaterialInfo>;
  /** Board thicknesses a person may choose, per role: now, the one chosen (null: the style's own), what the
   * shop sells the role's wood in (a board that covers its largest part) and the role's range. */
  thickness?: Record<string, { now: number; chosen: number | null; offered: number[]; range: [number, number] }>;
  parts?: PartData[];
  joints?: JointData[];
  hardware?: HardwareChoice[];
  movers?: MoverData[];
  /** What the drawer and compartment controls may offer (table drawers, shelf compartments). */
  layout?: Layout;
  /** A piece hung on the wall: how high it hangs, what carries it and every hole in the wall. */
  hung?: {
    mount_height_mm: number;
    mount: { connection: string; kind: "rods" | "brackets" | "cleat" | "hangers"; count: number; wall: string;
             wall_label: string; plug: string; auto: boolean; load: string };
    wall_holes: { x_mm: number; z_mm: number; what: string; joint: string }[];
  } | null;
  /** Own parts and openings: notes on how they were placed, and those left out with the reason. */
  own?: { parts: { id: string; part: string; notes: string[]; carries: string }[];
          left_out: { id: string; kind: "part" | "opening"; name: string; reason: string }[] };
  measurements?: Measurement[];
  notes?: string[];
  purchase?: Purchase;
  steps?: Step[];
}

/** A result with geometry: buildable, or a preview of a design that fails a check. */
export type ModelResult = DesignResult &
  Required<Pick<DesignResult, "parts" | "joints" | "dimensions" | "materials" | "measurements" | "title" | "product">>;

/** A successful result: everything the viewer and panels need is present. */
export type GoodResult = ModelResult & Required<Pick<DesignResult, "purchase" | "steps">>;

export function hasModel(r: DesignResult | null): r is ModelResult {
  return !!r && !!r.parts && !!r.joints && !!r.dimensions;
}

export function isGood(r: DesignResult | null): r is GoodResult {
  return !!r && r.ok && hasModel(r) && !!r.purchase && !!r.steps;
}

// ---- the part pane (POST /api/part, /api/part/preview) -----------------------------------------------

export type Verdict = "pass" | "warn" | "fail" | "error";

export interface PartChoice {
  value: string | number;
  label: string;
  note: string;
  ok: boolean;
  reason: string;
  /** Price change against the design as it is; null when either one has no price. */
  delta: number | null;
  verdict: Verdict;
  /** Fittings: one line on what this one is like. */
  blurb?: string;
  /** Handles: knob, bar, pull or hole, and the finish, for a small drawing. */
  shape?: string;
  finish?: string;
  pros?: string;
  cons?: string;
}

export interface PartEdit {
  id: string;
  label: string;
  kind: "number" | "choice";
  /** The input of the style this edit turns into (size_mark, length_mm, species, fronts, ...). */
  control: string;
  /** The part's own size this edit sets, or null for a setting in the style's own terms. */
  measure: "length" | "width" | "thickness" | null;
  value: string | number | null;
  value_label?: string;
  unit?: string;
  min?: number;
  max?: number;
  step?: number;
  choices?: PartChoice[];
  reset?: { label: string; patch: Partial<DesignSpec> } | null;
  note: string;
  /** Whether a change reaches the part's whole group (all four legs). */
  group: boolean;
  /** Fittings: the joint kind this edit picks hardware for. */
  joint?: string;
  /** What the change reaches when it is not the part's own group ("all 5 handles"). */
  scope?: string;
  /** A choice edit that also takes a value of its own within what can be built (a rim between the shop's
   * strips, a leg at a table height of its own): the range, the value now, and the value when it is one of its
   * own (null while one of the choices holds). Sent back with `free: true`. */
  free?: { min: number; max: number; step: number; unit: string; now: number; value: number | null };
}

export interface ChangeSummary {
  title: string;
  why: string;
  group: boolean;
  group_label: string;
  changes: { label: string; detail: string; parts: string[]; role: string }[];
  more: number;
  /** Every part the change touches, for the 3D view. */
  focus: string[];
  dims: string[];
  price: { before: number | null; after: number | null; delta: number | null; currency: string };
  checks: {
    verdict: Verdict;
    failing: string[];
    newly_failing: string[];
    fixed: string[];
    moved: { title: string; from: string; to: string }[];
  };
  errors: string[];
}

export interface PartSuggestion {
  id: string;
  title: string;
  reason: string;
  edit: string;
  value: string | number | null;
  patch: Partial<DesignSpec>;
  summary: ChangeSummary;
}

export interface PartInfo {
  part: {
    id: string;
    name: string;
    label: string;
    role: string;
    species: string;
    species_name: string;
    stock_item: string;
    length_mm: number;
    width_mm: number;
    thickness_mm: number;
    group: { one: string; many: string; count: number; ids: string[]; index: number };
    /** Designed for this piece by the assistant. */
    own?: boolean;
  };
  edits: PartEdit[];
  suggestions: PartSuggestion[];
  price: number | null;
  currency: string;
  verdict: Verdict;
}

export interface PartOption {
  scope: string;
  label: string;
  patch: Partial<DesignSpec>;
  summary: ChangeSummary;
}

export interface PartPreview {
  part: string;
  edit: string | null;
  title: string;
  why: string;
  options: PartOption[];
}

/** Whether a style sized by age also takes a height of its own (height_mm in its limits but not one of its
 * controls): unset, the age group's table or seat height holds. */
export function freeHeight(o: OptionInfo): boolean {
  return o.height_from !== "free" && o.size_marks.length > 0 && !!o.limits.height_mm
    && !(o.controls as string[]).includes("height_mm");
}
