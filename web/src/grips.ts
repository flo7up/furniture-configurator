// The handles a person pulls in the 3D view to change the piece: its overall sizes, and what a tapped part can do
// (a shelf up and down, a drawer along the front, the legs further in). Each handle knows where it sits, which way
// it goes, how far it may go and what change of the design a value stands for. No React and no three.js in here: the
// viewer draws the handles (three/Grips.tsx), pull.ts builds the piece while one is pulled.
import {
  freeHeight, hasModel, type DesignResult, type DesignSpec, type ModelResult, type OptionInfo, type PartData, type SizeMark,
  type Vec3, type Verdict,
} from "./types";

export interface GripSnap {
  value: number;
  label: string;
}

export interface Grip {
  /** "len", "wid", "hgt", "mount" for the whole piece; "part:<what>" for the tapped part. */
  key: string;
  title: string;
  /** Where the handle sits at `value`, and the way it goes as the value grows (API frame: mm, z up, front is -y). */
  at: Vec3;
  dir: Vec3;
  /** Value gained per millimetre the handle moves: 2 for a size that grows to both sides of the middle. */
  gain: number;
  /** Where `dir` points at the viewer the handle cannot be pulled along it: then it is pulled along this way. */
  aside?: { dir: Vec3; gain: number };
  value: number;
  min: number;
  max: number;
  step: number;
  /** Values the handle likes to stop at: the style's own sizes, the heights by age, the middle. */
  snaps: GripSnap[];
  /** The value in words: "1200 mm", "At the left". */
  text: (v: number) => string;
  /** The change of the design the value stands for. */
  patch: (v: number) => Partial<DesignSpec>;
}

/** What the handles read of the design: the settings of the piece as it was built (`result.spec`, every default
 * filled in), so a handle and the piece it sits on always agree. */
export type GripValues = Pick<DesignSpec,
  "length_mm" | "width_mm" | "height_mm" | "size_mark" | "top_shape" | "mount_height_mm" | "leg_inset_mm" | "rim_height_mm">;

const STEP = 10; // mm: the step the size sliders go in too
const mm = (v: number) => `${Math.round(v)} mm`;
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** Where the handle is when it stands for the value `v`. */
export function gripPoint(g: Grip, v: number): Vec3 {
  const d = (v - g.value) / g.gain;
  return [g.at[0] + g.dir[0] * d, g.at[1] + g.dir[1] * d, g.at[2] + g.dir[2] * d];
}

/** The value a pull comes to rest at: inside the range, on a snap that is within `magnet`, else on a step. */
export function settle(g: Grip, raw: number, magnet: number): number {
  const v = clamp(raw, g.min, g.max);
  if (v === g.min || v === g.max) return v; // an end need not be on a step
  let best: GripSnap | null = null;
  for (const s of g.snaps) {
    if (Math.abs(s.value - v) <= magnet && (!best || Math.abs(s.value - v) < Math.abs(best.value - v))) best = s;
  }
  if (best) return best.value;
  return clamp(Math.round(v / g.step) * g.step, g.min, g.max);
}

/** The next value up or down for the arrow keys. */
export const nudge = (g: Grip, v: number, by: number) => clamp(Math.round((v + by * g.step) / g.step) * g.step, g.min, g.max);

/** The diameters a round top may have. */
export function roundRange(o: OptionInfo): [number, number] | null {
  if (o.round_limits?.length === 2) return o.round_limits;
  const { length_mm: l, width_mm: w } = o.limits;
  return l && w ? [w[0], Math.min(l[1], w[1])] : null;
}

const has = (o: OptionInfo, c: string) => (o.controls as string[]).includes(c);

/** The part whose face reaches furthest along an axis: the biggest such face, the topmost, then the leftmost. */
function outermost(parts: PartData[], axis: 0 | 1 | 2, sign: 1 | -1): PartData | null {
  const reach = (p: PartData) => sign * p.center[axis] + p.size[axis] / 2;
  const far = Math.max(...parts.map(reach));
  const [a, b] = ([0, 1, 2] as const).filter((k) => k !== axis);
  const face = (p: PartData) => p.size[a] * p.size[b];
  const all = parts.filter((p) => reach(p) > far - 1.5);
  all.sort((p, q) => face(q) - face(p) || q.center[2] - p.center[2] || p.center[0] - q.center[0]);
  return all[0] ?? null;
}

