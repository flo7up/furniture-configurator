import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import type { FilmFrame, FilmHole } from "../film/plan";
import type { FilmPlayer } from "../film/player";
import type { CatalogInfo, JointData, ModelResult, PartData } from "../types";
import { body, cornerAttached, Linkage, type Attached, type LinkData } from "./Joints";
import { applyPose, moverPose, partGeometry, partTurn, toThree, type LiveState, type Moved } from "./Model";
import { woodForm, woodMaterials } from "./wood";

/**
 * The piece being built, played by a FilmPlayer: boards, fittings, holes and the tool at work, each where the
 * film's plan (film/plan.ts) says at this moment. It stands in for <Model> while the film runs.
 */

/** Bare wood beside the same wood oiled: paler and a little cooler (the oil deepens it). */
const BARE = new THREE.Color(1.24, 1.27, 1.32);
const WHITE = new THREE.Color(1, 1, 1);

type Frame = MutableRefObject<FilmFrame>;

function FilmPart({ part, radiusMm, paint, frame, live }: {
  part: PartData; radiusMm: number; paint: string | null; frame: Frame; live: MutableRefObject<LiveState>;
}) {
  const ref = useRef<THREE.Mesh>(null);
  const gl = useThree((s) => s.gl);
  const { geom, rot } = useMemo(() => partGeometry(part, radiusMm), [part, radiusMm]);
  const baseQ = useMemo(() => partTurn(part, rot), [part, rot]);
  const form = woodForm(part.stock_category);
  const wood = useMemo(() => woodMaterials(part.species, form, gl), [part.species, form, gl]);
  const coat = useMemo(() => (paint ? woodMaterials(part.species, form, gl, paint) : null), [part.species, form, gl, paint]);
  const gloss = useMemo(() => wood.map((m) => m.clearcoat), [wood]);
  useEffect(() => () => geom.dispose(), [geom]);
  useEffect(() => () => wood.forEach((m) => m.dispose()), [wood]);
  useEffect(() => () => coat?.forEach((m) => m.dispose()), [coat]);
  useFrame(() => {
    const mesh = ref.current;
    const f = frame.current.parts.get(part.id);
    if (!mesh || !f) return;
    mesh.visible = f.scale > 0;
    mesh.position.copy(f.p);
    mesh.quaternion.copy(f.q);
    const moved = live.current.moved?.get(part.id);
    if (moved) {
      applyPose(mesh.position, moved);
      mesh.quaternion.premultiply(moved.q);
    }
    mesh.quaternion.multiply(baseQ);
    mesh.scale.setScalar(Math.max(f.scale, 1e-3));
    if (coat && f.bare < 0.5) mesh.material = coat;
    else {
      mesh.material = wood;
      wood.forEach((m, i) => {
        m.color.copy(WHITE).lerp(BARE, f.bare);
        m.clearcoat = gloss[i] * (1 - f.bare);
      });
    }
  });
  return <mesh ref={ref} geometry={geom} material={wood} userData={{ part: part.id }} castShadow receiveShadow />;
}

function FilmJoint({ joint, parts, params, frame, live }: {
  joint: JointData; parts: Map<string, PartData>; params: Record<string, unknown>; frame: Frame; live: MutableRefObject<LiveState>;
}) {
  const ref = useRef<THREE.Group>(null);
  const base = useMemo(() => toThree(joint.position), [joint]);
  const content = useMemo(() => body(joint, parts, params), [joint, parts, params]);
  const attached = useMemo(() => cornerAttached(joint, parts, params), [joint, parts, params]);
  const links = (joint.params.links as LinkData[] | undefined) ?? [];
  useFrame(() => {
    const g = ref.current;
    if (!g) return;
    const off = frame.current.joints.get(joint.id);
    g.visible = !!off;
    if (!off) return;
    g.position.copy(base).add(off);
    g.quaternion.identity();
    const pose = live.current.moved?.get(joint.id);
    if (pose) {
      applyPose(g.position, pose);
      g.quaternion.copy(pose.q);
    }
  });
  return (
    <>
      <group ref={ref} userData={{ joint: joint.id }}>
        {content}
        {links.map((l, i) => (
          <Linkage key={i} link={l} base={base} live={live} />
        ))}
      </group>
      {attached.map((a, i) => (
        <OnFilmPart key={i} a={a} part={parts.get(a.part)} frame={frame} />
      ))}
    </>
  );
}

