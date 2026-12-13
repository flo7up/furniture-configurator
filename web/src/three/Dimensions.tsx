import { Line } from "@react-three/drei";
import * as THREE from "three";
import type { ModelResult } from "../types";
import { M, toThree } from "./Model";

export interface DimSpec {
  key: string;
  from: THREE.Vector3;
  to: THREE.Vector3;
  offset: THREE.Vector3;
  label: string;
  accent?: boolean;
}

const measure = (r: ModelResult, id: string) => r.measurements.find((m) => m.id === id);

/**
 * Dimension lines for the design: overall size for everything, plus what matters for the product:
 * knee room under tables and desks, seat height on benches, the space between shelves.
 */
/** `product` is the piece's family: table, seat, carcass, bed or wall. */
export function dimSpecs(r: ModelResult, product: string): DimSpec[] {
  const L = r.dimensions.length_mm * M;
  const W = r.dimensions.width_mm * M;
  const H = r.dimensions.height_mm * M;
  const g = 0.002;
  const round = r.spec?.top_shape === "round"; // one size: the diameter
  const lift = r.hung ? r.hung.mount_height_mm * M : 0; // a wall piece hangs this high: its sizes are drawn there
  const out: DimSpec[] = [
    {
      key: "len",
      from: new THREE.Vector3(-L / 2, lift + g, W / 2),
      to: new THREE.Vector3(L / 2, lift + g, W / 2),
      offset: new THREE.Vector3(0, 0, 0.14),
      label: `${round ? "Ø " : ""}${r.dimensions.length_mm} mm`,
    },
    ...(round
      ? []
      : [{
          key: "wid",
          from: new THREE.Vector3(L / 2, lift + g, W / 2),
          to: new THREE.Vector3(L / 2, lift + g, -W / 2),
          offset: new THREE.Vector3(0.14, 0, 0),
          label: `${r.dimensions.width_mm} mm`,
        }]),
    {
      key: "hgt",
      from: new THREE.Vector3(L / 2, lift, -W / 2),
      to: new THREE.Vector3(L / 2, lift + H, -W / 2),
      offset: new THREE.Vector3(0.14, 0, 0),
      label: product === "seat" ? `Seat ${r.dimensions.height_mm} mm` : `${r.dimensions.height_mm} mm`,
    },
  ];
  const knee = measure(r, "knee_room");
  // only where knees go under it: a coffee table has no knee room check, so no knee line either
  if (knee && product !== "seat" && r.checks.some((c) => c.title === "Knee room")) {
    const h = knee.value_mm * M;
    out.push({
      key: "knee",
      from: new THREE.Vector3(0, 0, W / 2 - 0.03),
      to: new THREE.Vector3(0, h, W / 2 - 0.03),
      offset: new THREE.Vector3(0, 0, 0),
      label: `Knee room ${Math.round(knee.value_mm)} mm`,
      accent: true,
    });
  }
  // a play tray: the rim (and the lid) stand above the play surface, so show where the child plays
  const surface = measure(r, "rim_height") ? measure(r, "table_height") : undefined;
  if (surface) {
    out.push({
      key: "play",
      from: new THREE.Vector3(-L / 2, 0, W / 2),
      to: new THREE.Vector3(-L / 2, surface.value_mm * M, W / 2),
      offset: new THREE.Vector3(-0.14, 0, 0),
      label: `Play surface ${Math.round(surface.value_mm)} mm`,
    });
  }
  if (product === "carcass" || product === "wall") {
    const shelves = r.parts
      .filter((p) => p.kind === "shelf" || p.role === "shelves")
      .sort((a, b) => a.center[2] - b.center[2]);
    // behind drawer fronts all the way up there is no shelf gap to plan around
    const fronts = (r.layout?.fronts ?? []).flat();
    const allDrawers = fronts.length > 0 && fronts.every((f) => f === "drawer");
    if (shelves.length >= 2 && !allDrawers) {
      const [lo, hi] = shelves;
      const y0 = (lo.center[2] + lo.size[2] / 2) * M;
      const y1 = (hi.center[2] - hi.size[2] / 2) * M;
      const z = (-(lo.center[1] - lo.size[1] / 2)) * M; // front edge
      out.push({
        key: "gap",
        from: new THREE.Vector3(-L * 0.22, y0, z + 0.004),
        to: new THREE.Vector3(-L * 0.22, y1, z + 0.004),
        offset: new THREE.Vector3(0, 0, 0),
        label: `${Math.round((y1 - y0) / M)} mm between ${r.parts.some((p) => p.role === "boards") ? "boards" : "shelves"}`,
        accent: true,
      });
    }
    const bottom = shelves[0];
    if (bottom) {
      const yb = (bottom.center[2] - bottom.size[2] / 2) * M;
      const z = toThree(bottom.center).z + (bottom.size[1] / 2) * M;
      if (yb > 0.03) {
        out.push({
          key: "floor",
          from: new THREE.Vector3(L * 0.22, 0, z + 0.004),
          to: new THREE.Vector3(L * 0.22, yb, z + 0.004),
          offset: new THREE.Vector3(0, 0, 0),
          label: product === "wall" ? `${Math.round(yb / M)} mm above the floor` : `${Math.round(yb / M)} mm`,
        });
      }
    }
  }
  return out;
}

/** Where the label of a dimension sits. */
export function dimMid(d: DimSpec): THREE.Vector3 {
  return d.from.clone().add(d.to).multiplyScalar(0.5).add(d.offset);
}

const ARROW_LEN = 0.022;
const ARROW_R = 0.0055;
const UP = new THREE.Vector3(0, 1, 0);

function Arrow({ tip, dir, color }: { tip: THREE.Vector3; dir: THREE.Vector3; color: string }) {
  const q = new THREE.Quaternion().setFromUnitVectors(UP, dir);
  return (
    <mesh position={tip.clone().addScaledVector(dir, -ARROW_LEN / 2)} quaternion={q} renderOrder={2}>
      <coneGeometry args={[ARROW_R, ARROW_LEN, 14]} />
      <meshBasicMaterial color={color} depthTest={false} transparent />
    </mesh>
  );
}

function Dimension({ from, to, offset, accent }: DimSpec) {
  const a = from.clone().add(offset);
  const b = to.clone().add(offset);
  const color = accent ? "#2f7a5a" : "#3d4540";
  const dir = b.clone().sub(a).normalize();
  const hasExt = offset.lengthSq() > 1e-8;
  const ext = offset.clone().normalize().multiplyScalar(0.018);
  return (
    <group>
      {hasExt && (
        <>
          <Line points={[from, a.clone().add(ext)]} color="#8b8f8a" lineWidth={0.8} dashed dashSize={0.01} gapSize={0.007} />
          <Line points={[to, b.clone().add(ext)]} color="#8b8f8a" lineWidth={0.8} dashed dashSize={0.01} gapSize={0.007} />
        </>
      )}
      <Line
        points={[a.clone().addScaledVector(dir, ARROW_LEN * 0.6), b.clone().addScaledVector(dir, -ARROW_LEN * 0.6)]}
        color={color}
        lineWidth={1.3}
        depthTest={false}
        transparent
        renderOrder={2}
      />
      <Arrow tip={a} dir={dir.clone().negate()} color={color} />
      <Arrow tip={b} dir={dir} color={color} />
    </group>
  );
}

export function Dimensions({ specs }: { specs: DimSpec[] }) {
  return (
    <group>
      {specs.map((d) => (
        <Dimension {...d} key={d.key} />
      ))}
    </group>
  );
}
