import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { toCreasedNormals } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import type { Axis, CatalogInfo, ModelResult, MoverData, Outline, PartData, Vec3 } from "../types";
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
  openOne?: Set<string>; // movers opened one by one (a right-click on a door): open while assembled
  play?: boolean; // open and close them again and again, one after another, to show how they move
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
export function partGeometry(p: PartData, radiusMm: number): { geom: THREE.BufferGeometry; rot: THREE.Euler } {
  if (p.outline) return shapedGeometry(p, p.outline, radiusMm);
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

/**
 * How a part's own geometry is turned in the piece. A turned part (a leg in a ring, an apron between two of
 * them) turns about three.js Y, the API's z: counter-clockwise seen from above is a positive turn about +Y.
 */
export const partTurn = (p: PartData, rot: THREE.Euler) =>
  new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), ((p.yaw_deg ?? 0) * Math.PI) / 180)
    .multiply(new THREE.Quaternion().setFromEuler(rot));

/** A world axis (API frame) as a three.js unit vector. */
const AXIS_THREE: Record<Axis, THREE.Vector3> = {
  x: new THREE.Vector3(1, 0, 0),
  y: new THREE.Vector3(0, 0, -1),
  z: new THREE.Vector3(0, 1, 0),
};

/** A rectangle with rounded corners as a path (mm); a radius near 0 gives sharp corners. */
function roundedRect(path: THREE.Path, x: number, y: number, w: number, h: number, r: number) {
  r = Math.min(r, w / 2, h / 2);
  if (r < 0.05) {
    path.moveTo(x, y);
    path.lineTo(x + w, y);
    path.lineTo(x + w, y + h);
    path.lineTo(x, y + h);
    path.lineTo(x, y);
    return;
  }
  path.moveTo(x + r, y);
  path.lineTo(x + w - r, y);
  path.absarc(x + w - r, y + r, r, -Math.PI / 2, 0, false);
  path.lineTo(x + w, y + h - r);
  path.absarc(x + w - r, y + h - r, r, 0, Math.PI / 2, false);
  path.lineTo(x + r, y + h);
  path.absarc(x + r, y + h - r, r, Math.PI / 2, Math.PI, false);
  path.lineTo(x, y + r);
  path.absarc(x + r, y + r, r, Math.PI, 1.5 * Math.PI, false);
}

/**
 * A board that is not a plain rectangle (round, oval, rounded corners) or has openings: its outline
 * extruded through the thickness, with the arrises rounded like every other part.
 *
 * Built in a local frame with X along the grain, Y through the thickness and Z = X × Y across the width,
 * in millimetres (so creased normals can tell the 3 mm round-over from the face), then scaled to metres.
 * Caps and edges where the grain runs along the edge take the face texture; edges the grain runs into
 * (the ends of a round top) take the end grain.
 */
