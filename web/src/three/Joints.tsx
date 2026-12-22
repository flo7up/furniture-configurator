import { useFrame } from "@react-three/fiber";
import { useMemo, useRef, type MutableRefObject, type ReactNode } from "react";
import * as THREE from "three";
import type { JointData, PartData } from "../types";
import { applyPose, M, toThree, type LiveState } from "./Model";

/**
 * Fittings drawn at their real size. Sizes come from the connection's catalog params, the joint's
 * own params and the parts it joins; nothing here is a part size of its own.
 */

const steel = new THREE.MeshStandardMaterial({ color: "#c9ced3", metalness: 0.75, roughness: 0.32, envMapIntensity: 1.1 });
const darkSteel = new THREE.MeshStandardMaterial({ color: "#5d636a", metalness: 0.6, roughness: 0.45 });
/** The dark inside of a hole cut through a panel. */
const holeShade = new THREE.MeshStandardMaterial({ color: "#2b241e", metalness: 0, roughness: 1 });
const brass = new THREE.MeshStandardMaterial({ color: "#c8a45c", metalness: 0.7, roughness: 0.35 });
const dowelWood = new THREE.MeshStandardMaterial({ color: "#d9bd8c", roughness: 0.8 });
const felt = new THREE.MeshStandardMaterial({ color: "#6a625a", roughness: 1 });
const knobWood = new THREE.MeshStandardMaterial({ color: "#e2c393", roughness: 0.62 });
const runnerSteel = new THREE.MeshStandardMaterial({ color: "#aab0b6", metalness: 0.7, roughness: 0.38 });
const blackMetal = new THREE.MeshStandardMaterial({ color: "#2b2c2e", metalness: 0.5, roughness: 0.48 });
const leather = new THREE.MeshStandardMaterial({ color: "#c49a6c", roughness: 0.82 });
const brushed = new THREE.MeshStandardMaterial({ color: "#c4c8cc", metalness: 0.8, roughness: 0.38, envMapIntensity: 1.1 });

const FINISH: Record<string, THREE.Material> = { wood: knobWood, black: blackMetal, leather, steel: brushed };

const UP = new THREE.Vector3(0, 1, 0);
const num = (v: unknown, fallback: number) => (typeof v === "number" && Number.isFinite(v) ? v : fallback);
const nums = (v: unknown): number[] => (Array.isArray(v) ? v.filter((x): x is number => typeof x === "number") : []);
/** An API-frame vector (mm, z up) as a three.js offset in metres. */
const off = (x: number, y: number, z: number) => new THREE.Vector3(x * M, z * M, -y * M);
/** Thread size from a component id such as hanger-bolt-m8 (mm). */
const metric = (component: string | undefined, fallback: number) => {
  const m = component?.match(/-m(\d+)/);
  return m ? Number(m[1]) : fallback;
};

/** A cylinder between two points. */
function Rod({ a, b, r, mat, seg = 14 }: { a: THREE.Vector3; b: THREE.Vector3; r: number; mat: THREE.Material; seg?: number }) {
  const d = b.clone().sub(a);
  const len = d.length();
  if (len < 1e-6) return null;
  const q = new THREE.Quaternion().setFromUnitVectors(UP, d.normalize());
  return (
    <mesh material={mat} position={a.clone().add(b).multiplyScalar(0.5)} quaternion={q} castShadow>
      <cylinderGeometry args={[r, r, len, seg]} />
    </mesh>
  );
}

/** Rotation whose local X is `x` and local Y is world up (x is horizontal). */
function basis(x: THREE.Vector3): THREE.Quaternion {
  const X = x.clone().setY(0).normalize();
  const Z = new THREE.Vector3().crossVectors(X, UP).normalize();
  return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(X, UP, Z));
}

/** Boxes and rods in a local frame; positions in metres. */
function Local({ q, children }: { q: THREE.Quaternion; children: ReactNode }) {
  return <group quaternion={q}>{children}</group>;
}

function Box({ at, size, mat }: { at: [number, number, number]; size: [number, number, number]; mat: THREE.Material }) {
  return (
    <mesh material={mat} position={at} castShadow>
      <boxGeometry args={size} />
    </mesh>
  );
}

/** A screw head: a short cylinder along local `axis`. */
function Head({ at, axis, r = 0.0035 }: { at: THREE.Vector3; axis: THREE.Vector3; r?: number }) {
  return <Rod a={at} b={at.clone().addScaledVector(axis, 0.0012)} r={r} mat={darkSteel} seg={10} />;
}

/** Slotted angle or anchor angle: an L of two flanges, `a` along local X, `b` down, `w` wide. */
function Angle({ a, b, w, slot, flangeOut }: { a: number; b: number; w: number; slot: boolean; flangeOut: 1 | -1 }) {
  const t = 0.0016;
  const s = flangeOut; // +1: horizontal flange runs along +X (under a top); -1: back from a wall at X = 0
  return (
    <>
      <Box at={[(s * a) / 2, -t / 2, 0]} size={[a, t, w]} mat={steel} />
      <Box at={[(s * t) / 2, -b / 2, 0]} size={[t, b, w]} mat={steel} />
      {slot && <Box at={[s * a * 0.62, -t - 0.0001, 0]} size={[a * 0.42, 0.0004, w * 0.16]} mat={darkSteel} />}
      <Head at={new THREE.Vector3(s * a * 0.3, -t, w * 0.25)} axis={new THREE.Vector3(0, -1, 0)} />
      <Head at={new THREE.Vector3(s * t, -b * 0.55, -w * 0.25)} axis={new THREE.Vector3(s, 0, 0)} />
    </>
  );
}

