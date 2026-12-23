import { ContactShadows, Edges, Environment, Lightformer, OrbitControls } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import {
  Component,
  forwardRef,
  lazy,
  Suspense,
  useCallback,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  useSyncExternalStore,
  type MutableRefObject,
  type ReactNode,
} from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { FilmPlayer } from "../film/player";
import { gripPoint, type Grip } from "../grips";
import type { Pull } from "../pull";
import type { CatalogInfo, ModelResult, Vec3 } from "../types";
import { PullBubble } from "../ui/PullBubble";
import { easeInOutCubic, fitDistance, PRESET_DIRS, type CameraPreset } from "./camera";
import { dimMid, Dimensions, dimSpecs } from "./Dimensions";
import { GripButtons, GripScene, type PullHandlers, type Ruler } from "./Grips";
import { DrillHoles, holeSize, type HoleMark } from "./Holes";
import { extents, M, Model, toThree, type LiveState, type PartMenuAt, type ViewState } from "./Model";
import { planBox, type PersonKind, type ScalePlan } from "./people/scale";
import { Room } from "./Room";
import { eyeView, roomFrame, sunPosition, wallMode, type RoomLook } from "./room";
import { ManualStudio } from "./ManualStudio";
import { ThumbStudio } from "./Thumbs";
import { noteContextLost, safeMode } from "./wood";

/** The people and things are fetched when someone asks to see them. */
const ScaleScene = lazy(() => import("./ScaleScene").then((m) => ({ default: m.ScaleScene })));

/** The build film, fetched when someone starts it. */
const BuildFilm = lazy(() => import("./BuildFilm").then((m) => ({ default: m.BuildFilm })));

/** `?debug` in the address exposes the scene to test scripts (camera moves, texture dumps). */
const DEBUG = typeof location !== "undefined" && new URLSearchParams(location.search).has("debug");

export interface ViewerHandle {
  /** JPEG data URL of the current view, scaled to fit width x height. */
  snapshot: (width: number, height: number, quality?: number) => string;
}

export interface CameraCommand {
  preset: CameraPreset;
  n: number; // bump to apply the preset again
}

interface Props {
  result: ModelResult;
  product: string;
  connections: CatalogInfo["connections"];
  view: ViewState;
  dims: boolean;
  pair: boolean;
  hovered: string | null;
  selected: string | null;
  onHover: (id: string | null) => void;
  onSelect: (id: string | null) => void;
  stale: boolean;
  camera: CameraCommand;
  /** Changes when the camera should re-frame the model, keeping its direction (explode, guide step). */
  frameKey: string;
  /** Pixels at the top of the stage covered by a message; the model is framed below it. */
  insetTop?: number;
  /** Pixels at the bottom of the stage covered by a sheet (the part pane on phones). */
  insetBottom?: number;
  /** Notes the design team pinned to parts, drawn in each agent's colour. */
  pins?: Pin[];
  /** People and everyday things shown with the assembled piece for scale. */
  scale?: ScalePlan | null;
  /** Name the people (Sizes and Plan), or the things as well with their sizes (Plan). */
  scaleLabels?: "people" | "all" | null;
  /** A person who has a seat was tapped: they sit down or stand up. */
  onPerson?: (kind: PersonKind) => void;
  /** The room the assembled piece is shown in; null shows it on the plain stage. */
  room?: RoomLook | null;
  /** The overall sizes that can be typed in: their labels are buttons ("len", "wid", "hgt"). */
  editableDims?: string;
  /** A size label was tapped; `at` is the label's place on the page. */
  onDimEdit?: (key: string, at: DOMRect) => void;
  /** Show a part's name and size when the mouse rests on it (the Plan mode). A tap still selects it. */
  tips?: boolean;
  /** Drill holes drawn on the parts (the Holes mode, or the holes a build step makes). */
  holes?: HoleMark[];
  /** Drill rows picked in the build guide (`step:row`): their holes stand out. */
  holeFocus?: Set<string> | null;
  /** Open or close one drawer, door or flap (from a part's right-click or long-press menu). */
  onToggleOpen?: (mover: string, open: boolean) => void;
  /** The piece being built, played in place of the piece; nothing else is drawn beside it meanwhile. */
  film?: FilmPlayer | null;
  /** The handles to pull: the piece's sizes, or what the tapped part can do. */
  grips?: Grip[];
  /** Show the handles only while the mouse is over the 3D view (the View mode: the piece alone). */
  gripsSoft?: boolean;
  /** The handle being pulled, and how the piece comes out there. */
  pull?: Pull | null;
  onPull?: PullHandlers;
}

const NO_GRIPS: Grip[] = [];
const NO_SUB = () => () => undefined;
const NO_PINS: Pin[] = [];
const NO_HOLES: HoleMark[] = [];

export interface Pin {
  key: string;
  part: string;
  text: string;
  agent: { name: string; color: string };
  /** Show the note's text, not just the agent's dot (the newest notes; hover shows any). */
  open: boolean;
}

// ---- matching furniture, drawn as translucent ghosts ----------------------------------------------

const ghostMat = new THREE.MeshStandardMaterial({
  color: "#7fa08f", transparent: true, opacity: 0.2, depthWrite: false, roughness: 1,
});

interface Ghost {
  kind: "stool" | "table";
  origin: [number, number, number];
  height: number;
  size: [number, number]; // x, z in metres
  label: string;
}

function ghostFor(r: ModelResult, family: string): Ghost | null {
  const L = r.dimensions.length_mm * M;
  const W = r.dimensions.width_mm * M;
  if (family === "seat") {
    const table = r.measurements.find((m) => m.id === "table_height");
    if (!table) return null;
    const tl = Math.max(0.8, L);
    const tw = 0.6;
    return {
      kind: "table", origin: [0, 0, -(W / 2 + 0.06 + tw / 2)], height: table.value_mm * M, size: [tl, tw],
      label: `Table ${Math.round(table.value_mm)} mm`,
    };
  }
  if (family !== "table" || !r.seat_height_mm) return null;
  const s = 0.28;
  return {
    kind: "stool", origin: [-L / 2 - 0.32, 0, W * 0.12], height: r.seat_height_mm * M, size: [s, s],
    label: `Seat ${r.seat_height_mm} mm`,
  };
}

function GhostFurniture({ g }: { g: Ghost }) {
  const t = g.kind === "table" ? 0.024 : 0.022;
  const leg = g.kind === "table" ? 0.04 : 0.028;
  const [sx, sz] = g.size;
  const inset = g.kind === "table" ? 0.05 : 0.03;
  const legs: [number, number][] = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
  return (
    <group position={g.origin}>
      <mesh material={ghostMat} position={[0, g.height - t / 2, 0]}>
        <boxGeometry args={[sx, t, sz]} />
        <Edges color="#5e8572" />
      </mesh>
      {legs.map(([ax, az], i) => (
        <mesh key={i} material={ghostMat} position={[ax * (sx / 2 - inset), (g.height - t) / 2, az * (sz / 2 - inset)]}>
          <boxGeometry args={[leg, g.height - t, leg]} />
          <Edges color="#5e8572" />
        </mesh>
      ))}
    </group>
  );
}

const mattressMat = new THREE.MeshStandardMaterial({
  color: "#f1eee7", roughness: 0.95, metalness: 0, transparent: true, opacity: 0.82,
});

/** A bed's mattress, lying on the slats: not a part to build, so it is drawn soft and pale. */
function Mattress({ m }: { m: { center: number[]; size: number[] } }) {
  const [sx, sy, sz] = m.size.map((v) => v * M);
  const geo = useMemo(() => new RoundedBoxGeometry(sx, sz, sy, 4, Math.min(0.04, sz / 3)), [sx, sy, sz]);
  return <mesh geometry={geo} material={mattressMat} position={toThree(m.center as Vec3)} receiveShadow />;
}

