// Pictures for the chat's choice cards, drawn by the 3D view itself: the person's own piece with each choice,
// in the same wood, light and tone as the stage. A hidden scene shares the stage's WebGL context (the wood maps
// are textures of that context), renders into an off-screen target and is read back as a small JPEG.
import { createPortal, useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import * as THREE from "three";
import { OutputPass } from "three/examples/jsm/postprocessing/OutputPass.js";
import { fetchModel } from "../api";
import type { Choice, ChoiceSet } from "../choices";
import type { CatalogInfo, ModelResult } from "../types";
import { fitDistance, PRESET_DIRS } from "./camera";
import { applyPose, extents, type LiveState, Model, moverPose, toThree, type ViewState } from "./Model";

/** Picture size in device pixels: 4:3, drawn at about half this on the card. */
export const THUMB_W = 288;
export const THUMB_H = 216;
const FOV = 30;
const ASPECT = THUMB_W / THUMB_H;
/** The backdrop before tone mapping (linear, past 1: AgX compresses it) comes out as #efede8, the warm light
 * grey of the stage. Worked out from three.js's AgX curve at the stage's exposure of 1.12. */
const BACKDROP = new THREE.Color(3.61, 3.31, 2.46);
/** Wait for a stage that never comes (no 3D in this browser) this long before falling back to drawings. */
const NO_STAGE_MS = 6000;

const DIRS: Record<Choice["view"], THREE.Vector3> = {
  persp: PRESET_DIRS.persp,
  front: new THREE.Vector3(0.42, 0.34, 1).normalize(),
  high: new THREE.Vector3(0.85, 1.45, 1.2).normalize(),
};

interface Job {
  key: string;
  result: ModelResult;
  position: THREE.Vector3;
  target: THREE.Vector3;
  opened: boolean;
  floor: number; // radius of the soft shadow under the piece, metres
  done: (url: string | null) => void;
}

// ---- the queue between the cards and the stage ---------------------------------------------------------

class Studio {
  private queue: Job[] = [];
  private show: ((job: Job | null) => void) | null = null;
  private busy = false;
  private waiting: number | undefined;

  /** The stage's renderer is ready: it takes jobs one at a time. Returns the detach function. */
  attach(show: (job: Job | null) => void): () => void {
    this.show = show;
    window.clearTimeout(this.waiting);
    this.next();
    return () => {
      if (this.show === show) this.show = null;
      this.busy = false;
    };
  }

  render(job: Omit<Job, "done">): Promise<string | null> {
    return new Promise((resolve) => {
      this.queue.push({ ...job, done: resolve });
      if (!this.show) {
        window.clearTimeout(this.waiting);
        this.waiting = window.setTimeout(() => this.flush(), NO_STAGE_MS);
      }
      this.next();
    });
  }

  finished(job: Job, url: string | null) {
    job.done(url);
    this.busy = false;
    this.next();
  }

  private next() {
    if (this.busy || !this.show) return;
    const job = this.queue.shift() ?? null;
    this.busy = !!job;
    this.show(job);
  }

  /** No 3D stage: every waiting card falls back to its drawing. */
  private flush() {
    if (this.show) return;
    for (const j of this.queue.splice(0)) j.done(null);
  }
}

const studio = new Studio();

// ---- framing --------------------------------------------------------------------------------------------

/** Each part's box where it stands, drawers and doors open when the picture shows them open. */
function partBoxes(r: ModelResult, opened: boolean): Map<string, THREE.Box3> {
  const poses = new Map<string, ReturnType<typeof moverPose>>();
  if (opened) for (const m of r.movers ?? []) for (const id of m.parts) poses.set(id, moverPose(m, 1));
  const out = new Map<string, THREE.Box3>();
  for (const p of r.parts) {
    const c = toThree(p.center);
    const pose = poses.get(p.id);
    if (pose) applyPose(c, pose);
    const e = extents(p);
    if (p.yaw_deg) {
      const m = Math.max(e.x, e.z);
      e.set(m, e.y, m); // a turned part: its box after any turn
    }
    out.set(p.id, new THREE.Box3().setFromCenterAndSize(c, e));
  }
  return out;
}

interface Framed {
  box: THREE.Box3;
  dir: THREE.Vector3;
  whole: boolean;
  floor: number;
}

function frame(c: Choice, r: ModelResult): Framed {
  const boxes = partBoxes(r, c.opened);
  const all = new THREE.Box3();
  for (const b of boxes.values()) all.union(b);
  all.min.y = Math.min(all.min.y, 0);
  const dir = DIRS[c.view] ?? DIRS.persp;
  const size = all.getSize(new THREE.Vector3());
  const floor = Math.max(size.x, size.z) * 0.62 + 0.05;
  let focus = c.focus.filter((id) => boxes.has(id));
  if (c.view === "front" && focus.length > 1) {
    // a handle: close up on one front, the nearest at the left
    const at = (id: string) => boxes.get(id)!.getCenter(new THREE.Vector3());
    focus = [[...focus].sort((a, b) => at(b).z - at(a).z || at(a).x - at(b).x)[0]];
  }
  if (!focus.length) return { box: all, dir, whole: true, floor };
  const box = new THREE.Box3();
  for (const id of focus) box.union(boxes.get(id)!);
  const s = box.getSize(new THREE.Vector3());
  // some of the piece around the parts, so the picture says where they are
  const pad = Math.max(0.04, 0.2 * Math.max(s.x, s.y, s.z));
  box.expandByScalar(pad);
  return { box: box.intersect(all.clone().expandByScalar(pad)), dir, whole: false, floor };
}

/** The camera for every card of a set. Whole pieces share one distance, so a bigger choice looks bigger. */
function cameras(choices: Choice[], models: (ModelResult | null)[]) {
  const framed = choices.map((c, i) => (models[i] ? frame(c, models[i]!) : null));
  const dist = framed.map((f) =>
    f ? fitDistance(f.box, f.box.getCenter(new THREE.Vector3()), f.dir, FOV, ASPECT, f.whole ? 0.84 : 0.92) : 0,
  );
  const shared = Math.max(0, ...framed.map((f, i) => (f?.whole ? dist[i] : 0)));
  return framed.map((f, i) => {
    if (!f) return null;
    const target = f.box.getCenter(new THREE.Vector3());
    const d = f.whole ? shared : dist[i];
    return { position: target.clone().addScaledVector(f.dir, d), target, floor: f.floor };
  });
}

// ---- pictures per card ------------------------------------------------------------------------------------

const pictures = new Map<string, string | null>(); // set:choice -> JPEG data URL, or null: draw it instead
const started = new Set<string>();
const listeners = new Set<() => void>();
let version = 0;
const MAX_KEPT = 160;

function publish(key: string, url: string | null) {
  pictures.set(key, url);
  if (pictures.size > MAX_KEPT) pictures.delete(pictures.keys().next().value!);
  version += 1;
  listeners.forEach((l) => l());
}

async function drawSet(set: Pick<ChoiceSet, "id" | "choices">) {
  const models = await Promise.all(
    set.choices.map((c) =>
      fetchModel(c.spec).then(
        (r) => (r.parts && r.joints && r.dimensions ? (r as ModelResult) : null),
        () => null,
      ),
    ),
  );
  const cams = cameras(set.choices, models);
  await Promise.all(
    set.choices.map(async (c, i) => {
      const key = `${set.id}:${c.id}`;
      const cam = cams[i];
      const r = models[i];
      if (!cam || !r) return publish(key, null);
      publish(key, await studio.render({ key, result: r, ...cam, opened: c.opened }));
    }),
  );
}

/**
 * The pictures of a set's cards: a data URL each, null where it has to be drawn instead, undefined while it is
 * being made. Pass null until the cards scroll into view.
 */
export function useChoicePictures(set: Pick<ChoiceSet, "id" | "choices"> | null): Record<string, string | null | undefined> {
  useSyncExternalStore(
    (l) => {
      listeners.add(l);
      return () => listeners.delete(l);
    },
    () => version,
  );
  useEffect(() => {
    if (!set || started.has(set.id)) return;
    started.add(set.id);
    void drawSet(set);
  }, [set]);
  const out: Record<string, string | null | undefined> = {};
  for (const c of set?.choices ?? []) out[c.id] = set ? pictures.get(`${set.id}:${c.id}`) : undefined;
  return out;
}

// ---- the hidden scene inside the stage's canvas ------------------------------------------------------------

let floorTex: THREE.CanvasTexture | null = null;
function floorAlpha(): THREE.CanvasTexture {
  if (floorTex) return floorTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d")!;
  const g = ctx.createRadialGradient(64, 64, 0, 64, 64, 64);
  g.addColorStop(0, "#fff");
  g.addColorStop(0.55, "#888");
  g.addColorStop(1, "#000");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 128, 128);
  floorTex = new THREE.CanvasTexture(c);
  return floorTex;
}

