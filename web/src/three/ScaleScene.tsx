import { useFrame, useThree, type ThreeEvent } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import type { LiveState } from "./Model";
import { Cat } from "./people/cat";
import { useModel } from "./people/load";
import { buildModel, chair, disposeModel, stool } from "./people/models";
import { Actor } from "./people/motion";
import { Rig } from "./people/rig";
import type { PersonKind, PersonPlan, ScalePlan, ThingPlan } from "./people/scale";

/**
 * The people and everyday things shown with the piece. They live: people breathe, look about, walk over and sit
 * down; the cat looks round. With reduced motion asked for, or in safe mode, they hold still.
 */

export const reducedMotion = () => typeof matchMedia !== "undefined" && matchMedia("(prefers-reduced-motion: reduce)").matches;

/** Where each person's head is now, for their label. */
export type Heads = MutableRefObject<Map<PersonKind, THREE.Vector3>>;

const seatKey = (p: PersonPlan) =>
  [p.stand.x, p.stand.z, p.stand.yaw, p.seat?.x, p.seat?.z, p.seat?.height, p.seat?.depth, p.seat?.yaw].map((v) => v?.toFixed(3) ?? "-").join(",");

function Person({ plan, seed, still, met, heads, onTap }: {
  plan: PersonPlan;
  seed: number;
  still: boolean;
  /** People who have already walked to their place once: they do not start over when the view comes back. */
  met: MutableRefObject<Set<string>>;
  heads: Heads;
  onTap?: (kind: PersonKind) => void;
}) {
  const scene = useModel(plan.file);
  const invalidate = useThree((s) => s.invalidate);
  const gl = useThree((s) => s.gl);
  const rig = useMemo(() => (scene ? new Rig(scene, plan.native, plan.stature) : null), [scene, plan.native, plan.stature]);
  const actor = useMemo(() => {
    if (!rig) return null;
    const a = new Actor(rig.build, plan.stand, plan.seat, seed);
    a.want = plan.sit && plan.seat ? "sit" : "stand";
    if (still || met.current.has(plan.kind)) a.settle();
    met.current.add(plan.kind);
    return a;
    // moves and wishes reach the actor through the effects below
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rig]);
  const key = seatKey(plan);
  const at = useRef(key);
  useEffect(() => {
    if (!actor) return;
    if (at.current !== key) {
      at.current = key;
      actor.move(plan.stand, plan.seat);
    }
    actor.want = plan.sit && plan.seat ? "sit" : "stand";
    if (still) actor.settle();
    invalidate();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [actor, key, plan.sit, still]);
  const seat = useMemo(() => (plan.own ? (plan.own.kind === "stool" ? stool(plan.own.height) : chair(plan.own.height)) : null), [plan.own?.kind, plan.own?.height]);
  useEffect(() => () => void (seat && disposeModel(seat)), [seat]);
  // gone: their label has nobody to name
  useEffect(() => {
    const all = heads.current;
    return () => void all.get(plan.kind)?.setScalar(NaN);
  }, [heads, plan.kind]);
  const seatAt = useRef<THREE.Group>(null);
  const hit = useRef<THREE.Mesh>(null);
  useFrame((_, dt) => {
    if (!rig || !actor) return;
    rig.pose(actor.step(still ? 0 : Math.min(dt, 0.05)));
    const head = rig.joint("head");
    head.y += plan.stature * 0.135;
    const h = heads.current.get(plan.kind);
    if (h) h.copy(head);
    else heads.current.set(plan.kind, head);
    if (hit.current) {
      const hips = rig.joint("pelvis");
      hit.current.position.set((hips.x + head.x) / 2, head.y / 2, (hips.z + head.z) / 2);
      hit.current.scale.set(plan.stature * 0.26, head.y, plan.stature * 0.26);
    }
    const s = plan.seat;
    if (seatAt.current && s) {
      const far = (s.slide ?? 0) * actor.slid;
      seatAt.current.position.set(s.x + Math.sin(s.yaw) * far, 0, s.z + Math.cos(s.yaw) * far);
      seatAt.current.rotation.y = s.yaw;
    }
  });
  const canSit = !!plan.seat && !!onTap;
  const tap = (e: ThreeEvent<MouseEvent>) => {
    if (e.delta > 4) return;
    e.stopPropagation();
    onTap!(plan.kind);
  };
  return (
    <>
      {scene && rig && <primitive object={scene} dispose={null} />}
      {seat && plan.seat && (
        <group ref={seatAt} position={[plan.seat.x, 0, plan.seat.z]} rotation-y={plan.seat.yaw}>
          <primitive object={seat} />
        </group>
      )}
      {scene && canSit && (
        // an unseen cylinder that takes the tap: testing the figure's own skin would be slow
        <mesh
          ref={hit}
          visible={false}
          onClick={tap}
          onPointerOver={() => (gl.domElement.style.cursor = "pointer")}
          onPointerOut={() => (gl.domElement.style.cursor = "")}
        >
          <cylinderGeometry args={[0.5, 0.5, 1, 10]} />
        </mesh>
      )}
    </>
  );
}

function Shoes({ file }: { file: "shoes-adult" | "shoes-child" }) {
  const scene = useModel(file);
  return scene ? <primitive object={scene} dispose={null} /> : null;
}

function LiveCat({ seed, still }: { seed: number; still: boolean }) {
  const cat = useMemo(() => new Cat(seed), [seed]);
  useFrame((_, dt) => {
    if (!still) cat.step(Math.min(dt, 0.05));
  });
  return <primitive object={cat.root} dispose={null} />;
}

function Built({ t }: { t: ThingPlan }) {
  const g = useMemo(() => buildModel(t.model, t.seed, t.width), [t.model, t.seed, t.width]);
  useEffect(() => () => void (g && disposeModel(g)), [g]);
  return g ? <primitive object={g} /> : null;
}

/** A thing in its place; on a drawer's bottom or a lid it goes along when that moves. */
function Thing({ t, live, still }: { t: ThingPlan; live: MutableRefObject<LiveState>; still: boolean }) {
  const ref = useRef<THREE.Group>(null);
  const home = useMemo(() => new THREE.Vector3(t.x, t.y, t.z), [t.x, t.y, t.z]);
  const turned = useMemo(() => new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), t.yaw), [t.yaw]);
  useFrame(() => {
    const g = ref.current;
    if (!g || !t.on) return;
    const m = live.current.moved?.get(t.on);
    g.position.copy(home);
    g.quaternion.copy(turned);
    g.visible = true;
    if (!m) return;
    if (t.lifts && (m.offset.lengthSq() > 1e-5 || Math.abs(m.q.w) < 0.9998)) g.visible = false;
    g.position.sub(m.pivot).applyQuaternion(m.q).add(m.pivot).add(m.offset);
    g.quaternion.premultiply(m.q);
  });
  return (
    <group ref={ref} position={home} quaternion={turned}>
      {t.model === "shoes-adult" || t.model === "shoes-child" ? <Shoes file={t.model} />
        : t.model === "cat" ? <LiveCat seed={t.seed} still={still} />
          : <Built t={t} />}
    </group>
  );
}

export function ScaleScene({ plan, live, heads, met, safe, onPerson }: {
  plan: ScalePlan;
  live: MutableRefObject<LiveState>;
  heads: Heads;
  met: MutableRefObject<Set<string>>;
  safe: boolean;
  onPerson?: (kind: PersonKind) => void;
}) {
  const still = useMemo(() => safe || reducedMotion(), [safe]);
  return (
    <>
      {plan.people.map((p, i) => (
        <Person key={p.kind} plan={p} seed={i + 1} still={still} met={met} heads={heads} onTap={onPerson} />
      ))}
      {plan.things.map((t) => (
        <Thing key={t.key + t.model} t={t} live={live} still={still} />
      ))}
    </>
  );
}