// ---- labels projected onto an HTML layer -----------------------------------------------------------

export interface SceneLabel {
  key: string;
  pos?: THREE.Vector3;
  part?: string; // follow a part as it moves
  /** From the part's centre (metres), for a label on a spot of the part (a drill hole). */
  offset?: THREE.Vector3;
  cls: string;
  content: React.ReactNode;
  /** Placed by TipPlacer beside its part, not on it. */
  beside?: boolean;
}

/** How far a size label keeps from the middle of a handle, sideways (from its edge) and up or down (pixels). */
const HANDLE_CLEAR = 18;
const LABEL_CLEAR = 29;
/** Stops of a handle closer together than this on the screen are not all named (pixels). */
const STOP_CLEAR = 18;

/**
 * Projects labels onto the overlay every frame. Plain DOM nodes positioned from here, rather than
 * one React root per label, so labels survive the canvas suspending and remounting its children.
 */
function LabelProjector({
  labels, nodes, live, handles,
}: {
  labels: SceneLabel[];
  nodes: MutableRefObject<Map<string, HTMLDivElement>>;
  live: MutableRefObject<LiveState>;
  /** Where the handles are on the screen: a size label moves up or down to keep clear of them. */
  handles: MutableRefObject<Map<string, { x: number; y: number }>>;
}) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    camera.updateMatrixWorld(); // the camera may have moved earlier in this frame
    const stops: { x: number; y: number; w: number }[] = [];
    for (const l of labels) {
      if (l.beside) continue;
      const el = nodes.current.get(l.key);
      if (!el) continue;
      const p = l.part ? live.current.position.get(l.part) : l.pos;
      if (!p) continue;
      if (Number.isNaN(p.x)) {
        el.style.visibility = "hidden";
        continue;
      }
      v.copy(p);
      if (l.part) v.y += live.current.lift;
      if (l.offset) v.add(l.offset);
      v.project(camera);
      const behind = v.z > 1 || v.z < -1;
      const x = ((v.x + 1) / 2) * size.width;
      let y = ((1 - v.y) / 2) * size.height;
      if (handles.current.size && l.cls.startsWith("dim")) {
        const half = el.offsetWidth / 2 + HANDLE_CLEAR;
        for (const h of handles.current.values()) {
          if (Math.abs(x - h.x) < half && Math.abs(y - h.y) < LABEL_CLEAR) y = h.y + (y < h.y ? -LABEL_CLEAR : LABEL_CLEAR);
        }
      }
      el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`;
      let covered = false;
      if (l.cls.startsWith("grip-snap")) {
        const w = el.offsetWidth;
        covered = stops.some((s) => Math.abs(s.x - x) < (s.w + w) / 2 && Math.abs(s.y - y) < STOP_CLEAR);
        if (!covered) stops.push({ x, y, w });
      }
      el.style.visibility = behind || covered ? "hidden" : "visible";
    }
  });
  return null;
}

// ---- a part's details, beside the part --------------------------------------------------------------

/** How long the mouse rests on a part before its details come up (ms). */
const TIP_DELAY = 450;
/** After a tip goes away, the next part's comes up at once for this long (ms): moving along the piece. */
const TIP_WARM = 600;
/** Strips at the top and foot of the stage where its tools and summary float (two rows of tools on a narrow stage). */
const TIP_SAFE_TOP = 64;
const TIP_SAFE_TOP_NARROW = 106;
const NARROW_STAGE = 780; // styles.css moves the camera row under the other tools here
const TIP_SAFE_BOTTOM = 66;
const TIP_GAP = 12;
const TIP_MARGIN = 8;

export interface PointerInfo {
  x: number; // page coordinates
  y: number;
  touch: boolean;
}

type Side = "above" | "below" | "right" | "left" | "near";

/**
 * Puts a part's tip next to the part on the screen, never over it: above it if there is room, else
 * below, to the right or to the left, near where the mouse came in. It keeps its side while that
 * side still fits, so it does not jump about when the view turns.
 */
function TipPlacer({
  part, labelKey, nodes, anchor,
}: {
  part: string;
  labelKey: string;
  nodes: MutableRefObject<Map<string, HTMLDivElement>>;
  /** Where the mouse was when the tip came up, in page coordinates. */
  anchor: MutableRefObject<PointerInfo | null>;
}) {
  const scene = useThree((s) => s.scene);
  const mesh = useRef<THREE.Object3D | null>(null);
  const side = useRef<Side | null>(null);
  const box = useMemo(() => new THREE.Box3(), []);
  const v = useMemo(() => new THREE.Vector3(), []);
  useEffect(() => {
    side.current = null;
    mesh.current = null;
  }, [part]);
  useFrame(({ camera, size, gl }) => {
    const el = nodes.current.get(labelKey);
    if (!el) return;
    if (!mesh.current || !mesh.current.parent) {
      mesh.current = null;
      scene.traverse((o) => {
        if (!mesh.current && o.userData.part === part) mesh.current = o;
      });
    }
    const m = mesh.current;
    if (!m) return;
    camera.updateMatrixWorld();
    m.updateWorldMatrix(true, false);
    box.setFromObject(m);
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (let i = 0; i < 8; i++) {
      v.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).project(camera);
      if (v.z > 1) continue; // a corner behind the camera
      const x = ((v.x + 1) / 2) * size.width;
      const y = ((1 - v.y) / 2) * size.height;
      x0 = Math.min(x0, x);
      x1 = Math.max(x1, x);
      y0 = Math.min(y0, y);
      y1 = Math.max(y1, y);
    }
    if (x0 === Infinity) {
      el.style.visibility = "hidden";
      return;
    }
    const W = size.width;
    const H = size.height;
    const safeTop = W <= NARROW_STAGE ? TIP_SAFE_TOP_NARROW : TIP_SAFE_TOP;
    x0 = Math.max(0, x0);
    y0 = Math.max(0, y0);
    x1 = Math.min(W, x1);
    y1 = Math.min(H, y1);
    const w = el.offsetWidth;
    const h = el.offsetHeight;
    const rect = gl.domElement.getBoundingClientRect();
    const a = anchor.current;
    const ax = Math.min(x1, Math.max(x0, a ? a.x - rect.left : (x0 + x1) / 2));
    const ay = Math.min(y1, Math.max(y0, a ? a.y - rect.top : (y0 + y1) / 2));
    const clampX = (x: number) => Math.min(W - w - TIP_MARGIN, Math.max(TIP_MARGIN, x));
    const clampY = (y: number) => Math.min(H - TIP_SAFE_BOTTOM - h, Math.max(safeTop, y));
    const spots: Record<Side, [number, number] | null> = {
      above: y0 - TIP_GAP - h >= safeTop ? [clampX(ax - w / 2), y0 - TIP_GAP - h] : null,
      below: y1 + TIP_GAP + h <= H - TIP_SAFE_BOTTOM ? [clampX(ax - w / 2), y1 + TIP_GAP] : null,
      right: x1 + TIP_GAP + w <= W - TIP_MARGIN ? [x1 + TIP_GAP, clampY(ay - h / 2)] : null,
      left: x0 - TIP_GAP - w >= TIP_MARGIN ? [x0 - TIP_GAP - w, clampY(ay - h / 2)] : null,
      // a part that fills the view: beside the mouse, on the side away from the part's middle
      near: [
        clampX(ax < (x0 + x1) / 2 ? ax - w - 18 : ax + 18),
        clampY(ay < (y0 + y1) / 2 ? ay - h - 18 : ay + 18),
      ],
    };
    const order: Side[] = ["above", "below", "right", "left", "near"];
    const keep = side.current && spots[side.current] ? side.current : null;
    const pick = keep ?? order.find((s) => spots[s])!;
    side.current = pick;
    const [x, y] = spots[pick]!;
    el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0)`;
    el.style.visibility = "visible";
  });
  return null;
}

