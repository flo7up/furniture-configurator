import * as THREE from "three";
import type { JointData, ModelResult, PartData, Step, Vec3 } from "../types";

/**
 * The film of a piece being built, planned from its own build steps: the boards are laid out, sanded, drilled and
 * oiled, then every part goes on in the step that joins it, its dowels before it and its screws after, the piece
 * lying as the manual says (upside down, on its side, on the wall). Nothing here knows a kind of furniture: which
 * parts, holes and fittings, in which order and which way up, all comes from the steps.
 *
 * Pure geometry over time: `buildFilm` plans it, `Film.sample(t)` says where everything is at second `t`.
 * Metres, y up, z to the front; "piece" offsets are in the assembled piece's own frame, before it is turned.
 */

const M = 0.001;
const v3 = (x = 0, y = 0, z = 0) => new THREE.Vector3(x, y, z);
/** An API vector (mm, z up, front -y) in metres, y up. */
const three = (v: Vec3 | number[]) => v3(v[0] * M, v[2] * M, -v[1] * M);
const dir3 = (v: Vec3 | number[]) => v3(v[0], v[2], -v[1]).normalize();
const clamp01 = (t: number) => Math.min(1, Math.max(0, t));
export const ease = (t: number) => {
  const u = clamp01(t);
  return u * u * (3 - 2 * u);
};
const bump = (t: number) => Math.sin(Math.PI * clamp01(t));

export type Pose = NonNullable<Step["pose"]>;
const POSE_Q: Record<Pose, THREE.Quaternion> = {
  upright: new THREE.Quaternion(),
  hung: new THREE.Quaternion(),
  upside_down: new THREE.Quaternion().setFromAxisAngle(v3(1, 0, 0), Math.PI),
  on_side: new THREE.Quaternion().setFromAxisAngle(v3(0, 0, 1), Math.PI / 2),
};

/** Where a part rests: on the floor with the boards laid out, or in the piece, pulled out by an offset. */
type Spot = { floor: { p: THREE.Vector3; q: THREE.Quaternion } } | { off: THREE.Vector3 };

interface Move {
  t0: number;
  t1: number;
  to: Spot;
  /** Goes round the piece on this side rather than through it (piece frame, metres at the middle of the way). */
  round?: THREE.Vector3;
}

interface Track {
  id: string;
  part: PartData;
  centre: THREE.Vector3;
  half: THREE.Vector3;
  yaw: THREE.Quaternion;
  born: number;
  start: Spot;
  moves: Move[];
  /** Little lifts off the floor: sanding, a coat of oil. */
  hops: { t0: number; t1: number; h: number }[];
  /** Bare wood until here, finished from the second moment on. */
  coat: [number, number];
}

interface Fit {
  t0: number;
  t1: number;
  /** Where it comes from, seen from its place. */
  from: THREE.Vector3;
  /** The part it is fixed to first: it moves with that one. Empty: the wall. */
  anchor: string;
}

/** A door, drawer or flap (index into the movers) open for a while. */
interface Open {
  mover: number;
  t0: number;
  t1: number;
}

export type ToolKind = "drill" | "saw";
interface Visit {
  t0: number;
  t1: number;
  tool: ToolKind;
  part: string | null;
  at: THREE.Vector3;
  dir: THREE.Vector3;
  along: THREE.Vector3 | null;
  depth: number;
  d: number;
}

export interface FilmHole {
  key: string;
  t: number;
  /** null: in the wall. */
  part: string | null;
  at: THREE.Vector3;
  dir: THREE.Vector3;
  d: number;
}

export interface Chapter {
  /** The build step it shows (index into the steps). */
  step: number;
  id: string;
  title: string;
  text: string;
  hardware: string[];
  t0: number;
  t1: number;
  /** What the camera frames. */
  box: THREE.Box3;
}

export interface PartFrame {
  p: THREE.Vector3;
  q: THREE.Quaternion;
  scale: number;
  /** 1 bare wood .. 0 oiled or painted. */
  bare: number;
}

export interface ToolFrame {
  tool: ToolKind;
  p: THREE.Vector3;
  q: THREE.Quaternion;
  /** 0 out of sight .. 1 at work. */
  show: number;
  /** Diameter of the bit (metres). */
  d: number;
  turning: boolean;
}

/** Everything at one moment. Part, joint and tool places are in the group's own frame. */
export interface FilmFrame {
  t: number;
  group: { p: THREE.Vector3; q: THREE.Quaternion };
  parts: Map<string, PartFrame>;
  joints: Map<string, THREE.Vector3 | null>;
  tool: ToolFrame | null;
  /** How far each door, drawer and flap is open (the last scene). */
  open: number[];
  /** Saw kerfs and hanger bolts drawn on their parts. */
  kerfs: boolean;
  bolts: boolean;
}

const FLY = 0.85; // from the floor to beside its place
const SLIDE = 0.45; // from there into its place
const HOVER = 1; // share of the exploded view's distance parts wait at
const GAP = 0.45; // a breath between two steps
const STANDOFF = 0.5; // a piece that ends up at a wall is put together this far before it

interface Kit {
  centre: THREE.Vector3;
  half: THREE.Vector3;
  explode: THREE.Vector3;
}

const kitOf = (p: PartData): Kit => ({
  centre: three(p.center),
  half: v3((p.size[0] * M) / 2, (p.size[2] * M) / 2, (p.size[1] * M) / 2),
  explode: three(p.explode),
});
const yawOf = (p: PartData) => new THREE.Quaternion().setFromAxisAngle(v3(0, 1, 0), ((p.yaw_deg ?? 0) * Math.PI) / 180);

