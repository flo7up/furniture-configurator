// Shapes returned by the Python API (src/furniture_configurator/api.py and design.to_json).

export type Vec3 = [number, number, number];
export type Axis = "x" | "y" | "z";

export interface DesignSpec {
  option: string;
  size_mark?: number | null;
  length_mm?: number | null;
  width_mm?: number | null;
  tier?: string | null;
  species?: Record<string, string>;
  leg_section_mm?: number | null;
  leg_inset_mm?: number | null;
  shop?: string;
}

export interface OptionInfo {
  id: string;
  name: string;
  tagline: string;
  concept: string;
  pros: string;
  cons: string;
  tool_tier: string;
  structure: { id: string; pattern: string };
  defaults: { size_mark: number; length_mm: number; width_mm: number; tier: string; leg_inset_mm: number };
  limits: Record<string, [number, number]>;
  size_marks: number[];
  roles: string[];
}

export interface SizeMark {
  size_mark: number;
  colour: string;
  age_indication: string;
  seat_height_mm: number | null;
  table_height_mm: number | null;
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

export interface CatalogInfo {
  options: OptionInfo[];
  size_marks: SizeMark[];
  tiers: TierInfo[];
  species: SpeciesInfo[];
  shops: { id: string; shop: string; currency: string; retrieved: string }[];
  rules: Record<string, string>;
}

export interface PartData {
  id: string;
  label: string;
  role: string;
  name: string;
  stock: string;
  stock_item: string;
  species: string;
  species_name: string;
  length_mm: number;
  width_mm: number;
  thickness_mm: number;
  center: Vec3;
  size: Vec3;
  grain: Axis;
  explode: Vec3;
}

export interface JointData {
  id: string;
  kind: string;
  connection: string;
  parts: string[];
  position: Vec3;
  direction: Vec3;
  explode: Vec3;
  hardware: { component: string; label: string; stock: string; qty: number }[];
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

export interface DesignResult {
  spec: Required<Omit<DesignSpec, "species">> & { species: Record<string, string> };
  ok: boolean;
  errors: string[];
  tiers: TierQuote[];
  leg_sections: number[];
  title?: string;
  structure?: string;
  dimensions?: { length_mm: number; width_mm: number; height_mm: number };
  seat_height_mm?: number;
  edge_radius_mm?: number;
  materials?: Record<string, MaterialInfo>;
  parts?: PartData[];
  joints?: JointData[];
  measurements?: Measurement[];
  notes?: string[];
  purchase?: {
    shop: string;
    currency: string;
    retrieved: string;
    lines: BuyLine[];
    pieces: { sku: string; name: string; parts: string[]; labels: string[]; cuts: number; offcut: string }[];
    cuts: number;
    totals: Record<string, number>;
    unpriced: string[];
    notes: string[];
  };
  steps?: Step[];
}

/** A successful result: everything the viewer and panels need is present. */
export type GoodResult = DesignResult & Required<Pick<DesignResult, "parts" | "joints" | "purchase" | "steps" | "dimensions" | "materials" | "measurements">>;

export function isGood(r: DesignResult | null): r is GoodResult {
  return !!r && r.ok && !!r.parts && !!r.purchase && !!r.steps;
}
