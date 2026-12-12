import { useMemo } from "react";
import * as THREE from "three";

/**
 * Size figures drawn beside the furniture so its size reads at a glance: a child of the chosen age,
 * an adult, a dining chair and a cat. Plain clay shapes, no faces: they give scale, not character.
 * Everything here is in metres, y up, the figure standing on the floor at its own origin.
 */

export type FigureKind = "child" | "adult" | "chair" | "cat";

export interface FigureSpec {
  kind: FigureKind;
  /** Standing height in metres (seat height for the chair is fixed below). */
  height: number;
  label: string;
}

export interface PlacedFigure extends FigureSpec {
  x: number;
  z: number;
  /** Footprint along x and z, for framing the camera. */
  size: [number, number];
}

const clay = new THREE.MeshStandardMaterial({ color: "#d3ccc1", roughness: 0.88, metalness: 0 });
const clayDark = new THREE.MeshStandardMaterial({ color: "#bdb3a6", roughness: 0.9, metalness: 0 });
const UP = new THREE.Vector3(0, 1, 0);
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

/** A capsule between two points. */
function Limb({ a, b, r, mat = clay }: { a: THREE.Vector3; b: THREE.Vector3; r: number; mat?: THREE.Material }) {
  const d = b.clone().sub(a);
  const len = d.length();
  const q = new THREE.Quaternion().setFromUnitVectors(UP, d.clone().normalize());
  return (
    <mesh material={mat} position={a.clone().add(b).multiplyScalar(0.5)} quaternion={q} castShadow receiveShadow>
      <capsuleGeometry args={[r, Math.max(0.001, len), 6, 14]} />
    </mesh>
  );
}

const v = (x: number, y: number, z = 0) => new THREE.Vector3(x, y, z);

/**
 * A standing person `h` metres tall. Proportions move from a small child's (about 4.3 head heights,
 * short legs) to an adult's (7.5 head heights) with height.
 */
function Person({ h }: { h: number }) {
  const t = clamp((h - 0.85) / (1.75 - 0.85), 0, 1);
  const head = h / (4.3 + 3.2 * t);
  const hip = h * (0.41 + 0.07 * t);
  const shoulder = h - head * 1.18;
  const halfShoulder = h * (0.125 - 0.01 * t);
  const rLeg = h * (0.047 - 0.007 * t);
  const rArm = h * (0.034 - 0.005 * t);
  const rTorso = halfShoulder * 0.7;
  const legX = rLeg * 1.15;
  const hand = hip - head * (0.15 + 0.35 * t);
  return (
    <group>
      {/* legs and feet */}
      {[-1, 1].map((s) => (
        <group key={s}>
          <Limb a={v(s * legX, rLeg * 0.9)} b={v(s * legX * 0.95, hip)} r={rLeg} />
          <mesh material={clayDark} position={[s * legX, rLeg * 0.42, rLeg * 0.7]} scale={[1, 0.55, 1.7]} castShadow>
            <sphereGeometry args={[rLeg * 1.05, 14, 10]} />
          </mesh>
        </group>
      ))}
      {/* torso: a flattened capsule from the hips to the shoulders */}
      <group position={[0, (hip + shoulder) / 2, 0]} scale={[1, 1, 0.62]}>
        <mesh material={clay} castShadow receiveShadow>
          <capsuleGeometry args={[rTorso, Math.max(0.01, shoulder - hip - rTorso * 0.9), 6, 18]} />
        </mesh>
      </group>
      {/* arms, hanging slightly away from the body */}
      {[-1, 1].map((s) => (
        <Limb key={s} a={v(s * (halfShoulder - rArm * 0.4), shoulder - rArm * 0.6)} b={v(s * (halfShoulder + rArm * 0.5), hand)} r={rArm} />
      ))}
      {/* neck and head */}
      <Limb a={v(0, shoulder - head * 0.05)} b={v(0, shoulder + head * 0.22)} r={head * 0.17} />
      <mesh material={clay} position={[0, h - head * 0.5, 0]} scale={[1, 1.1, 1]} castShadow>
        <sphereGeometry args={[head * 0.46, 22, 16]} />
      </mesh>
    </group>
  );
}

