// Pictures for the PDF build manual, drawn by the 3D view itself as clean line drawings: a hidden scene shares the
// stage's WebGL context (like the choice cards in Thumbs.tsx), builds the piece as one step of the guide shows it,
// picks the direction that shows that step's parts best, and draws three passes (object, normal, depth) that
// lineart.ts turns into lines and flat fills. Labels, arrows and drill marks are drawn on top in 2D.
import { createPortal, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState, type MutableRefObject } from "react";
import * as THREE from "three";
import type { CatalogInfo, ModelResult, Vec3 } from "../types";
import {
  anchorOn, DEPTH_FRAGMENT, DEPTH_VERTEX, drawLines, drawnBox, INK, objectCounts, objectSpots, type ObjStyle,
} from "./lineart";
import { type LiveState, Model, toThree, type ViewState } from "./Model";

/** A drill hole where the bit goes in (API frame, mm), on a part ("" for the wall). */
export interface HoleSpot {
  part: string;
  at: Vec3;
  dir: Vec3;
}

export interface HoleRow {
  d_mm: number;
  depth_mm: number | null;
  kind: "hole" | "kerf";
  spots: HoleSpot[];
}

/** A direction from the piece towards the camera, three.js frame (+z front, +y up). */
export type Dir = [number, number, number];

export interface Shot {
  key: string;
  result: ModelResult;
  /** Parts drawn; null: all. */
  show: string[] | null;
  /** The parts this picture is about: tinted, and the view is chosen to show them. */
  focus: string[];
  joints: string[] | null;
  explode: number;
  /** Parts drawn a little away from where they go, with an arrow each (the assembly steps). */
  insert: string[];
  /** Labels to pin: the text and the parts it names (the label goes on the first one that shows). */
  labels: { text: string; parts: string[] }[];
  holes: HoleRow[];
  width: number;
  height: number;
  /** A fixed direction; without one the studio tries several and keeps the best. */
  dir?: Dir;
  /** The direction the picture before used: kept unless another shows the parts clearly better. */
  prefer?: Dir;
  /** A close-up of this joint's fittings (a square detail for a round inset), instead of the whole step. */
  zoom?: string;
  /**
   * Joints that may get a close-up (alike ones, e.g. the four leg corners): keep the emptiest corner free for
   * it, and report the one that shows nearest to that corner.
   */
  mark?: string[];
}

export type Corner = "tl" | "tr" | "bl" | "br";

export interface Picture {
  url: string;
  dir: Dir;
  /** Where the marked joint is, as shares of the picture's width and height (top left 0, 0). */
  at?: [number, number];
  /** The corner kept free for the close-up. */
  corner?: Corner;
  /** The marked joint: the one of `mark` that the close-up should show. */
  joint?: string;
}

/** The close-up's round inset: its diameter as a share of the picture's height, and its margin. */
export const INSET = { size: 0.42, margin: 0.025 };

/** How far an inserted part hangs away from its place, as a share of its exploded offset. */
const INSERT = 0.55;
/** The drawing is made this many times larger and averaged down. */
const SS = 2;
/** Scoring renders. */
const LOW_W = 240;
const NO_STAGE_MS = 6000;

const ACCENT: [number, number, number] = [246, 214, 160];
const ACCENT_INK = "#b06f12";

export const PRIMARY: Dir = [0.55, 0.42, 0.72];

// ---- queue -------------------------------------------------------------------------------------------------

interface Job extends Shot {
  done: (p: Picture | null) => void;
}

class ManualQueue {
  private queue: Job[] = [];
  private show: ((job: Job | null) => void) | null = null;
  private busy = false;
  private waiting: number | undefined;

  attach(show: (job: Job | null) => void): () => void {
    this.show = show;
    window.clearTimeout(this.waiting);
    this.next();
    return () => {
      if (this.show === show) this.show = null;
      this.busy = false;
    };
  }

  render(shot: Shot): Promise<Picture | null> {
    return new Promise((resolve) => {
      this.queue.push({ ...shot, done: resolve });
      if (!this.show) {
        window.clearTimeout(this.waiting);
        this.waiting = window.setTimeout(() => this.flush(), NO_STAGE_MS);
      }
      this.next();
    });
  }

  /** True while a stage is there to draw: without one the manual goes out without pictures. */
  get ready() {
    return !!this.show;
  }

  finished(job: Job, p: Picture | null) {
    job.done(p);
    this.busy = false;
    this.next();
  }

  private next() {
    if (this.busy || !this.show) return;
    const job = this.queue.shift() ?? null;
    this.busy = !!job;
    this.show(job);
  }

  private flush() {
    if (this.show) return;
    for (const j of this.queue.splice(0)) j.done(null);
  }
}

export const manualQueue = new ManualQueue();

// ---- what is drawn ------------------------------------------------------------------------------------------

interface Obj {
  mesh: THREE.Mesh;
  part: string | null;
  /** The joint a fitting belongs to. */
  joint: string | null;
  style: ObjStyle;
  index: number;
}

const HOLE_COLOUR = new THREE.Color("#2b241e");

function materialColour(m: THREE.Material | THREE.Material[]): THREE.Color | null {
  const first = Array.isArray(m) ? m[0] : m;
  const c = (first as THREE.MeshStandardMaterial | undefined)?.color;
  return c ? c.clone() : null;
}