function on(p: PartData, axis: 0 | 1 | 2, sign: 1 | -1): Vec3 {
  const at: Vec3 = [...p.center];
  at[axis] += (sign * p.size[axis]) / 2;
  return at;
}

/** The style's own sizes along one side, as stops for the handle. */
function presetSnaps(o: OptionInfo, k: "length_mm" | "width_mm" | "height_mm"): GripSnap[] {
  const [lo, hi] = o.limits[k] ?? [0, 0];
  const own = new Set(o.presets.filter((p) => p.top_shape !== "round").map((p) => p[k]).filter((v): v is number => !!v));
  return [...own].filter((v) => v >= lo && v <= hi).sort((a, b) => a - b).map((v) => ({ value: v, label: String(v) }));
}

/** Handles for the length, the depth and the height of the whole piece (and how high a wall piece hangs). */
export function sizeGrips(r: ModelResult, o: OptionInfo, v: GripValues, marks: SizeMark[]): Grip[] {
  const out: Grip[] = [];
  // fronts and drawers have their own handles and knobs in the middle; own parts may stand out of the piece
  const moving = new Set((r.movers ?? []).flatMap((m) => m.parts));
  const still = r.parts.filter((p) => !moving.has(p.id) && !p.custom);
  const parts = still.length ? still : r.parts;
  const label = (k: string) => o.labels[k] ?? k;
  const side = outermost(parts, 0, 1);
  const front = outermost(parts, 1, -1);
  if (v.top_shape === "round") {
    const range = roundRange(o);
    if (range && side && v.length_mm) {
      out.push({
        key: "len", title: "Diameter", at: on(side, 0, 1), dir: [1, 0, 0], gain: 2, value: v.length_mm,
        min: range[0], max: range[1], step: STEP, snaps: [], text: (x) => `Ø ${mm(x)}`,
        patch: (x) => ({ length_mm: x, width_mm: x }),
      });
    }
  } else {
    if (has(o, "length_mm") && o.limits.length_mm && side && v.length_mm) {
      out.push({
        key: "len", title: label("length_mm"), at: on(side, 0, 1), dir: [1, 0, 0], gain: 2, value: v.length_mm,
        min: o.limits.length_mm[0], max: o.limits.length_mm[1], step: STEP, snaps: presetSnaps(o, "length_mm"),
        text: mm, patch: (x) => ({ length_mm: x }),
      });
    }
    if (has(o, "width_mm") && o.limits.width_mm && front && v.width_mm) {
      out.push({
        key: "wid", title: label("width_mm"), at: on(front, 1, -1), dir: [0, -1, 0], gain: 2, value: v.width_mm,
        min: o.limits.width_mm[0], max: o.limits.width_mm[1], step: STEP, snaps: presetSnaps(o, "width_mm"),
        text: mm, patch: (x) => ({ width_mm: x }),
      });
    }
  }
  const height = heightGrip(r, o, v, marks, parts);
  if (height) out.push(height);
  if (r.hung && has(o, "mount_height_mm") && o.limits.mount_height_mm && v.mount_height_mm) {
    const low = outermost(parts, 2, -1);
    if (low) {
      out.push({
        key: "mount", title: label("mount_height_mm"), at: on(low, 2, -1), dir: [0, 0, 1], gain: 1,
        value: v.mount_height_mm, min: o.limits.mount_height_mm[0], max: o.limits.mount_height_mm[1], step: STEP,
        snaps: [], text: mm, patch: (x) => ({ mount_height_mm: x }),
      });
    }
  }
  return out;
}

