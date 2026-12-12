import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import type { CatalogInfo, ModelResult, MoverData, PartData, Vec3 } from "../types";
import { JointGlyph } from "./Joints";
import { END_V_M, TEX_LENGTH_M, pieceCentres, texWidth, woodForm, woodMaterials } from "./wood";

export const M = 0.001;
/** API coordinates are mm, z up, front is -y; three.js is metres, y up, front is +z. */
export const toThree = (v: Vec3): THREE.Vector3 => new THREE.Vector3(v[0] * M, v[2] * M, -v[1] * M);
/** A part's extents along three.js X, Y, Z. */
export const extents = (p: PartData): THREE.Vector3 => new THREE.Vector3(p.size[0] * M, p.size[2] * M, p.size[1] * M);

const HOVER = new THREE.Color("#ffb547");
const SELECT = new THREE.Color("#5fb38f");
const FOCUS = new THREE.Color("#ffb547");
const FAIL = new THREE.Color("#e2483a");
const WHITE = new THREE.Color("#ffffff");

export interface ViewState {
  explode: number; // target 0..1
  instant: boolean; // jump instead of animating (used when capturing manual images)
  show: Set<string> | null; // parts drawn solid; others become ghosts. null = all
  focus: Set<string>;
  fail: Set<string>; // parts named by a failing check, drawn in red
  joints: Set<string> | null; // hardware drawn; null = all
  labels: boolean;
  open?: number; // drawers, doors and flaps: target 0 closed .. 1 open (only when assembled)
  group?: Set<string>; // parts a change to the selected part would also touch (the other legs)
}

/** Live positions and explode factors, written once per frame before anything reads them. */
export interface LiveState {
  factor: Map<string, number>;
  position: Map<string, THREE.Vector3>;
  /** How far the whole model is raised so exploded parts never sink through the floor. */
  lift: number;
  /** Parts and joints on an open drawer, door or flap: turn `q` about `pivot`, then move by `offset`. */
  moved?: Map<string, Moved>;
}

export interface Moved {
  q: THREE.Quaternion;
  pivot: THREE.Vector3;
  offset: THREE.Vector3;
}

/** A direction in the API frame (z up, front is -y) as a three.js unit vector. */
const dirThree = (v: Vec3) => new THREE.Vector3(v[0], v[2], -v[1]).normalize();

/** Where a mover's parts are when it is open by `o` (0..1). */
export function moverPose(m: MoverData, o: number, out?: Moved): Moved {
  const r = out ?? { q: new THREE.Quaternion(), pivot: new THREE.Vector3(), offset: new THREE.Vector3() };
  const axis = dirThree(m.axis);
  if (m.kind === "slide") {
    r.q.identity();
    r.pivot.set(0, 0, 0);
    r.offset.copy(axis).multiplyScalar(m.travel_mm * M * o);
  } else {
    r.q.setFromAxisAngle(axis, ((m.angle_deg * Math.PI) / 180) * o);
    r.pivot.copy(toThree(m.origin));
    r.offset.set(0, 0, 0);
  }
  return r;
}

/** Apply a pose to a point in place. */
export function applyPose(v: THREE.Vector3, p: Moved) {
  return v.sub(p.pivot).applyQuaternion(p.q).add(p.pivot).add(p.offset);
}

function hashId(id: string) {
  let h = 0;
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return h;
}

/**
 * A rounded box with local X along the grain. Box faces come in groups +X, -X, +Y, -Y, +Z, -Z:
 * the two X faces are end grain (material 1), the rest face grain (material 0). UVs are planar in
 * metres, so every part shows the grain at true scale:
 * - the broad faces (normal to the thinnest axis) run across the lamellae, as the glued panel does;
 * - the narrow edges each sit inside one lamella (or one log for planed timber), with no glue line;
 * - the end grain uses the same lamellae across, and the +X end starts the face texture, so its
 *   rings meet the face's rings at that arris.
 */