/** Half the height, width and depth of a box turned by `q`. */
function turnedHalf(half: THREE.Vector3, q: THREE.Quaternion, out = v3()) {
  const e = new THREE.Matrix4().makeRotationFromQuaternion(q).elements;
  const r = (row: number) => Math.abs(e[row]) * half.x + Math.abs(e[row + 4]) * half.y + Math.abs(e[row + 8]) * half.z;
  return out.set(r(0), r(1), r(2));
}

// ---- the boards laid out ---------------------------------------------------------------------------------------

/** Neat piles of like boards on the floor, left of `right`, the largest at the back; clear of a wall at `back`. */
function layOut(parts: PartData[], right: number, back: number | null): Map<string, { p: THREE.Vector3; q: THREE.Quaternion }> {
  interface Pile {
    ids: { id: string; q: THREE.Quaternion }[];
    l: number;
    w: number;
    t: number;
  }
  const piles = new Map<string, Pile[]>();
  for (const p of parts) {
    const { half } = kitOf(p);
    const axes = [[half.x, 0], [half.y, 1], [half.z, 2]].sort((a, b) => b[0] - a[0]);
    const unit = [v3(1, 0, 0), v3(0, 1, 0), v3(0, 0, 1)];
    // the longest side along x, the thinnest up
    const [a, b, c] = axes.map(([, i]) => unit[i]);
    const from = new THREE.Matrix4().makeBasis(a, c, b);
    const to = new THREE.Matrix4().makeBasis(v3(1, 0, 0), v3(0, 1, 0), v3(0, 0, 1));
    if (from.determinant() < 0) from.makeBasis(a, c, b.clone().negate());
    const q = new THREE.Quaternion().setFromRotationMatrix(to.multiply(from.transpose())).multiply(yawOf(p).invert());
    const [l, w, t] = axes.map(([h]) => h * 2);
    const key = [p.species, p.role === "slats" ? "slats" : "", ...[l, w, t].map((x) => Math.round(x * 100))].join("/");
    const list = piles.get(key) ?? [];
    let pile = list[list.length - 1];
    if (!pile || (pile.ids.length + 1) * t > 0.2) list.push((pile = { ids: [], l, w, t }));
    pile.ids.push({ id: p.id, q });
    piles.set(key, list);
  }
  const all = [...piles.values()].flat().sort((a, b) => b.l * b.w - a.l * a.w);
  const gap = 0.07;
  const area = all.reduce((s, p) => s + (p.l + gap) * (p.w + gap), 0);
  const wide = Math.max(...all.map((p) => p.l), Math.sqrt(area * 1.5));
  const rows: { piles: Pile[]; x: number; d: number }[] = [];
  for (const p of all) {
    const row = rows.find((r) => r.x + p.l <= wide + 1e-6 && p.w <= r.d + 0.001);
    if (row) {
      row.piles.push(p);
      row.x += p.l + gap;
    } else rows.push({ piles: [p], x: p.l + gap, d: p.w });
  }
  const depth = rows.reduce((s, r) => s + r.d + gap, -gap);
  const out = new Map<string, { p: THREE.Vector3; q: THREE.Quaternion }>();
  let z = Math.max(-depth / 2 + 0.05, back === null ? -Infinity : back + 0.08);
  for (const r of rows) {
    let x = right - wide;
    for (const p of r.piles) {
      p.ids.forEach(({ id, q }, i) => out.set(id, { p: v3(x + p.l / 2, p.t * (i + 0.5) + 0.001 * (i + 1), z + r.d / 2), q }));
      x += p.l + gap;
    }
    z += r.d + gap;
  }
  return out;
}

// ---- planning ---------------------------------------------------------------------------------------------------

const isDowel = (j: JointData) => j.hardware.some((h) => /dowel/.test(h.component) && !/cross/.test(h.component));
const isDriven = (j: JointData) => j.hardware.some((h) => /screw|bolt/.test(h.component));