/** The joint glyph or part fitting a mesh belongs to (Joints.tsx tags their groups), if any. */
function owner(o: THREE.Object3D): { joint?: string; onPart?: string } {
  for (let p: THREE.Object3D | null = o; p; p = p.parent) {
    if (p.userData?.onPart) return { onPart: p.userData.onPart as string, joint: p.userData.joint as string };
    if (p.userData?.joint) return { joint: p.userData.joint as string };
  }
  return {};
}

/**
 * Every mesh the picture shows, with its fill. Ghosts (parts the step does not show) are left out, and so are
 * fittings that belong with them: a kerf in an apron the step does not show, a bracket whose parts mostly are not
 * there yet.
 */
function collect(scene: THREE.Scene, shot: Shot): Obj[] {
  const show = shot.show ? new Set(shot.show) : null;
  const focus = new Set(shot.focus);
  const joints = new Map(shot.result.joints.map((j) => [j.id, j.parts]));
  const shown = (pid: string) => !show || show.has(pid);
  const out: Obj[] = [];
  scene.traverseVisible((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh) return;
    const part = (mesh.userData?.part as string | undefined) ?? null;
    if (part && !shown(part)) return;
    const own = part ? {} : owner(mesh);
    if (!part && show) {
      if (own.onPart && !shown(own.onPart)) return;
      const ps = own.joint && !own.onPart ? joints.get(own.joint) : undefined;
      if (ps?.length) {
        const n = ps.filter(shown).length;
        if (n === 0 || (ps.length > 1 && n * 2 < ps.length)) return;
      }
    }
    let style: ObjStyle;
    if (part) style = focus.has(part) ? { kind: "focus", rgb: ACCENT } : { kind: "part", rgb: [255, 255, 255] };
    else {
      const c = materialColour(mesh.material);
      if (c && c.equals(HOLE_COLOUR)) style = { kind: "hole", rgb: [74, 70, 66] };
      else {
        // fittings in greys by how light they are (sRGB): steel light, black metal darker
        const srgb = c ? c.clone().convertLinearToSRGB() : new THREE.Color(0.7, 0.7, 0.7);
        const l = 0.3 * srgb.r + 0.55 * srgb.g + 0.15 * srgb.b;
        const g = Math.round(150 + 90 * l);
        style = { kind: "metal", rgb: [g, g, g + 3] };
      }
    }
    out.push({ mesh, part, joint: own.joint ?? null, style, index: out.length + 1 });
  });
  return out;
}

// ---- passes -------------------------------------------------------------------------------------------------

interface Kit {
  idMats: Map<number, THREE.MeshBasicMaterial>;
  normal: THREE.MeshNormalMaterial;
  depth: THREE.ShaderMaterial;
  /** The same for fittings, drawn a hair nearer: a bracket flat on a board must win where the two touch. */
  normalNear: THREE.MeshNormalMaterial;
  depthNear: THREE.ShaderMaterial;
}

function nearer<M extends THREE.Material>(m: M): M {
  m.polygonOffset = true;
  m.polygonOffsetFactor = -1;
  m.polygonOffsetUnits = -4;
  m.side = THREE.DoubleSide;
  return m;
}

function makeKit(): Kit {
  const depth = new THREE.ShaderMaterial({
    vertexShader: DEPTH_VERTEX,
    fragmentShader: DEPTH_FRAGMENT,
    uniforms: { uNear: { value: 0 }, uFar: { value: 1 } },
  });
  const depthNear = nearer(depth.clone());
  depthNear.uniforms = depth.uniforms; // one set of uniforms for both
  return {
    idMats: new Map(),
    normal: new THREE.MeshNormalMaterial(),
    depth,
    normalNear: nearer(new THREE.MeshNormalMaterial()),
    depthNear,
  };
}

function idMaterial(kit: Kit, index: number, side: THREE.Side, near: boolean): THREE.MeshBasicMaterial {
  const key = (index * 4 + side) * 2 + (near ? 1 : 0);
  let m = kit.idMats.get(key);
  if (!m) {
    m = new THREE.MeshBasicMaterial({ toneMapped: false, side });
    if (near) nearer(m).side = side;
    m.color.setRGB((index & 255) / 255, ((index >> 8) & 255) / 255, 0, THREE.LinearSRGBColorSpace);
    kit.idMats.set(key, m);
  }
  return m;
}

function sideOf(m: THREE.Material | THREE.Material[]): THREE.Side {
  const first = Array.isArray(m) ? m[0] : m;
  return first?.side ?? THREE.FrontSide;
}

type Pass = "id" | "normal" | "depth";

/**
 * Draw the objects (only those in `only`, if given) with one pass's materials into `rt` and read it back.
 * Everything else in the scene is hidden for the moment.
 */