/** A saw kerf or a hanger bolt on its part, once the step that makes it has come. */
function OnFilmPart({ a, part, frame }: { a: Attached; part: PartData | undefined; frame: Frame }) {
  const ref = useRef<THREE.Group>(null);
  const rel = useMemo(() => (part ? toThree(a.at).sub(toThree(part.center)) : new THREE.Vector3()), [a, part]);
  useFrame(() => {
    const g = ref.current;
    const f = part && frame.current.parts.get(part.id);
    if (!g || !f) return;
    g.visible = a.kind === "kerf" ? frame.current.kerfs : frame.current.bolts;
    g.quaternion.copy(f.q);
    g.position.copy(rel).applyQuaternion(f.q).add(f.p);
  });
  return <group ref={ref}>{a.node}</group>;
}

const disc = new THREE.CircleGeometry(0.5, 20);
const holeMat = new THREE.MeshBasicMaterial({ color: "#2a2019", polygonOffset: true, polygonOffsetFactor: -4 });
const Z = new THREE.Vector3(0, 0, 1);

/** The holes drilled so far: a dark disc on the wood each. */
function FilmHoles({ holes, parts, frame }: { holes: FilmHole[]; parts: Map<string, PartData>; frame: Frame }) {
  const ref = useRef<THREE.InstancedMesh>(null);
  const at = useMemo(
    () => holes.map((h) => ({
      h,
      rel: h.part && parts.has(h.part) ? h.at.clone().sub(toThree(parts.get(h.part)!.center)) : h.at.clone(),
      q: new THREE.Quaternion().setFromUnitVectors(Z, h.dir.clone().negate()),
    })),
    [holes, parts],
  );
  const m = useMemo(() => new THREE.Matrix4(), []);
  const p = useMemo(() => new THREE.Vector3(), []);
  const q = useMemo(() => new THREE.Quaternion(), []);
  const s = useMemo(() => new THREE.Vector3(), []);
  useFrame(() => {
    const mesh = ref.current;
    if (!mesh) return;
    const f = frame.current;
    let n = 0;
    for (const { h, rel, q: turn } of at) {
      if (f.t < h.t) continue;
      const pf = h.part ? f.parts.get(h.part) : undefined;
      if (h.part && !pf) continue;
      p.copy(rel).addScaledVector(h.dir, -0.0003);
      if (pf) {
        p.applyQuaternion(pf.q).add(pf.p);
        q.copy(pf.q).multiply(turn);
      } else {
        // in the wall: it does not go with the piece
        q.copy(f.group.q).invert();
        p.sub(f.group.p).applyQuaternion(q);
        q.multiply(turn);
      }
      mesh.setMatrixAt(n++, m.compose(p, q, s.setScalar(h.d)));
    }
    mesh.count = n;
    mesh.visible = n > 0;
    mesh.instanceMatrix.needsUpdate = true;
  });
  return <instancedMesh ref={ref} args={[disc, holeMat, Math.max(1, holes.length)]} frustumCulled={false} />;
}

// ---- the tools ------------------------------------------------------------------------------------------------------

const shell = new THREE.MeshStandardMaterial({ color: "#3f6d5c", roughness: 0.55, transparent: true });
const grip = new THREE.MeshStandardMaterial({ color: "#2c2f30", roughness: 0.85, transparent: true });
const metal = new THREE.MeshStandardMaterial({ color: "#b9bfc4", metalness: 0.75, roughness: 0.32, transparent: true });
const beech = new THREE.MeshStandardMaterial({ color: "#c99f6b", roughness: 0.6, transparent: true });
const TOOL_MATS = [shell, grip, metal, beech];

/** A cordless drill, the tip of its bit at the origin, pointing along -Z; about 20 cm long and high. */
function Drill({ spin }: { spin: MutableRefObject<THREE.Group | null> }) {
  const housing = useMemo(() => new RoundedBoxGeometry(0.062, 0.068, 0.125, 4, 0.024), []);
  const handle = useMemo(() => new RoundedBoxGeometry(0.036, 0.11, 0.046, 4, 0.015), []);
  const battery = useMemo(() => new RoundedBoxGeometry(0.064, 0.044, 0.096, 4, 0.01), []);
  useEffect(() => () => [housing, handle, battery].forEach((g) => g.dispose()), [housing, handle, battery]);
  return (
    <>
      <group ref={spin}>
        <mesh name="bit" material={metal} position={[0, 0, 0.034]} rotation-x={Math.PI / 2}>
          <cylinderGeometry args={[0.5, 0.5, 0.068, 14]} />
        </mesh>
        {/* a flat across the bit, so it is seen turning */}
        <mesh name="flute" material={grip} position={[0, 0, 0.03]}>
          <boxGeometry args={[1.04, 0.22, 0.05]} />
        </mesh>
        <mesh material={grip} position={[0, 0, 0.085]} rotation-x={-Math.PI / 2} castShadow>
          <cylinderGeometry args={[0.011, 0.02, 0.036, 20]} />
        </mesh>
      </group>
      <mesh material={metal} position={[0, 0, 0.107]} rotation-x={Math.PI / 2}>
        <cylinderGeometry args={[0.023, 0.023, 0.01, 24]} />
      </mesh>
      <mesh geometry={housing} material={shell} position={[0, 0.002, 0.172]} castShadow />
      <mesh geometry={handle} material={grip} position={[0, -0.075, 0.196]} rotation-x={-0.14} castShadow />
      <mesh geometry={battery} material={shell} position={[0, -0.142, 0.186]} castShadow />
    </>
  );
}