export function buildFilm(result: ModelResult, wall: boolean): Film {
  const steps = result.steps ?? [];
  const kit = new Map(result.parts.map((p) => [p.id, kitOf(p)]));
  const joint = new Map(result.joints.map((j) => [j.id, j]));
  const whole = new THREE.Box3();
  for (const p of result.parts) {
    const k = kit.get(p.id)!;
    const h = turnedHalf(k.half, yawOf(p));
    whole.union(new THREE.Box3(k.centre.clone().sub(h), k.centre.clone().add(h)));
  }
  const size = whole.getSize(v3());

  // the first step that puts parts in place decides how the parts before it wait
  const joins = steps.findIndex((s) => s.explode === 0 && s.focus.length > 0);
  const poseOf = (i: number): Pose => steps[joins >= 0 && i < joins ? joins : i]?.pose ?? "upright";
  const poses = new Set(steps.map((_, i) => poseOf(i)));
  const across = Math.max(size.x, poses.has("on_side") ? size.y : 0);
  const floor = layOut(result.parts, -across / 2 - 0.5, wall ? whole.min.z : null);

  const tracks = new Map<string, Track>();
  for (const p of result.parts) {
    const k = kit.get(p.id)!;
    tracks.set(p.id, {
      id: p.id, part: p, centre: k.centre, half: k.half, yaw: yawOf(p), born: 0,
      start: { floor: floor.get(p.id)! }, moves: [], hops: [], coat: [0, 0],
    });
  }
  const now = (id: string): Spot => {
    const tr = tracks.get(id)!;
    return tr.moves[tr.moves.length - 1]?.to ?? tr.start;
  };
  const inPiece = (id: string) => "off" in now(id);
  const placed = new Set<string>();
  const fits = new Map<string, Fit>();
  const visits: Visit[] = [];
  const holes: FilmHole[] = [];
  const turns: { t0: number; t1: number; to: Pose }[] = [];
  const chapters: Chapter[] = [];
  let pose: Pose = poseOf(0);
  const first = pose;
  let t = 0;
  let kerfAt = Infinity;
  let boltAt = Infinity;

  // a drawer is put together before the opening it slides into
  const slide = new Map<string, THREE.Vector3>();
  for (const m of result.movers ?? []) {
    if (m.kind !== "slide") continue;
    const deep = Math.max(...m.parts.map((id) => (kit.get(id)?.half.z ?? 0) * 2), m.travel_mm * M);
    for (const id of m.parts) slide.set(id, dir3(m.axis).multiplyScalar(deep + 0.16));
  }
  const hover = (id: string) => {
    const k = kit.get(id)!;
    const s = slide.get(id);
    const e = k.explode.clone().multiplyScalar(s ? 0.35 : HOVER);
    if (!s && e.length() < 0.08) e.copy(k.explode.lengthSq() ? k.explode.clone().setLength(0.08) : v3(0, 0.12, 0));
    return s ? e.add(s) : e;
  };
  /** Later steps a part waits for (not the ones where every board is handled). */
  const later = (id: string, i: number) =>
    steps.some((s, k) => k > i && s.focus.includes(id) && !(s.explode === 1 && !s.joints.length && !s.drill?.length));
  const world = (id: string) => {
    const k = kit.get(id)!;
    const q = POSE_Q[pose];
    const c = k.centre.clone().applyQuaternion(q);
    const h = turnedHalf(k.half, q.clone().multiply(yawOf(tracks.get(id)!.part)));
    return { c, bottom: c.y - h.y, tall: h.y };
  };
  /** From the bottom up, the tall ones first, then left to right: how it goes together on the floor. */
  const inOrder = (ids: string[]) => {
    const w = new Map(ids.map((id) => [id, world(id)]));
    return [...ids].sort((a, b) => {
      const [p, q] = [w.get(a)!, w.get(b)!];
      const level = Math.round(p.bottom / 0.06) - Math.round(q.bottom / 0.06);
      return level || Math.round((q.tall - p.tall) / 0.08) || p.c.x - q.c.x || p.c.z - q.c.z;
    });
  };
  const send = (id: string, to: Spot, t0: number, t1: number, round?: THREE.Vector3) => tracks.get(id)!.moves.push({ t0, t1, to, round });
  const turnTo = (to: Pose) => {
    if (to === pose) return;
    const long = to !== "hung" || pose !== "upright" ? 1.7 : 1.3;
    if ([...tracks.keys()].some(inPiece)) {
      turns.push({ t0: t + 0.15, t1: t + 0.15 + long, to });
      t += long + 0.35;
    } else turns.push({ t0: t, t1: t + 0.01, to });
    pose = to;
  };
  /** Let the part come to its waiting place beside the piece. */
  const bring = (ids: string[]) => {
    const come = inOrder(ids.filter((id) => !inPiece(id)));
    if (!come.length) return;
    const gap = Math.min(0.16, 1.3 / come.length);
    come.forEach((id, i) => send(id, { off: hover(id) }, t + i * gap, t + i * gap + FLY));
    t += (come.length - 1) * gap + FLY + 0.1;
  };
  const work = (list: Omit<Visit, "t0" | "t1">[], each: number) => {
    for (const w of list) {
      visits.push({ ...w, t0: t, t1: t + each });
      t += each;
    }
  };
  const drillRows = (s: Step, only: (d: number, part: string) => boolean) => {
    const rows = (s.drill ?? []).map((r) => ({ r, spots: (r.spots ?? []).filter((x) => only(r.d_mm, x.part)) })).filter((x) => x.spots.length);
    if (!rows.length) return;
    const most = Math.max(1, Math.floor(7 / rows.length));
    rows.forEach(({ r, spots }, at) => {
      const saw = r.kind === "kerf";
      const n = at < 7 ? Math.min(spots.length, saw ? 3 : most) : 0;
      const each = saw ? 0.8 : 0.5;
      const t0 = t;
      // the ones worked on are spread over the row, the others follow in between
      const pick = [...Array(n).keys()].map((i) => Math.round((i * (spots.length - 1)) / Math.max(1, n - 1)));
      work([...new Set(pick)].map((i) => {
        const x = spots[i];
        return {
          tool: saw ? "saw" as const : "drill" as const, part: x.part || null, at: three(x.at), dir: dir3(x.dir), along: x.along ? dir3(x.along) : null,
          depth: Math.min(0.03, (x.depth_mm ?? r.depth_mm ?? 25) * M), d: Math.min(40, r.d_mm) * M,
        };
      }), each);
      if (saw) return;
      spots.forEach((x, i) => {
        const share = spots.length > 1 ? i / (spots.length - 1) : 0;
        holes.push({
          key: `${s.id}-${r.what}-${i}`, t: t0 + each * 0.45 + share * Math.max(0, t - t0 - each), part: x.part || null, at: three(x.at), dir: dir3(x.dir), d: r.d_mm * M,
        });
      });
    });
  };

  /** Fittings that go into the wall, and where: they hold on to it, not to a part. */
  const inWall = new Map<string, { at: THREE.Vector3; dir: THREE.Vector3 }>();
  for (const x of steps.flatMap((s) => s.drill ?? []).flatMap((r) => r.spots ?? [])) {
    if (!x.part && x.joint && !inWall.has(x.joint)) inWall.set(x.joint, { at: three(x.at), dir: dir3(x.dir) });
  }
  /** Where a fitting comes from: a dowel along its own hole, the rest the way the exploded view pulls them. */
  const approach = (j: JointData, anchor: string) => {
    if (!j.hardware.length) return v3(); // a cut or an opening: it is there once it is made
    const into = inWall.get(j.id);
    if (into && !anchor) return into.dir.clone().multiplyScalar(-0.17);
    const at = three(j.position);
    const e = three(j.explode);
    let from: THREE.Vector3;
    if (isDowel(j) && Math.hypot(...j.direction) > 0) {
      const d = dir3(j.direction);
      from = d.multiplyScalar(at.clone().sub(kit.get(anchor)!.centre).dot(d) >= 0 ? 0.13 : -0.13);
    } else from = e.lengthSq() ? e.setLength(0.17) : v3(0, 0.17, 0);
    // nothing comes up through the floor
    return from.clone().applyQuaternion(POSE_Q[pose]).y < -0.1 && pose !== "hung" ? v3() : from;
  };
  const fit = (j: JointData, t0: number, t1: number) => {
    if (fits.has(j.id)) return;
    const have = j.parts.filter((id) => tracks.has(id));
    const anchor = have.find((id) => placed.has(id)) ?? (inWall.has(j.id) ? "" : have.find(inPiece) ?? have[0] ?? "");
    fits.set(j.id, { t0, t1, from: approach(j, anchor), anchor });
  };

  /** Parts already joined to each other, by the name of one of them. */
  const glued = new Map<string, string>();
  /** Parts go to where `goal` says, one after another, dowels before and other fittings after each. */
  const join = (ids: string[], goal: (id: string) => THREE.Vector3, js: JointData[], final: boolean) => {
    const order = inOrder(ids);
    const at = new Map<string, number>(); // when each sub-assembly moves: its parts go together
    const fresh = js.filter((j) => !fits.has(j.id));
    const from = (id: string) => (inPiece(id) ? 0 : FLY);
    const long = order.reduce((s, id) => s + (from(id) ? 0.62 : 0.5), 0.6);
    const k = Math.min(1, (order.length > 8 ? 6.5 : 9) / long);
    let end = t;
    const there = new Set([...placed]);
    const after: { j: JointData; at: number }[] = [];
    let turnAt = t;
    for (const id of order) {
      const unit = final ? glued.get(id) : undefined;
      const began = unit ? at.get(unit) : undefined;
      const s = began ?? turnAt;
      const fly = from(id) * Math.max(k, 0.6);
      const slideS = SLIDE * Math.max(k, 0.6);
      const target = goal(id);
      if (fly) {
        // beside its place first, on the side it is pulled out to
        const wait = kit.get(id)!.explode.clone();
        if (wait.length() < 0.05) wait.set(0, pose === "upside_down" ? -0.12 : 0.12, 0);
        wait.setLength(Math.min(0.3, Math.max(0.14, wait.length())));
        const dr = slide.get(id);
        const aside = v3(wait.x, 0, wait.z);
        const round = placed.size && aside.length() > 0.1 ? aside.setLength(0.45) : undefined;
        send(id, { off: final && dr ? target.clone().add(dr) : target.clone().add(wait) }, s, s + fly, round);
      }
      send(id, { off: target }, s + fly, s + fly + slideS);
      there.add(id);
      const done = s + fly + slideS;
      for (const j of fresh) {
        if (fits.has(j.id) || !j.parts.includes(id)) continue;
        const have = j.parts.filter((x) => tracks.has(x));
        if (!have.every((x) => there.has(x) || !ids.includes(x))) continue;
        if (isDowel(j)) {
          // on the part already there, before this one slides over it
          const anchor = have.find((x) => x !== id && (there.has(x) || inPiece(x))) ?? id;
          fits.set(j.id, { t0: s + fly * 0.35, t1: s + fly * 0.35 + 0.32, from: approach(j, anchor), anchor });
        } else if (!after.some((a) => a.j === j)) after.push({ j, at: done });
      }
      end = Math.max(end, done);
      if (began === undefined) turnAt += (fly ? 0.62 : 0.5) * k;
      if (unit) at.set(unit, s);
    }
    t = end;
    if (final) for (const id of order) placed.add(id);
    return after.map((a) => a.j);
  };
  /** The driver at one of a joint's screws, where the drill plan says it goes in. */
  const driver = (j: JointData): Omit<Visit, "t0" | "t1">[] => {
    const wallSpot = inWall.get(j.id);
    if (wallSpot) return [{ tool: "drill", part: null, at: wallSpot.at.clone().addScaledVector(wallSpot.dir, -0.02), dir: wallSpot.dir, along: null, depth: 0.012, d: 0.005 }];
    const spot = steps.flatMap((s) => s.drill ?? []).flatMap((r) => r.spots ?? []).find((x) => x.joint === j.id && x.part);
    return spot ? [{ tool: "drill", part: spot.part, at: three(spot.at), dir: dir3(spot.dir), along: null, depth: 0.012, d: 0.005 }] : [];
  };
  /** Fittings that go on once their parts are together; the driver is seen at the first few. */
  const fasten = (js: JointData[]) => {
    const list = js.filter((j) => !fits.has(j.id));
    if (!list.length) return;
    const gap = Math.min(0.2, 1.6 / list.length);
    const t0 = t;
    list.forEach((j, i) => fit(j, t0 + i * gap, t0 + i * gap + 0.5));
    t = t0 + (list.length - 1) * gap + 0.55;
    const driven = list.filter(isDriven);
    work(driven.filter((_, i) => i % Math.ceil(driven.length / 3) === 0).slice(0, 3).flatMap(driver), 0.5);
  };

  // fittings in two halves, one on each side (a pair of runners), wait until both sides stand
  let pairs: JointData[] = [];
  const split = (j: JointData) => Array.isArray(j.params.rails) && j.parts.some((id) => tracks.has(id) && !placed.has(id));
  const doors = (result.movers ?? []).map((m, n) => ({ m, n })).filter(({ m }) => m.kind !== "slide");
  /** Seen from the front, does part `a` stand before part `b`? */
  const covers = (a: string, b: string) => {
    const [p, q] = [kit.get(a)!, kit.get(b)!];
    return p.centre.z > q.centre.z && Math.abs(p.centre.x - q.centre.x) < (p.half.x + q.half.x) * 0.9 && Math.abs(p.centre.y - q.centre.y) < (p.half.y + q.half.y) * 0.9;
  };
  const opens: Open[] = [];
  let aired: Open[] = [];

  const jointsOf = (s: Step) => s.joints.map((id) => joint.get(id)).filter((j): j is JointData => !!j);
  const each = (ids: string[]) => ids.filter((id, n) => ids.indexOf(id) === n && tracks.has(id));

  /** A step on loose parts: drilled, sawn, fitted with what goes on them now, or joined to one another. */
  const workOn = (s: Step, handled: string[]) => {
    const js = jointsOf(s);
    bring(handled);
    drillRows(s, () => true);
    if (js.some((j) => j.connection === "CN-07")) {
      if (s.drill?.some((r) => r.kind === "kerf")) kerfAt = Math.min(kerfAt, t - 0.4);
      if (s.hardware.length) boltAt = Math.min(boltAt, t);
    }
    // a step that only drills names the joints its holes are for: their fittings come later
    const now = js.filter((j) => j.connection !== "CN-07" && !fits.has(j.id) && (s.hardware.length > 0 || !s.drill?.length || !j.hardware.length));
    pairs = pairs.concat(now.filter(split));
    const mine = now.filter((j) => !split(j));
    const loose = each(handled.concat(s.show)).filter((id) => !placed.has(id));
    const linked = mine.filter((j) => j.parts.filter((id) => loose.includes(id)).length > 1);
    if (linked.length) {
      // a part of the piece put together on its own: it stays pulled out until its step comes
      const root = new Map(loose.map((id) => [id, id]));
      const find = (id: string): string => (root.get(id) === id ? id : find(root.get(id)!));
      const tie = (ids: string[]) => ids.slice(1).forEach((b) => root.set(find(b), find(ids[0])));
      for (const j of linked) tie(j.parts.filter((id) => loose.includes(id)));
      for (const m of result.movers ?? []) if (m.kind === "slide") tie(m.parts.filter((id) => loose.includes(id)));
      const groups = new Map<string, string[]>();
      for (const id of loose) groups.set(find(id), [...(groups.get(find(id)) ?? []), id]);
      const goal = new Map<string, THREE.Vector3>();
      for (const [name, ids] of groups) {
        if (ids.length < 2) continue;
        const main = [...ids].sort((a, b) => vol(kit.get(b)!) - vol(kit.get(a)!))[0];
        const off = slide.get(main) ?? kit.get(main)!.explode.clone();
        ids.forEach((id) => {
          goal.set(id, off);
          glued.set(id, name);
        });
      }
      fasten(join([...goal.keys()], (id) => goal.get(id)!, mine, false));
    }
    fasten(mine.filter((j) => j.parts.some((id) => tracks.has(id) && inPiece(id))));
  };

  const mounted: string[] = []; // on the wall already, for the piece to hang on
  /** A step that puts parts of the piece together for good. */
  const assemble = (s: Step, i: number, handled: string[]) => {
    const js = jointsOf(s);
    const to = poseOf(i);
    const last = i === steps.length - 1;
    const come = each(last ? [...tracks.keys()] : s.show.concat(handled)).filter((id) => !placed.has(id) && (last || handled.includes(id) || !later(id, i)));
    const home = (id: string): Spot => ({ floor: floor.get(id)! });
    if (!placed.size) for (const id of tracks.keys()) if (inPiece(id) && !come.includes(id) && come.length) send(id, home(id), t, t + FLY); // put aside again
    const wallWork = (s.drill ?? []).some((r) => r.spots?.some((x) => !x.part));
    if (poses.has("hung") && pose !== "hung" && placed.size && (to === "hung" || wallWork)) {
      // the wall is drilled, and what the piece hangs on is fixed to it, before the piece itself goes up
      drillRows(s, (_, part) => !part);
      if (come.length) {
        come.forEach((id) => send(id, { floor: { p: kit.get(id)!.centre, q: new THREE.Quaternion() } }, t, t + FLY + 0.3));
        t += FLY + 0.35;
        work(js.filter((j) => isDriven(j) && j.parts.some((id) => come.includes(id))).slice(0, 3).flatMap(driver), 0.5);
        mounted.push(...come);
      }
      if (to !== "hung") return;
      turnTo(to);
      mounted.forEach((id) => {
        send(id, { off: v3() }, t - 0.02, t - 0.01);
        placed.add(id);
      });
      result.joints.filter((j) => j.parts.length > 0 && j.parts.every((id) => mounted.includes(id))).forEach((j) => fit(j, t - 0.01, t));
      fasten(js.filter((j) => j.parts.every((id) => !tracks.has(id) || placed.has(id))));
      return;
    }
    turnTo(to);
    // hinge cups are bored in the loose door, plugs in the wall; other pilot holes come with their screws
    const loose = handled.filter((id) => !placed.has(id));
    const bored = (s.drill ?? []).some((r) => r.d_mm >= 20 && r.spots?.some((x) => loose.includes(x.part)));
    if (bored) bring(loose);
    drillRows(s, (d, part) => !part || (d >= 20 && loose.includes(part)));
    const shut = doors.filter(({ m }) => m.parts.every((id) => placed.has(id)) && come.some((id) => m.parts.some((d) => covers(d, id))));
    if (shut.length) {
      // the doors are opened for what goes in behind them
      aired = shut.map(({ n }) => ({ mover: n, t0: t, t1: Infinity }));
      opens.push(...aired);
      t += 0.8;
    }
    // supports go into the wall before the boards slide onto them
    if (pose === "hung") fasten(js.filter((j) => inWall.has(j.id) && j.parts.some((id) => come.includes(id))));
    const rest = join(come, () => v3(), js, true).concat(pairs.filter((j) => !split(j)));
    pairs = pairs.filter(split);
    fasten(rest);
    fasten(js.filter((j) => j.parts.every((id) => !tracks.has(id) || placed.has(id))));
    if (last) return;
    for (const o of aired) o.t1 = t;
    aired = [];
  };

  steps.forEach((s, i) => {
    const t0 = t;
    const handled = s.focus.filter((id) => tracks.has(id));
    if (i === 0) {
      const gap = Math.min(0.14, 1.9 / result.parts.length);
      [...floor.entries()].sort((a, b) => a[1].p.y - b[1].p.y || a[1].p.z - b[1].p.z || a[1].p.x - b[1].p.x)
        .forEach(([id], n) => (tracks.get(id)!.born = 0.15 + n * gap));
      t += 0.15 + result.parts.length * gap + 0.8;
    } else if (s.explode === 1 && handled.length && !s.joints.length && !s.drill?.length) {
      // every board in the hand once: sanded, or oiled
      const oil = s.id === "oil";
      const order = [...handled].sort((a, b) => tracks.get(a)!.centre.x - tracks.get(b)!.centre.x);
      const gap = Math.min(0.13, (oil ? 1.7 : 1.3) / order.length);
      order.forEach((id, n) => {
        const at = t + 0.1 + n * gap;
        tracks.get(id)!.hops.push({ t0: at, t1: at + 0.6, h: oil ? 0.05 : 0.09 });
        if (oil) tracks.get(id)!.coat = [at + 0.1, at + 0.75];
      });
      t += 0.1 + order.length * gap + 0.75;
    } else if (s.explode > 0) {
      if (joins >= 0 && i > joins) turnTo(poseOf(i));
      workOn(s, handled);
    } else assemble(s, i, handled);
    if (i === steps.length - 1) turnTo(pose === "hung" ? "hung" : "upright");
    // a piece on its head is turned over once all is done there; one on its side stands up when the next step starts
    else if (pose === "upside_down" && i >= joins && poseOf(i + 1) !== pose) turnTo(poseOf(i + 1));
    t = Math.max(t, t0 + 1.8) + GAP;
    chapters.push({
      step: i, id: s.id, title: s.title, text: s.summary, hardware: s.hardware, t0, t1: t, box: new THREE.Box3(),
    });
  });

  // the last look: doors, drawers and flaps open once and close again
  const movers = result.movers ?? [];
  if (movers.length && chapters.length) {
    const gap = movers.length > 1 ? Math.min(0.22, 1.1 / (movers.length - 1)) : 0;
    movers.forEach((_, n) => {
      const open = aired.find((o) => o.mover === n);
      if (open) open.t1 = t + 2.5 + n * gap;
      else opens.push({ mover: n, t0: t + n * gap, t1: t + 2.5 + n * gap });
    });
    t += 2.5 + (movers.length - 1) * gap + 1.1;
  } else t += 0.8;
  if (chapters.length) chapters[chapters.length - 1].t1 = t;
  // whatever no step names is there at the end all the same
  for (const j of result.joints) fit(j, t - 1, t - 0.9);

  const film = new Film(result, chapters, t, tracks, fits, visits, holes, turns, first, whole, opens, wall, kerfAt, boltAt);
  film.frameChapters();
  return film;
}