function pass(
  gl: THREE.WebGLRenderer, scene: THREE.Scene, cam: THREE.Camera, rt: THREE.WebGLRenderTarget, objs: Obj[],
  kind: Pass, kit: Kit, only?: Set<number>,
): Uint8Array {
  const hidden: THREE.Object3D[] = [];
  const keep = new Set(objs.filter((o) => !only || only.has(o.index)).map((o) => o.mesh));
  scene.traverse((o) => {
    if ((o as THREE.Mesh).isMesh || (o as THREE.Line).isLine || (o as THREE.Points).isPoints) {
      if (!keep.has(o as THREE.Mesh) && o.visible) {
        o.visible = false;
        hidden.push(o);
      }
    }
  });
  const saved = new Map<THREE.Mesh, THREE.Material | THREE.Material[]>();
  for (const o of objs) {
    if (!keep.has(o.mesh)) continue;
    saved.set(o.mesh, o.mesh.material);
    const side = sideOf(o.mesh.material);
    const near = o.style.kind === "metal";
    o.mesh.material =
      kind === "id" ? idMaterial(kit, o.index, side, near)
      : kind === "normal" ? (near ? kit.normalNear : kit.normal)
      : near ? kit.depthNear : kit.depth;
  }
  kit.normal.side = THREE.DoubleSide;
  kit.depth.side = THREE.DoubleSide;
  const prevTarget = gl.getRenderTarget();
  const prevClear = gl.getClearColor(new THREE.Color());
  const prevAlpha = gl.getClearAlpha();
  const bg = scene.background;
  const env = scene.environment;
  const pixels = new Uint8Array(rt.width * rt.height * 4);
  try {
    scene.background = null;
    scene.environment = null;
    gl.setClearColor(kind === "depth" ? 0xffffff : 0x000000, 1);
    gl.setRenderTarget(rt);
    gl.clear();
    gl.render(scene, cam);
    gl.readRenderTargetPixels(rt, 0, 0, rt.width, rt.height, pixels);
  } finally {
    gl.setRenderTarget(prevTarget);
    gl.setClearColor(prevClear, prevAlpha);
    scene.background = bg;
    scene.environment = env;
    for (const [m, mat] of saved) m.material = mat;
    for (const o of hidden) o.visible = true;
  }
  return pixels;
}

// ---- camera -------------------------------------------------------------------------------------------------

function sceneBox(objs: Obj[]): THREE.Box3 {
  const box = new THREE.Box3();
  for (const o of objs) box.expandByObject(o.mesh);
  return box;
}

/** Point the orthographic camera along `dir` at the box, with the whole box inside. */
function aim(cam: THREE.OrthographicCamera, box: THREE.Box3, dir: THREE.Vector3, aspect: number) {
  const c = box.getCenter(new THREE.Vector3());
  const R = Math.max(0.05, box.getSize(new THREE.Vector3()).length() / 2);
  cam.up.set(0, 1, 0);
  if (Math.abs(dir.y) > 0.985) cam.up.set(0, 0, -1);
  cam.position.copy(c).addScaledVector(dir, R * 4);
  cam.lookAt(c);
  const halfH = aspect >= 1 ? R : R / aspect;
  const halfW = halfH * aspect;
  cam.left = -halfW;
  cam.right = halfW;
  cam.top = halfH;
  cam.bottom = -halfH;
  cam.near = R * 2.8;
  cam.far = R * 5.2;
  cam.zoom = 1;
  cam.updateProjectionMatrix();
  cam.updateMatrixWorld();
}

/** Narrow the camera to what was drawn in `id` (rendered at w x h with the camera as it is), plus a margin. */
function tighten(cam: THREE.OrthographicCamera, id: Uint8Array, w: number, h: number, aspect: number, margin: number) {
  const b = drawnBox(id, w, h);
  if (!b) return false;
  const spanW = cam.right - cam.left;
  const spanH = cam.top - cam.bottom;
  const u0 = cam.left + (b.x0 / w) * spanW;
  const u1 = cam.left + ((b.x1 + 1) / w) * spanW;
  const v1 = cam.top - (b.y0 / h) * spanH;
  const v0 = cam.top - ((b.y1 + 1) / h) * spanH;
  const right = new THREE.Vector3().setFromMatrixColumn(cam.matrixWorld, 0);
  const up = new THREE.Vector3().setFromMatrixColumn(cam.matrixWorld, 1);
  cam.position.addScaledVector(right, (u0 + u1) / 2).addScaledVector(up, (v0 + v1) / 2);
  let halfW = ((u1 - u0) / 2) * (1 + margin);
  let halfH = ((v1 - v0) / 2) * (1 + margin);
  if (halfW / halfH < aspect) halfW = halfH * aspect;
  else halfH = halfW / aspect;
  cam.left = -halfW;
  cam.right = halfW;
  cam.top = halfH;
  cam.bottom = -halfH;
  cam.updateProjectionMatrix();
  cam.updateMatrixWorld();
  return true;
}

const deg = Math.PI / 180;
function dirFrom(az: number, el: number): Dir {
  return [Math.sin(az * deg) * Math.cos(el * deg), Math.sin(el * deg), Math.cos(az * deg) * Math.cos(el * deg)];
}

/** Directions tried for a step: around the piece at two heights, and two from below. */
const CANDIDATES: Dir[] = [
  PRIMARY,
  dirFrom(-37, 25),
  dirFrom(65, 28),
  dirFrom(-65, 28),
  dirFrom(35, 55),
  dirFrom(-35, 55),
  dirFrom(145, 30),
  dirFrom(-145, 30),
  dirFrom(115, 30),
  dirFrom(-115, 30),
  dirFrom(35, -28),
  dirFrom(-145, -28),
];

