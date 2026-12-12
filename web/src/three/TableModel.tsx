import { Html } from "@react-three/drei";
import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import type { GoodResult, JointData, PartData, Vec3 } from "../types";
import { TEX_LENGTH_M, TEX_WIDTH_M, woodTexture } from "./wood";

const M = 0.001;
/** API coordinates are mm, z up; three.js is metres, y up. */
export const toThree = (v: Vec3): THREE.Vector3 => new THREE.Vector3(v[0] * M, v[2] * M, -v[1] * M);

const HIGHLIGHT = new THREE.Color("#ffb547");
const SELECT = new THREE.Color("#5fb38f");

export interface ViewState {
  explode: number; // target 0..1
  instant: boolean; // jump instead of animating (used when capturing manual images)
  show: Set<string> | null; // parts drawn solid; others become ghosts. null = all
  focus: Set<string>;
  joints: Set<string> | null; // hardware drawn; null = all
  labels: boolean;
}

function hashOffset(id: string) {
  let h = 0;
  for (const c of id) h = (h * 31 + c.charCodeAt(0)) >>> 0;
  return [(h % 997) / 997, ((h >>> 10) % 991) / 991];
}

function partGeometry(p: PartData, radiusMm: number): { geom: THREE.BufferGeometry; rot: THREE.Euler } {
  const [sx, sy, sz] = [p.size[0] * M, p.size[2] * M, p.size[1] * M]; // three.js X, Y, Z extents
  let dims: [number, number, number];
  let rot = new THREE.Euler();
  if (p.grain === "z") {
    dims = [sy, sx, sz];
    rot = new THREE.Euler(0, 0, Math.PI / 2);
  } else if (p.grain === "y") {
    dims = [sz, sy, sx];
    rot = new THREE.Euler(0, Math.PI / 2, 0);
  } else {
    dims = [sx, sy, sz];
  }
  const r = Math.min(radiusMm * M, Math.min(...dims) / 2 - 0.0005);
  const geom = new RoundedBoxGeometry(dims[0], dims[1], dims[2], 3, Math.max(r, 0.0002));
  // Planar box mapping in metres so every part shows the grain at the same scale; local X is the grain.
  const [ox, oy] = hashOffset(p.id);
  const pos = geom.attributes.position;
  const nrm = geom.attributes.normal;
  const uv = geom.attributes.uv;
  for (let i = 0; i < pos.count; i++) {
    const ax = Math.abs(nrm.getX(i));
    const ay = Math.abs(nrm.getY(i));
    const az = Math.abs(nrm.getZ(i));
    const x = pos.getX(i);
    const y = pos.getY(i);
    const z = pos.getZ(i);
    if (ax >= ay && ax >= az) uv.setXY(i, ox + z * 0.05, oy + y / TEX_WIDTH_M); // end grain
    else if (ay >= az) uv.setXY(i, ox + x / TEX_LENGTH_M, oy + z / TEX_WIDTH_M);
    else uv.setXY(i, ox + x / TEX_LENGTH_M, oy + 0.37 + y / TEX_WIDTH_M);
  }
  uv.needsUpdate = true;
  return { geom, rot };
}

function PartMesh({
  part, radiusMm, eRef, view, hovered, selected, onHover, onSelect, anisotropy,
}: {
  part: PartData;
  radiusMm: number;
  eRef: MutableRefObject<number>;
  view: ViewState;
  hovered: boolean;
  selected: boolean;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
  anisotropy: number;
}) {
  const ref = useRef<THREE.Mesh>(null);
  const sizeKey = part.size.join(",");
  const { geom, rot } = useMemo(
    () => partGeometry(part, radiusMm),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [sizeKey, part.grain, part.id, radiusMm],
  );
  useEffect(() => () => geom.dispose(), [geom]);

  const material = useMemo(
    () =>
      new THREE.MeshStandardMaterial({
        map: woodTexture(part.species, anisotropy),
        roughness: 0.62,
        metalness: 0,
        envMapIntensity: 0.8,
      }),
    [part.species, anisotropy],
  );
  useEffect(() => () => material.dispose(), [material]);

  const ghost = view.show !== null && !view.show.has(part.id);
  const focus = view.focus.has(part.id);
  useEffect(() => {
    material.transparent = ghost;
    material.opacity = ghost ? 0.12 : 1;
    material.depthWrite = !ghost;
    const color = selected ? SELECT : HIGHLIGHT;
    const k = hovered ? 0.3 : selected ? 0.22 : focus ? 0.16 : 0;
    material.emissive.copy(color).multiplyScalar(k);
    material.needsUpdate = true;
  }, [material, ghost, focus, hovered, selected]);

  const base = useMemo(() => toThree(part.center), [part.center.join(",")]); // eslint-disable-line
  const ex = useMemo(() => toThree(part.explode), [part.explode.join(",")]); // eslint-disable-line
  useFrame(() => {
    if (!ref.current) return;
    ref.current.position.copy(base).addScaledVector(ex, eRef.current);
  });

  return (
    <mesh
      ref={ref}
      geometry={geom}
      material={material}
      rotation={rot}
      position={base}
      castShadow={!ghost}
      receiveShadow
      onPointerOver={(e: ThreeEvent<PointerEvent>) => {
        if (ghost) return;
        e.stopPropagation();
        onHover(part.id);
      }}
      onPointerOut={() => onHover(null)}
      onClick={(e: ThreeEvent<MouseEvent>) => {
        if (ghost) return;
        e.stopPropagation();
        onSelect(part.id);
      }}
    >
      {(hovered || (view.labels && focus)) && !ghost && (
        <Html center distanceFactor={undefined} zIndexRange={[20, 0]} style={{ pointerEvents: "none" }}>
          <div className={hovered ? "tip" : "tag"}>
            <b>{part.label}</b>
            {hovered && (
              <>
                <span>{part.name}</span>
                <span className="tip-sub">
                  {part.species_name} · {Math.round(part.length_mm)} × {Math.round(part.width_mm)} ×{" "}
                  {Math.round(part.thickness_mm)} mm · {part.stock}
                </span>
              </>
            )}
          </div>
        </Html>
      )}
    </mesh>
  );
}