const vol = (k: Kit) => k.half.x * k.half.y * k.half.z;

// ---- playing ------------------------------------------------------------------------------------------------------

export class Film {
  private frame: FilmFrame;
  /** Which parts are in the piece at the end of each chapter, and where: they decide how high it stands. */
  private rest: { id: string; off: THREE.Vector3 }[][] = [];

  constructor(
    readonly result: ModelResult,
    readonly chapters: Chapter[],
    readonly duration: number,
    private tracks: Map<string, Track>,
    private fits: Map<string, Fit>,
    private visits: Visit[],
    readonly holes: FilmHole[],
    private turns: { t0: number; t1: number; to: Pose }[],
    private first: Pose,
    private whole: THREE.Box3,
    private opens: Open[],
    private wall: boolean,
    private kerfAt: number,
    private boltAt: number,
  ) {
    this.frame = {
      t: -1, group: { p: v3(), q: new THREE.Quaternion() }, parts: new Map(), joints: new Map(), tool: null, open: [], kerfs: false, bolts: false,
    };
    for (const c of chapters) {
      const list: { id: string; off: THREE.Vector3 }[] = [];
      for (const tr of tracks.values()) {
        const last = tr.moves.filter((m) => m.t0 < c.t1 - 1e-6).pop();
        if (last && "off" in last.to) list.push({ id: tr.id, off: last.to.off });
      }
      this.rest.push(list);
    }
  }

