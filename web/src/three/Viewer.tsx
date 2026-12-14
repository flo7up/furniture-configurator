import { ContactShadows, Edges, Environment, Lightformer, OrbitControls } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import {
  Component,
  forwardRef,
  useEffect,
  useImperativeHandle,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type MutableRefObject,
  type ReactNode,
} from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { CatalogInfo, ModelResult, Vec3 } from "../types";
import { easeInOutCubic, fitDistance, PRESET_DIRS, type CameraPreset } from "./camera";
import { dimMid, Dimensions, dimSpecs } from "./Dimensions";
import { figureTop, Figures, placeFigures, type FigureSpec } from "./Figures";
import { extents, M, Model, toThree, type LiveState, type ViewState } from "./Model";
import { Room } from "./Room";
import { eyeView, roomFrame, sunPosition, wallMode, type RoomLook } from "./room";
import { ManualStudio } from "./ManualStudio";
import { ThumbStudio } from "./Thumbs";
import { noteContextLost, safeMode } from "./wood";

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
  /** Size figures (child, adult, chair, cat) drawn beside the furniture. */
  figures?: FigureSpec[];
  /** The room the assembled piece is shown in; null shows it on the plain stage. */
  room?: RoomLook | null;
  /** The overall sizes that can be typed in: their labels are buttons ("len", "wid", "hgt"). */
  editableDims?: string;
  /** A size label was tapped; `at` is the label's place on the page. */
  onDimEdit?: (key: string, at: DOMRect) => void;
  /** Show a part's name and size when the mouse rests on it (the Plan mode). A tap still selects it. */
  tips?: boolean;
}

const NO_PINS: Pin[] = [];
const NO_FIGURES: FigureSpec[] = [];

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
  cls: string;
  content: React.ReactNode;
  /** Placed by TipPlacer beside its part, not on it. */
  beside?: boolean;
}

/**
 * Projects labels onto the overlay every frame. Plain DOM nodes positioned from here, rather than
 * one React root per label, so labels survive the canvas suspending and remounting its children.
 */