// ---- camera ------------------------------------------------------------------------------------------

interface Move {
  fromPos: THREE.Vector3;
  fromTarget: THREE.Vector3;
  toPos: THREE.Vector3;
  toTarget: THREE.Vector3;
  t: number;
  dur: number;
}

/**
 * Frames the model: presets fly the camera round on an arc; exploding or changing the guide step
 * re-frames along the current direction; size changes only move it when the model no longer fits
 * or has become small. Any drag by the user cancels a move in progress.
 */
const BASE_FOV = 32;

/** Where the "room" preset stands: a photo from inside the room (see eyeView). */
export interface EyeView {
  pos: THREE.Vector3;
  target: THREE.Vector3;
  fov: number;
}

function CameraDirector({
  bounds, command, frameKey, instant, insetTop, insetBottom, eye, fly, slow = false, hold = false,
}: {
  bounds: THREE.Box3;
  command: CameraCommand;
  frameKey: string;
  instant: boolean;
  insetTop: number;
  insetBottom: number;
  eye: EyeView | null;
  /** Filled with "fly to this point": the camera glides there and turns round it from then on. */
  fly: MutableRefObject<((point: THREE.Vector3) => void) | null>;
  /** Take longer over each move: the camera of a film. */
  slow?: boolean;
  /** A handle is being pulled: the view stays where it is, whatever the piece does, until it is let go. */
  hold?: boolean;
}) {
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const size = useThree((s) => s.size);
  const invalidate = useThree((s) => s.invalidate);
  const move = useRef<Move | null>(null);
  const placed = useRef(false);
  // Once the person has turned, zoomed or flown the view, a change in size no longer re-frames it: only a
  // preset, the fit button, exploding or a build step does.
  const flown = useRef(false);

  const inRoom = command.preset === "room" && eye !== null;
  const go = (dir: THREE.Vector3 | null, jump: boolean, soft = false) => {
    if (!controls) return;
    if (inRoom && eye) {
      // a photo from inside the room: the camera stands where a person would
      if (soft) return;
      const toPos = eye.pos.clone();
      const toTarget = eye.target.clone();
      if (jump) {
        move.current = null;
        camera.position.copy(toPos);
        controls.target.copy(toTarget);
        controls.update();
        invalidate();
        return;
      }
      move.current = { fromPos: camera.position.clone(), fromTarget: controls.target.clone(), toPos, toTarget, t: 0, dur: 0.95 };
      invalidate();
      return;
    }
    const aspect = size.width / Math.max(1, size.height);
    const target = bounds.getCenter(new THREE.Vector3());
    const current = camera.position.clone().sub(controls.target);
    const d = (dir ?? current.clone().normalize()).clone();
    const vScale = Math.max(0.3, (size.height - insetTop - insetBottom) / Math.max(1, size.height));
    const dist = fitDistance(bounds, target, d, BASE_FOV, aspect, 0.78, vScale);
    if (soft) {
      const now = current.length();
      const moved = controls.target.distanceTo(target);
      if (now >= dist * 0.97 && now <= dist * 1.7 && moved < 0.08) return;
    }
    const toPos = target.clone().addScaledVector(d, dist);
    if (jump) {
      move.current = null;
      camera.position.copy(toPos);
      controls.target.copy(target);
      controls.update();
      invalidate();
      return;
    }
    move.current = {
      fromPos: camera.position.clone(), fromTarget: controls.target.clone(), toPos, toTarget: target, t: 0,
      dur: slow ? 1.3 : dir ? 0.85 : 0.6,
    };
    invalidate();
  };
  const goRef = useRef(go);
  goRef.current = go;
  /** Flown in close (nearer than two thirds of the distance that shows the whole piece). */
  const closeIn = () => {
    if (!controls || inRoom) return false;
    const now = camera.position.distanceTo(controls.target);
    const d = camera.position.clone().sub(controls.target).normalize();
    const vScale = Math.max(0.3, (size.height - insetTop - insetBottom) / Math.max(1, size.height));
    const fit = fitDistance(bounds, bounds.getCenter(new THREE.Vector3()), d, BASE_FOV, size.width / Math.max(1, size.height), 0.78, vScale);
    return now < fit * 0.66;
  };

  // Presets and resets.
  useEffect(() => {
    if (!controls) return;
    flown.current = false;
    goRef.current(PRESET_DIRS[command.preset], !placed.current || instant);
    placed.current = true;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [command.n, command.preset, controls]);

  // The room changed size or the piece moved in it: stand in the new spot.
  const eyeKey = eye ? [eye.pos.x, eye.pos.y, eye.pos.z, eye.target.x, eye.target.y, eye.target.z].map((v) => v.toFixed(3)).join(",") : "";
  const lastEye = useRef(eyeKey);
  useEffect(() => {
    if (hold || lastEye.current === eyeKey) return;
    lastEye.current = eyeKey;
    if (inRoom && placed.current) goRef.current(null, instant);
  }, [eyeKey, inRoom, instant, hold]);

  // The lens: a photo from inside the room is taken wider than the model views.
  const fovGoal = inRoom && eye ? eye.fov : BASE_FOV;
  useFrame((_, dt) => {
    if (Math.abs(camera.fov - fovGoal) < 0.05) {
      if (camera.fov !== fovGoal) {
        camera.fov = fovGoal;
        camera.updateProjectionMatrix();
      }
      return;
    }
    camera.fov += (fovGoal - camera.fov) * (instant ? 1 : 1 - Math.exp(-Math.min(dt, 0.1) * 7));
    camera.updateProjectionMatrix();
    invalidate();
  });

  // Explode and guide steps: re-frame along the current direction.
  const lastKey = useRef(frameKey);
  // when the camera was last sent flying: a double-click's first click opens the part's pane, and that
  // pane's re-framing must not undo the flight when it comes a moment after it. Nor does a pane opening or
  // closing pull the camera back out once the person has flown in close.
  const flewAt = useRef(-1e9);
  useEffect(() => {
    if (lastKey.current === frameKey) return;
    const side = (k: string) => k.replace(/\|(side|full)$/, "");
    const paneOnly = side(lastKey.current) === side(frameKey);
    lastKey.current = frameKey;
    if (paneOnly && (performance.now() - flewAt.current < 1200 || (flown.current && closeIn()))) return;
    flown.current = false;
    goRef.current(null, instant);
  }, [frameKey, instant]);

  // Size changes (of the model or of the canvas, as when a side pane opens): only when the model
  // no longer fits, after the sliders settle.
  useEffect(() => {
    if (!placed.current || flown.current || hold) return;
    const t = window.setTimeout(() => goRef.current(null, false, true), 380);
    return () => window.clearTimeout(t);
  }, [bounds, insetTop, insetBottom, size.width, size.height, hold]);

  // Shift the picture by half the covered strips (a message on top, a sheet below), easing in and out.
  const shift = useRef({ now: 0, w: 0, h: 0 });
  useFrame((_, dt) => {
    const sh = shift.current;
    const goal = (insetTop - insetBottom) / 2;
    const next = Math.abs(goal - sh.now) < 0.5 ? goal : sh.now + (goal - sh.now) * (1 - Math.exp(-Math.min(dt, 0.1) * 9));
    if (next === sh.now && sh.w === size.width && sh.h === size.height) return;
    sh.now = next;
    sh.w = size.width;
    sh.h = size.height;
    if (Math.abs(next) < 0.5) camera.clearViewOffset();
    else camera.setViewOffset(size.width, size.height, 0, -next, size.width, size.height);
    camera.updateProjectionMatrix();
    invalidate();
  });

  useEffect(() => {
    if (!controls) return;
    const stop = () => {
      move.current = null;
      flown.current = true;
    };
    controls.addEventListener("start", stop);
    return () => controls.removeEventListener("start", stop);
  }, [controls]);

  // Fly to a point (a double-click on a part, "Fly here" in its menu): it becomes the middle the view turns
  // round, and the camera comes about halves the way closer along its line of sight.
  fly.current = (point: THREE.Vector3) => {
    if (!controls) return;
    const from = camera.position.clone();
    const dist = from.distanceTo(point);
    const near = Math.min(dist, Math.max(0.14, dist * 0.45));
    const toPos = point.clone().add(from.sub(point).normalize().multiplyScalar(near));
    move.current = { fromPos: camera.position.clone(), fromTarget: controls.target.clone(), toPos, toTarget: point.clone(), t: 0, dur: 0.75 };
    flown.current = true;
    flewAt.current = performance.now();
    invalidate();
  };

  const s1 = useMemo(() => new THREE.Spherical(), []);
  const s2 = useMemo(() => new THREE.Spherical(), []);
  useFrame((_, dt) => {
    const m = move.current;
    if (!m || !controls) return;
    m.t = Math.min(1, m.t + Math.min(dt, 0.1) / m.dur);
    const e = easeInOutCubic(m.t);
    const target = m.fromTarget.clone().lerp(m.toTarget, e);
    s1.setFromVector3(m.fromPos.clone().sub(m.fromTarget));
    s2.setFromVector3(m.toPos.clone().sub(m.toTarget));
    let dTheta = s2.theta - s1.theta;
    if (dTheta > Math.PI) dTheta -= 2 * Math.PI;
    if (dTheta < -Math.PI) dTheta += 2 * Math.PI;
    const s = new THREE.Spherical(
      s1.radius + (s2.radius - s1.radius) * e,
      s1.phi + (s2.phi - s1.phi) * e,
      s1.theta + dTheta * e,
    );
    camera.position.copy(target).add(new THREE.Vector3().setFromSpherical(s));
    controls.target.copy(target);
    controls.update();
    if (m.t >= 1) move.current = null;
    invalidate();
  });
  return null;
}

/** Keys that fly the camera: forward, back, left, right, up and down (its middle travels along). */
const FLY_KEYS: Record<string, [number, number, number]> = {
  KeyW: [0, 0, 1], ArrowUp: [0, 0, 1], KeyS: [0, 0, -1], ArrowDown: [0, 0, -1],
  KeyA: [-1, 0, 0], ArrowLeft: [-1, 0, 0], KeyD: [1, 0, 0], ArrowRight: [1, 0, 0],
  KeyE: [0, 1, 0], PageUp: [0, 1, 0], KeyQ: [0, -1, 0], PageDown: [0, -1, 0],
};

const typing = (t: EventTarget | null) =>
  t instanceof HTMLElement && (t.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(t.tagName));

/**
 * Free flight on top of the turning view: W A S D or the arrow keys fly forward, back and sideways, Q and E
 * down and up (Shift faster), and the middle the view turns round travels along. Scrolling in once the view
 * is as close as it goes flies on through, so a hole inside a cabinet can be reached.
 */
function FlyControls({ reach }: { reach: number }) {
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const camera = useThree((s) => s.camera);
  const gl = useThree((s) => s.gl);
  const invalidate = useThree((s) => s.invalidate);
  const held = useRef(new Set<string>());
  const fast = useRef(false);
  useEffect(() => {
    if (!controls) return;
    const ping = (type: "start" | "end") => (controls as unknown as THREE.EventDispatcher<{ start: object; end: object }>).dispatchEvent({ type });
    const down = (e: KeyboardEvent) => {
      fast.current = e.shiftKey;
      if (e.ctrlKey || e.metaKey || e.altKey || typing(e.target) || !FLY_KEYS[e.code]) return;
      e.preventDefault();
      if (!held.current.size) ping("start");
      held.current.add(e.code);
      invalidate();
    };
    const up = (e: KeyboardEvent) => {
      fast.current = e.shiftKey;
      if (held.current.delete(e.code) && !held.current.size) ping("end");
    };
    const blur = () => held.current.clear();
    const wheel = (e: WheelEvent) => {
      if (e.deltaY >= 0 || controls.getDistance() > controls.minDistance * 1.05) return;
      const step = Math.min(0.06, Math.max(0.006, Math.abs(e.deltaY) * 0.0004)) * Math.max(1, reach);
      const fwd = camera.getWorldDirection(new THREE.Vector3());
      camera.position.addScaledVector(fwd, step);
      controls.target.addScaledVector(fwd, step);
      controls.update();
      invalidate();
    };
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", blur);
    gl.domElement.addEventListener("wheel", wheel, { passive: true });
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", blur);
      gl.domElement.removeEventListener("wheel", wheel);
    };
  }, [controls, camera, gl, invalidate, reach]);
  const fwd = useMemo(() => new THREE.Vector3(), []);
  const right = useMemo(() => new THREE.Vector3(), []);
  const step = useMemo(() => new THREE.Vector3(), []);
  useFrame((_, dt) => {
    if (!held.current.size || !controls) return;
    camera.getWorldDirection(fwd);
    right.crossVectors(fwd, camera.up).normalize();
    step.set(0, 0, 0);
    for (const code of held.current) {
      const [x, y, z] = FLY_KEYS[code];
      step.addScaledVector(right, x).addScaledVector(camera.up, y).addScaledVector(fwd, z);
    }
    if (step.lengthSq() < 1e-9) return;
    const speed = Math.max(0.35, reach * 0.8) * (fast.current ? 3 : 1) * Math.min(dt, 0.05);
    step.normalize().multiplyScalar(speed);
    camera.position.add(step);
    controls.target.add(step);
    controls.update();
    invalidate();
  });
  return null;
}