const metal = new THREE.MeshStandardMaterial({ color: "#c3c8ce", metalness: 0.55, roughness: 0.38, envMapIntensity: 1.2 });
const felt = new THREE.MeshStandardMaterial({ color: "#55595e", metalness: 0, roughness: 0.95 });

function JointGlyph({ joint, eRef }: { joint: JointData; eRef: MutableRefObject<number> }) {
  const ref = useRef<THREE.Group>(null);
  const base = useMemo(() => toThree(joint.position), [joint.position.join(",")]); // eslint-disable-line
  const ex = useMemo(() => toThree(joint.explode), [joint.explode.join(",")]); // eslint-disable-line
  useFrame(() => {
    if (ref.current) ref.current.position.copy(base).addScaledVector(ex, eRef.current);
  });
  const dir = joint.direction;
  const yaw = Math.atan2(-dir[1], dir[0]); // rotation about three.js Y so local +X points along `direction`
  const mat = metal;

  let body: React.ReactNode = null;
  if (joint.connection === "CN-07") {
    const ends = (joint.params.ends as number[][] | undefined) ?? [];
    const span = ends.length === 2 ? Math.hypot(ends[0][0] - ends[1][0], ends[0][1] - ends[1][1]) * M : 0.08;
    body = (
      <group rotation={[0, yaw, 0]}>
        <mesh material={mat} castShadow>
          <boxGeometry args={[0.003, 0.04, span]} />
        </mesh>
        <mesh material={mat} position={[0.035, 0, 0]} rotation={[0, 0, Math.PI / 2]} castShadow>
          <cylinderGeometry args={[0.004, 0.004, 0.07, 12]} />
        </mesh>
        <mesh material={mat} position={[0.006, 0, 0]} rotation={[0, 0, Math.PI / 2]}>
          <cylinderGeometry args={[0.008, 0.008, 0.007, 6]} />
        </mesh>
      </group>
    );
  } else if (joint.connection === "CN-08") {
    const [pl, pw] = (joint.params.plate_size_mm as number[] | undefined) ?? [140, 80];
    const pt = (joint.params.plate_thickness_mm as number | undefined) ?? 3;
    body = (
      <group>
        <mesh material={mat} castShadow>
          <boxGeometry args={[pl * M, pt * M, pw * M]} />
        </mesh>
        <mesh material={mat} position={[0, -0.006, 0]}>
          <cylinderGeometry args={[0.011, 0.011, 0.01, 6]} />
        </mesh>
      </group>
    );
  } else if (joint.connection === "CN-11") {
    body = (
      <group rotation={[0, yaw, 0]}>
        <mesh material={mat} position={[0.008, -0.002, 0]} castShadow>
          <boxGeometry args={[0.022, 0.003, 0.026]} />
        </mesh>
      </group>
    );
  } else if (joint.connection === "CN-19") {
    body = (
      <mesh material={felt} position={[0, 0.0015, 0]}>
        <cylinderGeometry args={[0.012, 0.012, 0.004, 20]} />
      </mesh>
    );
  }
  return (
    <group ref={ref} position={base}>
      {body}
    </group>
  );
}

export function TableModel({
  result, view, hovered, selected, onHover, onSelect,
}: {
  result: GoodResult;
  view: ViewState;
  hovered: string | null;
  selected: string | null;
  onHover: (id: string | null) => void;
  onSelect: (id: string) => void;
}) {
  const eRef = useRef(view.explode);
  const anisotropy = useThree((s) => s.gl.capabilities.getMaxAnisotropy());
  const invalidate = useThree((s) => s.invalidate);
  useFrame((_, dt) => {
    const target = view.explode;
    if (view.instant) eRef.current = target;
    else eRef.current += (target - eRef.current) * (1 - Math.exp(-dt * 7));
    if (Math.abs(eRef.current - target) > 1e-4) invalidate();
  });
  const radius = result.edge_radius_mm ?? 3;
  return (
    <group>
      {result.parts.map((p) => (
        <PartMesh
          key={p.id}
          part={p}
          radiusMm={radius}
          eRef={eRef}
          view={view}
          hovered={hovered === p.id}
          selected={selected === p.id}
          onHover={onHover}
          onSelect={onSelect}
          anisotropy={anisotropy}
        />
      ))}
      {result.joints
        .filter((j) => view.joints === null || view.joints.has(j.id))
        .map((j) => (
          <JointGlyph key={j.id} joint={j} eRef={eRef} />
        ))}
    </group>
  );
}