function shapedGeometry(p: PartData, o: Outline, radiusMm: number): { geom: THREE.BufferGeometry; rot: THREE.Euler } {
  const [ga, wa, ta] = p.axes ?? [p.grain, p.grain === "x" ? "y" : "x", "z"];
  const X = AXIS_THREE[ga].clone();
  const Y = AXIS_THREE[ta].clone();
  const Z = new THREE.Vector3().crossVectors(X, Y);
  const sgnV = Z.dot(AXIS_THREE[wa]) >= 0 ? 1 : -1; // local Z runs along +width (1) or against it (-1)
  const L = p.length_mm;
  const Wd = p.width_mm;
  const T = p.thickness_mm;
  const a = L / 2;
  const b = Wd / 2;

  // Shape coordinates: sx along the length, sy across the width; local Z = -sy after the turn below.
  const shape = new THREE.Shape();
  if (o.shape === "round" || o.shape === "oval") shape.absellipse(0, 0, a, b, 0, Math.PI * 2, false, 0);
  else roundedRect(shape, -a, -b, L, Wd, Math.max(o.shape === "rounded" ? o.corner_radius_mm : 0, radiusMm));
  for (const c of o.cutouts) {
    const hole = new THREE.Path();
    const cu = c.u;
    const cv = -sgnV * c.v;
    if (c.shape === "round") hole.absarc(cu, cv, c.length_mm / 2, 0, Math.PI * 2, true);
    else roundedRect(hole, cu - c.length_mm / 2, cv - c.width_mm / 2, c.length_mm, c.width_mm, c.corner_radius_mm);
    shape.holes.push(hole);
  }
  const bev = Math.max(0, Math.min(radiusMm, T / 2 - 0.5));
  let geom: THREE.BufferGeometry = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(0.1, T - 2 * bev),
    bevelEnabled: bev > 0.05,
    bevelThickness: bev,
    bevelSize: bev,
    bevelOffset: -bev,
    bevelSegments: 2,
    curveSegments: 32,
  });
  geom.translate(0, 0, -(T - 2 * bev) / 2);
  geom.rotateX(-Math.PI / 2); // (sx, sy, through) -> (sx, through, -sy)
  if (geom.index) geom = geom.toNonIndexed();

  // UVs, and the sides sorted into face grain (0) and end grain (1) by which way each triangle faces.
  const form = woodForm(p.stock_category);
  const W = texWidth(form);
  const pieces = pieceCentres(p.species, form);
  const h = hashId(p.id);
  const across = form === "panel" ? ((h >>> 8) % 1000) / 1000 : pieces[h % pieces.length];
  const edgeV = pieces[(h + 7) % pieces.length];
  const ou = -a / 1000 / TEX_LENGTH_M;
  const pos = geom.attributes.position;
  const sides = geom.groups.find((g) => g.materialIndex === 1);
  const tris = pos.count / 3;
  const end: boolean[] = new Array(tris).fill(false);
  const A = new THREE.Vector3();
  const B = new THREE.Vector3();
  const C = new THREE.Vector3();
  const n = new THREE.Vector3();
  for (let t = 0; t < tris; t++) {
    const inSides = !!sides && t * 3 >= sides.start && t * 3 < sides.start + sides.count;
    if (!inSides) continue;
    A.fromBufferAttribute(pos, 3 * t);
    B.fromBufferAttribute(pos, 3 * t + 1);
    C.fromBufferAttribute(pos, 3 * t + 2);
    n.subVectors(C, B).cross(A.clone().sub(B)).normalize();
    end[t] = Math.abs(n.x) > 0.72 && Math.abs(n.y) < 0.6;
  }
  const order = [...Array(tris).keys()].sort((i, j) => Number(end[i]) - Number(end[j]));
  const firstEnd = order.findIndex((t) => end[t]);
  const posOut = new Float32Array(tris * 9);
  const uvOut = new Float32Array(tris * 6);
  order.forEach((t, k) => {
    for (let c = 0; c < 3; c++) {
      const i = 3 * t + c;
      const x = pos.getX(i);
      const y = pos.getY(i);
      const z = pos.getZ(i);
      posOut.set([x, y, z], (3 * k + c) * 3);
      const isCap = !sides || t * 3 < sides.start || t * 3 >= sides.start + sides.count;
      let u: number;
      let v: number;
      if (end[t]) {
        u = across + z / 1000 / W;
        v = 0.5 + y / 1000 / END_V_M;
      } else if (isCap) {
        u = ou + x / 1000 / TEX_LENGTH_M;
        v = across + z / 1000 / W;
      } else {
        u = ou + x / 1000 / TEX_LENGTH_M;
        v = edgeV + y / 1000 / W;
      }
      uvOut.set([u, v], (3 * k + c) * 2);
    }
  });
  const out = new THREE.BufferGeometry();
  out.setAttribute("position", new THREE.BufferAttribute(posOut, 3));
  out.setAttribute("uv", new THREE.BufferAttribute(uvOut, 2));
  const nFace = firstEnd < 0 ? tris : firstEnd;
  out.addGroup(0, nFace * 3, 0);
  if (nFace < tris) out.addGroup(nFace * 3, (tris - nFace) * 3, 1);
  geom.dispose();
  const creased = toCreasedNormals(out, (50 * Math.PI) / 180);
  creased.scale(M, M, M);
  const rot = new THREE.Euler().setFromRotationMatrix(new THREE.Matrix4().makeBasis(X, Y, Z));
  return { geom: creased, rot };
}