/** The first time someone moves the view: how to fly, for a few seconds, then never again. */
const HINT_KEY = "fc.navhint.v1";

// ---- snapshots for the printed manual and saved designs ------------------------------------------------

function Snapshotter({ handle }: { handle: MutableRefObject<((w: number, h: number, q?: number) => string) | null> }) {
  const gl = useThree((s) => s.gl);
  const scene = useThree((s) => s.scene);
  const camera = useThree((s) => s.camera);
  handle.current = (w, h, q = 0.86) => {
    gl.render(scene, camera);
    const src = gl.domElement;
    const scale = Math.min(w / src.width, h / src.height);
    const out = document.createElement("canvas");
    out.width = Math.round(src.width * scale);
    out.height = Math.round(src.height * scale);
    const ctx = out.getContext("2d")!;
    const g = ctx.createRadialGradient(out.width / 2, out.height * 0.35, 0, out.width / 2, out.height * 0.35, out.width * 0.75);
    g.addColorStop(0, "#fbfaf7");
    g.addColorStop(0.55, "#efede8");
    g.addColorStop(1, "#e4e1da");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, out.width, out.height);
    ctx.drawImage(src, 0, 0, out.width, out.height);
    return out.toDataURL("image/jpeg", q);
  };
  return null;
}

// ---- stage: floor, wall, light -----------------------------------------------------------------------