/** Points (API frame, mm) a joint lists in params.points, relative to the joint's position, in metres. */
function pointsOf(j: JointData): THREE.Vector3[] {
  const pts = (j.params.points as number[][] | undefined) ?? [];
  const P = j.position;
  return pts.filter((q) => q.length === 3).map((q) => off(q[0] - P[0], q[1] - P[1], q[2] - P[2]));
}

/** An API-frame box size (mm along x, y, z) as three.js box args (metres along X, Y, Z). */
const boxArgs = (s: [number, number, number]): [number, number, number] => [s[0] * M, s[2] * M, s[1] * M];

/**
 * Fittings of a part the assistant designed: dowels at each point across the joint, steel angles in the
 * inside corner (flange a on one face, flange b up the other), shelf pins under the board.
 */
function ownBody(j: JointData, params: Record<string, unknown>): ReactNode {
  const pts = pointsOf(j);
  const d3 = toThree(j.direction).normalize();
  if (j.connection === "CN-02") {
    const dd = num(params.dowel_d_mm, 8) * M;
    const len = num(params.dowel_len_mm, 35);
    const depth = (j.params.depth_mm as Record<string, number> | undefined) ?? {};
    const own = num(depth[j.parts[0]], len / 2);
    const other = num(depth[j.parts[1]], len - own);
    return pts.map((c, i) => (
      <Rod key={i} a={c.clone().addScaledVector(d3, -other * M)} b={c.clone().addScaledVector(d3, own * M)} r={dd / 2} mat={dowelWood} />
    ));
  }
  if (j.connection === "CN-20") {
    const r = (num(params.hole_d_mm, 5) / 2) * M;
    const depth = num(params.hole_depth_mm, 12) * M;
    const len = num(params.pin_len_mm, 24) * M;
    return pts.map((c, i) => (
      <Rod key={i} a={c.clone().addScaledVector(d3, -depth)} b={c.clone().addScaledVector(d3, len - depth)} r={r} mat={steel} seg={10} />
    ));
  }
  if (j.connection === "CN-09" || j.connection === "CN-11") {
    const [a, b, w] = nums(params.angle_size_mm).length === 3 ? nums(params.angle_size_mm) : [32, 32, 40];
    const fa = nums(j.params.flange_a);
    const fb = nums(j.params.flange_b);
    if (fa.length !== 3 || fb.length !== 3) return null;
    const t = 1.6;
    const lineAxis = [0, 1, 2].find((k) => !fa[k] && !fb[k]) ?? 0;
    const size = (la: number, lb: number): [number, number, number] => {
      const s: [number, number, number] = [t, t, t];
      for (let k = 0; k < 3; k++) {
        if (k === lineAxis) s[k] = w;
        else if (fa[k]) s[k] = la;
        else if (fb[k]) s[k] = lb;
      }
      return s;
    };
    const flangeA = size(a, t); // a along flange a, the sheet's thickness along flange b
    const flangeB = size(t, b); // the sheet's thickness along flange a, b along flange b
    const offA = off(fa[0] * a / 2 + fb[0] * t / 2, fa[1] * a / 2 + fb[1] * t / 2, fa[2] * a / 2 + fb[2] * t / 2);
    const offB = off(fb[0] * b / 2 + fa[0] * t / 2, fb[1] * b / 2 + fa[1] * t / 2, fb[2] * b / 2 + fa[2] * t / 2);
    return pts.map((c, i) => (
      <group key={i} position={c}>
        <mesh material={steel} position={offA} castShadow>
          <boxGeometry args={boxArgs(flangeA)} />
        </mesh>
        <mesh material={steel} position={offB} castShadow>
          <boxGeometry args={boxArgs(flangeB)} />
        </mesh>
      </group>
    ));
  }
  return null;
}

/**
 * A front's handle in the style the design uses (the connection's params.shape): a knob, a bar on two
 * feet, a leather loop or a finger hole through the front. Bars run along params.axis ("x", "y" or "z").
 */