/** A domestic cat in profile, facing +x: about 46 cm long without the tail, 25 cm at the shoulder. */
function Cat() {
  const tail = useMemo(() => {
    const curve = new THREE.CatmullRomCurve3([v(-0.2, 0.2), v(-0.29, 0.24), v(-0.35, 0.33), v(-0.34, 0.42), v(-0.3, 0.46)]);
    return new THREE.TubeGeometry(curve, 24, 0.015, 8, false);
  }, []);
  return (
    <group>
      <group position={[0, 0.2, 0]} rotation={[0, 0, Math.PI / 2]} scale={[1, 1, 0.82]}>
        <mesh material={clayDark} castShadow receiveShadow>
          <capsuleGeometry args={[0.075, 0.25, 6, 16]} />
        </mesh>
      </group>
      {[
        [0.13, 0.038], [0.13, -0.038], [-0.13, 0.038], [-0.13, -0.038],
      ].map(([x, z], i) => (
        <Limb key={i} a={v(x, 0.016, z)} b={v(x, 0.17, z)} r={0.017} mat={clayDark} />
      ))}
      <mesh material={clayDark} position={[0.235, 0.285, 0]} castShadow>
        <sphereGeometry args={[0.058, 18, 14]} />
      </mesh>
      <mesh material={clayDark} position={[0.285, 0.268, 0]} castShadow>
        <sphereGeometry args={[0.028, 12, 10]} />
      </mesh>
      {[-1, 1].map((s) => (
        <mesh key={s} material={clayDark} position={[0.228, 0.345, s * 0.03]} rotation={[s * -0.25, 0, -0.15]} castShadow>
          <coneGeometry args={[0.02, 0.045, 4]} />
        </mesh>
      ))}
      <mesh geometry={tail} material={clayDark} castShadow />
    </group>
  );
}

/** A plain dining chair: seat 45 cm high, back 86 cm. */
function Chair() {
  const seat = 0.45;
  const w = 0.43;
  const d = 0.42;
  const t = 0.025;
  const leg = 0.032;
  const legs: [number, number, number][] = [
    [-1, -1, seat - t], [1, -1, seat - t], [-1, 1, 0.86], [1, 1, 0.86],
  ];
  return (
    <group rotation={[0, -0.45, 0]}>
      <mesh material={clay} position={[0, seat - t / 2, 0]} castShadow receiveShadow>
        <boxGeometry args={[w, t, d]} />
      </mesh>
      {legs.map(([sx, sz, top], i) => (
        <mesh key={i} material={clay} position={[sx * (w / 2 - leg / 2), top / 2, -sz * (d / 2 - leg / 2)]} castShadow>
          <boxGeometry args={[leg, top, leg]} />
        </mesh>
      ))}
      {[0.62, 0.78].map((y) => (
        <mesh key={y} material={clay} position={[0, y, -(d / 2 - leg / 2)]} castShadow>
          <boxGeometry args={[w - leg, 0.06, 0.018]} />
        </mesh>
      ))}
    </group>
  );
}

const FOOTPRINT: Record<FigureKind, (h: number) => [number, number]> = {
  child: (h) => [h * 0.3, h * 0.16],
  adult: (h) => [h * 0.27, h * 0.16],
  chair: () => [0.5, 0.5],
  cat: () => [0.68, 0.14],
};

/**
 * Line the figures up to the right of the furniture, smallest closest, so each stands next to what it
 * is compared with. `right` is the furniture's right edge, `front` the z of its front face.
 */
export function placeFigures(specs: FigureSpec[], right: number, front: number): PlacedFigure[] {
  // The chair stands nearest the piece, the cat between it and the people, all on one line,
  // so no figure sits in front of the piece's own dimension labels.
  const order: FigureKind[] = ["chair", "cat", "child", "adult"];
  const sorted = [...specs].sort((a, b) => order.indexOf(a.kind) - order.indexOf(b.kind));
  let x = right + 0.3;
  return sorted.map((f) => {
    const size = FOOTPRINT[f.kind](f.height);
    const placed: PlacedFigure = { ...f, size, x: x + size[0] / 2, z: Math.max(0, front - 0.1) };
    x += size[0] + 0.14;
    return placed;
  });
}

export function Figures({ figures }: { figures: PlacedFigure[] }) {
  return (
    <>
      {figures.map((f) => (
        <group key={f.kind} position={[f.x, 0, f.z]}>
          {f.kind === "cat" ? <Cat /> : f.kind === "chair" ? <Chair /> : <Person h={f.height} />}
        </group>
      ))}
    </>
  );
}

/** Where a figure's label sits: just above its top. */
export function figureTop(f: PlacedFigure): THREE.Vector3 {
  const top = f.kind === "chair" ? 0.9 : f.kind === "cat" ? 0.44 : f.height + 0.06;
  return new THREE.Vector3(f.x, top, f.z);
}