  chapterAt(t: number): number {
    let k = 0;
    while (k + 1 < this.chapters.length && t >= this.chapters[k + 1].t0) k++;
    return k;
  }

  /** The turn of the piece at `t`, how far it hangs and how far it is back at its wall (0..1 each). */
  private turn(t: number) {
    const near = (p: Pose) => (p === "hung" || (p === "upright" && !this.hangs) ? 1 : 0);
    let q = POSE_Q[this.first].clone();
    let hung = this.first === "hung" ? 1 : 0;
    let back = near(this.first);
    for (const x of this.turns) {
      if (t <= x.t0) break;
      const u = ease((t - x.t0) / (x.t1 - x.t0));
      q = q.clone().slerp(POSE_Q[x.to], u);
      hung = THREE.MathUtils.lerp(hung, x.to === "hung" ? 1 : 0, u);
      back = THREE.MathUtils.lerp(back, near(x.to), u);
    }
    return { q, hung, away: this.wall ? (1 - back) * STANDOFF : 0 };
  }

  private low(q: THREE.Quaternion, tr: Track, off: THREE.Vector3) {
    const c = tr.centre.clone().add(off).applyQuaternion(q);
    return c.y - turnedHalf(tr.half, q.clone().multiply(tr.yaw)).y;
  }