function handle(j: JointData, d3: THREE.Vector3): ReactNode {
  const p = j.params;
  const shape = String(p.shape ?? "knob");
  const mat = FINISH[String(p.finish ?? "wood")] ?? knobWood;
  // a drawer at an end of a frame has its front along y
  const ax = toThree(p.axis === "z" ? [0, 0, 1] : p.axis === "y" ? [0, 1, 0] : [1, 0, 0]).normalize();
  const proj = num(p.projection_mm, 28) * M;
  if (shape === "hole") {
    const r = (num(p.diameter_mm, 30) / 2) * M;
    const t = num(p.thickness_mm, 20) * M;
    return <Rod a={d3.clone().multiplyScalar(0.0005)} b={d3.clone().multiplyScalar(-t - 0.0004)} r={r} mat={holeShade} seg={28} />;
  }
  if (shape === "bar" || shape === "pull") {
    const len = num(p.length_mm, 136) * M;
    const gap = num(p.spacing_mm, 96) * M;
    const b = num(p.bar_mm, 12) * M;
    if (shape === "bar") {
      const out = d3.clone().multiplyScalar(proj - b / 2);
      return (
        <>
          {[-1, 1].map((s) => {
            const foot = ax.clone().multiplyScalar((s * gap) / 2);
            return <Rod key={s} a={foot} b={foot.clone().add(out)} r={Math.min(b * 0.42, 0.0045)} mat={mat} seg={16} />;
          })}
          <Rod a={ax.clone().multiplyScalar(-len / 2).add(out)} b={ax.clone().multiplyScalar(len / 2).add(out)}
               r={b / 2} mat={mat} seg={20} />
        </>
      );
    }
    // Leather pull: a strap bent into a loop between its two screws, drawn in a frame whose X runs along the
    // handle and Y out of the front; the tube is flattened across to the strap's width.
    const z = new THREE.Vector3().crossVectors(ax, d3).normalize();
    const q = new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(ax, d3, z));
    const r = 0.0016;
    const curve = new THREE.CubicBezierCurve3(
      new THREE.Vector3(-len / 2, 0.0008, 0), new THREE.Vector3(-gap / 2, proj * 1.3, 0),
      new THREE.Vector3(gap / 2, proj * 1.3, 0), new THREE.Vector3(len / 2, 0.0008, 0),
    );
    return (
      <group quaternion={q}>
        <mesh material={leather} scale={[1, 1, b / 2 / r]} castShadow>
          <tubeGeometry args={[curve, 32, r, 8, false]} />
        </mesh>
        {[-1, 1].map((s) => (
          <Rod key={s} a={new THREE.Vector3((s * gap) / 2, 0.0004, 0)} b={new THREE.Vector3((s * gap) / 2, 0.0024, 0)}
               r={0.0032} mat={darkSteel} seg={12} />
        ))}
      </group>
    );
  }
  // Knob: a short neck and a flattened ball, out from the front face.
  const d = num(p.diameter_mm, 40) * M;
  const neck = proj * 0.42;
  return (
    <>
      <Rod a={new THREE.Vector3()} b={d3.clone().multiplyScalar(neck)} r={d * 0.22} mat={mat} seg={20} />
      <mesh
        material={mat}
        position={d3.clone().multiplyScalar(neck + (proj - neck) / 2)}
        quaternion={new THREE.Quaternion().setFromUnitVectors(UP, d3)}
        scale={[1, (proj - neck) / d, 1]}
        castShadow
      >
        <sphereGeometry args={[d / 2, 24, 16]} />
      </mesh>
    </>
  );
}