const same = (a: Dir, b?: Dir) => !!b && Math.abs(a[0] - b[0]) + Math.abs(a[1] - b[1]) + Math.abs(a[2] - b[2]) < 0.05;

/** Point the camera along `dir` at a fixed box (a close-up): the box fills the frame, nothing is tightened. */
function aimAt(cam: THREE.OrthographicCamera, box: THREE.Box3, dir: THREE.Vector3, aspect: number, scene: THREE.Box3) {
  aim(cam, scene, dir, aspect); // near and far from the whole scene, so parts in front are drawn too
  const c = box.getCenter(new THREE.Vector3());
  const toCam = cam.position.clone().sub(scene.getCenter(new THREE.Vector3())).length();
  cam.position.copy(c).addScaledVector(dir, toCam);
  cam.lookAt(c);
  const right = new THREE.Vector3().setFromMatrixColumn(cam.matrixWorld, 0);
  const up = new THREE.Vector3().setFromMatrixColumn(cam.matrixWorld, 1);
  let hw = 0;
  let hh = 0;
  const v = new THREE.Vector3();
  for (let i = 0; i < 8; i++) {
    v.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).sub(c);
    hw = Math.max(hw, Math.abs(v.dot(right)));
    hh = Math.max(hh, Math.abs(v.dot(up)));
  }
  if (hw / hh < aspect) hw = hh * aspect;
  else hh = hw / aspect;
  cam.left = -hw;
  cam.right = hw;
  cam.top = hh;
  cam.bottom = -hh;
  cam.updateProjectionMatrix();
  cam.updateMatrixWorld();
}

/**
 * How well a direction shows the step's parts and fittings: their share in view, unhidden, and big enough.
 * With `frame` (a close-up) the camera looks at that box instead of the whole piece.
 */
function score(
  gl: THREE.WebGLRenderer, scene: THREE.Scene, cam: THREE.OrthographicCamera, rt: THREE.WebGLRenderTarget,
  objs: Obj[], kit: Kit, box: THREE.Box3, dir: Dir, shot: Shot, keyIdx: Set<number>, frame?: THREE.Box3,
): number {
  const aspect = rt.width / rt.height;
  const d = new THREE.Vector3(...dir).normalize();
  if (frame) aimAt(cam, frame, d, aspect, box);
  else {
    aim(cam, box, d, aspect);
    const rough = pass(gl, scene, cam, rt, objs, "id", kit);
    tighten(cam, rough, rt.width, rt.height, aspect, 0.04);
  }
  const all = objectCounts(pass(gl, scene, cam, rt, objs, "id", kit));
  const alone = objectCounts(pass(gl, scene, cam, rt, objs, "id", kit, keyIdx));
  // per focus part: how much of it shows with everything else in front of it
  const byPart = new Map<string, { seen: number; whole: number }>();
  let metalSeen = 0;
  let metalWhole = 0;
  let seenArea = 0;
  for (const o of objs) {
    if (!keyIdx.has(o.index)) continue;
    const seen = all.get(o.index) ?? 0;
    const whole = alone.get(o.index) ?? 0;
    seenArea += seen;
    if (o.part) {
      const s = byPart.get(o.part) ?? { seen: 0, whole: 0 };
      s.seen += seen;
      s.whole += whole;
      byPart.set(o.part, s);
    } else {
      metalSeen += seen;
      metalWhole += whole;
    }
  }
  let parts = 0;
  for (const s of byPart.values()) parts += s.whole ? Math.min(1, s.seen / s.whole) : 0;
  parts = byPart.size ? parts / byPart.size : 1;
  const metal = metalWhole ? Math.min(1, metalSeen / metalWhole) : 1;
  const area = Math.min(1, seenArea / (rt.width * rt.height) / 0.45);
  let prior = 0;
  if (same(dir, shot.prefer)) prior += frame ? 0.12 : 0.07;
  if (same(dir, PRIMARY)) prior += 0.04;
  if (dir[1] < 0) prior -= 0.14;
  if (dir[2] < 0) prior -= 0.05;
  return frame ? 0.85 * metal + 0.25 * area + prior : 0.5 * parts + 0.3 * metal + 0.25 * area + prior;
}

/** The corner of the picture with the least drawing in it: there the close-up goes. */
function freeCorner(id: Uint8Array, w: number, h: number, side: number, margin: number): Corner {
  const best = { c: "tr" as Corner, n: Infinity };
  const order: Corner[] = ["tr", "tl", "br", "bl"];
  for (const c of order) {
    const x0 = c.endsWith("l") ? margin : w - margin - side;
    const y0 = c.startsWith("t") ? margin : h - margin - side; // top-down rows
    let n = 0;
    for (let y = y0; y < y0 + side; y += 3) {
      for (let x = x0; x < x0 + side; x += 3) {
        const dx = x - (x0 + side / 2);
        const dy = y - (y0 + side / 2);
        if (dx * dx + dy * dy > (side / 2) ** 2) continue;
        const i = ((h - 1 - Math.floor(y)) * w + Math.floor(x)) * 4;
        if (id[i] | id[i + 1]) n++;
      }
    }
    if (n < best.n * 0.85) {
      best.c = c;
      best.n = n;
    }
  }
  return best.c;
}