function heightGrip(r: ModelResult, o: OptionInfo, v: GripValues, marks: SizeMark[], parts: PartData[]): Grip | null {
  const range = o.limits.height_mm;
  if (!range) return null;
  const byAge = freeHeight(o);
  if (!byAge && !has(o, "height_mm")) return null;
  const ages = byAge
    ? marks.filter((m) => o.size_marks.includes(m.size_mark) && o.heights[String(m.size_mark)])
      .map((m) => ({ mark: m.size_mark, mm: o.heights[String(m.size_mark)].height_mm,
                     label: o.heights[String(m.size_mark)].label || m.age_indication }))
    : [];
  const value = v.height_mm ?? ages.find((a) => a.mark === v.size_mark)?.mm ?? null;
  if (value === null) return null;
  // The board that is this high: a bed's frame, not its headboard; a play table's top, not the rim on it.
  const lift = r.hung?.mount_height_mm ?? 0;
  const level = parts.filter((p) => Math.abs(p.center[2] + p.size[2] / 2 - lift - value) < 2.5);
  const top = outermost(level.length ? level : parts, 2, 1);
  if (!top) return null;
  /** The age group a height belongs to: the one chosen now, where two share a height. */
  const ageAt = (x: number) => {
    const at = ages.filter((a) => a.mm === x);
    return at.find((a) => a.mark === v.size_mark) ?? at[0];
  };
  const stops = byAge
    ? [...new Set(ages.map((a) => a.mm))].filter((x) => x >= range[0] && x <= range[1]).sort((a, b) => a - b)
      .map((x) => ({ value: x, label: ageAt(x)!.label }))
    : presetSnaps(o, "height_mm");
  return {
    key: "hgt", title: o.labels.height_mm ?? "Height", at: on(top, 2, 1), dir: [0, 0, 1], gain: 1, value,
    min: range[0], max: range[1], step: STEP, snaps: stops,
    text: (x) => (ageAt(x) ? `${mm(x)} · ${ageAt(x)!.label}` : mm(x)),
    // an age group brings its own height; any other height is one of its own, checked against the age group
    patch: (x) => {
      const age = ageAt(x);
      return age ? { size_mark: age.mark, height_mm: null } : { height_mm: x };
    },
  };
}

/** Handles for the tapped part: what it can do besides changing with the whole piece. */
export function partGrips(r: ModelResult, o: OptionInfo, v: GripValues, spec: DesignSpec, id: string): Grip[] {
  const p = r.parts.find((x) => x.id === id);
  if (!p || p.custom) return [];
  const shelf = shelfGrip(r, o, p);
  if (shelf) return [shelf];
  if (p.role === "fronts") return drawerGrips(r, o, p);
  if (p.role === "rim") return rimGrip(r, o, v, p);
  if (p.role === "legs" || p.role === "ends") return insetGrip(o, v, spec, p);
  return [];
}

/** A board between two compartments: up gives the one below more room and the one above less. */
function shelfGrip(r: ModelResult, o: OptionInfo, p: PartData): Grip | null {
  const gaps = r.layout?.compartments_mm ?? [];
  if (!has(o, "compartments_mm") || gaps.length < 2 || p.kind !== "shelf") return null;
  const boards = r.parts.filter((x) => x.role === p.role && x.kind === "shelf" && !x.custom);
  const top = outermost(boards, 2, 1)!;
  // the levels from the top board down: the loose shelves behind doors sit between them and are not one of these
  let z = top.center[2];
  let below = -1;
  for (let i = 0; i < gaps.length - 1; i++) {
    z -= gaps[i] + p.size[2];
    if (Math.abs(p.center[2] - z) < 3) below = i + 1;
  }
  if (below < 0) return null;
  const least = r.layout?.min_gap_mm ?? 0;
  const both = gaps[below - 1] + gaps[below];
  if (both - 2 * least < STEP) return null;
  const even = Math.round(both / 2);
  return {
    key: "part:shelf", title: `${p.name}`, at: on(p, 1, -1), dir: [0, 0, 1], gain: 1, value: Math.round(gaps[below]),
    min: least, max: Math.floor(both - least), step: STEP, snaps: [{ value: even, label: "even" }],
    text: (x) => `${mm(x)} below · ${mm(both - x)} above`,
    // The others keep the height they have; the one above takes what is left, so they always add up.
    patch: (x) => {
      const next = gaps.map((g, i) => (i === below ? x : i === below - 1 ? 0 : Math.round(g)));
      const equal = gaps.every((g, i) => Math.abs((i === below ? x : i === below - 1 ? both - x : g) - both / 2) <= 1);
      // unset is "all equal", but for a style that starts with unequal ones (a wardrobe's hat shelf)
      return { compartments_mm: equal && !o.defaults.compartments_mm ? null : next, drawer_travel_mm: null };
    },
  };
}

const PLACES = ["left", "center", "right"] as const;
const PLACE_TEXT = ["At the left", "In the middle", "At the right"];