let floorTex: THREE.CanvasTexture | null = null;
function floorAlpha(): THREE.CanvasTexture {
  if (floorTex) return floorTex;
  const c = document.createElement("canvas");
  c.width = c.height = 256;
  const ctx = c.getContext("2d")!;
  const g = ctx.createRadialGradient(128, 128, 0, 128, 128, 128);
  g.addColorStop(0, "#fff");
  g.addColorStop(0.45, "#bbb");
  g.addColorStop(1, "#000");
  ctx.fillStyle = g;
  ctx.fillRect(0, 0, 256, 256);
  floorTex = new THREE.CanvasTexture(c);
  return floorTex;
}

function Floor({ radius }: { radius: number }) {
  return (
    <>
      <mesh rotation-x={-Math.PI / 2} position={[0, -0.0015, 0]}>
        <circleGeometry args={[radius, 64]} />
        <meshBasicMaterial color="#dcd7cc" alphaMap={floorAlpha()} transparent opacity={0.55} depthWrite={false} />
      </mesh>
      <mesh rotation-x={-Math.PI / 2} receiveShadow position={[0, -0.0005, 0]}>
        <planeGeometry args={[radius * 2.4, radius * 2.4]} />
        <shadowMaterial opacity={0.14} />
      </mesh>
    </>
  );
}

let wallTex: THREE.CanvasTexture | null = null;
/** Fades the wall out to the sides and the top, so it reads as a backdrop rather than a room. */
function wallAlpha(): THREE.CanvasTexture {
  if (wallTex) return wallTex;
  const c = document.createElement("canvas");
  c.width = 256;
  c.height = 128;
  const ctx = c.getContext("2d")!;
  const h = ctx.createLinearGradient(0, 0, 256, 0);
  h.addColorStop(0, "#000");
  h.addColorStop(0.3, "#fff");
  h.addColorStop(0.7, "#fff");
  h.addColorStop(1, "#000");
  ctx.fillStyle = h;
  ctx.fillRect(0, 0, 256, 128);
  ctx.globalCompositeOperation = "multiply";
  const v = ctx.createLinearGradient(0, 0, 0, 128);
  v.addColorStop(0, "#000");
  v.addColorStop(0.45, "#fff");
  v.addColorStop(1, "#fff");
  ctx.fillStyle = v;
  ctx.fillRect(0, 0, 256, 128);
  wallTex = new THREE.CanvasTexture(c);
  return wallTex;
}

/** The wall a shelf is anchored to. */
function Wall({ z, width, height }: { z: number; width: number; height: number }) {
  return (
    <mesh position={[0, height / 2, z - 0.0008]} receiveShadow>
      <planeGeometry args={[width, height]} />
      <meshStandardMaterial
        color="#f1eee8"
        emissive="#f1eee8"
        emissiveIntensity={0.32}
        roughness={1}
        alphaMap={wallAlpha()}
        transparent
        depthWrite={false}
      />
    </mesh>
  );
}

function KeyLight({ reach, shadow, from }: { reach: number; shadow: boolean; from?: THREE.Vector3 | null }) {
  const r = Math.max(1.4, reach);
  return (
    <directionalLight
      position={from ? [from.x, from.y, from.z] : [1.7 * r * 0.6, 3.2 * r * 0.6, 2.1 * r * 0.6]}
      intensity={from ? 2.3 : 2.0}
      color={from ? "#fff3e0" : "#fff6ea"}
      castShadow={shadow}
      shadow-mapSize={[2048, 2048]}
      shadow-bias={-0.0003}
      shadow-normalBias={0.015}
      shadow-radius={7}
      shadow-camera-left={-r}
      shadow-camera-right={r}
      shadow-camera-top={r}
      shadow-camera-bottom={-r}
      shadow-camera-near={0.1}
      shadow-camera-far={r * 6 + (from ? from.length() : 0)}
    />
  );
}

/** Reports the canvas' width over height (the room photo's lens depends on it). */
function AspectWatch({ onAspect }: { onAspect: (a: number) => void }) {
  const size = useThree((s) => s.size);
  const a = Math.round((size.width / Math.max(1, size.height)) * 20) / 20;
  useEffect(() => onAspect(a), [a, onAspect]);
  return null;
}

/** In safe mode the canvas draws only on demand: one frame whenever something it shows changes. */
function Redraw({ deps }: { deps: unknown[] }) {
  const invalidate = useThree((s) => s.invalidate);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  useEffect(() => invalidate(), deps);
  return null;
}

// ---- a part's menu: right-click, or hold a finger on it -------------------------------------------------

/** "door" from "Door, left 1", "drawer" from "Drawer 2": what the menu calls the front. */
const frontNoun = (label: string) => (label.split(/[ ,]/)[0] || "front").toLowerCase();

function PartMenu({
  at, result, view, onToggleOpen, onFly, onDetails, onClose,
}: {
  at: PartMenuAt;
  result: ModelResult;
  view: ViewState;
  onToggleOpen?: (mover: string, open: boolean) => void;
  onFly: () => void;
  onDetails: () => void;
  onClose: () => void;
}) {
  const part = result.parts.find((p) => p.id === at.part);
  const mover = (result.movers ?? []).find((m) => m.parts.includes(at.part));
  const canMove = !!mover && !!onToggleOpen && view.explode < 0.05 && view.show === null;
  const open = !!mover && ((view.open ?? 0) > 0 || !!view.openOne?.has(mover.id));
  const noun = mover ? frontNoun(mover.label) : "";
  const ref = useRef<HTMLDivElement>(null);
  // keep it on the page: flip left or up when it would run off the edge
  const [pos, setPos] = useState({ x: at.x, y: at.y });
  useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    const r = el.getBoundingClientRect();
    const x = at.x + r.width + 8 > window.innerWidth ? Math.max(8, at.x - r.width) : at.x;
    const y = at.y + r.height + 8 > window.innerHeight ? Math.max(8, at.y - r.height) : at.y;
    setPos({ x, y });
  }, [at.x, at.y]);
  const act = (f: () => void) => () => {
    f();
    onClose();
  };
  useEffect(() => {
    ref.current?.querySelector("button")?.focus({ preventScroll: true });
  }, []);
  return (
    <div className="part-menu" role="menu" ref={ref} style={{ left: pos.x, top: pos.y }} onContextMenu={(e) => e.preventDefault()}>
      {part && <div className="part-menu-head">{part.label} · {part.name}</div>}
      {canMove && mover && (
        <button role="menuitem" onClick={act(() => onToggleOpen!(mover.id, !open))}>
          {open ? `Close the ${noun}` : `Open the ${noun}`}
        </button>
      )}
      <button role="menuitem" onClick={act(onFly)}>
        Fly here
      </button>
      <button role="menuitem" onClick={act(onDetails)}>
        Part details
      </button>
    </div>
  );
}

// ---- viewer -----------------------------------------------------------------------------------------

/** Keeps a 3D failure (no WebGL, a blocked or lost context) inside the stage instead of the whole app. */
class GlBoundary extends Component<{ onError: (error: Error) => void; children: ReactNode }, { failed: boolean }> {
  state = { failed: false };
  static getDerivedStateFromError() {
    return { failed: true };
  }
  componentDidCatch(error: Error) {
    this.props.onError(error);
  }
  render() {
    return this.state.failed ? null : this.props.children;
  }
}

type GlProblem = null | "lost" | "failed";

/** One console line naming the GPU and mode, so a screenshot of the console says what ran. */
function logRenderer(gl: THREE.WebGLRenderer, safe: boolean) {
  try {
    const ctx = gl.getContext();
    const info = ctx.getExtension("WEBGL_debug_renderer_info");
    const name = info ? ctx.getParameter(info.UNMASKED_RENDERER_WEBGL) : ctx.getParameter(ctx.RENDERER);
    console.info(`3D view: ${name}${safe ? " (safe mode)" : ""}`);
  } catch {
    // diagnostics only
  }
}