function partGeometry(p: PartData, radiusMm: number): { geom: THREE.BufferGeometry; rot: THREE.Euler } {
  const e = extents(p);
  let dims: [number, number, number];
  let rot = new THREE.Euler();
  if (p.grain === "z") {
    dims = [e.y, e.x, e.z];
    rot = new THREE.Euler(0, 0, Math.PI / 2);
  } else if (p.grain === "y") {
    dims = [e.z, e.y, e.x];
    rot = new THREE.Euler(0, Math.PI / 2, 0);
  } else {
    dims = [e.x, e.y, e.z];
  }
  const r = Math.min(radiusMm * M, Math.min(...dims) / 2 - 0.0005);
  const geom = new RoundedBoxGeometry(dims[0], dims[1], dims[2], 3, Math.max(r, 0.0002));

  const form = woodForm(p.stock_category);
  const W = texWidth(form);
  const pieces = pieceCentres(p.species, form);
  const h = hashId(p.id);
  const piece = (k: number) => pieces[(h + k * 7) % pieces.length];
  const ou = -dims[0] / 2 / TEX_LENGTH_M; // +X end at u = 0
  // Panels: the broad face crosses the lamellae from a random start; timber: each face in one log.
  const across = form === "panel" ? ((h >>> 8) % 1000) / 1000 : piece(0);
  const thinY = dims[1] <= dims[2];

  const pos = geom.attributes.position;
  const uv = geom.attributes.uv;
  const index = geom.index; // RoundedBoxGeometry is non-indexed: groups count vertices
  for (const g of geom.groups) {
    let lo = g.start;
    let hi = g.start + g.count - 1;
    if (index) {
      lo = Infinity;
      hi = -Infinity;
      for (let k = g.start; k < g.start + g.count; k++) {
        const v = index.getX(k);
        if (v < lo) lo = v;
        if (v > hi) hi = v;
      }
    }
    const mi = g.materialIndex ?? 2;
    const normalY = mi === 2 || mi === 3;
    const broad = mi > 1 && normalY === thinY;
    for (let i = lo; i <= hi; i++) {
      const x = pos.getX(i);
      const y = pos.getY(i);
      const z = pos.getZ(i);
      const wide = thinY ? z : y; // coordinate across the width
      const thin = thinY ? y : z; // coordinate through the thickness
      if (mi <= 1) uv.setXY(i, across + wide / W, 0.5 + thin / END_V_M);
      else if (broad) uv.setXY(i, ou + x / TEX_LENGTH_M, (form === "panel" || mi % 2 === 0 ? across : piece(mi)) + wide / W);
      else uv.setXY(i, ou + x / TEX_LENGTH_M, piece(mi) + thin / W);
    }
    g.materialIndex = mi <= 1 ? 1 : 0;
  }
  uv.needsUpdate = true;
  return { geom, rot };
}

function PartMesh({
  part, radiusMm, live, view, hovered, selected, onHover, onSelect,
}: {
  part: PartData;
  radiusMm: number;
  live: MutableRefObject<LiveState>;
  view: ViewState;
  hovered: boolean;
  selected: boolean;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
}) {
  const ref = useRef<THREE.Mesh>(null);
  const sizeKey = part.size.join(",");
  const { geom, rot } = useMemo(
    () => partGeometry(part, radiusMm),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sizeKey, part.grain, part.id, part.species, part.stock_category, radiusMm],
  );
  useEffect(() => () => geom.dispose(), [geom]);
  const baseQ = useMemo(() => new THREE.Quaternion().setFromEuler(rot), [rot]);

  const gl = useThree((s) => s.gl);
  const form = woodForm(part.stock_category);
  const materials = useMemo(() => woodMaterials(part.species, form, gl), [part.species, form, gl]);
  useEffect(() => () => materials.forEach((m) => m.dispose()), [materials]);

  const ghost = view.show !== null && !view.show.has(part.id);
  const focus = view.focus.has(part.id);
  const grouped = !!view.group?.has(part.id);
  const fail = view.fail.has(part.id);
  useEffect(() => {
    for (const m of materials) {
      m.transparent = ghost;
      m.opacity = ghost ? 0.13 : 1;
      m.depthWrite = !ghost;
      m.needsUpdate = true;
    }
  }, [materials, ghost]);

  useFrame(({ clock }) => {
    const mesh = ref.current;
    if (!mesh) return;
    const p = live.current.position.get(part.id);
    if (p) mesh.position.copy(p);
    const moved = live.current.moved?.get(part.id);
    if (moved) mesh.quaternion.copy(moved.q).multiply(baseQ);
    else mesh.quaternion.copy(baseQ);
    // Tint the wood itself (the map is multiplied by the colour) and add a little glow, so the
    // highlight reads under filmic tone mapping on light and dark species alike.
    let tint = WHITE;
    let mix = 0;
    let glow = 0;
    if (hovered) [tint, mix, glow] = [HOVER, 0.32, 0.1];
    else if (selected) [tint, mix, glow] = [SELECT, 0.58, 0.14];
    else if (grouped) [tint, mix, glow] = [SELECT, 0.34, 0.07];
    else if (fail) [tint, mix, glow] = [FAIL, 0.5 + 0.18 * Math.sin(clock.elapsedTime * 3.2), 0.1];
    else if (focus && view.labels) [tint, mix, glow] = [FOCUS, 0.38, 0.08];
    else if (focus) [tint, mix, glow] = [FOCUS, 0.3, 0.05];
    for (const m of materials) {
      m.color.copy(WHITE).lerp(tint, mix);
      m.emissive.copy(tint).multiplyScalar(glow);
    }
  });

  return (
    <mesh
      ref={ref}
      geometry={geom}
      material={materials}
      rotation={rot}
      position={toThree(part.center)}
      castShadow={!ghost}
      receiveShadow
      onPointerOver={(e: ThreeEvent<PointerEvent>) => {
        if (ghost) return;
        e.stopPropagation();
        onHover(part.id);
      }}
      onPointerOut={() => onHover(null)}
      onClick={(e: ThreeEvent<MouseEvent>) => {
        if (ghost || e.delta > 6) return; // a drag that turned the view is not a click on the part
        e.stopPropagation();
        onSelect(part.id);
      }}
    />
  );
}

const easeInOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const DURATION = 1.05; // seconds for one explode or assemble move
const OPEN_DURATION = 0.9; // seconds to open or close the drawers, doors and flaps
const STAGGER = 0.38; // share of the move spent starting parts one after another

/**
 * Explode and assemble with a stagger: when taking apart, parts that travel furthest leave first;
 * when putting together, the closest parts land first, like the real build. Joints follow the mean
 * of their parts.
 */
function useExplode(result: ModelResult, view: ViewState, live: MutableRefObject<LiveState>) {
  const invalidate = useThree((s) => s.invalidate);
  const state = useRef({ from: new Map<string, number>(), to: 0, t: 1 });
  const opening = useRef({ from: 0, to: 0, t: 1, now: 0 });
  const openTarget = view.explode > 0.05 ? 0 : (view.open ?? 0);
  const movers = useMemo(() => result.movers ?? [], [result.movers]);
  const byMover = useMemo(() => {
    const parts = new Map<string, MoverData>();
    for (const m of movers) for (const id of [...m.parts, ...m.joints]) parts.set(id, m);
    return parts;
  }, [movers]);
  useEffect(() => {
    const o = opening.current;
    o.from = o.now;
    o.to = openTarget;
    o.t = view.instant ? 1 : 0;
    invalidate();
  }, [openTarget, view.instant, invalidate]);
  const order = useMemo(() => {
    const mags = result.parts.map((p) => [p.id, Math.hypot(...p.explode)] as const);
    const out = [...mags].sort((a, b) => b[1] - a[1]).map(([id]) => id);
    return { out, back: [...out].reverse() };
  }, [result.parts]);
  const base = useMemo(
    () => new Map(result.parts.map((p) => [p.id, { c: toThree(p.center), e: toThree(p.explode) }])),
    [result.parts],
  );

  // Start a new move from wherever each part is now.
  useEffect(() => {
    const s = state.current;
    const from = new Map<string, number>();
    for (const p of result.parts) from.set(p.id, live.current.factor.get(p.id) ?? view.explode);
    s.from = from;
    s.to = view.explode;
    s.t = view.instant ? 1 : 0;
    invalidate();
  }, [view.explode, view.instant, result.parts, live, invalidate]);

  useFrame((_, dt) => {
    const s = state.current;
    if (s.t < 1) s.t = Math.min(1, s.t + Math.min(dt, 0.1) / DURATION);
    const o = opening.current;
    if (o.t < 1) o.t = Math.min(1, o.t + Math.min(dt, 0.1) / OPEN_DURATION);
    o.now = o.from + (o.to - o.from) * easeInOutCubic(o.t);
    if (!live.current.moved) live.current.moved = new Map();
    const moved = live.current.moved;
    moved.clear();
    if (o.now > 1e-4) {
      const poses = new Map(movers.map((m) => [m.id, moverPose(m, o.now)]));
      for (const [id, m] of byMover) moved.set(id, poses.get(m.id)!);
    }
    let mean = 0;
    let any = false;
    for (const p of result.parts) {
      const from = s.from.get(p.id) ?? s.to;
      const opening = s.to > from;
      const list = opening ? order.out : order.back;
      const rank = list.length > 1 ? list.indexOf(p.id) / (list.length - 1) : 0;
      const local = Math.min(1, Math.max(0, (s.t - rank * STAGGER) / (1 - STAGGER)));
      const f = from + (s.to - from) * easeInOutCubic(local);
      live.current.factor.set(p.id, f);
      const b = base.get(p.id);
      if (b) {
        let v = live.current.position.get(p.id);
        if (!v) live.current.position.set(p.id, (v = new THREE.Vector3()));
        v.copy(b.c).addScaledVector(b.e, f);
        const pose = moved.get(p.id);
        if (pose) applyPose(v, pose);
      }
      mean += f;
      any = true;
    }
    live.current.factor.set("*", any ? mean / result.parts.length : s.to);
    // Parts that explode downwards would sink through the floor: raise the whole model instead.
    let bottom = 0;
    for (const p of result.parts) {
      const v = live.current.position.get(p.id);
      if (v) bottom = Math.min(bottom, v.y - extents(p).y / 2);
    }
    const sink = Math.max(0, -bottom);
    live.current.lift = sink + Math.min(0.012, sink);
    if (s.t < 1 || o.t < 1) invalidate();
  }, -1);
}

