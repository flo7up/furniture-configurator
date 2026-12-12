import { ContactShadows, Edges, Environment, Lightformer, Line, OrbitControls } from "@react-three/drei";
import { Canvas, useFrame, useThree } from "@react-three/fiber";
import { forwardRef, useEffect, useImperativeHandle, useMemo, useRef } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitControlsImpl } from "three-stdlib";
import type { GoodResult } from "../types";
import { TableModel, type ViewState } from "./TableModel";

export interface ViewerHandle {
  /** JPEG data URL of the current view, scaled to fit width x height. */
  snapshot: (width: number, height: number, quality?: number) => string;
}

interface Props {
  result: GoodResult;
  view: ViewState;
  dims: boolean;
  seat: boolean;
  hovered: string | null;
  selected: string | null;
  onHover: (id: string | null) => void;
  onSelect: (id: string | null) => void;
  stale: boolean;
  resetKey: number;
}

const M = 0.001;

interface DimSpec {
  key: string;
  from: THREE.Vector3;
  to: THREE.Vector3;
  offset: THREE.Vector3;
  label: string;
}

/** Overall length, depth and height as dimension lines (labels are drawn by the label layer). */
function dimSpecs(r: GoodResult): DimSpec[] {
  const L = r.dimensions.length_mm * M;
  const W = r.dimensions.width_mm * M;
  const H = r.dimensions.height_mm * M;
  const g = 0.002;
  return [
    {
      key: "len",
      from: new THREE.Vector3(-L / 2, g, W / 2),
      to: new THREE.Vector3(L / 2, g, W / 2),
      offset: new THREE.Vector3(0, 0, 0.13),
      label: `${r.dimensions.length_mm} mm`,
    },
    {
      key: "wid",
      from: new THREE.Vector3(L / 2, g, W / 2),
      to: new THREE.Vector3(L / 2, g, -W / 2),
      offset: new THREE.Vector3(0.13, 0, 0),
      label: `${r.dimensions.width_mm} mm`,
    },
    {
      key: "hgt",
      from: new THREE.Vector3(L / 2, 0, -W / 2),
      to: new THREE.Vector3(L / 2, H, -W / 2),
      offset: new THREE.Vector3(0.13, 0, 0),
      label: `${r.dimensions.height_mm} mm`,
    },
  ];
}

function dimMid(d: DimSpec): THREE.Vector3 {
  return d.from.clone().add(d.to).multiplyScalar(0.5).add(d.offset);
}

function Dimension({ from, to, offset }: DimSpec) {
  const a = from.clone().add(offset);
  const b = to.clone().add(offset);
  const tick = offset.clone().normalize().multiplyScalar(0.02);
  return (
    <group>
      <Line points={[from, a]} color="#8b8f8a" lineWidth={0.8} dashed dashSize={0.01} gapSize={0.008} />
      <Line points={[to, b]} color="#8b8f8a" lineWidth={0.8} dashed dashSize={0.01} gapSize={0.008} />
      <Line points={[a, b]} color="#3d4540" lineWidth={1.2} />
      <Line points={[a.clone().sub(tick), a.clone().add(tick)]} color="#3d4540" lineWidth={1.2} />
      <Line points={[b.clone().sub(tick), b.clone().add(tick)]} color="#3d4540" lineWidth={1.2} />
    </group>
  );
}

function Dimensions({ r }: { r: GoodResult }) {
  return (
    <group>
      {dimSpecs(r).map((d) => (
        <Dimension {...d} key={d.key} />
      ))}
    </group>
  );
}

const SEAT_SIZE = 0.28;

function seatOrigin(r: GoodResult): [number, number, number] {
  return [-(r.dimensions.length_mm * M) / 2 - 0.3, 0, r.dimensions.width_mm * M * 0.12];
}

/** A screen-space label pinned to a point in the scene. */
export interface SceneLabel {
  key: string;
  pos: THREE.Vector3;
  text: string;
  cls: string;
}

