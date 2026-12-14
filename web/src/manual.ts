// The PDF build manual: line drawings of every step from the 3D view (three/ManualStudio.tsx), laid out by the
// server (POST /api/manual/pdf) with the parts, fittings, tools and steps of the design, and downloaded.
import { manualQueue, PRIMARY, type Corner, type Dir, type HoleRow, type Shot } from "./three/ManualStudio";
import type { GoodResult, JointData, PartData, Step } from "./types";

/** A step's close-up of one joint's fittings: a square picture, where that joint is in the step's picture, and
 * the corner of that picture where the round inset goes. */
export interface ManualDetail {
  url: string;
  at: [number, number];
  corner: Corner;
}

export interface ManualPictures {
  cover: string;
  steps: Record<string, string>;
  details: Record<string, ManualDetail>;
  parts: Record<string, string>;
}

/** Fittings that are bought: not glue, and not the kerfs and holes the joints draw. */
const fittingCount = (j: JointData) => j.hardware.filter((h) => !/glue/i.test(h.label)).length;

/**
 * The joints a step's close-up may show: those that hold a part the step works on and have the most kinds of
 * fittings, all of one kind and connection (the four leg corners, say). The step's picture picks the one that
 * shows best near its free corner.
 */
export function zoomJoints(step: Step, joints: Map<string, JointData>): string[] {
  if (!step.joints.length) return [];
  if (!(step.hardware.length || (step.drill ?? []).length)) return [];
  const focus = new Set(step.focus);
  const rated: { j: JointData; score: number }[] = [];
  for (const id of step.joints) {
    const j = joints.get(id);
    if (!j) continue;
    const n = fittingCount(j);
    if (!n) continue;
    rated.push({ j, score: n + (j.parts.some((p) => focus.has(p)) ? 10 : 0) });
  }
  if (!rated.length) return [];
  const top = rated.reduce((a, b) => (b.score > a.score ? b : a));
  return rated
    .filter((r) => r.score === top.score && r.j.kind === top.j.kind && r.j.connection === top.j.connection)
    .map((r) => r.j.id);
}

const MARK = /^([A-Za-z]+)(\d+)([A-Za-z]*)$/;

/** Part marks with runs shortened, as the server writes them: L1, L2, L3, L4 -> L1–L4, F1L, F2L, F3L -> F1L–F3L. */
export function marks(labels: string[]): string {
  const key = (m: string): [string, string, number] => {
    const g = m.match(MARK);
    return g ? [g[1], g[3], Number(g[2])] : [m, "", 0];
  };
  const sorted = [...new Set(labels)].sort((a, b) => {
    const [pa, sa, na] = key(a);
    const [pb, sb, nb] = key(b);
    return pa.localeCompare(pb) || sa.localeCompare(sb) || na - nb || a.localeCompare(b);
  });
  const out: string[] = [];
  let i = 0;
  while (i < sorted.length) {
    let j = i;
    const m = sorted[i].match(MARK);
    while (m && j + 1 < sorted.length) {
      const nx = sorted[j + 1].match(MARK);
      if (!nx || nx[1] !== m[1] || nx[3] !== m[3] || Number(nx[2]) !== Number(m[2]) + (j + 1 - i)) break;
      j++;
    }
    out.push(j - i >= 2 ? `${sorted[i]}–${sorted[j]}` : sorted.slice(i, j + 1).join(", "));
    i = j + 1;
  }
  return out.join(", ");
}

/** Parts of the same shape and stock: one drawing on the parts page. Keyed by the first part's id. */
export function partGroups(parts: PartData[]): PartData[][] {
  const groups = new Map<string, PartData[]>();
  for (const p of parts) {
    const size = [...p.size].map((v) => Math.round(v)).sort((a, b) => a - b).join("x");
    const key = [size, p.stock, p.outline ? JSON.stringify(p.outline) : "", (p.end_cuts_deg ?? []).join(",")].join("|");
    groups.set(key, [...(groups.get(key) ?? []), p]);
  }
  return [...groups.values()];
}

/** Labels for a step's parts: each mark, or one label for a long run (19 slats get "S1–S19"). */
function stepLabels(step: Step, byId: Map<string, PartData>): Shot["labels"] {
  const ps = step.focus.map((id) => byId.get(id)).filter((p): p is PartData => !!p);
  if (ps.length <= 12) return ps.map((p) => ({ text: p.label, parts: [p.id] }));
  const runs = new Map<string, PartData[]>();
  for (const p of ps) {
    // one tag per letter and ending: F1L, F2L, F3L, F4L share one, F1R… another
    const g = p.label.match(MARK);
    const k = g ? `${g[1]}#${g[3]}` : p.label;
    runs.set(k, [...(runs.get(k) ?? []), p]);
  }
  const out: Shot["labels"] = [];
  for (const run of runs.values()) {
    if (run.length < 3) for (const p of run) out.push({ text: p.label, parts: [p.id] });
    else {
      const mid = Math.floor(run.length / 2);
      const order = [run[mid], ...run.slice(0, mid).reverse(), ...run.slice(mid + 1)];
      out.push({ text: marks(run.map((p) => p.label)), parts: order.map((p) => p.id) });
    }
  }
  return out.slice(0, 14);
}