// ---- drawing on top -----------------------------------------------------------------------------------------

interface Tag {
  x: number;
  y: number;
  w: number;
  h: number;
}

function roundRect(ctx: CanvasRenderingContext2D, x: number, y: number, w: number, h: number, r: number) {
  ctx.beginPath();
  ctx.moveTo(x + r, y);
  ctx.arcTo(x + w, y, x + w, y + h, r);
  ctx.arcTo(x + w, y + h, x, y + h, r);
  ctx.arcTo(x, y + h, x, y, r);
  ctx.arcTo(x, y, x + w, y, r);
  ctx.closePath();
}

function overlaps(a: Tag, b: Tag, pad: number) {
  return a.x - pad < b.x + b.w && b.x - pad < a.x + a.w && a.y - pad < b.y + b.h && b.y - pad < a.y + a.h;
}

/** Share of a rectangle (final pixels) that is paper in the object pass, so labels sit beside the drawing. */
function paperShare(id: Uint8Array, w: number, h: number, ss: number, r: Tag): number {
  let paper = 0;
  let all = 0;
  const step = 3 * ss;
  for (let y = r.y * ss; y < (r.y + r.h) * ss; y += step) {
    for (let x = r.x * ss; x < (r.x + r.w) * ss; x += step) {
      all++;
      if (x < 0 || y < 0 || x >= w || y >= h) continue;
      const i = ((h - 1 - Math.floor(y)) * w + Math.floor(x)) * 4;
      if (!(id[i] | id[i + 1])) paper++;
    }
  }
  return all ? paper / all : 0;
}

function arrow(ctx: CanvasRenderingContext2D, ax: number, ay: number, bx: number, by: number, lw: number) {
  const len = Math.hypot(bx - ax, by - ay);
  const ux = (bx - ax) / len;
  const uy = (by - ay) / len;
  const head = lw * 4.2;
  ctx.lineCap = "round";
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = lw * 2.6;
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(bx - ux * head * 0.6, by - uy * head * 0.6);
  ctx.stroke();
  ctx.strokeStyle = ACCENT_INK;
  ctx.lineWidth = lw;
  ctx.beginPath();
  ctx.moveTo(ax, ay);
  ctx.lineTo(bx - ux * head * 0.6, by - uy * head * 0.6);
  ctx.stroke();
  ctx.fillStyle = ACCENT_INK;
  ctx.beginPath();
  ctx.moveTo(bx, by);
  ctx.lineTo(bx - ux * head - uy * head * 0.55, by - uy * head + ux * head * 0.55);
  ctx.lineTo(bx - ux * head + uy * head * 0.55, by - uy * head - ux * head * 0.55);
  ctx.closePath();
  ctx.fill();
}

// ---- one picture --------------------------------------------------------------------------------------------