/** What a joint's fittings look like, round the joint's position. */
export function body(j: JointData, parts: Map<string, PartData>, params: Record<string, unknown>): ReactNode {
  const d3 = toThree(j.direction).normalize();
  if (j.kind === "knob") return handle(j, d3);
  const P = j.position;
  const [pa, pb] = j.parts.map((id) => parts.get(id));
  const hw = (prefix: string) => j.hardware.find((h) => h.component.startsWith(prefix));
  if (j.params.custom || (j.params.flange_a && j.params.points)) return ownBody(j, params);

  switch (j.connection) {
    case "CN-02": {
      // Wooden dowels across the joint line, half in each part.
      const dd = num(params.dowel_d_mm, 8) * M;
      const len = num(params.dowel_len_mm, 35) * M;
      const at: THREE.Vector3[] = [];
      if (pb && nums(j.params.dowels_from_front_mm).length) {
        for (const f of nums(j.params.dowels_from_front_mm)) at.push(off(0, pb.center[1] - pb.size[1] / 2 + f - P[1], 0));
      } else if (pb && nums(j.params.dowels_from_top_mm).length) {
        const top = pb.center[2] + pb.size[2] / 2;
        for (const f of nums(j.params.dowels_from_top_mm)) at.push(off(0, 0, top - f - P[2]));
      } else at.push(new THREE.Vector3());
      return at.map((c, i) => (
        <Rod key={i} a={c.clone().addScaledVector(d3, -len / 2)} b={c.clone().addScaledVector(d3, len / 2)} r={dd / 2} mat={dowelWood} />
      ));
    }
    case "CN-05": {
      // Connector bolt through the end panel into the rail's end, caught by a cross dowel.
      const boltD = metric(hw("connector-bolt")?.component, 6) * M;
      const len = num(params.bolt_len_mm, 100) * M;
      const crossR = (num(params.cross_bore_mm, 10) / 2) * M;
      const crossAt = num(params.cross_from_end_mm, 55) * M;
      const panelT = pa ? Math.abs(pa.size[0] * j.direction[0]) + Math.abs(pa.size[1] * j.direction[1]) : 20;
      const railT = pb ? Math.abs(pb.size[1] * j.direction[0]) + Math.abs(pb.size[0] * j.direction[1]) : 20;
      const across = new THREE.Vector3().crossVectors(d3, UP).normalize();
      const by = num(j.params.bolt_y, P[1]);
      return nums(j.params.bolts_z).map((bz, i) => {
        const c = off(0, by - P[1], bz - P[2]);
        const outer = c.clone().addScaledVector(d3, -panelT * M);
        const cross = c.clone().addScaledVector(d3, crossAt);
        return (
          <group key={i}>
            <Rod a={outer} b={outer.clone().addScaledVector(d3, len)} r={boltD / 2} mat={steel} />
            <Rod a={outer.clone().addScaledVector(d3, -0.0018)} b={outer} r={boltD * 1.25} mat={darkSteel} seg={20} />
            <Rod
              a={cross.clone().addScaledVector(across, (-railT / 2) * M)}
              b={cross.clone().addScaledVector(across, (railT / 2) * M)}
              r={crossR}
              mat={brass}
            />
          </group>
        );
      });
    }
    case "CN-07": {
      // Corner bracket: a lip bent into a kerf on each apron, an arm screwed flat to each apron, the plate
      // across the leg's corner; washer and cap nut on the hanger bolt (the bolt and kerfs: cornerAttached).
      const ends = (j.params.ends as number[][] | undefined) ?? [];
      const tabs = (j.params.tab_ends as number[][] | undefined) ?? [];
      if (ends.length !== 2) return null;
      const h = num(params.bracket_height_mm, 35);
      const t = num(params.plate_thickness_mm, 1.5);
      const lip = num(params.bracket_lip_mm, 6);
      const [a, b] = ends;
      const [ta, tb] = tabs.length === 2 ? tabs : [a, b];
      const inY = -Math.sign(a[1]) || 1; // into the frame from the long apron's inside face
      const inX = -Math.sign(b[0]) || 1;
      const pts: [number, number][] = [
        [a[0], a[1] - inY * lip], [a[0], a[1] + (inY * t) / 2], [ta[0], a[1] + (inY * t) / 2],
        [b[0] + (inX * t) / 2, tb[1]], [b[0] + (inX * t) / 2, b[1]], [b[0] - inX * lip, b[1]],
      ];
      const P2 = (q: [number, number]) => off(q[0] - P[0], q[1] - P[1], 0);
      const segs = pts.slice(1).map((q, i) => {
        const A = P2(pts[i]);
        const B = P2(q);
        const len = A.distanceTo(B) + t * M; // a little longer, so the bends close
        return (
          <group key={i} position={A.clone().add(B).multiplyScalar(0.5)} quaternion={basis(B.clone().sub(A))}>
            <Box at={[0, 0, 0]} size={[len, h * M, t * M]} mat={steel} />
          </group>
        );
      });
      // screws through each arm into its apron, staggered in height
      const per = Math.max(1, Math.round(num(params.screws_per_tab, 2)));
      const screws: ReactNode[] = [];
      for (let k = 1; k <= per; k++) {
        const f = k / (per + 1);
        const dz = ((k % 2 ? 1 : -1) * h * 0.22) * M;
        const ya = a[1] + inY * t;
        const xa = a[0] + (ta[0] - a[0]) * f;
        const xb = b[0] + inX * t;
        const yb = b[1] + (tb[1] - b[1]) * f;
        screws.push(<Head key={`a${k}`} at={P2([xa, ya]).setY(dz)} axis={off(0, inY, 0).normalize()} />);
        screws.push(<Head key={`b${k}`} at={P2([xb, yb]).setY(dz)} axis={off(inX, 0, 0).normalize()} />);
      }
      // washer and cap nut where the bolt comes through the plate's middle
      const mid = P2([(ta[0] + b[0] + (inX * t) / 2) / 2, (a[1] + (inY * t) / 2 + tb[1]) / 2]);
      const outward = d3.clone().negate(); // away from the leg
      const w0 = mid.clone().addScaledVector(outward, (t / 2) * M);
      const w1 = w0.clone().addScaledVector(outward, num(params.washer_mm, 1.6) * M);
      const n1 = w1.clone().addScaledVector(outward, 0.0075);
      const nutQ = new THREE.Quaternion().setFromUnitVectors(UP, outward);
      return (
        <>
          {segs}
          {screws}
          <Rod a={w0} b={w1} r={0.0085} mat={steel} seg={20} />
          <Rod a={w1} b={n1} r={0.0075} mat={brushed} seg={6} />
          <mesh material={brushed} position={n1} quaternion={nutQ} scale={[1, 0.85, 1]} castShadow>
            <sphereGeometry args={[0.0064, 18, 10, 0, Math.PI * 2, 0, Math.PI / 2]} />
          </mesh>
        </>
      );
    }
    case "CN-08": {
      // Mounting plate under the top; the leg's hanger bolt screws into its threaded collar.
      const [pl, pw] = nums(params.plate_size_mm).length === 2 ? nums(params.plate_size_mm) : [140, 80];
      const pt = num(params.plate_thickness_mm, 3) * M;
      const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]];
      return (
        <>
          <Box at={[0, -pt / 2, 0]} size={[pl * M, pt, pw * M]} mat={steel} />
          <Rod a={new THREE.Vector3(0, -pt, 0)} b={new THREE.Vector3(0, -pt - 0.009, 0)} r={0.0085} mat={steel} seg={6} />
          {corners.map(([sx, sz], i) => (
            <Head key={i} at={new THREE.Vector3(sx * pl * M * 0.38, -pt, sz * pw * M * 0.32)} axis={new THREE.Vector3(0, -1, 0)} />
          ))}
        </>
      );
    }
    case "CN-11": {
      const [a, b, w] = nums(params.angle_size_mm).length === 3 ? nums(params.angle_size_mm) : [32, 32, 40];
      return (
        <Local q={basis(d3)}>
          <Angle a={a * M} b={b * M} w={w * M} slot flangeOut={1} />
        </Local>
      );
    }
    case "CN-44": {
      // A clothes rail: a steel tube from one upright to the next, held in a socket at each end.
      const ends = (j.params.ends as number[][] | undefined) ?? [];
      if (ends.length !== 2) return null;
      const r = (num(j.params.d_mm, 25) / 2) * M;
      const [a, b] = ends.map((e) => off(e[0] - P[0], e[1] - P[1], 0));
      const along = b.clone().sub(a).normalize();
      return (
        <>
          <Rod a={a} b={b} r={r} mat={steel} seg={20} />
          <Rod a={a} b={a.clone().addScaledVector(along, 0.012)} r={r * 1.5} mat={darkSteel} seg={20} />
          <Rod a={b} b={b.clone().addScaledVector(along, -0.012)} r={r * 1.5} mat={darkSteel} seg={20} />
        </>
      );
    }
    case "CN-19": {
      const r = (num(params.glide_diameter_mm, 24) / 2) * M;
      return <Rod a={new THREE.Vector3(0, 0, 0)} b={new THREE.Vector3(0, 0.003, 0)} r={r} mat={felt} seg={24} />;
    }
    case "CN-20": {
      const r = (num(params.hole_d_mm, 5) / 2) * M;
      const depth = num(params.hole_depth_mm, 12) * M;
      const len = num(params.pin_len_mm, 24) * M;
      return <Rod a={d3.clone().multiplyScalar(-depth)} b={d3.clone().multiplyScalar(len - depth)} r={r} mat={steel} seg={10} />;
    }
    case "CN-21": {
      const [a, b, w] = nums(params.angle_size_mm).length === 3 ? nums(params.angle_size_mm) : [32, 32, 40];
      return (
        <Local q={basis(d3)}>
          <Angle a={a * M} b={b * M} w={w * M} slot={false} flangeOut={-1} />
        </Local>
      );
    }
    case "CN-46": {
      // Hidden shelf support: a black steel rod from the wall into the hole in the board's back edge.
      const r = (num(params.rod_d_mm, 12) / 2) * M;
      const len = num(j.params.rod_mm, num(params.rod_len_mm, 200)) * M;
      return <Rod a={new THREE.Vector3()} b={d3.clone().multiplyScalar(len)} r={r} mat={blackMetal} seg={16} />;
    }
    case "CN-47": {
      // Pressed-steel bracket: the leg down the wall, the arm under the board, two wall screws in the leg.
      const b = (j.params.bracket ?? {}) as Record<string, unknown>;
      const depth = num(b.depth_mm, 150);
      const h = num(b.height_mm, 200);
      const w = num(b.width_mm, 37);
      const t = num(params.plate_mm, 2);
      const end = num(params.hole_from_end_mm, 25);
      const front = new THREE.Vector3(0, 0, 1);
      return (
        <>
          <mesh material={blackMetal} position={off(0, -t / 2, -h / 2)} castShadow>
            <boxGeometry args={[w * M, h * M, t * M]} />
          </mesh>
          <mesh material={blackMetal} position={off(0, -depth / 2, -t / 2)} castShadow>
            <boxGeometry args={[w * M, t * M, depth * M]} />
          </mesh>
          {[end, h - end].map((z) => (
            <Head key={z} at={off(0, -t, -z)} axis={front} r={0.0045} />
          ))}
        </>
      );
    }
    case "CN-48":
    case "CN-49": {
      // French cleat: the strips are parts of their own. Cabinet hangers: a steel disc pressed into the back of
      // the top rail. Both: one screw through the bottom rail into the wall, its head on the rail's inside.
      const front = new THREE.Vector3(0, 0, 1);
      if (j.params.lock && pa) return <Head at={off(0, -pa.size[1], 0)} axis={front} r={0.0055} />;
      if (j.connection === "CN-49") {
        const r = (num(params.bore_d_mm, 30) / 2) * M;
        return (
          <>
            <Rod a={off(0, 0.3, 0)} b={off(0, -2.5, 0)} r={r} mat={steel} seg={24} />
            <Rod a={off(0, 0.5, 2)} b={off(0, -6, 2)} r={0.003} mat={darkSteel} seg={10} />
          </>
        );
      }
      return null;
    }
    case "CN-25": // wooden runner strips are parts of their own
    case "CN-29": // the lid strips are parts of their own; their screws are hidden
    case "CN-43": // a tray's strips: screwed from below, through the top
    case "CN-01":
      return null; // screws hidden inside the joint
    case "CN-09": {
      // Steel angle in the inside corner where a bearer meets an apron: one flange on each face.
      const [a, , w] = nums(params.angle_size_mm).length === 3 ? nums(params.angle_size_mm) : [32, 32, 40];
      const corner = nums(j.params.corner);
      if (corner.length !== 2) return null;
      const dx = num(j.params.dx, 1);
      const dy = num(j.params.dy, 1);
      const t = 1.6;
      const c = off(corner[0] - P[0], corner[1] - P[1], 0);
      const alongBearer = off(t / 2 * dx, (a / 2) * dy, 0).add(c);
      const alongApron = off((a / 2) * dx, (t / 2) * dy, 0).add(c);
      return (
        <>
          <mesh material={steel} position={alongBearer} castShadow>
            <boxGeometry args={[t * M, w * M, a * M]} />
          </mesh>
          <mesh material={steel} position={alongApron} castShadow>
            <boxGeometry args={[a * M, w * M, t * M]} />
          </mesh>
        </>
      );
    }
    case "CN-22": {
      // Drawer runners: a steel rail along each side of the drawer (drawn on the bearer side).
      const rails = (j.params.rails as number[][] | undefined) ?? [];
      const len = num(j.params.length_mm, 400) * M;
      const h = num(j.params.height_mm, 45) * M;
      const w = Math.min(num(j.params.width_mm, 12.7), 12.7) * M;
      // rails run along y, or along x on a drawer at an end of the frame
      const ax = j.params.along === "x";
      const rail = (across: number, up: number, along: number): [number, number, number] =>
        ax ? [along, up, across] : [across, up, along];
      return rails.map((r, i) => (
        <group key={i} position={off(r[0] - P[0], r[1] - P[1], r[2] - P[2])}>
          <mesh material={runnerSteel} castShadow>
            <boxGeometry args={rail(w * 0.9, h, len)} />
          </mesh>
          <mesh material={darkSteel} position={[0, 0, 0]}>
            <boxGeometry args={rail(w * 0.95, h * 0.28, len * 0.995)} />
          </mesh>
        </group>
      ));
    }
    case "CN-24": {
      // Travel stop: a small block under the top.
      const [bx, by, bz] = nums(j.params.block_mm).length === 3 ? nums(j.params.block_mm) : [40, 20, 12];
      const turned = j.params.along === "x"; // a drawer at an end: the block lies across the other way
      return (
        <mesh material={dowelWood} castShadow>
          <boxGeometry args={turned ? [by * M, bz * M, bx * M] : [bx * M, bz * M, by * M]} />
        </mesh>
      );
    }
    case "CN-26":
    case "CN-39": {
      // Cup hinge (CN-39 has a damper inside; it looks the same): the cup in the back of the door, an arm across to the cross plate on the cabinet side.
      const r = (num(j.params.cup_d_mm, num(params.cup_d_mm, 35)) / 2) * M;
      const dx = num(j.params.side_x, P[0]) - P[0];
      const plateY = num(j.params.plate_y, P[1] + 37) - P[1];
      const s = Math.sign(dx) || 1;
      return (
        <>
          <Rod a={off(0, -1, 0)} b={off(0, -12, 0)} r={r} mat={steel} seg={24} />
          <Box at={off(dx / 2, 7, 0).toArray()} size={[Math.abs(dx) * M, 14 * M, 12 * M]} mat={steel} />
          <Box at={off(dx - s * 2, plateY, 0).toArray()} size={[3 * M, 52 * M, 18 * M]} mat={darkSteel} />
        </>
      );
    }
    case "CN-27": {
      // Flap opening down: a piano hinge along the bottom edge, a folding stay each side, a magnetic catch.
      const len = num(j.params.hinge_mm, 600) * M;
      const w = num(j.params.width_mm, 32);
      const c = nums(j.params.catch);
      return (
        <>
          <mesh material={steel} position={off(0, 1.5, 0)} rotation={[0, 0, Math.PI / 2]} castShadow>
            <cylinderGeometry args={[0.0028, 0.0028, len, 10]} />
          </mesh>
          <Box at={off(0, w / 4 + 3, 0.6).toArray()} size={[len, 1.2 * M, (w / 2) * M]} mat={steel} />
          {c.length === 3 && (
            <Box at={off(c[0] - P[0], c[1] - P[1], c[2] - P[2]).toArray()} size={[75 * M, 17 * M, 19 * M]} mat={darkSteel} />
          )}
        </>
      );
    }
    case "CN-28": {
      // Flap opening up: two cup hinges under the shelf above, a spring stay on the side.
      const r = (num(j.params.cup_d_mm, 35) / 2) * M;
      const hinges = (j.params.hinges as number[][] | undefined) ?? [];
      const above = num(j.params.above_z, P[2]);
      return (
        <>
          {hinges.map((h, i) => (
            <group key={i} position={off(h[0] - P[0], h[1] - P[1], h[2] - P[2])}>
              <Rod a={off(0, -1, 0)} b={off(0, -12, 0)} r={r} mat={steel} seg={24} />
              <Box at={off(0, 18, (above - h[2]) / 2).toArray()} size={[14 * M, (above - h[2]) * M, 30 * M]} mat={steel} />
            </group>
          ))}
        </>
      );
    }
    case "CN-30": {
      // Hinged lid: a piano hinge along the back edge, a toy-box lid support inside each end panel.
      const len = num(j.params.hinge_mm, 600) * M;
      return (
        <mesh material={steel} position={off(0, 1.5, 0)} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[0.0028, 0.0028, len, 10]} />
        </mesh>
      );
    }
    case "CN-31": {
      // Hand hole: a slot with round ends right through the end panel.
      const w = num(j.params.width_mm, 120);
      const h = num(j.params.height_mm, 35);
      const t = num(j.params.thickness_mm, 18) + 0.8;
      const a = new THREE.Vector3(-t / 2 * M, 0, 0);
      const b = new THREE.Vector3(t / 2 * M, 0, 0);
      return (
        <>
          <Box at={[0, 0, 0]} size={[t * M, h * M, (w - h) * M]} mat={holeShade} />
          {[-1, 1].map((s) => (
            <Rod key={s} a={a.clone().add(off(0, (s * (w - h)) / 2, 0))} b={b.clone().add(off(0, (s * (w - h)) / 2, 0))}
                 r={(h / 2) * M} mat={holeShade} seg={20} />
          ))}
        </>
      );
    }
    default:
      return (
        <mesh material={steel}>
          <sphereGeometry args={[0.006, 12, 8]} />
        </mesh>
      );
  }
}

