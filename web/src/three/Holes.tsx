import { Edges } from "@react-three/drei";
import { useFrame, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import type { DrillRow, DrillSpot, PartData, Step, Vec3 } from "../types";
import { M, toThree, type LiveState } from "./Model";

/**
 * The drill plan's holes drawn on the parts: where the bit goes in (a dark hole with a coloured rim), which
 * way it goes (a short stub standing out of the hole) and, for the hole under the mouse or the rows picked
 * in the build guide, how deep (the bore drawn through the wood). A dot of fixed screen size marks each hole
 * so a 3 mm pilot hole can be found on a two-metre bed. Holes ride with their part when the piece explodes.
 *
 * Positions come from the server (holes.py): one spot per hole the manual counts.
 */

export interface HoleMark {
  key: string; // `${step}:${row}:${i}`
  step: string;
  row: number;
  spot: DrillSpot;
  d: number; // mm: the bit, or a kerf's width
  depth: number | null; // mm; null: right through
  kind: "hole" | "kerf";
  what: string;
}

/** Every hole of the given steps (all of them, or the one step a build guide shows). */
export function holeMarks(steps: Step[]): HoleMark[] {
  const out: HoleMark[] = [];
  for (const st of steps) {
    (st.drill ?? []).forEach((r: DrillRow, row) => {
      (r.spots ?? []).forEach((spot, i) => {
        out.push({
          key: `${st.id}:${row}:${i}`, step: st.id, row, spot, d: r.d_mm,
          depth: spot.depth_mm ?? r.depth_mm, kind: r.kind, what: r.what,
        });
      });
    });
  }
  return out;
}

/** "Ø 8 mm · 12 mm deep" or "Kerf 3 mm wide · 8 mm deep". */
export function holeSize(h: HoleMark): string {
  const n = (v: number) => (Math.abs(v - Math.round(v)) > 0.05 ? String(Math.round(v * 10) / 10) : String(Math.round(v)));
  if (h.kind === "kerf") return `Kerf ${n(h.d)} mm wide · ${n(h.depth ?? 0)} mm deep`;
  return `Ø ${n(h.d)} mm · ${h.depth ? `${n(h.depth)} mm deep` : "through"}`;
}

const RIM = new THREE.Color("#0f7d8c");
const RIM_HI = new THREE.Color("#ff8a1f");
const DIM = new THREE.Color("#9fb9bd");

const dirThree = (v: Vec3) => new THREE.Vector3(v[0], v[2], -v[1]).normalize();
const Z = new THREE.Vector3(0, 0, 1);
const Y = new THREE.Vector3(0, 1, 0);

/** A disc texture: the dark hole in the middle, the coloured rim round it (white, tinted by the material). */
let faceTex: THREE.CanvasTexture | null = null;
function holeFace(): THREE.CanvasTexture {
  if (faceTex) return faceTex;
  const c = document.createElement("canvas");
  c.width = c.height = 128;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = "#ffffff";
  ctx.beginPath();
  ctx.arc(64, 64, 63, 0, Math.PI * 2);
  ctx.fill();
  const g = ctx.createRadialGradient(64, 64, 0, 64, 64, 46);
  g.addColorStop(0, "#120d09");
  g.addColorStop(0.75, "#1d1611");
  g.addColorStop(1, "#3a2c21");
  ctx.fillStyle = g;
  ctx.beginPath();
  ctx.arc(64, 64, 46, 0, Math.PI * 2);
  ctx.fill();
  faceTex = new THREE.CanvasTexture(c);
  faceTex.colorSpace = THREE.SRGBColorSpace;
  return faceTex;
}

/** The screen-size dot: a ring with a white edge, so it reads on light and dark wood. */
let dotTex: THREE.CanvasTexture | null = null;
function dotTexture(): THREE.CanvasTexture {
  if (dotTex) return dotTex;
  const c = document.createElement("canvas");
  c.width = c.height = 64;
  const ctx = c.getContext("2d")!;
  ctx.fillStyle = "#ffffff";
  ctx.beginPath();
  ctx.arc(32, 32, 30, 0, Math.PI * 2);
  ctx.fill();
  ctx.fillStyle = "#ffffff";
  ctx.globalCompositeOperation = "destination-out";
  ctx.beginPath();
  ctx.arc(32, 32, 12, 0, Math.PI * 2);
  ctx.fill();
  ctx.globalCompositeOperation = "source-over";
  ctx.strokeStyle = "rgba(255,255,255,0.95)";
  ctx.lineWidth = 3;
  ctx.beginPath();
  ctx.arc(32, 32, 30, 0, Math.PI * 2);
  ctx.stroke();
  dotTex = new THREE.CanvasTexture(c);
  return dotTex;
}

const unitCyl = new THREE.CylinderGeometry(1, 1, 1, 18);
const unitDisc = new THREE.CircleGeometry(1, 32);
const hitMat = new THREE.MeshBasicMaterial({ transparent: true, opacity: 0, depthWrite: false });
const kerfMat = new THREE.MeshBasicMaterial({ color: "#1d1611" });

interface Placed {
  mark: HoleMark;
  part: PartData | undefined;
  rel: THREE.Vector3; // entry point from the part's centre (metres)
  dir: THREE.Vector3; // into the part
}

function HoleGlyph({
  p, live, hot, dim, onHover,
}: {
  p: Placed;
  live: MutableRefObject<LiveState>;
  hot: boolean;
  dim: boolean;
  onHover: (key: string | null) => void;
}) {
  const ref = useRef<THREE.Group>(null);
  const { mark, dir } = p;
  const d = Math.max(mark.d, 1.5) * M;
  const out = dir.clone().negate();
  const q = useMemo(() => new THREE.Quaternion().setFromUnitVectors(Z, out), [out.x, out.y, out.z]); // eslint-disable-line
  const qStub = useMemo(() => new THREE.Quaternion().setFromUnitVectors(Y, out), [out.x, out.y, out.z]); // eslint-disable-line
  const rim = Math.max(1.2 * M, d * 0.2);
  const stubLen = (14 + Math.min(mark.d, 20) * 0.6) * M;
  const stubR = Math.min(Math.max(d * 0.09, 0.45 * M), 1.4 * M);
  const depth = (mark.depth ?? (mark.kind === "kerf" ? 8 : 18)) * M;
  const faceMat = useMemo(
    () => new THREE.MeshBasicMaterial({ map: holeFace(), transparent: true, polygonOffset: true, polygonOffsetFactor: -4 }),
    [],
  );
  const stubMat = useMemo(() => new THREE.MeshBasicMaterial({ transparent: true }), []);
  const boreMat = useMemo(
    () => new THREE.MeshBasicMaterial({ transparent: true, opacity: 0.45, depthTest: false, depthWrite: false }),
    [],
  );
  useEffect(() => () => [faceMat, stubMat, boreMat].forEach((m) => m.dispose()), [faceMat, stubMat, boreMat]);
  const color = hot ? RIM_HI : dim ? DIM : RIM;
  faceMat.color.copy(color);
  stubMat.color.copy(color);
  stubMat.opacity = dim ? 0.45 : 0.95;
  boreMat.color.copy(RIM_HI);

  useFrame(() => {
    const g = ref.current;
    if (!g) return;
    if (p.part) {
      const at = live.current.position.get(p.part.id);
      g.position.copy(at ?? toThree(p.part.center)).add(p.rel);
      g.position.y += live.current.lift;
    } else g.position.copy(p.rel);
  });

  const over = (e: ThreeEvent<PointerEvent>) => {
    e.stopPropagation();
    onHover(mark.key);
  };
  const kerf = mark.kind === "kerf" && mark.spot.along;
  const along = kerf ? dirThree(mark.spot.along!) : null;
  const kerfQ = useMemo(() => {
    if (!along) return null;
    const x = new THREE.Vector3().crossVectors(along, dir).normalize();
    return new THREE.Quaternion().setFromRotationMatrix(new THREE.Matrix4().makeBasis(x, along, dir));
  }, [along?.x, along?.y, along?.z, dir.x, dir.y, dir.z]); // eslint-disable-line
  const len = (mark.spot.len_mm ?? 60) * M;

  return (
    <group ref={ref} userData={{ hole: mark.step, row: mark.row }}>
      {kerf && kerfQ ? (
        <group quaternion={kerfQ}>
          {/* the kerf: the cut drawn dark, a hair proud of the face, its outline in the hole colour */}
          <mesh material={kerfMat} position={[0, 0, depth / 2 - 0.3 * M]} scale={[d, len, depth + 0.6 * M]}>
            <boxGeometry args={[1, 1, 1]} />
            <Edges color={color} threshold={10} />
          </mesh>
          <mesh material={hitMat} scale={[Math.max(d * 4, 0.012), len, 1]} position={[0, 0, -0.5 * M]}
                onPointerOver={over} onPointerOut={() => onHover(null)}>
            <planeGeometry args={[1, 1]} />
          </mesh>
        </group>
      ) : (
        <>
          <mesh geometry={unitDisc} material={faceMat} quaternion={q} scale={[d / 2 + rim, d / 2 + rim, 1]}
                position={out.clone().multiplyScalar(0.25 * M)} />
          <mesh geometry={unitCyl} material={stubMat} quaternion={qStub} scale={[stubR, stubLen, stubR]}
                position={out.clone().multiplyScalar(stubLen / 2)} />
          {hot && (
            <mesh geometry={unitCyl} material={boreMat} quaternion={qStub} scale={[d / 2, depth, d / 2]}
                  position={dir.clone().multiplyScalar(depth / 2)} renderOrder={5} />
          )}
          <mesh geometry={unitDisc} material={hitMat} quaternion={q}
                scale={[Math.max(d / 2 + 4 * M, 7 * M), Math.max(d / 2 + 4 * M, 7 * M), 1]}
                position={out.clone().multiplyScalar(0.5 * M)} onPointerOver={over} onPointerOut={() => onHover(null)} />
        </>
      )}
    </group>
  );
}

/** Dots of a fixed size on the screen, one per hole, following the parts. */
function HoleDots({ placed, live, hot, focus }: {
  placed: Placed[];
  live: MutableRefObject<LiveState>;
  hot: string | null;
  focus: Set<string> | null;
}) {
  const { points, geom } = useMemo(() => {
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.BufferAttribute(new Float32Array(Math.max(1, placed.length) * 3), 3));
    g.setAttribute("color", new THREE.BufferAttribute(new Float32Array(Math.max(1, placed.length) * 3), 3));
    const m = new THREE.PointsMaterial({
      size: 11, sizeAttenuation: false, map: dotTexture(), vertexColors: true, transparent: true, alphaTest: 0.2,
      depthWrite: false,
    });
    const pts = new THREE.Points(g, m);
    pts.renderOrder = 3;
    pts.raycast = () => undefined; // the glyphs under them take the mouse
    return { points: pts, geom: g };
  }, [placed.length]);
  useEffect(() => () => {
    geom.dispose();
    (points.material as THREE.Material).dispose();
  }, [points, geom]);
  useEffect(() => {
    const col = geom.attributes.color.array as Float32Array;
    placed.forEach((p, i) => {
      const key = `${p.mark.step}:${p.mark.row}`;
      const c = p.mark.key === hot || (focus && focus.has(key)) ? RIM_HI : focus && !focus.has(key) ? DIM : RIM;
      col.set([c.r, c.g, c.b], i * 3);
    });
    geom.attributes.color.needsUpdate = true;
  }, [placed, hot, focus, geom]);
  const v = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    const arr = geom.attributes.position.array as Float32Array;
    placed.forEach((p, i) => {
      if (p.part) {
        v.copy(live.current.position.get(p.part.id) ?? toThree(p.part.center)).add(p.rel);
        v.y += live.current.lift;
      } else v.copy(p.rel);
      v.addScaledVector(p.dir, -0.0012); // a hair out of the surface, so the wood does not hide it
      arr.set([v.x, v.y, v.z], i * 3);
    });
    geom.attributes.position.needsUpdate = true;
    geom.setDrawRange(0, placed.length);
    geom.computeBoundingSphere();
  });
  return <primitive object={points} />;
}

