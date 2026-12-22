import type { ModelResult, PartData } from "../../types";
import type { Place, Seat } from "./motion";

/**
 * Who and what is shown with the piece for scale, and where: people beside it, on it or at it, and everyday
 * things where they would really go (shoes under a bench, plates on a table, books on a shelf). Every place is
 * worked out from the piece's own boards, so what does not fit is left out and said so.
 * Pure geometry in metres: x to the right, y up, z to the front, the piece in the middle, the floor at 0.
 */

const M = 0.001;

export type PersonKind = "woman" | "man" | "child";
export type ThingKind = "shoes" | "plates" | "books" | "laptop" | "mug" | "plant" | "toys" | "cat" | "chair";

export interface PersonWish {
  kind: PersonKind;
  stature: number;
  label: string;
  sit: boolean;
}

export interface SeatOwn {
  kind: "chair" | "stool";
  height: number;
}

export interface PersonPlan extends PersonWish {
  file: "woman" | "man" | "child-3" | "child-6" | "child-10";
  /** The height the figure was made at. */
  native: number;
  stand: Place;
  /** null: nothing to sit on or no room left on it; the person stands. */
  seat: Seat | null;
  /** The chair or stool that comes with the person, at a table. */
  own: SeatOwn | null;
}

export interface Box {
  x0: number; x1: number;
  y0: number; y1: number;
  z0: number; z1: number;
}

/** What is drawn for a thing: one model with its size. */
export type ModelKind =
  | "shoes-adult" | "shoes-child" | "setting" | "plate-stack" | "glasses" | "cutlery" | "book-row" | "book-stack"
  | "laptop" | "mug" | "plant" | "blocks" | "crayons" | "cat" | "chair";

export interface ThingPlan {
  key: string;
  kind: ThingKind;
  model: ModelKind;
  x: number; y: number; z: number;
  yaw: number;
  /** The part it lies on when that part can move (a drawer's bottom, a lid): the thing goes with it. */
  on: string | null;
  /** It lies on a lid: put away while the lid is open. */
  lifts: boolean;
  /** Behind a door or in a drawer: seen only when that is open. */
  hidden: string | null;
  /** A row of books this long (metres). */
  width?: number;
  seed: number;
  box: Box;
}

export interface ScalePlan {
  people: PersonPlan[];
  things: ThingPlan[];
  /** What a wished thing or person could not do here, in words. */
  notes: Partial<Record<ThingKind | "people", string>>;
  /** One label per kind of thing: what it is and its real size. */
  labels: { key: string; text: string; x: number; y: number; z: number; hidden: string | null }[];
}

/** Sizes along x, y (up) and z, metres: real, measured or usual household sizes. */
export const SIZES: Record<ModelKind, [number, number, number]> = {
  "shoes-adult": [0.255, 0.12, 0.3],
  "shoes-child": [0.195, 0.092, 0.187],
  setting: [0.48, 0.12, 0.3],
  "plate-stack": [0.27, 0.085, 0.27],
  glasses: [0.24, 0.11, 0.16],
  cutlery: [0.17, 0.02, 0.22],
  "book-row": [0.3, 0.245, 0.18],
  "book-stack": [0.24, 0.1, 0.18],
  laptop: [0.32, 0.22, 0.3],
  mug: [0.125, 0.095, 0.085],
  plant: [0.22, 0.46, 0.22],
  blocks: [0.2, 0.13, 0.12],
  crayons: [0.3, 0.012, 0.21],
  cat: [0.24, 0.46, 0.42],
  chair: [0.44, 0.86, 0.48],
};

const TEXT: Record<ModelKind, string> = {
  "shoes-adult": "Shoes, size 44 · 30 cm",
  "shoes-child": "Child's shoes, size 28 · 18 cm",
  setting: "Dinner plate · 27 cm",
  "plate-stack": "Plates · 27 cm",
  glasses: "Glasses · 11 cm high",
  cutlery: "Cutlery · 21 cm",
  "book-row": "Books · 24 cm high",
  "book-stack": "Books · 24 cm",
  laptop: "Laptop · 32 cm",
  mug: "Mug · 9 cm",
  plant: "Plant · 46 cm high",
  blocks: "Building blocks · 4 cm",
  crayons: "A4 sheet · 30 cm",
  cat: "Cat · 46 cm high",
  chair: "Chair · seat 45 cm",
};