/** A drawer at the front of a table: along the front (where there is room), wider and higher. */
function drawerGrips(r: ModelResult, o: OptionInfo, p: PartData): Grip[] {
  const L = r.layout;
  const side = L?.sides?.front;
  if (!L || r.family !== "table" || !/^drawer-\d+-front$/.test(p.id)) return [];
  const width = L.front_width_mm ?? side?.front_width_mm ?? null;
  const row = r.parts.filter((x) => x.role === "fronts" && /^drawer-\d+-front$/.test(x.id)).sort((a, b) => a.center[0] - b.center[0]);
  const n = row.length;
  const i = row.findIndex((x) => x.id === p.id);
  const align = L.drawer_align ?? "center";
  const face = p.center[1] - p.size[1] / 2;
  const out: Grip[] = [];
  // How far each edge of this front goes per millimetre of width: the row keeps its place, so an inner edge may
  // stand still while the outer one moves. The width's handle is on the edge that moves most: `wide` is its side.
  const right = align === "left" ? i + 1 : align === "right" ? i + 1 - n
    : align === "sides" ? (i < Math.floor((n + 1) / 2) ? i + 1 : i + 1 - n) : i + 1 - n / 2;
  const left = right - 1;
  const [wide, slope] = Math.abs(right) >= Math.abs(left) ? [1, right] : [-1, left];
  const travel = (side?.room_mm ?? 0) / 2; // from the middle to one end
  if (has(o, "drawer_align") && travel >= STEP) {
    out.push({
      key: "part:place", title: n > 1 ? "Drawers" : "Drawer", at: [p.center[0], face, p.center[2] + p.size[2] / 2], dir: [1, 0, 0],
      gain: 1 / travel, value: align === "left" ? -1 : align === "right" ? 1 : 0, min: -1, max: 1, step: 1, snaps: [],
      text: (x) => PLACE_TEXT[x + 1], patch: (x) => ({ drawer_align: PLACES[x + 1] }),
    });
  }
  if (has(o, "drawer_width_mm") && width !== null && L.drawer_width_mm && L.drawer_width_mm[1] - L.drawer_width_mm[0] >= STEP) {
    out.push({
      key: "part:width", title: "Drawer width", at: [p.center[0] + (wide * p.size[0]) / 2, face, p.center[2]], dir: [Math.sign(slope), 0, 0],
      gain: 1 / Math.abs(slope), value: Math.round(width), min: L.drawer_width_mm[0], max: L.drawer_width_mm[1], step: STEP,
      snaps: [], text: mm, patch: (x) => ({ drawer_width_mm: x }),
    });
  }
  if (has(o, "drawer_height_mm") && L.front_height_mm && L.drawer_height_mm && L.drawer_height_mm[1] - L.drawer_height_mm[0] >= STEP) {
    out.push({
      key: "part:height", title: "Drawer height",
      // off the middle, clear of the other two: a low front has little room for three
      at: [p.center[0] - wide * p.size[0] * 0.3, face, p.center[2] - p.size[2] / 2], dir: [0, 0, -1], gain: 1,
      value: Math.round(L.front_height_mm), min: L.drawer_height_mm[0], max: L.drawer_height_mm[1], step: STEP, snaps: [],
      text: mm, patch: (x) => ({ drawer_height_mm: x }),
    });
  }
  return out;
}

/** The rim of a play tray: higher or lower, stopping where the shop sells a strip of that height. */
function rimGrip(r: ModelResult, o: OptionInfo, v: GripValues, p: PartData): Grip[] {
  const range = r.layout?.rim_height_mm;
  if (!range || !v.rim_height_mm) return [];
  const [lo, hi] = range;
  if (hi - lo < 5) return [];
  return [{
    key: "part:rim", title: "Rim", at: on(p, 2, 1), dir: [0, 0, 1], gain: 1, value: v.rim_height_mm, min: lo, max: hi, step: 5,
    snaps: (o.tray?.rim_heights_mm ?? []).filter((x) => x >= lo && x <= hi).map((x) => ({ value: x, label: String(x) })),
    text: (x) => `${mm(x)} high`, patch: (x) => ({ rim_height_mm: x }),
  }];
}

/** A leg in one of the corners goes in from both sides, so across; an end panel goes in from the end. All of them
 * alike. Under a rounded top the legs follow the curve: there the inset is a number in the part pane only. */