export function DrillHoles({
  marks, parts, live, hot, focus, onHover,
}: {
  marks: HoleMark[];
  parts: Map<string, PartData>;
  live: MutableRefObject<LiveState>;
  /** The hole under the mouse. */
  hot: string | null;
  /** Rows picked in the build guide (`step:row`): their holes stand out, the rest go pale. */
  focus: Set<string> | null;
  onHover: (key: string | null) => void;
}) {
  const placed = useMemo<Placed[]>(
    () =>
      marks
        .filter((m) => m.spot.part === "" || parts.has(m.spot.part))
        .map((m) => {
          const part = m.spot.part ? parts.get(m.spot.part) : undefined;
          const at = toThree(m.spot.at);
          return { mark: m, part, rel: part ? at.sub(toThree(part.center)) : at, dir: dirThree(m.spot.dir) };
        }),
    [marks, parts],
  );
  return (
    <>
      {placed.map((p) => {
        const row = `${p.mark.step}:${p.mark.row}`;
        return (
          <HoleGlyph
            key={p.mark.key}
            p={p}
            live={live}
            hot={p.mark.key === hot || !!focus?.has(row)}
            dim={!!focus && !focus.has(row)}
            onHover={onHover}
          />
        );
      })}
      <HoleDots placed={placed} live={live} hot={hot} focus={focus} />
    </>
  );
}