/** Table edge a person needs at a meal (metres): the usual 60 cm. */
const PLACE_W = 0.6;

// ---- the piece as boxes --------------------------------------------------------------------------------------

export interface Board extends Box {
  id: string;
  part: PartData;
  mover: string | null;
  /** The board is round or oval: only the ellipse inside its box is there. */
  round: boolean;
}

export function boardsOf(result: ModelResult): Board[] {
  const mover = new Map((result.movers ?? []).flatMap((m) => m.parts.map((p) => [p, m.id] as const)));
  return result.parts.map((p) => {
    const a = ((p.yaw_deg ?? 0) * Math.PI) / 180;
    const c = Math.abs(Math.cos(a));
    const s = Math.abs(Math.sin(a));
    const sx = p.size[0] * c + p.size[1] * s;
    const sz = p.size[0] * s + p.size[1] * c;
    const [x, y, z] = [p.center[0], p.center[2], -p.center[1]];
    return {
      id: p.id, part: p, mover: mover.get(p.id) ?? null,
      round: p.outline?.shape === "round" || p.outline?.shape === "oval",
      x0: (x - sx / 2) * M, x1: (x + sx / 2) * M,
      y0: (y - p.size[2] / 2) * M, y1: (y + p.size[2] / 2) * M,
      z0: (z - sz / 2) * M, z1: (z + sz / 2) * M,
    };
  });
}

const EPS = 0.0015;
export const overlaps = (a: Box, b: Box) =>
  a.x0 < b.x1 - EPS && a.x1 > b.x0 + EPS && a.y0 < b.y1 - EPS && a.y1 > b.y0 + EPS && a.z0 < b.z1 - EPS && a.z1 > b.z0 + EPS;

interface Surface extends Box {
  id: string; // the board, or "floor"
  y: number;
  round: boolean;
  mover: string | null;
  hidden: string | null;
  kind: "top" | "inside" | "drawer" | "floor";
}

/** Flat boards things can lie on, highest first, with what covers their front. */
function surfacesOf(result: ModelResult, boards: Board[]): Surface[] {
  const slides = new Map((result.movers ?? []).map((m) => [m.id, m] as const));
  const top = Math.max(...boards.map((b) => b.y1));
  const out: Surface[] = [];
  for (const b of boards) {
    const [sx, sy, sz] = [b.x1 - b.x0, b.y1 - b.y0, b.z1 - b.z0];
    if (sy > 0.065 || sx < 0.12 || sz < 0.1 || b.part.role === "slats") continue;
    const m = b.mover ? slides.get(b.mover) : undefined;
    const drawer = m?.kind === "slide" && b.y1 < top - 0.02;
    if (m && !drawer && b.y1 < top - 0.02) continue; // a door lying flat, a flap
    // a front standing before the gap above this board hides what is on it until it opens
    const front = m ? undefined : boards.find((f) => f.mover && f.y0 < b.y1 + 0.06 && f.y1 > b.y1 + 0.05 && f.z0 > b.z1 - 0.06
      && f.x0 < b.x1 - 0.05 && f.x1 > b.x0 + 0.05);
    const lid = m ? undefined : boards.find((f) => f.mover && slides.get(f.mover)?.id.startsWith("lid") && f.y0 >= b.y1 && f.x0 < b.x1 && f.x1 > b.x0);
    out.push({
      id: b.id, x0: b.x0, x1: b.x1, y0: b.y0, y1: b.y1, z0: b.z0, z1: b.z1, y: b.y1, round: b.round, mover: b.mover,
      hidden: drawer ? b.mover : (front?.mover ?? lid?.mover ?? null),
      kind: drawer ? "drawer" : b.y1 > top - 0.02 ? "top" : "inside",
    });
  }
  return out.sort((a, b) => b.y - a.y);
}