/** Something a fitting puts into a part (a saw kerf, a hanger bolt): drawn at `at` (API mm) and moving with the part. */
export interface Attached {
  kind: "kerf" | "bolt";
  part: string;
  at: [number, number, number];
  node: ReactNode;
}

/** The kerfs in the two aprons and the hanger bolt in the leg, for a corner bracket (CN-07). */
export function cornerAttached(j: JointData, parts: Map<string, PartData>, params: Record<string, unknown>): Attached[] {
  if (j.connection !== "CN-07" || j.params.custom) return [];
  const ends = (j.params.ends as number[][] | undefined) ?? [];
  const corner = nums(j.params.leg_corner);
  if (ends.length !== 2) return [];
  const out: Attached[] = [];
  const kw = num(params.kerf_width_mm, 3);
  const kd = num(params.kerf_depth_mm, 8);
  const z = j.position[2];
  ends.forEach((e, i) => {
    const apron = parts.get(j.parts[1 + i]);
    if (!apron) return;
    const along = i === 0 ? 0 : 1; // the long apron runs along x, the short one along y
    const inward = -Math.sign(e[along === 0 ? 1 : 0]) || 1;
    // the kerf: from the inside face into the apron, standing a hair proud so it reads on the face
    const depth = kd + 0.3;
    const c: [number, number, number] =
      along === 0 ? [e[0], e[1] + inward * (0.3 - kd) / 2, apron.center[2]] : [e[0] + inward * (0.3 - kd) / 2, e[1], apron.center[2]];
    const size: [number, number, number] = along === 0 ? [kw, depth, apron.size[2] - 0.6] : [depth, kw, apron.size[2] - 0.6];
    out.push({ kind: "kerf", part: apron.id, at: c, node: <mesh material={holeShade}><boxGeometry args={boxArgs(size)} /></mesh> });
  });
  const leg = parts.get(j.parts[0]);
  if (leg && corner.length === 2) {
    const len = num(params.bolt_len_mm, 50);
    const outMm = num(j.params.bolt_out_mm, 23);
    const dir = off(j.direction[0], j.direction[1], 0).normalize().negate(); // out of the leg's corner
    const r = (metric(j.hardware.find((h) => h.component.startsWith("hanger-bolt"))?.component, 8) / 2) * M;
    out.push({
      kind: "bolt",
      part: leg.id,
      at: [corner[0], corner[1], z],
      node: <Rod a={dir.clone().multiplyScalar(-(len - outMm) * M)} b={dir.clone().multiplyScalar(outMm * M)} r={r} mat={steel} />,
    });
  }
  return out;
}