/** Dashed lines from where each part sits when built to where it hangs in the exploded view. */
function AssemblyGuides({ result, view, live }: { result: ModelResult; view: ViewState; live: MutableRefObject<LiveState> }) {
  const parts = useMemo(
    () => result.parts.filter((p) => Math.hypot(...p.explode) > 1 && (view.show === null || view.show.has(p.id))),
    [result.parts, view.show],
  );
  const { line, geom } = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(Math.max(1, parts.length) * 6), 3));
    const m = new THREE.LineDashedMaterial({
      color: "#6f7a73", dashSize: 0.014, gapSize: 0.01, transparent: true, opacity: 0.75, depthWrite: false,
    });
    return { line: new THREE.LineSegments(g, m), geom: g };
  }, [parts.length]);
  useEffect(() => () => {
    geom.dispose();
    (line.material as THREE.Material).dispose();
  }, [line, geom]);
  const starts = useMemo(() => parts.map((p) => toThree(p.center)), [parts]);
  useFrame(() => {
    const arr = geom.attributes.position.array as Float32Array;
    let maxF = 0;
    parts.forEach((p, i) => {
      const now = live.current.position.get(p.id) ?? starts[i];
      maxF = Math.max(maxF, live.current.factor.get(p.id) ?? 0);
      arr.set([starts[i].x, starts[i].y, starts[i].z, now.x, now.y, now.z], i * 6);
    });
    geom.attributes.position.needsUpdate = true;
    geom.setDrawRange(0, parts.length * 2);
    geom.computeBoundingSphere();
    line.computeLineDistances();
    line.visible = maxF > 0.08;
    (line.material as THREE.LineDashedMaterial).opacity = Math.min(0.75, maxF * 1.4);
  });
  return <primitive object={line} />;
}

export function Model({
  result, view, hovered, selected, onHover, onSelect, live, connections, guides,
}: {
  result: ModelResult;
  view: ViewState;
  hovered: string | null;
  selected: string | null;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
  live: MutableRefObject<LiveState>;
  connections: CatalogInfo["connections"];
  guides: boolean;
}) {
  useExplode(result, view, live);
  const group = useRef<THREE.Group>(null);
  useFrame(() => {
    if (group.current) group.current.position.y = live.current.lift;
  }, -1);
  const radius = result.edge_radius_mm ?? 3;
  const byId = useMemo(() => new Map(result.parts.map((p) => [p.id, p])), [result.parts]);
  return (
    <group ref={group}>
      {result.parts.map((p) => (
        <PartMesh
          key={p.id}
          part={p}
          radiusMm={radius}
          live={live}
          view={view}
          hovered={hovered === p.id}
          selected={selected === p.id}
          onHover={onHover}
          onSelect={onSelect}
        />
      ))}
      {result.joints
        .filter((j) => view.joints === null || view.joints.has(j.id))
        .map((j) => (
          <JointGlyph key={j.id} joint={j} parts={byId} live={live} params={connections[j.connection]?.params ?? {}} />
        ))}
      {guides && <AssemblyGuides result={result} view={view} live={live} />}
    </group>
  );
}