/** One model per free spot: tries spots on a surface from `ax`, `az` (0..1 across and front to back) outwards. */
class Packer {
  private taken: Box[] = [];
  constructor(private solid: Board[]) {}

  reserve(b: Box) {
    this.taken.push(b);
  }

  /** `over`: how far it may stick out over the front edge (shoes on a shallow shelf). */
  put(s: Surface, size: [number, number, number], ax: number, az: number, margin = 0.02, over = 0): Box | null {
    const [w, h, d] = size;
    const x0 = s.x0 + margin + w / 2;
    const x1 = s.x1 - margin - w / 2;
    const z0 = s.z0 + (over ? 0.004 : margin) + d / 2;
    const z1 = s.z1 - (over ? -over : margin) - d / 2;
    if (x1 < x0 - 1e-6 || z1 < z0 - 1e-6) return null;
    const N = 14;
    const spots: [number, number, number][] = [];
    for (let i = 0; i <= N; i++) for (let k = 0; k <= 6; k++) {
      const [u, v] = [i / N, k / 6];
      spots.push([Math.abs(u - ax) * (x1 - x0) + Math.abs(v - az) * (z1 - z0) * 1.4, x0 + (x1 - x0) * u, z0 + (z1 - z0) * v]);
    }
    spots.push([-1, x0 + (x1 - x0) * ax, z0 + (z1 - z0) * az]);
    spots.sort((a, b) => a[0] - b[0]);
    for (const [, x, z] of spots) {
      const box: Box = { x0: x - w / 2, x1: x + w / 2, y0: s.y, y1: s.y + h, z0: z - d / 2, z1: z + d / 2 };
      if (s.round && !insideEllipse(box, s)) continue;
      const mine = (b: Board) => b.id === s.id;
      if (this.solid.some((b) => !mine(b) && overlaps(box, b))) continue;
      if (this.taken.some((b) => overlaps(box, b))) continue;
      this.taken.push(box);
      return box;
    }
    return null;
  }
}

function insideEllipse(b: Box, s: Box, slack = 0.98) {
  const [cx, cz, a, c] = [(s.x0 + s.x1) / 2, (s.z0 + s.z1) / 2, ((s.x1 - s.x0) / 2) * slack, ((s.z1 - s.z0) / 2) * slack];
  return [b.x0, b.x1].every((x) => [b.z0, b.z1].every((z) => ((x - cx) / a) ** 2 + ((z - cz) / c) ** 2 <= 1));
}

// ---- people ----------------------------------------------------------------------------------------------------

const FIGURES = [
  { file: "child-3", native: 0.98, upTo: 1.07 },
  { file: "child-6", native: 1.16, upTo: 1.28 },
  { file: "child-10", native: 1.4, upTo: 9 },
] as const;

export function figureFor(kind: PersonKind, stature: number): Pick<PersonPlan, "file" | "native"> {
  if (kind === "woman") return { file: "woman", native: 1.66 };
  if (kind === "man") return { file: "man", native: 1.78 };
  const f = FIGURES.find((x) => stature <= x.upTo)!;
  return { file: f.file, native: f.native };
}

export interface Surroundings {
  family: string;
  product?: string;
  /** The room's floor round the piece (world), when a room is shown: nobody stands outside it. */
  room?: { x0: number; x1: number; z0: number; z1: number } | null;
  /** The seat is not free now (its lid is open, the piece is pulled apart). */
  seatTaken?: boolean;
}

const shoulder = (st: number) => 0.13 + 0.225 * st; // the width a person takes up: 0.5 m for an adult

/** Chairs round a table, best seen first: the left end, the middle behind it, the right end. Where a wall keeps
 *  the ends from being used (`ends` false), two sit side by side behind it when it is long enough. */