function insetGrip(o: OptionInfo, v: GripValues, spec: DesignSpec, p: PartData): Grip[] {
  const range = o.limits.leg_inset_mm;
  const corners = !spec.legs || spec.legs.pattern === "corners";
  const square = !v.top_shape || v.top_shape === "rectangle";
  if (!range || !has(o, "leg_inset_mm") || !corners || !square || Math.abs(p.center[0]) < 20) return [];
  const inX = p.center[0] > 0 ? -1 : 1;
  const inY = p.role === "legs" ? (p.center[1] > 0 ? -1 : 1) : 0;
  const at: Vec3 = [p.center[0] - (inX * p.size[0]) / 2, p.center[1] - ((inY || 1) * p.size[1]) / 2, p.center[2]];
  return [{
    key: "part:inset", title: o.labels.leg_inset_mm ?? "Leg inset", at,
    ...(inY
      ? { dir: [inX * Math.SQRT1_2, inY * Math.SQRT1_2, 0] as Vec3, gain: Math.SQRT1_2, aside: { dir: [inX, 0, 0] as Vec3, gain: 1 } }
      : { dir: [inX, 0, 0] as Vec3, gain: 1 }),
    value: v.leg_inset_mm ?? range[0], min: range[0], max: range[1], step: 5, snaps: [],
    text: (x) => `${mm(x)} in from the edge`, patch: (x) => ({ leg_inset_mm: x }),
  }];
}

// ---- where the piece can be built -----------------------------------------------------------------

/** How the piece comes out at one value of a handle: `error` where it cannot be built at all. */
export interface Probe {
  value: number;
  verdict: Verdict;
  /** What it costs there, where it passes. */
  total?: number | null;
}

const SAMPLES = 12;
/** Values to try along a handle's way: evenly spaced, its ends, its stops and where it is now. */
export function sampleValues(g: Grip): number[] {
  const n = Math.min(SAMPLES, Math.max(1, Math.round((g.max - g.min) / g.step)));
  const out = new Set<number>([g.min, g.max, g.value, ...g.snaps.map((s) => s.value)]);
  for (let i = 1; i < n; i++) out.add(clamp(Math.round((g.min + ((g.max - g.min) * i) / n) / g.step) * g.step, g.min, g.max));
  return [...out].sort((a, b) => a - b).slice(0, 24);
}

const good = (v: Verdict) => v === "pass" || v === "warn";

export function verdictOf(r: DesignResult): Verdict {
  if (!hasModel(r)) return "error";
  const all = new Set(r.checks.map((c) => c.status));
  return all.has("fail") || !r.ok ? "fail" : all.has("warn") ? "warn" : "pass";
}

/** The step halfway between each two neighbours that came out differently: asked again and again, it finds where
 * passing turns into failing in a few tries. Empty once every such place is known to the step. */
export function refineValues(g: Grip, probes: Probe[]): number[] {
  const out: number[] = [];
  const s = [...probes].sort((a, b) => a.value - b.value);
  for (let i = 1; i < s.length; i++) {
    const [lo, hi] = [s[i - 1], s[i]];
    if (good(lo.verdict) === good(hi.verdict)) continue;
    const first = (Math.floor(lo.value / g.step) + 1) * g.step; // the steps strictly between the two
    const last = (Math.ceil(hi.value / g.step) - 1) * g.step;
    if (first <= last) out.push(Math.round((first + last) / 2 / g.step) * g.step);
  }
  return out;
}

/** The stretches of the handle's way along which every value tried passes the checks. */
export function goodSpans(probes: Probe[]): [number, number][] {
  const out: [number, number][] = [];
  let from: number | null = null;
  let last = 0;
  for (const p of [...probes].sort((a, b) => a.value - b.value)) {
    if (good(p.verdict)) {
      from ??= p.value;
      last = p.value;
    } else if (from !== null) {
      out.push([from, last]);
      from = null;
    }
  }
  if (from !== null) out.push([from, last]);
  return out;
}

/** The nearest value at which the piece can be built, for a handle let go where it cannot. */
export function nearestBuilt(v: number, probes: Probe[]): number | null {
  const able = probes.filter((p) => p.verdict !== "error");
  if (!able.length) return null;
  return able.reduce((a, b) => (Math.abs(b.value - v) < Math.abs(a.value - v) ? b : a)).value;
}