function capture(
  gl: THREE.WebGLRenderer, scene: THREE.Scene, cam: THREE.OrthographicCamera, shot: Shot, live: LiveState,
): Picture | null {
  const objs = collect(scene, shot);
  if (!objs.length) return null;
  const kit = makeKit();
  const W = shot.width;
  const H = shot.height;
  const aspect = W / H;
  const low = new THREE.WebGLRenderTarget(LOW_W, Math.round(LOW_W / aspect), { depthBuffer: true });
  const big = new THREE.WebGLRenderTarget(W * SS, H * SS, { depthBuffer: true });
  try {
    const box = sceneBox(objs);
    const focus = new Set(shot.focus);
    // a close-up: the joint's fittings with some of the wood around them
    let frame: THREE.Box3 | undefined;
    let keyIdx: Set<number>;
    if (shot.zoom) {
      const mine = objs.filter((o) => o.joint === shot.zoom);
      if (!mine.length) return null;
      frame = sceneBox(mine);
      const size = frame.getSize(new THREE.Vector3());
      const side = Math.max(0.07, Math.max(size.x, size.y, size.z) * 1.9);
      frame.setFromCenterAndSize(frame.getCenter(new THREE.Vector3()), new THREE.Vector3(side, side, side));
      keyIdx = new Set(mine.map((o) => o.index));
    } else {
      // the objects a view is judged by: the focus parts, and the fittings and holes the step draws
      keyIdx = new Set(objs.filter((o) => (o.part ? focus.has(o.part) : focus.size > 0)).map((o) => o.index));
    }
    let dir: Dir = shot.dir ?? shot.prefer ?? PRIMARY;
    if (!shot.dir && keyIdx.size) {
      let best = -Infinity;
      for (const d of CANDIDATES) {
        const s = score(gl, scene, cam, low, objs, kit, box, d, shot, keyIdx, frame);
        if (s > best + 1e-6) {
          best = s;
          dir = d;
        }
      }
    }
    const d = new THREE.Vector3(...dir).normalize();
    if (frame) aimAt(cam, frame, d, aspect, box);
    else {
      // frame: rough, then tight around what is drawn
      aim(cam, box, d, aspect);
      const rough = pass(gl, scene, cam, low, objs, "id", kit);
      const roomy = shot.labels.length || shot.insert.length || shot.mark?.length;
      tighten(cam, rough, low.width, low.height, aspect, roomy ? 0.2 : 0.06);
    }
    const range = cam.far - cam.near;
    kit.depth.uniforms.uNear.value = cam.near;
    kit.depth.uniforms.uFar.value = cam.far;
    const id = pass(gl, scene, cam, big, objs, "id", kit);
    const normal = pass(gl, scene, cam, big, objs, "normal", kit);
    const depth = pass(gl, scene, cam, big, objs, "depth", kit);
    const pixel = (cam.right - cam.left) / big.width;
    const styles: ObjStyle[] = [];
    for (const o of objs) styles[o.index] = o.style;
    const thick = Math.max(1, Math.round((Math.max(W, H) / 1400) * 1.2 * (frame ? 1.5 : 1)));
    const img = drawLines({ w: big.width, h: big.height, id, normal, depth, range, pixel }, styles, SS, {
      inner: thick,
      outer: thick * 2,
    });
    const canvas = document.createElement("canvas");
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext("2d");
    if (!ctx) return null;
    ctx.putImageData(img, 0, 0);
    const pic: Picture = { url: "", dir };
    const keep: Tag[] = [];
    if (frame) {
      // a close-up shows its fittings, or it is no use
      const seen = objectCounts(id);
      const whole = [...keyIdx].reduce((n, i) => n + (seen.get(i) ?? 0), 0);
      if (whole < (big.width * big.height) / 400) return null;
    }
    if (shot.mark?.length) {
      const side = INSET.size * H;
      const margin = INSET.margin * H;
      const corner = freeCorner(id, big.width, big.height, side * SS, margin * SS);
      const cx = corner.endsWith("l") ? margin + side / 2 : W - margin - side / 2;
      const cy = corner.startsWith("t") ? margin + side / 2 : H - margin - side / 2;
      const seen = objectCounts(id);
      let best: { joint: string; x: number; y: number; d: number } | null = null;
      for (const joint of shot.mark) {
        const mine = objs.filter((o) => o.joint === joint);
        // only a joint whose fittings show, and not under the inset
        const px = mine.reduce((n, o) => n + (seen.get(o.index) ?? 0), 0);
        if (!mine.length || px < 12 * SS * SS) continue;
        const c = sceneBox(mine).getCenter(new THREE.Vector3()).project(cam);
        const x = ((c.x + 1) / 2) * W;
        const y = ((1 - c.y) / 2) * H;
        const d = Math.hypot(x - cx, y - cy);
        if (d < side / 2 + margin * 2) continue;
        if (!best || d < best.d) best = { joint, x, y, d };
      }
      if (best) {
        pic.at = [best.x / W, best.y / H];
        pic.corner = corner;
        pic.joint = best.joint;
        keep.push({
          x: corner.endsWith("l") ? margin : W - margin - side,
          y: corner.startsWith("t") ? margin : H - margin - side,
          w: side,
          h: side,
        });
      }
    }
    overlay(ctx, shot, objs, id, big.width, big.height, cam, live, W, H, keep);
    pic.url = canvas.toDataURL("image/png");
    return pic;
  } finally {
    low.dispose();
    big.dispose();
    kit.normal.dispose();
    kit.depth.dispose();
    kit.normalNear.dispose();
    kit.depthNear.dispose();
    for (const m of kit.idMats.values()) m.dispose();
  }
}