function tableSeats(L: number, W: number, desk: boolean, height: number, ends: boolean): Seat[] {
  const under = 0.1; // the chair's front edge under the table's
  const slide = 0.42;
  const d = 0.42;
  const seat = (x: number, z: number, yaw: number): Seat => {
    const f = { x: Math.sin(yaw), z: Math.cos(yaw) };
    // pulled out first; `slide` brings it to the table
    const front = { x: x + f.x * (under - slide), z: z + f.z * (under - slide) };
    return { x: front.x - (f.x * d) / 2, z: front.z - (f.z * d) / 2, yaw, height, depth: d, frontAt: front, slide };
  };
  if (desk) return [seat(0, W / 2, Math.PI)];
  const [left, right] = [seat(-L / 2, 0, Math.PI / 2), seat(L / 2, 0, -Math.PI / 2)];
  if (ends || L < 2 * PLACE_W) return [left, seat(0, -W / 2, 0), right];
  return [left, seat(-L / 4, -W / 2, 0), seat(L / 4, -W / 2, 0), right];
}

function planPeople(result: ModelResult, wishes: PersonWish[], at: Surroundings, notes: ScalePlan["notes"]): PersonPlan[] {
  const L = result.dimensions.length_mm * M;
  const W = result.dimensions.width_mm * M;
  const H = result.dimensions.height_mm * M;
  const order: PersonKind[] = ["child", "woman", "man"];
  const list = [...wishes].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));

  // side by side to the right of the piece; in a room without space there, to its left, else in front of it
  const need = list.reduce((s, p) => s + shoulder(p.stature) + 0.12, 0.22);
  const room = at.room;
  const side = !room || room.x1 - L / 2 >= need ? 1 : -L / 2 - room.x0 >= need ? -1 : 0;
  let run = 0.22;
  const stands = list.map((p): Place => {
    const w = shoulder(p.stature);
    const off = run + w / 2;
    run += w + 0.12;
    if (side === 0) {
      const z = Math.min(W / 2 + 0.95, room ? room.z1 - 0.3 : 9);
      return { x: L / 2 - off + 0.2, z, yaw: 0 };
    }
    return { x: side * (L / 2 + off), z: Math.max(0.05, W / 2 - 0.12), yaw: 0 };
  });

  const seats: (Seat | null)[] = list.map(() => null);
  const own: (SeatOwn | null)[] = list.map(() => null);
  const sitters = list.map((p, i) => ({ p, i })).filter(({ p }) => p.sit && !at.seatTaken);
  const bench = (length: number, depth: number, height: number, cx: number, cz: number) => {
    // as many as fit side by side; whoever stands nearest walks to the far end, so nobody crosses
    const fit: typeof sitters = [];
    let used = 0;
    for (const s of sitters) {
      const w = shoulder(s.p.stature) * 0.94;
      if (used + w > length + 0.06 && fit.length) continue;
      fit.push(s);
      used += w;
    }
    const spare = Math.max(0, length - used) / (fit.length + 1);
    let x = cx - (side || 1) * (length / 2);
    for (const { p, i } of fit) {
      const w = shoulder(p.stature) * 0.94;
      x += (side || 1) * (spare + w / 2);
      seats[i] = { x, z: cz, yaw: 0, height, depth, frontAt: { x, z: cz + depth / 2 } };
      x += (side || 1) * (w / 2);
    }
    if (fit.length < sitters.length) {
      notes.people = `There is room for ${fit.length} to sit: about ${Math.round(length * 100)} cm for ${fit.length === 1 ? "one" : "them"}.`;
    }
  };
  if (sitters.length) {
    if (at.family === "seat") {
      bench(L, W, H, 0, 0);
    } else if (at.family === "bed" && result.layout?.mattress) {
      const m = result.layout.mattress;
      const long = m.size[0] * M;
      bench(Math.min(1.6, long * 0.7), m.size[1] * M, (m.center[2] + m.size[2] / 2) * M - 0.035, m.center[0] * M, -m.center[1] * M);
    } else if (at.family === "table" && result.seat_height_mm) {
      const height = result.seat_height_mm * M;
      const small = height < 0.4; // a children's table: grown-ups stand by
      const clear = (s: Seat) => !room || (s.x > room.x0 + 0.3 && s.x < room.x1 - 0.3 && s.z > room.z0 + 0.3 && s.z < room.z1 - 0.3);
      const around = (ends: boolean) => tableSeats(L, W, at.product === "desk", height, ends).filter(clear);
      const free = around(true).length < sitters.length ? around(false) : around(true);
      let n = 0;
      for (const { p, i } of sitters) {
        if (small && p.kind !== "child") continue;
        const s = free[n++];
        if (!s) {
          notes.people = "Not everyone finds a seat here.";
          break;
        }
        seats[i] = s;
        own[i] = { kind: small ? "stool" : "chair", height };
        // they wait next to their chair, on the side the usual view comes from
        const f = { x: Math.sin(s.yaw), z: Math.cos(s.yaw) };
        stands[i] = s.yaw === 0
          ? { x: s.frontAt.x + (s.frontAt.x < 0 ? -1 : 1) * 0.55, z: s.frontAt.z - 0.12, yaw: 0 }
          : { x: s.frontAt.x - f.x * 0.05, z: s.frontAt.z - f.z * 0.05 + (Math.abs(f.z) > 0.5 ? 0 : 0.62), yaw: Math.abs(f.z) > 0.5 ? s.yaw : 0 };
        if (Math.abs(f.z) > 0.5 && s.yaw !== 0) stands[i] = { x: s.frontAt.x + 0.6, z: s.frontAt.z, yaw: s.yaw };
      }
      if (small && sitters.some(({ p }) => p.kind !== "child")) notes.people = "Grown-ups stand by: the matching seat is made for children.";
    }
  }
  return list.map((p, i) => ({ ...p, ...figureFor(p.kind, p.stature), stand: stands[i], seat: seats[i], own: own[i] }));
}