/** Follows its part as the model explodes, so a kerf stays in its apron and a bolt in its leg. */
function OnPart({ a, joint, parts, live }: {
  a: Attached; joint: string; parts: Map<string, PartData>; live: MutableRefObject<LiveState>;
}) {
  const ref = useRef<THREE.Group>(null);
  const part = parts.get(a.part);
  const rel = useMemo(
    () => (part ? toThree(a.at).sub(toThree(part.center)) : new THREE.Vector3()),
    [a.at.join(","), part], // eslint-disable-line react-hooks/exhaustive-deps
  );
  useFrame(() => {
    if (!ref.current || !part) return;
    const p = live.current.position.get(part.id);
    ref.current.position.copy(p ?? toThree(part.center)).add(rel);
  });
  return (
    <group ref={ref} position={toThree(a.at)} userData={{ onPart: a.part, joint }}>
      {a.node}
    </group>
  );
}

export function JointGlyph({
  joint, parts, live, params,
}: {
  joint: JointData;
  parts: Map<string, PartData>;
  live: MutableRefObject<LiveState>;
  params: Record<string, unknown>;
}) {
  const ref = useRef<THREE.Group>(null);
  const base = useMemo(() => toThree(joint.position), [joint.position.join(",")]); // eslint-disable-line
  const ex = useMemo(() => toThree(joint.explode), [joint.explode.join(",")]); // eslint-disable-line
  const content = useMemo(
    () => body(joint, parts, params),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [joint, parts, params],
  );
  useFrame(() => {
    if (!ref.current) return;
    let f = 0;
    let n = 0;
    for (const id of joint.parts) {
      const v = live.current.factor.get(id);
      if (v !== undefined) {
        f += v;
        n++;
      }
    }
    const k = n ? f / n : (live.current.factor.get("*") ?? 0);
    ref.current.position.copy(base).addScaledVector(ex, k);
    const pose = live.current.moved?.get(joint.id);
    if (pose) {
      applyPose(ref.current.position, pose);
      ref.current.quaternion.copy(pose.q);
    } else ref.current.quaternion.identity();
  });
  const links = (joint.params.links as LinkData[] | undefined) ?? [];
  const attached = useMemo(() => cornerAttached(joint, parts, params), [joint, parts, params]);
  return (
    <>
      <group ref={ref} position={base} userData={{ joint: joint.id }}>
        {content}
        {links.map((l, i) => (
          <Linkage key={i} link={l} base={base} live={live} />
        ))}
      </group>
      {attached.map((a, i) => (
        <OnPart key={i} a={a} joint={joint.id} parts={parts} live={live} />
      ))}
    </>
  );
}