  private stand(q: THREE.Quaternion, k: number) {
    const list = this.rest[k];
    if (!list?.length) {
      const c = this.whole.getCenter(v3()).applyQuaternion(q);
      return -(c.y - turnedHalf(this.whole.getSize(v3()).multiplyScalar(0.5), q).y);
    }
    return -Math.min(...list.map((r) => this.low(q, this.tracks.get(r.id)!, r.off)));
  }

  /** Where everything is at `t` seconds. The same object is filled again on every call. */
  sample(t: number): FilmFrame {
    const f = this.frame;
    f.t = t;
    const k = this.chapterAt(t);
    const { q, hung, away } = this.turn(t);
    const c0 = this.whole.getCenter(v3());
    const c1 = c0.clone().applyQuaternion(q);

    // each part: from its last rest to the next, and how much it already belongs to the piece
    const state = new Map<string, { from: Spot; to: Spot; u: number; w: number; round?: THREE.Vector3 }>();
    for (const tr of this.tracks.values()) {
      let from = tr.start;
      let to = tr.start;
      let u = 1;
      let round: THREE.Vector3 | undefined;
      for (const m of tr.moves) {
        if (t < m.t0) break;
        from = to;
        to = m.to;
        u = ease((t - m.t0) / (m.t1 - m.t0));
        round = m.round;
      }
      // it counts early: the piece is up before what comes in under it arrives
      const w = "off" in to ? ("off" in from ? 1 : ease(u * 2.2)) : 0;
      state.set(tr.id, { from, to, u, w, round });
    }

    // it stands on whatever is lowest; while something comes in from below, it is lifted over it
    const c = this.chapters[k];
    const line = THREE.MathUtils.lerp(this.stand(q, Math.max(0, k - 1)), this.stand(q, k), c ? ease((t - c.t0) / 0.8) : 1);
    let extra = 0;
    for (const [id, s] of state) {
      if (!s.w) continue;
      const tr = this.tracks.get(id)!;
      const off = this.offset(s);
      extra = Math.max(extra, s.w * (-this.low(q, tr, off) - line));
    }
    f.group.q.copy(q);
    f.group.p.set(
      c0.x - c1.x,
      THREE.MathUtils.lerp(line + Math.max(0, extra), 0, hung),
      c0.z - c1.z + away,
    );
    const back = q.clone().invert();

    const place = (s: Spot, tr: Track) => {
      if ("off" in s) return { p: tr.centre.clone().add(s.off), q: new THREE.Quaternion() };
      return { p: s.floor.p.clone().sub(f.group.p).applyQuaternion(back), q: back.clone().multiply(s.floor.q) };
    };
    const up = v3(0, 1, 0).applyQuaternion(back);
    for (const [id, s] of state) {
      const tr = this.tracks.get(id)!;
      let pf = f.parts.get(id);
      if (!pf) f.parts.set(id, (pf = { p: v3(), q: new THREE.Quaternion(), scale: 1, bare: 0 }));
      const a = place(s.from, tr);
      const b = place(s.to, tr);
      pf.p.copy(a.p).lerp(b.p, s.u);
      pf.q.copy(a.q).slerp(b.q, s.u);
      if ("floor" in s.from && s.from !== s.to && !("off" in s.to && s.to.off.lengthSq() === 0)) {
        pf.p.addScaledVector(up, bump(s.u) * 0.22);
        if (s.round) pf.p.addScaledVector(s.round, bump(s.u));
        // a wide board turning over in the air keeps its edge off the floor
        const low = pf.p.clone().applyQuaternion(q).y + f.group.p.y - turnedHalf(tr.half, q.clone().multiply(pf.q).multiply(tr.yaw)).y;
        if (low < 0) pf.p.addScaledVector(up, -low);
      }
      for (const h of tr.hops) if (t > h.t0 && t < h.t1) pf.p.addScaledVector(up, bump((t - h.t0) / (h.t1 - h.t0)) * h.h);
      const born = clamp01((t - tr.born) / 0.42);
      pf.scale = born <= 0 ? 0 : 0.7 + 0.3 * ease(born);
      if (born < 1) pf.p.addScaledVector(up, (1 - ease(born)) * 0.24);
      pf.bare = tr.coat[1] > 0 ? 1 - ease((t - tr.coat[0]) / (tr.coat[1] - tr.coat[0])) : 0;
    }

    for (const [id, x] of this.fits) {
      if (t < x.t0) {
        f.joints.set(id, null);
        continue;
      }
      const s = state.get(x.anchor);
      f.joints.set(id, (s ? this.offset(s) : v3()).addScaledVector(x.from, 1 - ease((t - x.t0) / (x.t1 - x.t0))));
    }
    f.tool = this.toolAt(t, f);
    f.open.length = 0;
    for (const o of this.opens) {
      const at = ease((t - o.t0) / 1.15) * (1 - ease((t - o.t1) / 0.95));
      f.open[o.mover] = Math.max(f.open[o.mover] ?? 0, at);
    }
    f.kerfs = t >= this.kerfAt;
    f.bolts = t >= this.boltAt;
    return f;
  }