// ---- things ----------------------------------------------------------------------------------------------------

function planThings(result: ModelResult, wishes: ThingKind[], people: PersonPlan[], at: Surroundings, notes: ScalePlan["notes"]): ThingPlan[] {
  const boards = boardsOf(result);
  const surfaces = surfacesOf(result, boards);
  const L = result.dimensions.length_mm * M;
  const W = result.dimensions.width_mm * M;
  const room = at.room;
  const pack = new Packer(boards);
  const out: ThingPlan[] = [];
  const floor = (x0: number, x1: number, z0: number, z1: number): Surface => ({
    id: "floor", kind: "floor", y: 0, y0: 0, y1: 0, round: false, mover: null, hidden: null,
    x0: room ? Math.max(room.x0, x0) : x0, x1: room ? Math.min(room.x1, x1) : x1,
    z0: room ? Math.max(room.z0, z0) : z0, z1: room ? Math.min(room.z1, z1) : z1,
  });
  const under = floor(-L / 2, L / 2, -W / 2, W / 2 + 0.08);
  const before = floor(-L / 2, L / 2, W / 2 + 0.03, W / 2 + 0.5);
  const left = floor(-L / 2 - 0.75, -L / 2 - 0.08, -W / 2, Math.max(W / 2, 0.55 - W / 2));

  // people keep their place: on the seat, their legs in front of it, and where they stand
  for (const p of people) {
    const w = shoulder(p.stature) / 2;
    if (p.seat && at.family !== "table") {
      pack.reserve({ x0: p.seat.x - w, x1: p.seat.x + w, y0: 0, y1: 2, z0: p.seat.frontAt.z - 0.02, z1: p.seat.frontAt.z + 0.5 });
      pack.reserve({ x0: p.seat.x - w, x1: p.seat.x + w, y0: p.seat.height - 0.05, y1: 2, z0: p.seat.frontAt.z - p.seat.depth, z1: p.seat.frontAt.z });
    }
    if (p.seat && p.own) {
      // the chair, from pulled out to pushed in
      const ends = [0, p.seat.slide ?? 0].map((d) => [p.seat!.x + Math.sin(p.seat!.yaw) * d, p.seat!.z + Math.cos(p.seat!.yaw) * d]);
      const [xs, zs] = [ends.map((e) => e[0]), ends.map((e) => e[1])];
      pack.reserve({ x0: Math.min(...xs) - 0.25, x1: Math.max(...xs) + 0.25, y0: 0, y1: p.seat.height, z0: Math.min(...zs) - 0.25, z1: Math.max(...zs) + 0.25 });
    }
    pack.reserve({ x0: p.stand.x - w, x1: p.stand.x + w, y0: 0, y1: 2, z0: p.stand.z - 0.2, z1: p.stand.z + 0.25 });
  }

  const tops = surfaces.filter((s) => s.kind === "top");
  const inside = surfaces.filter((s) => s.kind === "inside" && s.y > 0.01);
  const open = inside.filter((s) => !s.hidden);
  const shut = inside.filter((s) => s.hidden);
  const drawers = surfaces.filter((s) => s.kind === "drawer");
  const low = [...inside].sort((a, b) => a.y - b.y);
  const child = people.some((p) => p.kind === "child") && !people.some((p) => p.kind !== "child");
  const seatMm = result.seat_height_mm ?? 0;
  const small = child || (seatMm > 0 && seatMm < 400);

  const add = (kind: ThingKind, model: ModelKind, tries: [Surface | undefined, number, number][], extra: { yaw?: number; width?: number; over?: number } = {}): boolean => {
    const base = SIZES[model];
    const size: [number, number, number] = [extra.width ?? base[0], base[1], base[2]];
    for (const [s, ax, az] of tries) {
      if (!s) continue;
      const box = pack.put(s, size, ax, az, 0.02, extra.over);
      if (!box) continue;
      out.push({
        key: `${kind}-${out.length}`, kind, model, x: (box.x0 + box.x1) / 2, y: s.y, z: (box.z0 + box.z1) / 2, yaw: extra.yaw ?? 0,
        on: s.mover ? s.id : null, lifts: s.kind === "top" && !!s.mover, hidden: s.hidden, width: extra.width, seed: out.length + 1, box,
      });
      return true;
    }
    return false;
  };
  const all = (list: Surface[], ax: number, az: number) => list.map((s) => [s, ax, az] as [Surface, number, number]);

  const does: Record<ThingKind, () => boolean> = {
    chair: () => at.family === "table" && !small
      ? add("chair", "chair", [[left, 1, 0.5], [before, 0, 1]], { yaw: Math.PI / 2 })
      : add("chair", "chair", [[left, 0.6, 0.6], [before, 0, 1]], { yaw: 0.5 }),
    plates: () => {
      if (at.family === "table" && tops[0]) {
        const n = settings(tops[0], pack, out, people, at.product === "desk" ? 1 : 12);
        for (const d of drawers.slice(0, 1)) add("plates", "cutlery", [[d, 0.2, 0.5]]);
        if (n) return true;
      }
      const a = add("plates", "plate-stack", [...all(open, 0.35, 0.6), ...all(shut, 0.35, 0.6), ...all(tops, 0.3, 0.5)]);
      const b = add("plates", "glasses", [...all(open, 0.7, 0.6), ...all(shut, 0.7, 0.6), ...all(tops, 0.7, 0.5)]);
      for (const d of drawers.slice(0, 1)) add("plates", "cutlery", [[d, 0.2, 0.5]]);
      return a || b;
    },
    shoes: () => {
      const adult = !small || people.some((p) => p.kind !== "child");
      const spots: [Surface | undefined, number, number][] = at.family === "seat"
        ? [[under, 0.12, 0.7], [before, 0.05, 0.4], [left, 1, 1]]
        : at.family === "carcass"
          ? [...all(low.filter((s) => !s.hidden && s.y < 0.6), 0.1, 0.8), ...all(low.filter((s) => s.y < 0.6), 0.1, 0.8), [before, 0.1, 0.3]]
          : [[before, 0.12, 0.3], [under, 0.15, 0.6], [left, 1, 1]];
      let ok = false;
      if (adult) ok = add("shoes", "shoes-adult", spots, { over: 0.05 }) || ok;
      if (small || at.family === "seat") ok = add("shoes", "shoes-child", spots.map(([s, , az]) => [s, 0.42, az]), { over: 0.02 }) || ok;
      return ok;
    },
    laptop: () => add("laptop", "laptop", [...all(tops, 0.5, at.product === "desk" ? 0.8 : 0.7), ...all(open, 0.5, 0.8)]),
    mug: () => add("mug", "mug", [...all(tops, 0.72, 0.62), ...all(open, 0.7, 0.8), ...all(shut, 0.7, 0.8)], { yaw: -0.5 }),
    plant: () => add("plant", "plant", [
      ...(at.family === "seat" ? [] : all(tops, 0.9, 0.25)), ...all(open, 0.85, 0.5), [left, 0.9, 0.3], [before, 0, 0.5], ...all(tops, 0.95, 0.3),
    ]),
    books: () => {
      let ok = false;
      // a row in up to four open compartments, standing against one side, else a pile on top
      const rows = [...open, ...(at.family === "wall" ? tops : []), ...(open.length ? [] : shut)].slice(0, 4);
      rows.forEach((s, i) => {
        const span = s.x1 - s.x0;
        const width = Math.min(span * (0.42 + 0.14 * ((i * 7) % 3)), 0.55);
        for (const w of [width, 0.24, 0.16]) {
          if (add("books", "book-row", [[s, i % 2, 0.6]], { width: w })) {
            ok = true;
            break;
          }
        }
      });
      if (!ok) ok = add("books", "book-stack", [...all(tops, 0.12, 0.3), ...all(inside, 0.2, 0.5), [left, 1, 0.8]], { yaw: 0.12 });
      return ok;
    },
    toys: () => {
      const boxes = low.filter((s) => s.hidden?.startsWith("lid"));
      const a = add("toys", "blocks", [...(at.family === "table" ? all(tops, 0.3, 0.45) : []), ...all(boxes, 0.35, 0.5), ...all(low.filter((s) => s.y < 1), 0.3, 0.7), [before, 0.8, 0.6], ...all(tops, 0.3, 0.5)], { yaw: 0.2 });
      if (at.family === "table") add("toys", "crayons", all(tops, 0.6, 0.75), { yaw: 0 });
      return a;
    },
    cat: () => add("cat", "cat", [[left, 1, 0.9], [before, 0, 0.9], [before, 1, 0.9]], { yaw: 0.35 }),
  };
  const order: ThingKind[] = [...(at.product === "desk" ? (["laptop"] as const) : []), "plates", "laptop", "books", "toys", "shoes", "plant", "mug", "cat", "chair"];
  for (const k of new Set(order)) {
    if (!wishes.includes(k)) continue;
    if (!does[k]()) notes[k] = "no room here";
  }
  return out;
}