/** Arrows for parts that go in, labels with the parts' marks, and the drill holes. */
function overlay(
  ctx: CanvasRenderingContext2D, shot: Shot, objs: Obj[], id: Uint8Array, w: number, h: number,
  cam: THREE.OrthographicCamera, live: LiveState, W: number, H: number, keep: Tag[] = [],
) {
  const ss = w / W;
  const project = (v: THREE.Vector3) => {
    const p = v.clone().project(cam);
    return { x: ((p.x + 1) / 2) * W, y: ((1 - p.y) / 2) * H };
  };
  const byPart = new Map<string, Obj[]>();
  for (const o of objs) if (o.part) byPart.set(o.part, [...(byPart.get(o.part) ?? []), o]);
  const parts = new Map(shot.result.parts.map((p) => [p.id, p]));
  const lw = Math.max(2.4, W / 400);
  const placed: Tag[] = [...keep];

  // arrows: from where an inserted part hangs to where it goes
  const lift = new THREE.Vector3(0, live.lift, 0);
  const inserted = shot.insert.filter((pid) => byPart.has(pid));
  const every = Math.max(1, Math.ceil(inserted.length / 8));
  inserted.forEach((pid, k) => {
    if (k % every) return;
    const p = parts.get(pid);
    if (!p) return;
    const home = toThree(p.center).add(lift);
    const now = (live.position.get(pid)?.clone() ?? home.clone()).add(lift);
    const a = project(now);
    const b = project(home);
    const len = Math.hypot(b.x - a.x, b.y - a.y);
    if (len < 12) return;
    const ux = (b.x - a.x) / len;
    const uy = (b.y - a.y) / len;
    // start where the arrow leaves the part, end short of its place
    const keys = new Set((byPart.get(pid) ?? []).map((o) => o.index));
    let t = 0;
    while (t < len) {
      const x = Math.round((a.x + ux * t) * ss);
      const y = Math.round((a.y + uy * t) * ss);
      if (x < 0 || y < 0 || x >= w || y >= h) break;
      const i = ((h - 1 - y) * w + x) * 4;
      if (!keys.has(id[i] | (id[i + 1] << 8))) break;
      t += 2;
    }
    const start = Math.min(t + lw * 2.5, len * 0.5);
    const end = Math.max(len, start + W * 0.045);
    arrow(ctx, a.x + ux * start, a.y + uy * start, a.x + ux * end, a.y + uy * end, lw * 1.3);
  });

  // drill holes: a ring at each hole that shows, and one tag per row with the bit size
  const moveOf = (pid: string) => {
    const p = parts.get(pid);
    const now = live.position.get(pid);
    return p && now ? now.clone().sub(toThree(p.center)) : new THREE.Vector3();
  };
  const font = Math.round(Math.max(W, H) * 0.017);
  ctx.font = `600 ${font}px Inter, "Helvetica Neue", Arial, sans-serif`;
  ctx.textBaseline = "middle";
  const tagFor = (text: string, ax: number, ay: number, style: "part" | "hole") => {
    const tw = ctx.measureText(text).width + font * 0.9;
    const th = font * 1.55;
    const cx = W / 2;
    const cy = H / 2;
    const base = Math.atan2(ay - cy, ax - cx);
    let best: { r: Tag; s: number } | null = null;
    for (const dist of [font * 2.6, font * 4, font * 5.6]) {
      for (const turn of [0, 0.35, -0.35, 0.75, -0.75, 1.2, -1.2, Math.PI]) {
        const ang = base + turn;
        const tx = ax + Math.cos(ang) * dist;
        const ty = ay + Math.sin(ang) * dist;
        const r = { x: Math.round(tx - tw / 2), y: Math.round(ty - th / 2), w: Math.round(tw), h: Math.round(th) };
        if (r.x < 4 || r.y < 4 || r.x + r.w > W - 4 || r.y + r.h > H - 4) continue;
        const clash = placed.some((q) => overlaps(r, q, font * 0.4));
        const s = paperShare(id, w, h, ss, r) * 2 - (clash ? 3 : 0) - Math.abs(turn) * 0.08 - dist / (font * 40);
        if (!best || s > best.s) best = { r, s };
      }
    }
    if (!best) return;
    const r = best.r;
    placed.push(r);
    // leader from the tag's nearest edge to the anchor dot
    const ex = Math.max(r.x, Math.min(ax, r.x + r.w));
    const ey = Math.max(r.y, Math.min(ay, r.y + r.h));
    ctx.strokeStyle = style === "hole" ? ACCENT_INK : "#222220";
    ctx.lineWidth = Math.max(1.4, lw * 0.6);
    ctx.beginPath();
    ctx.moveTo(ax, ay);
    ctx.lineTo(ex, ey);
    ctx.stroke();
    ctx.fillStyle = style === "hole" ? ACCENT_INK : "#222220";
    ctx.beginPath();
    ctx.arc(ax, ay, Math.max(2.5, lw * 1.1), 0, Math.PI * 2);
    ctx.fill();
    roundRect(ctx, r.x, r.y, r.w, r.h, r.h / 2);
    ctx.fillStyle = style === "hole" ? "#fff6e6" : "#ffffff";
    ctx.fill();
    ctx.lineWidth = Math.max(1.6, lw * 0.75);
    ctx.stroke();
    ctx.fillStyle = "#1f1f1c";
    ctx.textAlign = "center";
    ctx.fillText(text, r.x + r.w / 2, r.y + r.h / 2 + 1);
  };

  const look = cam.getWorldDirection(new THREE.Vector3());
  for (const row of shot.holes) {
    const shown: { x: number; y: number }[] = [];
    for (const s of row.spots) {
      // a hole drilled into a face turned away (the underside of a top seen from above) is not drawn
      if (s.dir && new THREE.Vector3(s.dir[0], s.dir[2], -s.dir[1]).normalize().dot(look) < 0.08) continue;
      const at = toThree(s.at).add(s.part ? moveOf(s.part) : new THREE.Vector3()).add(lift);
      const q = project(at);
      if (q.x < 0 || q.y < 0 || q.x >= W || q.y >= H) continue;
      // only holes on a face that shows: the pixel there must be its part (or the wall, drawn as paper)
      if (s.part) {
        const keys = new Set((byPart.get(s.part) ?? []).map((o) => o.index));
        let ok = false;
        for (let dy = -2; dy <= 2 && !ok; dy++) {
          for (let dx = -2; dx <= 2 && !ok; dx++) {
            const x = Math.round(q.x * ss) + dx;
            const y = Math.round(q.y * ss) + dy;
            if (x < 0 || y < 0 || x >= w || y >= h) continue;
            const i = ((h - 1 - y) * w + x) * 4;
            ok = keys.has(id[i] | (id[i + 1] << 8));
          }
        }
        if (!ok) continue;
      }
      shown.push(q);
      const r = Math.max(5, lw * 2.4);
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = lw * 1.8;
      ctx.beginPath();
      ctx.arc(q.x, q.y, r, 0, Math.PI * 2);
      ctx.stroke();
      ctx.strokeStyle = ACCENT_INK;
      ctx.lineWidth = lw * 0.9;
      ctx.beginPath();
      ctx.arc(q.x, q.y, r, 0, Math.PI * 2);
      ctx.moveTo(q.x - r * 1.5, q.y);
      ctx.lineTo(q.x + r * 1.5, q.y);
      ctx.moveTo(q.x, q.y - r * 1.5);
      ctx.lineTo(q.x, q.y + r * 1.5);
      ctx.stroke();
    }
    if (shown.length) {
      const d = row.kind === "kerf" ? `${row.d_mm} mm` : `Ø ${row.d_mm}`;
      const deep = row.depth_mm ? ` · ${Math.round(row.depth_mm)} mm` : "";
      tagFor(`${d}${deep}`, shown[0].x, shown[0].y, "hole");
    }
  }

  // part marks
  for (const l of shot.labels) {
    for (const pid of l.parts) {
      const os = byPart.get(pid);
      if (!os) continue;
      const keys = new Set(os.map((o) => o.index));
      const spots = objectSpots(id, w, h);
      let n = 0;
      let sx = 0;
      let sy = 0;
      for (const k of keys) {
        const s = spots.get(k);
        if (!s) continue;
        n += s.count;
        sx += s.x * s.count;
        sy += s.y * s.count;
      }
      if (n < 40 * ss * ss) continue; // hardly shows: try the next part of the label
      const at = anchorOn(id, w, h, keys, { x: sx / n, y: sy / n });
      if (!at) continue;
      tagFor(l.text, at.x / ss, at.y / ss, "part");
      break;
    }
  }
  void INK;
}