/** A finger held still this long on a part opens its menu, as a right-click does with a mouse (ms). */
const LONG_PRESS = 520;

/** Where a part was right-clicked or long-pressed: page coordinates and the point on the part (world). */
export interface PartMenuAt {
  part: string;
  x: number;
  y: number;
  point: THREE.Vector3;
}

function PartMesh({
  part, radiusMm, paint, live, view, hovered, selected, onHover, onSelect, onMenu, onFly,
}: {
  part: PartData;
  radiusMm: number;
  /** A paint colour that covers the wood (the chosen finish), or null for oiled wood. */
  paint: string | null;
  live: MutableRefObject<LiveState>;
  view: ViewState;
  hovered: boolean;
  selected: boolean;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
  onMenu?: (at: PartMenuAt) => void;
  onFly?: (point: THREE.Vector3) => void;
}) {
  const ref = useRef<THREE.Mesh>(null);
  // a finger held still on the part: its menu, and the tap that ends the press does not also select it
  const press = useRef<{ t: number; x: number; y: number; fired: boolean } | null>(null);
  useEffect(() => () => {
    if (press.current) window.clearTimeout(press.current.t);
  }, []);
  const sizeKey = part.size.join(",");
  const outlineKey = part.outline ? JSON.stringify(part.outline) : "";
  const { geom, rot } = useMemo(
    () => partGeometry(part, radiusMm),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sizeKey, outlineKey, part.grain, part.id, part.species, part.stock_category, radiusMm],
  );
  useEffect(() => () => geom.dispose(), [geom]);
  // eslint-disable-next-line react-hooks/exhaustive-deps
  const baseQ = useMemo(() => partTurn(part, rot), [rot, part.yaw_deg]);
  const baseRot = useMemo(() => new THREE.Euler().setFromQuaternion(baseQ), [baseQ]);

  const gl = useThree((s) => s.gl);
  const form = woodForm(part.stock_category);
  const materials = useMemo(() => woodMaterials(part.species, form, gl, paint), [part.species, form, gl, paint]);
  useEffect(() => () => materials.forEach((m) => m.dispose()), [materials]);
  // the colour the highlights start from: the paint, or white so the wood's own map shows unchanged
  const base = useMemo(() => (paint ? new THREE.Color(paint) : WHITE), [paint]);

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
      m.color.copy(base).lerp(tint, mix);
      m.emissive.copy(tint).multiplyScalar(glow);
    }
  });

  return (
    <mesh
      ref={ref}
      geometry={geom}
      material={materials}
      rotation={baseRot}
      position={toThree(part.center)}
      userData={{ part: part.id }}
      castShadow={!ghost}
      receiveShadow
      onPointerOver={(e: ThreeEvent<PointerEvent>) => {
        if (ghost) return;
        e.stopPropagation();
        onHover(part.id);
      }}
      onPointerOut={() => onHover(null)}
      onPointerDown={(e: ThreeEvent<PointerEvent>) => {
        if (ghost || !onMenu || e.pointerType !== "touch") return;
        e.stopPropagation();
        const { clientX: x, clientY: y } = e.nativeEvent;
        const point = e.point.clone();
        if (press.current) window.clearTimeout(press.current.t);
        const p = { x, y, fired: false, t: 0 };
        p.t = window.setTimeout(() => {
          p.fired = true;
          onMenu({ part: part.id, x, y, point });
        }, LONG_PRESS);
        press.current = p;
        const cancel = (ev: PointerEvent) => {
          if (ev.type === "pointermove" && Math.hypot(ev.clientX - x, ev.clientY - y) < 9) return;
          window.clearTimeout(p.t);
          window.removeEventListener("pointermove", cancel);
          window.removeEventListener("pointerup", cancel);
          window.removeEventListener("pointercancel", cancel);
        };
        window.addEventListener("pointermove", cancel);
        window.addEventListener("pointerup", cancel);
        window.addEventListener("pointercancel", cancel);
      }}
      onClick={(e: ThreeEvent<MouseEvent>) => {
        if (ghost || e.delta > 6) return; // a drag that turned the view is not a click on the part
        e.stopPropagation();
        if (press.current?.fired) {
          press.current = null;
          return;
        }
        onSelect(part.id);
      }}
      onContextMenu={(e: ThreeEvent<MouseEvent>) => {
        if (ghost || !onMenu) return;
        e.stopPropagation();
        e.nativeEvent.preventDefault();
        if (e.delta > 6) return; // the end of a right-drag that moved the view
        onMenu({ part: part.id, x: e.nativeEvent.clientX, y: e.nativeEvent.clientY, point: e.point.clone() });
      }}
      onDoubleClick={(e: ThreeEvent<MouseEvent>) => {
        if (ghost || !onFly) return;
        e.stopPropagation();
        onFly(e.point.clone());
      }}
    />
  );
}

const easeInOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
const DURATION = 1.05; // seconds for one explode or assemble move
const OPEN_DURATION = 0.9; // seconds to open or close one drawer, door or flap
const OPEN_STAGGER = 0.16; // seconds between one front starting to move and the next
/** The motion loop: open, stay open, close, stay closed (seconds). */
const LOOP = { open: 1.2, hold: 1.1, close: 1.0, rest: 0.8 };
const LOOP_LEN = LOOP.open + LOOP.hold + LOOP.close + LOOP.rest;

/** How far open a front is at time `t` of the motion loop (it starts opening at 0). */
function loopAt(t: number): number {
  const u = ((t % LOOP_LEN) + LOOP_LEN) % LOOP_LEN;
  if (u < LOOP.open) return easeInOutCubic(u / LOOP.open);
  if (u < LOOP.open + LOOP.hold) return 1;
  if (u < LOOP.open + LOOP.hold + LOOP.close) return 1 - easeInOutCubic((u - LOOP.open - LOOP.hold) / LOOP.close);
  return 0;
}

interface Opening {
  from: number;
  to: number;
  t: number;
  now: number;
  wait: number; // seconds before this front starts its move
}
const STAGGER = 0.38; // share of the move spent starting parts one after another

/**
 * Explode and assemble with a stagger: when taking apart, parts that travel furthest leave first;
 * when putting together, the closest parts land first, like the real build. Joints follow the mean
 * of their parts.
 */