/** A fine back saw: teeth at the origin along X, the blade standing up along Y, its handle at +X. */
function Saw() {
  const blade = useMemo(() => {
    const s = new THREE.Shape();
    s.moveTo(-0.14, 0);
    s.lineTo(0.12, 0);
    s.lineTo(0.12, 0.062);
    s.lineTo(-0.14, 0.05);
    const g = new THREE.ExtrudeGeometry(s, { depth: 0.0008, bevelEnabled: false });
    g.translate(0, 0, -0.0004);
    return g;
  }, []);
  const handle = useMemo(() => new RoundedBoxGeometry(0.13, 0.03, 0.024, 4, 0.011), []);
  useEffect(() => () => [blade, handle].forEach((g) => g.dispose()), [blade, handle]);
  return (
    <>
      <mesh geometry={blade} material={metal} castShadow />
      <mesh material={grip} position={[-0.01, 0.055, 0]} rotation-z={0.046} castShadow>
        <boxGeometry args={[0.26, 0.01, 0.005]} />
      </mesh>
      <mesh geometry={handle} material={beech} position={[0.182, 0.05, 0]} rotation-z={0.12} castShadow />
    </>
  );
}

function Tool({ frame }: { frame: Frame }) {
  const ref = useRef<THREE.Group>(null);
  const drill = useRef<THREE.Group>(null);
  const saw = useRef<THREE.Group>(null);
  const spin = useRef<THREE.Group | null>(null);
  const turn = useRef(0);
  useFrame((_, dt) => {
    const g = ref.current;
    if (!g) return;
    const x = frame.current.tool;
    g.visible = !!x && x.show > 0.01;
    if (!x || !g.visible) return;
    g.position.copy(x.p);
    g.quaternion.copy(x.q);
    for (const m of TOOL_MATS) m.opacity = x.show;
    if (drill.current) drill.current.visible = x.tool === "drill";
    if (saw.current) saw.current.visible = x.tool === "saw";
    if (spin.current) {
      if (x.turning) turn.current += Math.min(dt, 0.05) * 26;
      spin.current.rotation.z = turn.current;
      for (const c of spin.current.children) {
        if (c.name === "bit") c.scale.set(x.d, 1, x.d);
        if (c.name === "flute") c.scale.set(x.d, x.d, 1);
      }
    }
  });
  return (
    <group ref={ref} visible={false}>
      <group ref={drill}>
        <Drill spin={spin} />
      </group>
      <group ref={saw}>
        <Saw />
      </group>
    </group>
  );
}

export function BuildFilm({ player, result, connections }: {
  player: FilmPlayer; result: ModelResult; connections: CatalogInfo["connections"];
}) {
  const invalidate = useThree((s) => s.invalidate);
  const group = useRef<THREE.Group>(null);
  const frame = useRef<FilmFrame>(player.film.sample(player.t));
  const live = useRef<LiveState>({ factor: new Map(), position: new Map(), lift: 0, moved: new Map() });
  const parts = useMemo(() => new Map(result.parts.map((p) => [p.id, p])), [result.parts]);
  useEffect(() => player.subscribe(() => invalidate()), [player, invalidate]);
  useFrame((_, dt) => {
    player.tick(Math.min(dt, 0.1));
    const f = (frame.current = player.film.sample(player.t));
    if (group.current) {
      group.current.position.copy(f.group.p);
      group.current.quaternion.copy(f.group.q);
    }
    const moved = live.current.moved as Map<string, Moved>;
    moved.clear();
    (result.movers ?? []).forEach((m, i) => {
      const o = f.open[i] ?? 0;
      if (o < 1e-4) return;
      const pose = moverPose(m, o);
      for (const id of [...m.parts, ...m.joints]) moved.set(id, pose);
    });
    if (player.playing) invalidate();
  }, -1);
  const radius = result.edge_radius_mm ?? 3;
  return (
    <group ref={group}>
      {result.parts.map((p) => (
        <FilmPart key={p.id} part={p} radiusMm={radius} paint={result.finish?.colour ?? null} frame={frame} live={live} />
      ))}
      {result.joints.map((j) => (
        <FilmJoint key={j.id} joint={j} parts={parts} params={connections[j.connection]?.params ?? {}} frame={frame} live={live} />
      ))}
      <FilmHoles holes={player.film.holes} parts={parts} frame={frame} />
      <Tool frame={frame} />
    </group>
  );
}