  private get hangs() {
    return this.first === "hung" || this.turns.some((x) => x.to === "hung");
  }

  /** A part's offset from its place in the piece (0 while it is still on its way from the floor). */
  private offset(s: { from: Spot; to: Spot; u: number }): THREE.Vector3 {
    if (!("off" in s.to)) return v3();
    return "off" in s.from ? s.from.off.clone().lerp(s.to.off, s.u) : s.to.off.clone();
  }

  private toolAt(t: number, f: FilmFrame): ToolFrame | null {
    const away = 0.45; // seconds it takes to come and to leave
    const back = f.group.q.clone().invert();
    const i = this.visits.findIndex((v) => t < v.t1 + away);
    if (i < 0) return null;
    const v = this.visits[i];
    const before = this.visits[i - 1];
    if (t < v.t0 - away && !(before && v.t0 - before.t1 < away)) return null;
    const pose = (x: Visit, out: number) => {
      const pf = x.part ? f.parts.get(x.part) : null;
      const tr = x.part ? this.tracks.get(x.part) : null;
      // a hole in the wall stays where it is while the piece stands before it
      const at = pf && tr ? x.at.clone().sub(tr.centre).applyQuaternion(pf.q).add(pf.p) : x.at.clone().sub(f.group.p).applyQuaternion(back);
      const d = x.dir.clone().applyQuaternion(pf ? pf.q : back);
      const q = new THREE.Quaternion();
      if (x.tool === "saw" && x.along) {
        // the blade stands in the cut: teeth into the wood, moving along it
        const a = x.along.clone().applyQuaternion(pf ? pf.q : back).normalize();
        if (a.dot(v3(0, 1, 0).applyQuaternion(back)) < -0.1) a.negate(); // the handle up, in the hand
        q.setFromRotationMatrix(new THREE.Matrix4().makeBasis(a, d.clone().negate(), v3().crossVectors(a, d.clone().negate())));
        if (out <= 0.002) at.addScaledVector(a, Math.sin((t - x.t0) * 17) * 0.035);
      } else {
        // the bit points into the wood, the handle down (or to the front, when drilling down)
        const z = d.clone().negate();
        const y = v3(0, 1, 0).applyQuaternion(back);
        if (Math.abs(y.dot(z)) > 0.8) y.set(0.45, 0, -0.9).applyQuaternion(back);
        y.addScaledVector(z, -y.dot(z)).normalize();
        q.setFromRotationMatrix(new THREE.Matrix4().makeBasis(v3().crossVectors(y, z), y, z));
      }
      return { p: at.addScaledVector(d, -out), q };
    };
    const long = v.t1 - v.t0;
    const u = (t - v.t0) / long;
    // down to the wood, in, and out again
    const out = u < 0.3 ? THREE.MathUtils.lerp(0.09, 0.001, ease(u / 0.3)) : u < 0.7 ? -v.depth * ease((u - 0.3) / 0.4) : THREE.MathUtils.lerp(-v.depth, 0.09, ease((u - 0.7) / 0.3));
    const here = pose(v, t < v.t0 || t > v.t1 ? 0.09 : out);
    let show = 1;
    if (before && before.t1 > v.t0 - away && t < v.t0 + long * 0.3) {
      // straight on from the last hole
      const last = pose(before, 0.09);
      const m = ease((t - (v.t0 - 0.02)) / (long * 0.22));
      here.p.copy(last.p.lerp(here.p, m));
      here.q.copy(last.q.slerp(here.q, m));
    } else if (t < v.t0) show = ease((t - v.t0 + away) / away);
    if (t > v.t1) show = 1 - ease((t - v.t1) / away);
    return { tool: v.tool, p: here.p, q: here.q, show, d: v.d, turning: u > 0.12 && u < 0.88 };
  }