/** Lay the table: before everyone who sits at it, then as many places as fit at 60 cm each. Returns how many. */
function settings(top: Surface, pack: Packer, out: ThingPlan[], people: PersonPlan[], most: number): number {
  const [w, h, d] = SIZES.setting;
  const cx = (top.x0 + top.x1) / 2;
  const cz = (top.z0 + top.z1) / 2;
  const L = top.x1 - top.x0;
  const W = top.z1 - top.z0;
  const spots: [number, number, number][] = [];
  const inset = 0.03 + d / 2;
  for (const { seat } of people) {
    if (!seat) continue;
    // straight ahead of the seat, just inside the edge
    const f = { x: Math.sin(seat.yaw), z: Math.cos(seat.yaw) };
    const reach = Math.abs(f.x) > 0.5 ? L / 2 : W / 2;
    const own = Math.abs(f.x) > 0.5 ? seat.z - cz : seat.x - cx;
    const bow = top.round ? reach * (1 - Math.sqrt(Math.max(0, 1 - (own / (Math.abs(f.x) > 0.5 ? W / 2 : L / 2)) ** 2))) + 0.04 : 0;
    const at = reach - inset - bow;
    spots.push(Math.abs(f.x) > 0.5 ? [cx - f.x * at, seat.z, seat.yaw] : [seat.x, cz - f.z * at, seat.yaw]);
  }
  if (top.round && Math.abs(L - W) < 0.15) {
    const n = Math.min(8, Math.floor((Math.PI * Math.min(L, W)) / PLACE_W));
    for (let i = 0; i < n; i++) {
      const a = (i * 2 * Math.PI) / n - Math.PI / 2;
      spots.push([cx + Math.sin(a) * (L / 2 - inset - 0.04), cz + Math.cos(a) * (W / 2 - inset - 0.04), a + Math.PI]);
    }
  } else {
    const n = Math.max(1, Math.floor((L * (top.round ? 0.75 : 1)) / PLACE_W));
    const both = W >= 0.62;
    for (let i = 0; i < n; i++) {
      const x = cx + (i - (n - 1) / 2) * Math.min(L / n, 0.75);
      const pull = top.round ? (1 - Math.sqrt(Math.max(0, 1 - ((x - cx) / (L / 2)) ** 2))) * (W / 2) : 0;
      spots.push([x, top.z1 - inset - pull, Math.PI]);
      if (both) spots.push([x, top.z0 + inset + pull, 0]);
    }
  }
  let laid = 0;
  for (const [x, z, yaw] of spots) {
    if (laid >= most) break;
    const c = Math.abs(Math.cos(yaw));
    const s = Math.abs(Math.sin(yaw));
    // a turned setting: its plate must fit, its cutlery may come close to the next one
    const [bw, bd] = [Math.max(w * c + d * s, 0.27), Math.max(w * s + d * c, 0.27)];
    const box: Box = { x0: x - bw / 2, x1: x + bw / 2, y0: top.y, y1: top.y + h, z0: z - bd / 2, z1: z + bd / 2 };
    const plate: Box = { ...box, x0: x - 0.2, x1: x + 0.2, z0: z - 0.15, z1: z + 0.15 };
    if (out.some((t) => t.model === "setting" && overlaps(t.box, Math.abs(s) > 0.5 ? box : plate))) continue;
    if (box.x0 < top.x0 - 0.02 || box.x1 > top.x1 + 0.02 || box.z0 < top.z0 - 0.02 || box.z1 > top.z1 + 0.02) continue;
    pack.reserve(box);
    out.push({ key: `plates-${out.length}`, kind: "plates", model: "setting", x, y: top.y, z, yaw, on: top.mover ? top.id : null, lifts: !!top.mover, hidden: null, seed: out.length + 1, box });
    laid++;
  }
  return laid;
}