// ---- the hidden scene ---------------------------------------------------------------------------------------

const NO_SELECT = () => {};

/** Moves the inserted parts a little away from their place, after the explode has set every part. */
function Insert({ shot, result, live }: { shot: Shot; result: ModelResult; live: MutableRefObject<LiveState> }) {
  const parts = useMemo(() => new Map(result.parts.map((p) => [p.id, p])), [result.parts]);
  useFrame(() => {
    for (const id of shot.insert) {
      const p = parts.get(id);
      if (!p) continue;
      live.current.factor.set(id, INSERT);
      let v = live.current.position.get(id);
      if (!v) live.current.position.set(id, (v = new THREE.Vector3()));
      v.copy(toThree(p.center)).addScaledVector(toThree(p.explode), INSERT);
    }
  }, -0.5);
  return null;
}

function ShotScene({ shot, connections, live }: {
  shot: Shot; connections: CatalogInfo["connections"]; live: MutableRefObject<LiveState>;
}) {
  // square arrises: the lines fall on the edges instead of spreading over a rounded band
  const result = useMemo(() => ({ ...shot.result, edge_radius_mm: 0 }), [shot.result]);
  const view = useMemo<ViewState>(
    () => ({
      explode: shot.explode,
      instant: true,
      show: shot.show ? new Set(shot.show) : null,
      focus: new Set(),
      fail: new Set(),
      joints: shot.joints ? new Set(shot.joints) : null,
      labels: false,
      open: 0,
    }),
    [shot],
  );
  return (
    <>
      <Model
        result={result}
        view={view}
        hovered={null}
        selected={null}
        onHover={NO_SELECT}
        onSelect={NO_SELECT}
        live={live}
        connections={connections}
        guides={false}
      />
      {shot.insert.length > 0 && <Insert shot={shot} result={result} live={live} />}
    </>
  );
}

/** Mounted inside the stage's canvas: draws one manual picture at a time, never on screen. */
export function ManualStudio({ connections }: { connections: CatalogInfo["connections"] }) {
  const gl = useThree((s) => s.gl);
  const invalidate = useThree((s) => s.invalidate);
  const [job, setJob] = useState<Job | null>(null);
  const scene = useMemo(() => new THREE.Scene(), []);
  const camera = useMemo(() => new THREE.OrthographicCamera(-1, 1, 1, -1, 0.1, 10), []);
  const live = useRef<LiveState>({ factor: new Map(), position: new Map(), lift: 0 });
  useEffect(() => manualQueue.attach(setJob), []);
  const frames = useRef(0);
  useEffect(() => {
    frames.current = 0;
    live.current = { factor: new Map(), position: new Map(), lift: 0 };
    if (job) invalidate();
  }, [job, invalidate]);
  useFrame(() => {
    if (!job) return;
    frames.current += 1;
    if (frames.current < 5) {
      invalidate(); // the stage may draw on demand only (safe mode)
      return;
    }
    frames.current = -1e9; // once per job
    let pic: Picture | null = null;
    try {
      scene.updateMatrixWorld(true);
      pic = capture(gl, scene, camera, job, live.current);
    } catch (e) {
      console.warn("Could not draw a manual picture:", e);
    }
    manualQueue.finished(job, pic);
  });
  if (!job) return null;
  return createPortal(<ShotScene key={job.key} shot={job} connections={connections} live={live} />, scene, {
    events: { enabled: false, priority: 0 },
  });
}