/** A stay or lid support (generators/fronts.py link): mm, API frame, the moving end where it is when shut. */
export interface LinkData {
  part: string;
  kind: "fold" | "strut";
  moving: [number, number, number];
  fixed: [number, number, number];
  knee: "up" | "down";
  length_mm?: number;
}

const unitRod = new THREE.CylinderGeometry(1, 1, 1, 10);
const X_AXIS = new THREE.Vector3(1, 0, 0);
const _a = new THREE.Vector3();
const _b = new THREE.Vector3();
const _d = new THREE.Vector3();

/** Put a unit rod mesh between two points (metres, in the joint's frame). */
function span(mesh: THREE.Mesh | null, a: THREE.Vector3, b: THREE.Vector3, r: number) {
  if (!mesh) return;
  _d.copy(b).sub(a);
  const len = _d.length();
  mesh.visible = len > 1e-5;
  if (!mesh.visible) return;
  mesh.position.copy(a).add(b).multiplyScalar(0.5);
  mesh.quaternion.setFromUnitVectors(UP, _d.normalize());
  mesh.scale.set(r, len, r);
}

/**
 * A stay that moves with its front: one end stays on the cabinet, the other follows the flap or lid
 * as it swings. A folding stay keeps its two arms' length and bends at the knee until it is straight;
 * a spring stay slides its rod out of the body. Small plates mark where each end is screwed on.
 */