export function planScale(result: ModelResult, people: PersonWish[], things: ThingKind[], at: Surroundings): ScalePlan {
  const notes: ScalePlan["notes"] = {};
  const who = planPeople(result, people, at, notes);
  const what = planThings(result, things, who, at, notes);
  const labels: ScalePlan["labels"] = [];
  const said = new Set<ModelKind>();
  for (const t of [...what].sort((a, b) => Number(!!a.hidden) - Number(!!b.hidden))) {
    if (said.has(t.model)) continue;
    said.add(t.model);
    const n = what.filter((x) => x.model === "setting").length;
    const text = t.model === "setting" && n > 1 ? `Laid for ${n} · plates 27 cm` : TEXT[t.model];
    labels.push({ key: t.key, text, x: t.x, y: t.box.y1 + 0.04, z: t.z, hidden: t.hidden });
  }
  return { people: who, things: what, notes, labels };
}

/** The part of the space the people and things take up, for framing the view. */
export function planBox(plan: ScalePlan): Box[] {
  const out = plan.things.filter((t) => !t.hidden).map((t) => t.box);
  for (const p of plan.people) {
    const w = shoulder(p.stature) / 2;
    const s = p.seat;
    if (p.sit && s) {
      const f = { x: Math.sin(s.yaw) * (s.slide ?? 0), z: Math.cos(s.yaw) * (s.slide ?? 0) };
      const top = s.height + p.stature * 0.54;
      out.push({ x0: s.x + f.x - 0.3, x1: s.x + f.x + 0.3, y0: 0, y1: top, z0: s.z + f.z - 0.3, z1: s.z + f.z + 0.3 });
    } else out.push({ x0: p.stand.x - w, x1: p.stand.x + w, y0: 0, y1: p.stature + 0.08, z0: p.stand.z - 0.15, z1: p.stand.z + 0.15 });
  }
  return out;
}