const NO_SELECT = () => {};

function StudioScene({ job, connections, lit }: { job: Job; connections: CatalogInfo["connections"]; lit: boolean }) {
  const live = useRef<LiveState>({ factor: new Map(), position: new Map(), lift: 0 });
  const view = useMemo<ViewState>(
    () => ({
      explode: 0, instant: true, show: null, focus: new Set(), fail: new Set(), joints: null, labels: false,
      open: job.opened ? 1 : 0,
    }),
    [job.opened],
  );
  return (
    <>
      <hemisphereLight args={["#fffaf0", "#d6cfc2", lit ? 0.6 : 1.6]} />
      <directionalLight position={[2.2, 3.6, 2.6]} intensity={1.9} color="#fff6ea" />
      <mesh rotation-x={-Math.PI / 2} position={[0, 0.0005, 0]}>
        <circleGeometry args={[job.floor, 48]} />
        <meshBasicMaterial color="#5a4a3a" alphaMap={floorAlpha()} transparent opacity={0.3} depthWrite={false} />
      </mesh>
      <Model
        result={job.result}
        view={view}
        hovered={null}
        selected={null}
        onHover={NO_SELECT}
        onSelect={NO_SELECT}
        live={live}
        connections={connections}
        guides={false}
      />
    </>
  );
}