function useExplode(result: ModelResult, view: ViewState, live: MutableRefObject<LiveState>) {
  const invalidate = useThree((s) => s.invalidate);
  const state = useRef({ from: new Map<string, number>(), to: 0, t: 1 });
  const openTarget = view.explode > 0.05 ? 0 : (view.open ?? 0);
  const oneKey = view.explode > 0.05 || !view.openOne ? "" : [...view.openOne].sort().join(",");
  const play = !!view.play && view.explode <= 0.05 && !view.instant;
  // fronts move one after another: top to bottom, then left to right, like a hand going along them
  const movers = useMemo(() => {
    const at = new Map(result.parts.map((p) => [p.id, p.center]));
    const key = (m: MoverData) => {
      const cs = m.parts.map((id) => at.get(id)).filter((c): c is Vec3 => !!c);
      const mean = (k: number) => (cs.length ? cs.reduce((a, c) => a + c[k], 0) / cs.length : 0);
      return { z: Math.round(mean(2) / 60), x: mean(0) };
    };
    return [...(result.movers ?? [])]
      .map((m) => ({ m, k: key(m) }))
      .sort((a, b) => b.k.z - a.k.z || a.k.x - b.k.x)
      .map(({ m }) => m);
  }, [result.movers, result.parts]);
  const opening = useRef(new Map<string, Opening>());
  const loop = useRef({ t: 0, on: false });
  const stagger = movers.length > 1 ? Math.min(OPEN_STAGGER, (LOOP.hold * 0.8) / (movers.length - 1)) : 0;
  const byMover = useMemo(() => {
    const parts = new Map<string, MoverData>();
    for (const m of movers) for (const id of [...m.parts, ...m.joints]) parts.set(id, m);
    return parts;
  }, [movers]);
  const lastTarget = useRef(openTarget);
  useEffect(() => {
    const all = opening.current;
    const n = movers.length;
    const one = new Set(oneKey ? oneKey.split(",") : []);
    // the toggle for every front moves them one after another; a single front opened by hand goes at once
    const together = lastTarget.current !== openTarget;
    lastTarget.current = openTarget;
    movers.forEach((m, i) => {
      const o = all.get(m.id) ?? { from: 0, to: 0, t: 1, now: 0, wait: 0 };
      all.set(m.id, o);
      const to = openTarget > 0 || one.has(m.id) ? 1 : 0;
      if (o.to === to && !view.instant) return;
      o.from = o.now;
      o.to = to;
      o.t = view.instant ? 1 : 0;
      // opening starts at the first front, closing at the last, so the motion runs along and back
      o.wait = view.instant || o.from === o.to || !together ? 0 : (to > o.from ? i : n - 1 - i) * stagger;
      if (view.instant) o.now = o.to;
    });
    invalidate();
  }, [openTarget, oneKey, view.instant, movers, stagger, invalidate]);
  useEffect(() => {
    const l = loop.current;
    if (play) {
      // start where the fronts are: closing first if they stand open, else opening
      const open = movers.some((m) => (opening.current.get(m.id)?.now ?? 0) > 0.5);
      l.t = open ? LOOP.open + LOOP.hold : 0;
      l.on = true;
    } else if (l.on) {
      // stop: every front goes from where it is to the view's target
      l.on = false;
      const one = new Set(oneKey ? oneKey.split(",") : []);
      for (const [id, o] of opening.current) {
        o.from = o.now;
        o.to = openTarget > 0 || one.has(id) ? 1 : 0;
        o.t = 0;
        o.wait = 0;
      }
    }
    invalidate();
  }, [play]); // eslint-disable-line react-hooks/exhaustive-deps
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
    const step = Math.min(dt, 0.1);
    const l = loop.current;
    if (l.on) l.t += step;
    let moving = l.on;
    if (!live.current.moved) live.current.moved = new Map();
    const moved = live.current.moved;
    moved.clear();
    const poses = new Map<string, Moved>();
    movers.forEach((m, i) => {
      const o = opening.current.get(m.id);
      if (!o) return;
      if (l.on) o.now = loopAt(l.t - i * stagger);
      else if (o.wait > 0) {
        o.wait -= step;
        moving = true;
      } else {
        if (o.t < 1) {
          o.t = Math.min(1, o.t + step / OPEN_DURATION);
          moving = true;
        }
        o.now = o.from + (o.to - o.from) * easeInOutCubic(o.t);
      }
      if (o.now > 1e-4) poses.set(m.id, moverPose(m, o.now));
    });
    for (const [id, m] of byMover) {
      const pose = poses.get(m.id);
      if (pose) moved.set(id, pose);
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
    if (s.t < 1 || moving) invalidate();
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
  result, view, hovered, selected, onHover, onSelect, live, connections, guides, onMenu, onFly,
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
  onMenu?: (at: PartMenuAt) => void;
  onFly?: (point: THREE.Vector3) => void;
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
          paint={result.finish?.colour ?? null}
          live={live}
          view={view}
          hovered={hovered === p.id}
          selected={selected === p.id}
          onHover={onHover}
          onSelect={onSelect}
          onMenu={onMenu}
          onFly={onFly}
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