function GlNotice({ problem, onRetry }: { problem: GlProblem; onRetry: () => void }) {
  if (!problem) return null;
  return (
    <div className="gl-notice" role="status">
      {problem === "lost" ? (
        <>
          <b>The 3D view paused</b>
          <span>The browser dropped the 3D graphics. The view comes back in a simpler, safer mode.</span>
        </>
      ) : (
        <>
          <b>The 3D view can't start in this browser</b>
          <span>
            The browser has switched off 3D graphics for this page, often after a graphics problem. Close every
            window of the browser and open the page again. The chat, checks, prices and build guide work without it.
          </span>
        </>
      )}
      <button onClick={onRetry}>Try again</button>
    </div>
  );
}

export const Viewer = forwardRef<ViewerHandle, Props>(function Viewer(
  {
    result, product, connections, view, dims, pair, hovered, selected, onHover, onSelect, stale, camera, frameKey,
    insetTop = 0, insetBottom = 0, pins = NO_PINS, scale = null, scaleLabels = null, onPerson, room = null, editableDims = "", onDimEdit,
    tips = false, holes = NO_HOLES, holeFocus = null, onToggleOpen, film = null, grips = NO_GRIPS, gripsSoft = false,
    pull = null, onPull,
  },
  ref,
) {
  const fly = useRef<((point: THREE.Vector3) => void) | null>(null);
  const [hotHole, setHotHole] = useState<string | null>(null);
  const [menu, setMenu] = useState<PartMenuAt | null>(null);
  const [hint, setHint] = useState<"" | "mouse" | "touch">("");
  const hintShown = useRef(false);
  // the person is turning, moving or flying the view (between the controls' start and end)
  const dragging = useRef(false);
  const startMove = useCallback(() => {
    dragging.current = true;
    setMenu(null);
  }, []);
  const endMove = useCallback(() => {
    dragging.current = false;
  }, []);
  /** The first time the person really moves the view, say once how else it can be moved. */
  const noteMoved = useCallback(() => {
    if (!dragging.current || hintShown.current) return;
    hintShown.current = true;
    try {
      if (localStorage.getItem(HINT_KEY)) return;
      localStorage.setItem(HINT_KEY, "1");
    } catch {
      return; // no storage: no hint rather than one on every visit
    }
    setHint(pointer.current.touch ? "touch" : "mouse");
  }, []);
  useEffect(() => {
    if (!hint) return;
    const t = window.setTimeout(() => setHint(""), 9000);
    return () => window.clearTimeout(t);
  }, [hint]);
  useEffect(() => {
    if (!menu) return;
    const close = (e: Event) => {
      if (e instanceof KeyboardEvent) {
        if (e.key === "Escape") setMenu(null);
        return;
      }
      if (e.target instanceof Element && e.target.closest(".part-menu")) return;
      setMenu(null);
    };
    window.addEventListener("pointerdown", close, true);
    window.addEventListener("keydown", close);
    window.addEventListener("wheel", close, { passive: true });
    return () => {
      window.removeEventListener("pointerdown", close, true);
      window.removeEventListener("keydown", close);
      window.removeEventListener("wheel", close);
    };
  }, [menu]);
  const snap = useRef<((w: number, h: number, q?: number) => string) | null>(null);
  useImperativeHandle(ref, () => ({
    snapshot: (w, h, q) => snap.current?.(w, h, q) ?? "",
  }));
  const [attempt, setAttempt] = useState(0); // a new attempt mounts a fresh canvas and WebGL context
  const [problem, setProblem] = useState<GlProblem>(null);
  // The canvas that may report a loss. Unmounting a canvas forces its context lost on purpose (the
  // renderer frees the GPU); those losses must not count, so a replaced or unmounted canvas is ignored.
  const current = useRef(0);
  useLayoutEffect(() => () => void (current.current = -1), []);
  const retry = () => {
    current.current += 1;
    setProblem(null);
    setAttempt((n) => n + 1);
  };
  // Decided per canvas: a context lost on this page switches the next canvas to safe mode.
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const safe = useMemo(() => safeMode(), [attempt]);
  useEffect(() => {
    // A browser that blocks 3D after a loss never restores the context: say so instead of waiting.
    if (problem !== "lost") return;
    const t = setTimeout(() => setProblem((p) => (p === "lost" ? "failed" : p)), 8000);
    return () => clearTimeout(t);
  }, [problem]);
  const live = useRef<LiveState>({ factor: new Map(), position: new Map(), lift: 0 });

  // A part's details come up after the mouse has rested on it a moment, and never while the view is
  // being turned, for a part already open in the part pane, or for a finger (a tap opens the pane).
  const pointer = useRef<PointerInfo>({ x: 0, y: 0, touch: false });
  const tipAnchor = useRef<PointerInfo | null>(null);
  const [pressed, setPressed] = useState(false);
  const [tip, setTip] = useState<string | null>(null);
  const tipNow = useRef<string | null>(null);
  const warmUntil = useRef(0);
  useEffect(() => {
    const want = tips && hovered && hovered !== selected && !pressed && !pointer.current.touch ? hovered : null;
    const show = (id: string | null) => {
      if (tipNow.current && !id) warmUntil.current = performance.now() + TIP_WARM;
      if (id) tipAnchor.current = { ...pointer.current };
      tipNow.current = id;
      setTip(id);
    };
    if (!want) {
      show(null);
      return;
    }
    if (want === tipNow.current) return;
    const quick = tipNow.current !== null || performance.now() < warmUntil.current;
    if (quick) {
      show(want);
      return;
    }
    const t = window.setTimeout(() => show(want), TIP_DELAY);
    return () => window.clearTimeout(t);
  }, [tips, hovered, selected, pressed]);
  useEffect(() => {
    if (!pressed) return;
    const up = () => setPressed(false);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    return () => {
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
    };
  }, [pressed]);
  const notePointer = (e: React.PointerEvent) => {
    pointer.current = { x: e.clientX, y: e.clientY, touch: e.pointerType === "touch" };
  };

  // the handles: buttons over the canvas, put in place from inside it
  const gripNodes = useRef(new Map<string, HTMLElement>());
  const bubble = useRef<HTMLDivElement>(null);
  const ruler = useRef<Ruler | null>(null);
  const gripSpots = useRef(new Map<string, { x: number; y: number }>());
  const [pullTouch, setPullTouch] = useState(false);
  const shownGrips = useMemo(() => (pull ? [pull.grip] : grips), [pull, grips]);

  const chapter = useSyncExternalStore(film?.subscribe ?? NO_SUB, () => film?.chapter ?? 0);
  const assembled = view.explode < 0.05 && !film;
  const showDims = dims && assembled;
  const ghost = useMemo(() => ghostFor(result, product), [result, product]);
  // someone sitting at the table already shows its seat, on a real chair
  const showGhost = pair && assembled && view.show === null && ghost !== null && !scale?.people.some((p) => p.own && p.sit);
  const mattress = result.layout?.mattress;
  const specs = useMemo(() => (showDims ? dimSpecs(result, product) : []), [result, product, showDims]);
  const scaled = assembled && view.show === null ? scale : null;
  const met = useRef(new Set<string>());
  const heads = useRef(new Map<PersonKind, THREE.Vector3>());
  const anyOpen = (view.open ?? 0) > 0 || !!view.openOne?.size;

  // What the camera frames: every part where it will be at the target explode, plus overlays.
  const bounds = useMemo(() => {
    if (film) return film.film.chapters[chapter]?.box ?? film.film.box;
    const box = new THREE.Box3();
    for (const p of result.parts) {
      const c = toThree(p.center).addScaledVector(toThree(p.explode), view.explode);
      box.union(new THREE.Box3().setFromCenterAndSize(c, extents(p)));
    }
    if (showDims) {
      box.max.x += 0.2;
      box.max.z += 0.2;
      if (result.hung) box.min.y = 0; // a wall piece's height above the floor is one of its dimensions
    }
    if (showGhost && ghost) {
      const [x, , z] = ghost.origin;
      box.union(
        new THREE.Box3(
          new THREE.Vector3(x - ghost.size[0] / 2, 0, z - ghost.size[1] / 2),
          new THREE.Vector3(x + ghost.size[0] / 2, ghost.height, z + ghost.size[1] / 2),
        ),
      );
    }
    for (const b of scaled ? planBox(scaled) : []) {
      box.union(new THREE.Box3(new THREE.Vector3(b.x0, b.y0, b.z0), new THREE.Vector3(b.x1, b.y1, b.z1)));
    }
    box.min.y = Math.min(box.min.y, 0);
    return box;
  }, [result.parts, view.explode, showDims, showGhost, ghost, scaled, film, chapter]);

  // how far the light and the floor reach: during a film everything it shows, so they stay still
  const extent = useMemo(() => film?.film.box ?? bounds, [film, bounds]);
  const reach = useMemo(() => {
    let r = 0;
    for (let i = 0; i < 8; i++) {
      const c = new THREE.Vector3(i & 1 ? extent.max.x : extent.min.x, i & 2 ? extent.max.y : extent.min.y, i & 4 ? extent.max.z : extent.min.z);
      r = Math.max(r, c.length());
    }
    return r + 0.2;
  }, [extent]);

  // The room stands round the assembled piece, as long as nothing flies apart and no build step is shown.
  const showRoom = !!room && assembled && view.show === null;
  const footprint = useMemo(() => {
    const box = new THREE.Box3();
    for (const p of result.parts) box.union(new THREE.Box3().setFromCenterAndSize(toThree(p.center), extents(p)));
    return box;
  }, [result.parts]);
  const frame = useMemo(() => (showRoom && room ? roomFrame(room, footprint) : null), [showRoom, room, footprint]);
  const sun = useMemo(() => (frame && room ? sunPosition(room, frame) : null), [frame, room]);
  const [aspect, setAspect] = useState(1.6);
  const eye = useMemo<EyeView | null>(() => {
    if (!frame || !room) return null;
    const target = footprint.getCenter(new THREE.Vector3());
    target.y = Math.min(Math.max(target.y, 0.3), 1.3);
    return eyeView(room, frame, target, aspect);
  }, [frame, room, footprint, aspect]);

  const partsById = useMemo(() => new Map(result.parts.map((p) => [p.id, p])), [result.parts]);
  const onEdit = useRef(onDimEdit);
  onEdit.current = onDimEdit;
  const labels = useMemo<SceneLabel[]>(() => {
    const out: SceneLabel[] = [];
    const editable = onEdit.current ? editableDims.split(",") : [];
    for (const d of specs) {
      if (pull?.grip.key === d.key) continue; // the label at the handle says it
      if (editable.includes(d.key)) {
        out.push({
          key: d.key, pos: dimMid(d), cls: "dim edit",
          content: (
            <button title="Change this size" onClick={(e) => onEdit.current?.(d.key, e.currentTarget.getBoundingClientRect())}>
              {d.label}
            </button>
          ),
        });
      } else out.push({ key: d.key, pos: dimMid(d), cls: d.accent ? "dim accent" : "dim", content: d.label });
    }
    // the stops of the handle, the one it is at first: where they stand close together, that one is shown
    const at = pull?.value ?? 0;
    for (const s of [...(pull?.grip.snaps ?? [])].sort((a, b) => Math.abs(a.value - at) - Math.abs(b.value - at))) {
      out.push({
        key: `snap-${s.value}`, pos: toThree(gripPoint(pull!.grip, s.value)),
        cls: "grip-snap" + (pull!.grip.dir[2] !== 0 ? " beside" : "") + (s.value === pull!.value ? " on" : ""),
        content: s.label,
      });
    }
    if (showGhost && ghost) {
      const [x, , z] = ghost.origin;
      out.push({ key: "ghost", pos: new THREE.Vector3(x, ghost.height + 0.045, z), cls: "dim seat", content: ghost.label });
    }
    if (scaled && scaleLabels) {
      for (const p of scaled.people) {
        // the label goes along with the person's head, and waits (NaN) until they are there
        let at = heads.current.get(p.kind);
        if (!at) heads.current.set(p.kind, (at = new THREE.Vector3(NaN, NaN, NaN)));
        out.push({ key: `person-${p.kind}`, pos: at, offset: new THREE.Vector3(0, 0.05, 0), cls: "dim figure", content: p.label });
      }
      for (const l of scaleLabels === "all" ? scaled.labels : []) {
        if (l.hidden && !anyOpen) continue;
        out.push({ key: `thing-${l.key}`, pos: new THREE.Vector3(l.x, l.y, l.z), cls: "dim figure", content: l.text });
      }
    }
    if (film) return out;
    if (view.labels) {
      for (const id of view.focus) {
        if (id === tip || !partsById.has(id)) continue;
        out.push({ key: `tag-${id}`, part: id, cls: "tag", content: partsById.get(id)!.label });
      }
    }
    const perPart = new Map<string, number>();
    for (const pin of pins) {
      if (!partsById.has(pin.part)) continue;
      const n = perPart.get(pin.part) ?? 0;
      perPart.set(pin.part, n + 1);
      out.push({
        key: `pin-${pin.key}`,
        part: pin.part,
        cls: pin.open ? "pin open" : "pin",
        content: (
          <div className="pin-inner" style={{ top: n * 30, ["--agent" as string]: pin.agent.color }}>
            <span className="pin-dot">{pin.agent.name[0]}</span>
            <span className="pin-body">
              <b>{pin.agent.name}</b> {pin.text}
            </span>
          </div>
        ),
      });
    }
    const hole = hotHole ? holes.find((x) => x.key === hotHole) : undefined;
    if (hole) {
      const part = hole.spot.part ? partsById.get(hole.spot.part) : undefined;
      const at = toThree(hole.spot.at);
      out.push({
        key: "hole-tip",
        ...(part ? { part: part.id, offset: at.sub(toThree(part.center)) } : { pos: at }),
        cls: "tip hole-tip",
        content: (
          <>
            <b>{hole.what}</b>
            <span className="tip-sub">
              {holeSize(hole)} · {part ? part.label : "wall"}
            </span>
          </>
        ),
      });
    }
    const h = tip && !hole ? partsById.get(tip) : undefined;
    if (h) {
      out.push({
        key: `tip-${h.id}`,
        part: h.id,
        beside: true,
        cls: "tip",
        content: (
          <>
            <b>{h.label}</b>
            <span>{h.name}</span>
            <span className="tip-sub">
              {h.species_name} · {Math.round(h.length_mm)} × {Math.round(h.width_mm)} × {Math.round(h.thickness_mm)} mm ·{" "}
              {h.stock}
            </span>
          </>
        ),
      });
    }
    return out;
  }, [specs, showGhost, ghost, scaled, scaleLabels, anyOpen, view.labels, view.focus, tip, partsById, pins, editableDims, hotHole, holes, film, pull]);
  const labelNodes = useRef(new Map<string, HTMLDivElement>());
  const wallZ = !showRoom && wallMode(product) !== "none" ? -(result.dimensions.width_mm * M) / 2 : null;
  const span = Math.max(extent.max.x - extent.min.x, extent.max.z - extent.min.z);

  return (
    <div
      className={stale ? "viewer stale" : "viewer"}
      onPointerMoveCapture={notePointer}
      onPointerDownCapture={(e) => {
        notePointer(e);
        setPressed(true);
      }}
    >
      <GlBoundary
        key={attempt}
        onError={(error) => {
          console.warn("3D view unavailable:", error);
          setProblem("failed");
        }}
      >
      <Canvas
        key={attempt}
        shadows={safe ? false : { type: THREE.PCFShadowMap }}
        dpr={safe ? 1 : [1, 2]}
        frameloop={safe ? "demand" : "always"}
        gl={(defaults) => {
          // Listen before the context exists: a loss while the first frame and its wood are made
          // must still reach the notice. three.js keeps the context restorable (preventDefault).
          const canvas = defaults.canvas as HTMLCanvasElement;
          const mine = current.current;
          canvas.addEventListener("webglcontextlost", () => {
            if (mine !== current.current) return;
            noteContextLost();
            setProblem("lost");
          });
          canvas.addEventListener("webglcontextrestored", () => {
            if (mine === current.current) retry();
          });
          return new THREE.WebGLRenderer({ ...defaults, antialias: !safe, preserveDrawingBuffer: true });
        }}
        camera={{ fov: 32, near: 0.02, far: 60, position: [1.2, 1.1, 1.6] }}
        onPointerMissed={() => onSelect(null)}
        onCreated={(s) => {
          if (DEBUG) Object.assign(window, { __fcDebug: s });
          s.gl.toneMapping = THREE.AgXToneMapping;
          s.gl.toneMappingExposure = 1.12;
          logRenderer(s.gl, safe);
          if (s.gl.getContext().isContextLost()) setProblem("lost");
        }}
        className="canvas"
      >
        {safe && (
          <Redraw deps={[result, view, dims, pair, hovered, selected, labels, insetTop, insetBottom, camera, frameKey, stale, room, scaled, film, chapter, shownGrips, pull]} />
        )}
        <Snapshotter handle={snap} />
        <ThumbStudio connections={connections} />
        <ManualStudio connections={connections} />
        <OrbitControls
          makeDefault
          enableDamping
          dampingFactor={0.09}
          zoomToCursor
          minDistance={0.06}
          maxDistance={30}
          maxPolarAngle={showRoom ? Math.PI * 0.495 : Math.PI * 0.97}
          onStart={startMove}
          onEnd={endMove}
          onChange={noteMoved}
        />
        <FlyControls reach={reach} />
        <CameraDirector
          fly={fly}
          bounds={bounds}
          command={camera}
          frameKey={film ? `film|${chapter}` : frameKey}
          slow={!!film}
          hold={!!pull}
          instant={view.instant}
          insetTop={insetTop}
          insetBottom={insetBottom}
          eye={eye}
        />
        <AspectWatch onAspect={setAspect} />
        <hemisphereLight args={["#fffaf0", "#d6cfc2", safe ? 1.6 : 0.5]} />
        <KeyLight reach={sun ? Math.max(reach, 2.4) : reach} shadow={!safe} from={sun} />
        {!safe && (
        <Environment resolution={256} frames={1}>
          <Lightformer intensity={1.5} position={[0, 5, 0]} rotation-x={Math.PI / 2} scale={[8, 8, 1]} />
          <Lightformer intensity={1.1} position={[-4, 2, 3]} rotation-y={Math.PI / 4} scale={[5, 3, 1]} color="#fff1dc" />
          <Lightformer intensity={0.7} position={[4, 1.5, -2]} rotation-y={-Math.PI / 3} scale={[4, 2, 1]} color="#edf3ff" />
          <Lightformer intensity={0.5} position={[0, 1, 5]} scale={[8, 1.5, 1]} color="#fffaf2" />
          <Lightformer form="ring" intensity={2} position={[3, 4, 4]} scale={1.2} color="#fff4e4" />
        </Environment>
        )}
        {film ? (
          <Suspense fallback={null}>
            <BuildFilm player={film} result={result} connections={connections} />
          </Suspense>
        ) : (
        <Model
          result={result}
          view={view}
          hovered={hovered}
          selected={selected}
          onHover={onHover}
          onSelect={(id) => onSelect(id)}
          live={live}
          connections={connections}
          guides={view.explode > 0.05}
          onMenu={(at) => setMenu(at)}
          onFly={(p) => fly.current?.(p)}
        />
        )}
        {!film && holes.length > 0 && (
          <DrillHoles marks={holes} parts={partsById} live={live} hot={hotHole} focus={holeFocus} onHover={setHotHole} />
        )}
        {showDims && <Dimensions specs={specs} />}
        {showGhost && ghost && <GhostFurniture g={ghost} />}
        {mattress && assembled && view.show === null && <Mattress m={mattress} />}
        {scaled && (
          <Suspense fallback={null}>
            <ScaleScene plan={scaled} live={live} heads={heads} met={met} safe={safe} onPerson={onPerson} />
          </Suspense>
        )}
        {wallZ !== null && (
          <Wall z={wallZ} width={Math.max(4, result.dimensions.length_mm * M * 5)} height={Math.max(2.6, footprint.max.y * 1.8)} />
        )}
        {frame && room && <Room look={room} frame={frame} />}
        {onPull && !film && (
          <GripScene grips={shownGrips} pull={pull} result={result} nodes={gripNodes} bubble={bubble} ruler={ruler} spots={gripSpots}
            live={live} touch={pullTouch} />
        )}
        <LabelProjector labels={labels} nodes={labelNodes} live={live} handles={gripSpots} />
        {tip && !film && partsById.has(tip) && <TipPlacer part={tip} labelKey={`tip-${tip}`} nodes={labelNodes} anchor={tipAnchor} />}
        {!frame && <Floor radius={Math.max(2.2, span * 1.6)} />}
        {!safe && (
        <ContactShadows
          position={[0, 0.0006, 0]}
          scale={Math.max(2, span * 2.2)}
          blur={2.2}
          far={0.9}
          opacity={0.5}
          resolution={512}
          frames={Infinity}
          color="#3b3026"
        />
        )}
      </Canvas>
      </GlBoundary>
      <GlNotice problem={problem} onRetry={retry} />
      {menu && (
        <PartMenu
          at={menu}
          result={result}
          view={view}
          onToggleOpen={onToggleOpen}
          onFly={() => fly.current?.(menu.point)}
          onDetails={() => onSelect(menu.part)}
          onClose={() => setMenu(null)}
        />
      )}
      {hint && (
        <div className="nav-hint" role="status" onClick={() => setHint("")}>
          {hint === "touch" ? (
            <>
              <span>Pinch to zoom</span>
              <span>Two fingers to move</span>
              <span>Hold a part for more</span>
            </>
          ) : (
            <>
              <span>Scroll to fly in</span>
              <span>Right-drag to move</span>
              <span>Double-click to fly to a spot</span>
              <span>W A S D, Q E to fly</span>
              <span>Right-click a part for more</span>
            </>
          )}
        </div>
      )}
      <div className="labels" aria-hidden="true">
        {labels.map((l) => (
          <div
            key={l.key}
            className={l.cls}
            style={{ visibility: "hidden" }}
            ref={(el) => {
              if (el) labelNodes.current.set(l.key, el);
              else labelNodes.current.delete(l.key);
            }}
          >
            {l.content}
          </div>
        ))}
      </div>
      {onPull && !film && (
        <GripButtons grips={shownGrips} pull={pull} soft={gripsSoft} nodes={gripNodes} ruler={ruler} on={onPull} onTouch={setPullTouch} />
      )}
      {pull && <PullBubble ref={bubble} pull={pull} touch={pullTouch} />}
    </div>
  );
});