interface Kit {
  drawn: THREE.WebGLRenderTarget;
  toned: THREE.WebGLRenderTarget;
  pass: OutputPass;
  pixels: Uint8Array;
}

/** Draw `scene` into the off-screen target, tone-map it like the stage and read it back as a JPEG. */
function capture(gl: THREE.WebGLRenderer, scene: THREE.Scene, camera: THREE.Camera, kit: Kit): string | null {
  const target = gl.getRenderTarget();
  const clear = gl.getClearColor(new THREE.Color());
  const alpha = gl.getClearAlpha();
  try {
    gl.setClearColor(BACKDROP, 1);
    gl.setRenderTarget(kit.drawn);
    gl.clear();
    gl.render(scene, camera);
    kit.pass.render(gl, kit.toned, kit.drawn, 0, false);
    gl.readRenderTargetPixels(kit.toned, 0, 0, THUMB_W, THUMB_H, kit.pixels);
  } finally {
    gl.setRenderTarget(target);
    gl.setClearColor(clear, alpha);
  }
  // a target the GPU could not draw into reads back empty: draw the card instead
  let lit = 0;
  for (let i = 3; i < kit.pixels.length; i += 4 * 97) lit += kit.pixels[i];
  if (!lit) return null;
  const canvas = document.createElement("canvas");
  canvas.width = THUMB_W;
  canvas.height = THUMB_H;
  const ctx = canvas.getContext("2d");
  if (!ctx) return null;
  const img = ctx.createImageData(THUMB_W, THUMB_H);
  const row = THUMB_W * 4;
  for (let y = 0; y < THUMB_H; y++) img.data.set(kit.pixels.subarray((THUMB_H - 1 - y) * row, (THUMB_H - y) * row), y * row);
  ctx.putImageData(img, 0, 0);
  return canvas.toDataURL("image/jpeg", 0.86);
}

/**
 * Mounted inside the stage's canvas: takes one card at a time, builds its piece in a scene of its own (no
 * pointer events, never drawn on screen), waits a few frames for the parts to settle and the drawers to open,
 * then captures it.
 */
export function ThumbStudio({ connections }: { connections: CatalogInfo["connections"] }) {
  const gl = useThree((s) => s.gl);
  const stage = useThree((s) => s.scene);
  const invalidate = useThree((s) => s.invalidate);
  const [job, setJob] = useState<Job | null>(null);
  const scene = useMemo(() => new THREE.Scene(), []);
  const camera = useMemo(() => new THREE.PerspectiveCamera(FOV, ASPECT, 0.02, 40), []);
  const kit = useMemo<Kit>(
    () => ({
      drawn: new THREE.WebGLRenderTarget(THUMB_W, THUMB_H, { samples: 4, type: THREE.HalfFloatType }),
      toned: new THREE.WebGLRenderTarget(THUMB_W, THUMB_H, { depthBuffer: false }),
      pass: new OutputPass(),
      pixels: new Uint8Array(THUMB_W * THUMB_H * 4),
    }),
    [],
  );
  useEffect(
    () => () => {
      kit.drawn.dispose();
      kit.toned.dispose();
      kit.pass.dispose();
    },
    [kit],
  );
  useEffect(() => studio.attach(setJob), []);
  const frames = useRef(0);
  useEffect(() => {
    frames.current = 0;
    if (job) invalidate();
  }, [job, invalidate]);
  useFrame(() => {
    if (!job) return;
    frames.current += 1;
    if (frames.current < 4) {
      invalidate(); // the stage may draw on demand only (safe mode)
      return;
    }
    camera.position.copy(job.position);
    camera.lookAt(job.target);
    camera.updateMatrixWorld();
    scene.environment = stage.environment;
    let url: string | null = null;
    try {
      url = capture(gl, scene, camera, kit);
    } catch (e) {
      console.warn("Could not draw a choice card:", e);
    }
    frames.current = -1e9; // once per job
    studio.finished(job, url);
  });
  if (!job) return null;
  const lit = !!stage.environment; // the stage's image light, shared below; without it (safe mode) more sky light
  return createPortal(<StudioScene key={job.key} job={job} connections={connections} lit={lit} />, scene, {
    events: { enabled: false, priority: 0 },
  });
}