function LabelProjector({
  labels, nodes, live,
}: {
  labels: SceneLabel[];
  nodes: MutableRefObject<Map<string, HTMLDivElement>>;
  live: MutableRefObject<LiveState>;
}) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    camera.updateMatrixWorld(); // the camera may have moved earlier in this frame
    for (const l of labels) {
      if (l.beside) continue;
      const el = nodes.current.get(l.key);
      if (!el) continue;
      const p = l.part ? live.current.position.get(l.part) : l.pos;
      if (!p) continue;
      v.copy(p);
      if (l.part) v.y += live.current.lift;
      v.project(camera);
      const behind = v.z > 1 || v.z < -1;
      const x = ((v.x + 1) / 2) * size.width;
      const y = ((1 - v.y) / 2) * size.height;
      el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`;
      el.style.visibility = behind ? "hidden" : "visible";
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
  bounds, command, frameKey, instant, insetTop, insetBottom, eye,
}: {
  bounds: THREE.Box3;
  command: CameraCommand;
  frameKey: string;
  instant: boolean;
  insetTop: number;
  insetBottom: number;
  eye: EyeView | null;
}) {
  const camera = useThree((s) => s.camera) as THREE.PerspectiveCamera;
  const controls = useThree((s) => s.controls) as unknown as OrbitControlsImpl | null;
  const size = useThree((s) => s.size);
  const invalidate = useThree((s) => s.invalidate);
  const move = useRef<Move | null>(null);
  const placed = useRef(false);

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
      dur: dir ? 0.85 : 0.6,
    };
    invalidate();
  };
  const goRef = useRef(go);
  goRef.current = go;

  // Presets and resets.
  useEffect(() => {
    if (!controls) return;
    goRef.current(PRESET_DIRS[command.preset], !placed.current || instant);
    placed.current = true;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [command.n, command.preset, controls]);

  // The room changed size or the piece moved in it: stand in the new spot.
  const eyeKey = eye ? [eye.pos.x, eye.pos.y, eye.pos.z, eye.target.x, eye.target.y, eye.target.z].map((v) => v.toFixed(3)).join(",") : "";
  const lastEye = useRef(eyeKey);
  useEffect(() => {
    if (lastEye.current === eyeKey) return;
    lastEye.current = eyeKey;
    if (inRoom && placed.current) goRef.current(null, instant);
  }, [eyeKey, inRoom, instant]);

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
  useEffect(() => {
    if (lastKey.current === frameKey) return;
    lastKey.current = frameKey;
    goRef.current(null, instant);
  }, [frameKey, instant]);

  // Size changes (of the model or of the canvas, as when a side pane opens): only when the model
  // no longer fits, after the sliders settle.
  useEffect(() => {
    if (!placed.current) return;
    const t = window.setTimeout(() => goRef.current(null, false, true), 380);
    return () => window.clearTimeout(t);
  }, [bounds, insetTop, insetBottom, size.width, size.height]);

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
    const stop = () => (move.current = null);
    controls.addEventListener("start", stop);
    return () => controls.removeEventListener("start", stop);
  }, [controls]);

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
    insetTop = 0, insetBottom = 0, pins = NO_PINS, figures = NO_FIGURES, room = null, editableDims = "", onDimEdit,
    tips = false,
  },
  ref,
) {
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

  const assembled = view.explode < 0.05;
  const showDims = dims && assembled;
  const ghost = useMemo(() => ghostFor(result, product), [result, product]);
  const showGhost = pair && assembled && view.show === null && ghost !== null;
  const mattress = result.layout?.mattress;
  const specs = useMemo(() => (showDims ? dimSpecs(result, product) : []), [result, product, showDims]);
  const showFigures = assembled && view.show === null && figures.length > 0;
  // The parent builds a new list each render: key on its content so the camera does not re-frame.
  const figureKey = figures.map((f) => `${f.kind}:${f.height}:${f.label}`).join("|");
  const placed = useMemo(
    () => (showFigures ? placeFigures(figures, (result.dimensions.length_mm * M) / 2, (result.dimensions.width_mm * M) / 2) : []),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [showFigures, figureKey, result.dimensions.length_mm, result.dimensions.width_mm],
  );

  // What the camera frames: every part where it will be at the target explode, plus overlays.
  const bounds = useMemo(() => {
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
    for (const f of placed) {
      const top = figureTop(f).y;
      box.union(
        new THREE.Box3(new THREE.Vector3(f.x - f.size[0] / 2, 0, f.z - f.size[1] / 2), new THREE.Vector3(f.x + f.size[0] / 2, top, f.z + f.size[1] / 2)),
      );
    }
    box.min.y = Math.min(box.min.y, 0);
    return box;
  }, [result.parts, view.explode, showDims, showGhost, ghost, placed]);

  const reach = useMemo(() => {
    let r = 0;
    for (let i = 0; i < 8; i++) {
      const c = new THREE.Vector3(i & 1 ? bounds.max.x : bounds.min.x, i & 2 ? bounds.max.y : bounds.min.y, i & 4 ? bounds.max.z : bounds.min.z);
      r = Math.max(r, c.length());
    }
    return r + 0.2;
  }, [bounds]);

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
    if (showGhost && ghost) {
      const [x, , z] = ghost.origin;
      out.push({ key: "ghost", pos: new THREE.Vector3(x, ghost.height + 0.045, z), cls: "dim seat", content: ghost.label });
    }
    for (const f of placed) {
      out.push({ key: `figure-${f.kind}`, pos: figureTop(f), cls: "dim figure", content: f.label });
    }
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
    const h = tip ? partsById.get(tip) : undefined;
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
  }, [specs, showGhost, ghost, placed, view.labels, view.focus, tip, partsById, pins, editableDims]);
  const labelNodes = useRef(new Map<string, HTMLDivElement>());
  const wallZ = !showRoom && wallMode(product) !== "none" ? -(result.dimensions.width_mm * M) / 2 : null;
  const span = Math.max(bounds.max.x - bounds.min.x, bounds.max.z - bounds.min.z);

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
        camera={{ fov: 32, near: 0.05, far: 60, position: [1.2, 1.1, 1.6] }}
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
          <Redraw deps={[result, view, dims, pair, hovered, selected, labels, insetTop, insetBottom, camera, frameKey, stale, room]} />
        )}
        <Snapshotter handle={snap} />
        <ThumbStudio connections={connections} />
        <ManualStudio connections={connections} />
        <OrbitControls
          makeDefault
          enableDamping
          dampingFactor={0.09}
          minDistance={0.35}
          maxDistance={14}
          maxPolarAngle={Math.PI * 0.495}
        />
        <CameraDirector
          bounds={bounds}
          command={camera}
          frameKey={frameKey}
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
        />
        {showDims && <Dimensions specs={specs} />}
        {showGhost && ghost && <GhostFurniture g={ghost} />}
        {mattress && assembled && view.show === null && <Mattress m={mattress} />}
        {placed.length > 0 && <Figures figures={placed} />}
        {wallZ !== null && (
          <Wall z={wallZ} width={Math.max(4, result.dimensions.length_mm * M * 5)} height={Math.max(2.6, footprint.max.y * 1.8)} />
        )}
        {frame && room && <Room look={room} frame={frame} />}
        <LabelProjector labels={labels} nodes={labelNodes} live={live} />
        {tip && partsById.has(tip) && <TipPlacer part={tip} labelKey={`tip-${tip}`} nodes={labelNodes} anchor={tipAnchor} />}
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
    </div>
  );
});