function holes(step: Step): HoleRow[] {
  const out: HoleRow[] = [];
  for (const row of step.drill ?? []) {
    const spots = (row as { spots?: HoleRow["spots"] }).spots;
    if (spots?.length) out.push({ d_mm: row.d_mm, depth_mm: row.depth_mm, kind: row.kind, spots });
  }
  return out;
}

/** A step without parts to show: buying and cutting, before any part is in hand. */
export function pictureless(step: Step): boolean {
  return step.focus.length === 0 && step.explode >= 0.99;
}

const STEP_W = 1400;
const STEP_H = 1000;

/** Draw every picture of the manual, one after another. */
export async function drawManualPictures(
  good: GoodResult, onProgress?: (done: number, total: number) => void,
): Promise<ManualPictures> {
  const byId = new Map(good.parts.map((p) => [p.id, p]));
  const groups = partGroups(good.parts);
  const steps = good.steps.filter((s) => !pictureless(s));
  const jointsById = new Map(good.joints.map((j) => [j.id, j]));
  const zooms = new Map(steps.map((s) => [s.id, zoomJoints(s, jointsById)]));
  const total = 1 + steps.length + [...zooms.values()].filter((z) => z.length).length + groups.length;
  let done = 0;
  const tick = () => onProgress?.(++done, total);
  const out: ManualPictures = { cover: "", steps: {}, details: {}, parts: {} };
  const base = { result: good, holes: [] as HoleRow[] };

  const cover = await manualQueue.render({
    ...base, key: "cover", show: null, focus: [], joints: null, explode: 0, insert: [], labels: [],
    width: 1600, height: 1150, dir: PRIMARY,
  });
  out.cover = cover?.url ?? "";
  tick();

  let prefer: Dir | undefined;
  for (const s of steps) {
    const assembling = s.explode < 0.05 && s.focus.length > 0;
    const insert = assembling ? s.focus.filter((id) => {
      const p = byId.get(id);
      return !!p && Math.hypot(...p.explode) > 1;
    }) : [];
    const pic = await manualQueue.render({
      ...base,
      key: `step-${s.id}`,
      show: s.show.length ? s.show : null,
      focus: s.focus,
      joints: s.joints,
      explode: s.explode,
      insert,
      labels: stepLabels(s, byId),
      holes: holes(s),
      width: STEP_W,
      height: STEP_H,
      prefer,
      mark: zooms.get(s.id),
    });
    if (pic) {
      out.steps[s.id] = pic.url;
      prefer = pic.dir;
    }
    tick();
    if (!zooms.get(s.id)?.length) continue;
    const zoom = pic?.joint;
    const detail = zoom && pic.at && pic.corner ? await manualQueue.render({
      ...base,
      key: `detail-${s.id}`,
      show: s.show.length ? s.show : null,
      focus: s.focus,
      joints: s.joints,
      explode: s.explode,
      insert,
      labels: [],
      holes: holes(s),
      width: 720,
      height: 720,
      prefer: pic.dir,
      zoom,
    }) : null;
    if (detail && pic?.at && pic.corner) out.details[s.id] = { url: detail.url, at: pic.at, corner: pic.corner };
    tick();
  }

  for (const g of groups) {
    const p = g[0];
    const pic = await manualQueue.render({
      ...base, key: `part-${p.id}`, show: [p.id], focus: [], joints: [], explode: 0, insert: [], labels: [],
      width: 640, height: 460, dir: PRIMARY,
    });
    if (pic) out.parts[p.id] = pic.url;
    tick();
  }
  return out;
}

/** Ask the server for the PDF of this design with these pictures. */
export async function fetchManualPdf(good: GoodResult, name: string, pictures: ManualPictures): Promise<Blob> {
  const r = await fetch("/api/manual/pdf", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ spec: good.spec, name, pictures }),
  });
  if (!r.ok) {
    let detail = "";
    try {
      const j = await r.json();
      detail = typeof j.detail === "string" ? j.detail : "";
    } catch {
      /* not JSON */
    }
    throw new Error(detail || `The PDF could not be made (${r.status})`);
  }
  return r.blob();
}

/** True when the 3D view is there to draw the pictures (else the PDF has the text and lists only). */
export const canDraw = () => manualQueue.ready;

if (typeof location !== "undefined" && new URLSearchParams(location.search).has("debug")) {
  Object.assign(window, { __fcManual: { drawManualPictures, partGroups, marks } });
}