export function Linkage({ link, base, live }: { link: LinkData; base: THREE.Vector3; live: MutableRefObject<LiveState> }) {
  const arm1 = useRef<THREE.Mesh>(null);
  const arm2 = useRef<THREE.Mesh>(null);
  const knee = useRef<THREE.Mesh>(null);
  const plateM = useRef<THREE.Mesh>(null);
  const fixed = useMemo(() => toThree(link.fixed).sub(base), [link.fixed.join(","), base]); // eslint-disable-line
  const shut = useMemo(() => toThree(link.moving), [link.moving.join(",")]); // eslint-disable-line
  const shutLen = useMemo(() => toThree(link.moving).distanceTo(toThree(link.fixed)), [link.moving.join(","), link.fixed.join(",")]); // eslint-disable-line
  const strut = link.kind === "strut";
  useFrame(() => {
    // the moving end, in the world, then in this joint's frame (the joint itself does not move)
    _a.copy(shut);
    const pose = live.current.moved?.get(link.part);
    if (pose) applyPose(_a, pose);
    _a.sub(base);
    if (plateM.current) {
      plateM.current.position.copy(_a);
      if (pose) plateM.current.quaternion.copy(pose.q);
      else plateM.current.quaternion.identity();
    }
    if (strut) {
      // body from the cabinet end, as long as most of the shut stay; the rod runs on to the flap
      _d.copy(_a).sub(fixed).normalize();
      _b.copy(fixed).addScaledVector(_d, Math.min(_a.distanceTo(fixed), shutLen * 0.85));
      span(arm1.current, fixed, _b, 0.0065);
      span(arm2.current, _b, _a, 0.0028);
      if (knee.current) knee.current.visible = false;
      return;
    }
    const L = link.length_mm ? link.length_mm * M : shutLen;
    const d = _a.distanceTo(fixed);
    const half = L / 2;
    // the knee sits off the line between the ends, in the plane of the panel the stay is screwed to
    const h = d < L ? Math.sqrt(Math.max(0, half * half - (d / 2) * (d / 2))) : 0;
    _d.copy(_a).sub(fixed).normalize();
    _b.crossVectors(_d, X_AXIS).normalize();
    if ((link.knee === "up") !== (_b.y > 0)) _b.negate();
    _b.multiplyScalar(h).add(_d.copy(_a).add(fixed).multiplyScalar(0.5));
    span(arm1.current, fixed, _b, 0.0035);
    span(arm2.current, _b, _a, 0.0035);
    knee.current?.position.copy(_b);
  });
  return (
    <>
      <mesh ref={arm1} geometry={unitRod} material={strut ? darkSteel : steel} castShadow />
      <mesh ref={arm2} geometry={unitRod} material={steel} castShadow />
      <mesh ref={knee} material={darkSteel}>
        <sphereGeometry args={[0.005, 10, 8]} />
      </mesh>
      <Box at={fixed.toArray()} size={[3 * M, 22 * M, 30 * M]} mat={darkSteel} />
      <mesh ref={plateM} material={darkSteel}>
        <boxGeometry args={[3 * M, 18 * M, 24 * M]} />
      </mesh>
    </>
  );
}