/**
 * Projects labels onto the overlay every frame. Plain DOM nodes positioned from here, rather than
 * one React root per label, so labels survive the canvas suspending and remounting its children.
 */
function LabelProjector({ labels, nodes }: { labels: SceneLabel[]; nodes: React.MutableRefObject<Map<string, HTMLDivElement>> }) {
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(({ camera, size }) => {
    for (const l of labels) {
      const el = nodes.current.get(l.key);
      if (!el) continue;
      v.copy(l.pos).project(camera);
      const behind = v.z > 1 || v.z < -1;
      const x = ((v.x + 1) / 2) * size.width;
      const y = ((1 - v.y) / 2) * size.height;
      el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`;
      el.style.visibility = behind ? "hidden" : "visible";
    }
  });
  return null;
}

const ghostMat = new THREE.MeshStandardMaterial({
  color: "#7fa08f", transparent: true, opacity: 0.22, depthWrite: false, roughness: 1,
});

/** A translucent stool at the matching seat height (same size mark), in front of the table. */
function SeatGhost({ r }: { r: GoodResult }) {
  const h = (r.seat_height_mm ?? 300) * M;
  const seat = SEAT_SIZE;
  const t = 0.022;
  const leg = 0.028;
  const legs: [number, number][] = [
    [-1, -1], [1, -1], [1, 1], [-1, 1],
  ];
  return (
    <group position={seatOrigin(r)}>
      <mesh material={ghostMat} position={[0, h - t / 2, 0]}>
        <boxGeometry args={[seat, t, seat]} />
        <Edges color="#5e8572" />
      </mesh>
      {legs.map(([sx, sz], i) => (
        <mesh key={i} material={ghostMat} position={[sx * (seat / 2 - 0.03), (h - t) / 2, sz * (seat / 2 - 0.03)]}>
          <boxGeometry args={[leg, h - t, leg]} />
          <Edges color="#5e8572" />
        </mesh>
      ))}
    </group>
  );
}

function CameraRig({ r, controls, resetKey }: { r: GoodResult; controls: React.RefObject<OrbitControlsImpl | null>; resetKey: number }) {
  const camera = useThree((s) => s.camera);
  const invalidate = useThree((s) => s.invalidate);
  const aspect = useThree((s) => s.size.width / Math.max(1, s.size.height));
  const option = r.spec.option;
  const H = r.dimensions.height_mm * M;
  const span = Math.max(r.dimensions.length_mm, r.dimensions.width_mm) * M;
  const narrow = aspect < 1.25;
  useEffect(() => {
    // Step back on narrow (phone) viewports so the whole table and the seat stay in view.
    const fit = narrow ? Math.min(2, Math.pow(1.25 / aspect, 0.85)) : 1;
    const k = Math.max(0.9, span / 0.8) * 1.32 * fit;
    camera.position.set(1.2 * k, 0.78 * k + H * 0.5, 1.6 * k);
    const c = controls.current;
    if (c) {
      c.target.set(0, H * 0.42, 0);
      c.update();
    }
    invalidate();
    // Only re-frame when the option changes or a reset is requested, not on every slider move.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [option, resetKey, narrow]);
  useEffect(() => {
    const c = controls.current;
    if (c) {
      c.target.y = H * 0.42;
      c.update();
      invalidate();
    }
  }, [H, controls, invalidate]);
  return null;
}

function Snapshotter({ handle }: { handle: React.MutableRefObject<((w: number, h: number, q?: number) => string) | null> }) {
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
    ctx.fillStyle = "#efede8";
    ctx.fillRect(0, 0, out.width, out.height);
    ctx.drawImage(src, 0, 0, out.width, out.height);
    return out.toDataURL("image/jpeg", q);
  };
  return null;
}

export const Viewer = forwardRef<ViewerHandle, Props>(function Viewer(
  { result, view, dims, seat, hovered, selected, onHover, onSelect, stale, resetKey },
  ref,
) {
  const controls = useRef<OrbitControlsImpl | null>(null);
  const snap = useRef<((w: number, h: number, q?: number) => string) | null>(null);
  useImperativeHandle(ref, () => ({
    snapshot: (w, h, q) => snap.current?.(w, h, q) ?? "",
  }));
  const shadowSpan = useMemo(() => Math.max(result.dimensions.length_mm, result.dimensions.width_mm) * M * 2.4, [result.dimensions]);
  const showDims = dims && view.explode < 0.05;
  const showSeat = seat && view.explode < 0.05 && view.show === null;
  const labels = useMemo<SceneLabel[]>(() => {
    const out: SceneLabel[] = [];
    if (showDims) for (const d of dimSpecs(result)) out.push({ key: d.key, pos: dimMid(d), text: d.label, cls: "dim" });
    if (showSeat) {
      const [x, , z] = seatOrigin(result);
      const h = (result.seat_height_mm ?? 300) * M;
      out.push({ key: "seat", pos: new THREE.Vector3(x, h + 0.045, z), text: `Seat ${result.seat_height_mm} mm`, cls: "dim seat" });
    }
    return out;
  }, [result, showDims, showSeat]);
  const labelNodes = useRef(new Map<string, HTMLDivElement>());

  return (
    <div className={stale ? "viewer stale" : "viewer"}>
    <Canvas
      shadows={{ type: THREE.PCFShadowMap }}
      dpr={[1, 2]}
      gl={{ preserveDrawingBuffer: true, antialias: true, toneMapping: THREE.NeutralToneMapping, toneMappingExposure: 0.95 }}
      camera={{ fov: 32, near: 0.05, far: 40, position: [1.2, 1.1, 1.6] }}
      onPointerMissed={() => onSelect(null)}
      className="canvas"
    >
      <Snapshotter handle={snap} />
      <CameraRig r={result} controls={controls} resetKey={resetKey} />
      <hemisphereLight args={["#fffaf0", "#d8d2c6", 0.55]} />
      <directionalLight
        position={[1.8, 3.2, 2.2]}
        intensity={2.1}
        castShadow
        shadow-mapSize={[2048, 2048]}
        shadow-bias={-0.0004}
        shadow-normalBias={0.02}
        shadow-camera-left={-1.5}
        shadow-camera-right={1.5}
        shadow-camera-top={1.5}
        shadow-camera-bottom={-1.5}
      />
      <Environment resolution={128} frames={1}>
        <Lightformer intensity={1.6} position={[0, 4, 0]} rotation-x={Math.PI / 2} scale={[6, 6, 1]} />
        <Lightformer intensity={0.8} position={[-4, 1.5, 2]} rotation-y={Math.PI / 3} scale={[4, 2, 1]} color="#fff3e0" />
        <Lightformer intensity={0.6} position={[4, 1, -2]} rotation-y={-Math.PI / 3} scale={[4, 2, 1]} color="#eef4ff" />
      </Environment>
      <TableModel result={result} view={view} hovered={hovered} selected={selected} onHover={onHover} onSelect={(id) => onSelect(id)} />
      {showDims && <Dimensions r={result} />}
      {showSeat && <SeatGhost r={result} />}
      <LabelProjector labels={labels} nodes={labelNodes} />
      <mesh rotation-x={-Math.PI / 2} receiveShadow position={[0, -0.0005, 0]}>
        <planeGeometry args={[12, 12]} />
        <shadowMaterial opacity={0.16} />
      </mesh>
      <ContactShadows position={[0, 0.0005, 0]} scale={shadowSpan} blur={2.4} far={0.8} opacity={0.42} resolution={512} frames={Infinity} />
      <OrbitControls
        ref={controls}
        makeDefault
        enableDamping
        dampingFactor={0.09}
        minDistance={0.5}
        maxDistance={6}
        maxPolarAngle={Math.PI * 0.9}
      />
    </Canvas>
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
            {l.text}
          </div>
        ))}
      </div>
    </div>
  );
});