  /** Everything the film ever shows: how far the light and the floor have to reach. */
  get box(): THREE.Box3 {
    return this.chapters.reduce((b, c) => b.union(c.box), new THREE.Box3());
  }

  /** What the camera should see in each chapter: the boards while they are handled, then the piece and what comes to it. */
  frameChapters() {
    this.chapters.forEach((c, k) => {
      const boards = !this.rest[k].length;
      for (let i = 0; i <= 6; i++) {
        const t = c.t0 + ((c.t1 - c.t0) * i) / 6 + (i === 6 ? -1e-3 : i === 0 && k > 0 ? 0.9 : 0);
        const f = this.sample(t);
        const { q, p } = f.group;
        for (const tr of this.tracks.values()) {
          const pf = f.parts.get(tr.id)!;
          const at = pf.p.clone().applyQuaternion(q).add(p);
          const mine = this.rest[k].some((r) => r.id === tr.id);
          if (!boards && !mine) continue;
          // still on its way from the boards: the camera waits at the piece
          const settled = boards || tr.moves.some((m) => "off" in m.to && t >= m.t1);
          if (!settled) continue;
          const h = turnedHalf(tr.half, q.clone().multiply(pf.q).multiply(tr.yaw));
          c.box.union(new THREE.Box3(at.clone().sub(h), at.clone().add(h)));
        }
      }
      // and the holes made in the wall
      for (const h of this.holes) if (!h.part && h.t >= c.t0 && h.t < c.t1) c.box.union(new THREE.Box3().setFromCenterAndSize(h.at, v3(0.3, 0.3, 0.1)));
      if (c.box.isEmpty()) c.box.copy(this.whole);
      c.box.min.y = Math.min(0, c.box.min.y);
    });
  }
}
