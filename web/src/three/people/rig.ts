import * as THREE from "three";

/**
 * Posing a figure. Its bones have no turn of their own at rest (scripts/build_people.py), so a pose is a turn
 * per bone in plain x (the figure's left), y (up), z (forward). Legs and arms are solved from where the feet and
 * hands should be, so a foot stays put on the floor whatever the seat height or the person's size.
 * All positions given here are world metres; the figure itself is scaled by `scale` to its height.
 */

export type Side = 0 | 1; // left, right
const SFX = ["l", "r"] as const;
const FINGERS = ["index", "middle", "ring", "pinky"] as const;

export interface HandPose {
  /** The wrist, world. */
  at: THREE.Vector3;
  /** Where the elbow points. */
  elbow: THREE.Vector3;
  /** Which way the fingers and the palm face; without them the hand follows the forearm. */
  fingers?: THREE.Vector3;
  palm?: THREE.Vector3;
  /** 0 flat, 1 a loose fist. */
  curl: number;
}

export interface FootPose {
  /** Where the middle of the ankle is when the foot is flat, world. */
  at: THREE.Vector3;
  yaw: number;
  /** Heel up (positive) turning about the ball of the foot, toes up (negative) about the heel. */
  pitch: number;
  /** The foot hangs free: it turns about the ankle instead. */
  free?: boolean;
}

export interface Pose {
  pelvis: THREE.Vector3;
  /** Forward tilt, turn and sideways lean of the pelvis. */
  tilt: number;
  yaw: number;
  lean: number;
  chest: { tilt: number; yaw: number; lean: number };
  head: { tilt: number; yaw: number; lean: number };
  feet: [FootPose, FootPose];
  hands: [HandPose, HandPose];
  /** How far the knees point outwards from straight ahead. */
  splay: number;
  /** Shoulders lifted by breathing (metres). */
  breath: number;
}

/** Sizes of the figure's own body, in world metres at its height. */
export interface Build {
  stature: number;
  hipY: number;
  hipX: number;
  thigh: number;
  shin: number;
  /** Ankle above the sole of the shoe. */
  ankle: number;
  shoulderY: number;
  shoulderX: number;
  upperArm: number;
  foreArm: number;
  /** Ankle to the ball of the foot, forwards. */
  ball: number;
  /** Height of the hips with the legs straight under them (at rest they stand apart). */
  tall: number;
}

const eulerQ = (tilt: number, yaw: number, lean: number) =>
  new THREE.Quaternion().setFromEuler(new THREE.Euler(tilt, yaw, lean, "YXZ"));

/** The turn that takes one direction with its hinge to another. */
function turn(dir0: THREE.Vector3, hinge0: THREE.Vector3, dir1: THREE.Vector3, hinge1: THREE.Vector3) {
  const frame = (d: THREE.Vector3, h: THREE.Vector3) => {
    const x = d.clone().normalize();
    const y = h.clone().addScaledVector(x, -h.dot(x)).normalize();
    return new THREE.Matrix4().makeBasis(x, y, new THREE.Vector3().crossVectors(x, y));
  };
  return new THREE.Quaternion().setFromRotationMatrix(frame(dir1, hinge1).multiply(frame(dir0, hinge0).transpose()));
}

export class Rig {
  readonly root: THREE.Object3D;
  readonly scale: number;
  readonly build: Build;
  private bones = new Map<string, THREE.Object3D>();
  private rest = new Map<string, THREE.Vector3>();
  private q = new Map<string, THREE.Quaternion>();
  private p = new Map<string, THREE.Vector3>();
  private parent = new Map<string, string>();

  /** `scene` is the loaded figure (its own copy), `native` the height it was made at, `stature` the height wanted. */
  constructor(scene: THREE.Object3D, native: number, stature: number) {
    this.root = scene;
    this.scale = stature / native;
    scene.scale.setScalar(this.scale);
    const base = scene.getObjectByName("Root")!;
    base.traverse((o) => {
      this.bones.set(o.name, o);
      const up = o === base ? null : this.rest.get(o.parent!.name)!;
      this.rest.set(o.name, up ? up.clone().add(o.position) : o.position.clone());
      if (up) this.parent.set(o.name, o.parent!.name);
    });
    const r = (n: string) => this.rest.get(n)!;
    const k = this.scale;
    this.build = {
      stature,
      hipY: r("thigh_l").y * k,
      hipX: r("thigh_l").x * k,
      thigh: r("thigh_l").distanceTo(r("calf_l")) * k,
      shin: r("calf_l").distanceTo(r("foot_l")) * k,
      ankle: r("foot_l").y * k,
      shoulderY: r("upperarm_l").y * k,
      shoulderX: r("upperarm_l").x * k,
      upperArm: r("upperarm_l").distanceTo(r("lowerarm_l")) * k,
      foreArm: r("lowerarm_l").distanceTo(r("hand_l")) * k,
      ball: (r("ball_l").z - r("foot_l").z) * k,
      tall: (r("foot_l").y + r("calf_l").distanceTo(r("foot_l")) + r("thigh_l").distanceTo(r("calf_l"))
        + r("pelvis").y - r("thigh_l").y) * k,
    };
  }

  /** Turn a bone to `q` (world); where it sits follows from its parent. */
  private set(name: string, q: THREE.Quaternion) {
    const bone = this.bones.get(name);
    if (!bone) return;
    const up = this.parent.get(name);
    const pq = up ? this.q.get(up)! : new THREE.Quaternion();
    bone.quaternion.copy(pq).invert().multiply(q);
    this.q.set(name, q);
    this.p.set(name, this.where(name));
  }

  /** Where a bone starts, given its parent's pose (figure units). */
  private where(name: string): THREE.Vector3 {
    const up = this.parent.get(name);
    if (!up) return new THREE.Vector3();
    if (name === "pelvis") return this.bones.get(name)!.position.clone();
    return this.rest.get(name)!.clone().sub(this.rest.get(up)!).applyQuaternion(this.q.get(up)!).add(this.p.get(up)!);
  }

  /** Two bones reaching from a joint to `goal` (figure units), the middle joint pointing to `pole`. */
  private limb(a: string, b: string, c: string, goal: THREE.Vector3, pole: THREE.Vector3, restPole: THREE.Vector3) {
    const s = this.where(a);
    const r = (n: string) => this.rest.get(n)!;
    const la = r(a).distanceTo(r(b));
    const lb = r(b).distanceTo(r(c));
    const dir = goal.clone().sub(s);
    const d = THREE.MathUtils.clamp(dir.length(), Math.abs(la - lb) + 1e-4, (la + lb) * 0.9995);
    dir.normalize();
    const out = pole.clone().addScaledVector(dir, -pole.dot(dir)).normalize();
    const x = (la * la + d * d - lb * lb) / (2 * d);
    const mid = s.clone().addScaledVector(dir, x).addScaledVector(out, Math.sqrt(Math.max(0, la * la - x * x)));
    const end = s.clone().addScaledVector(dir, d);
    const hinge = new THREE.Vector3().crossVectors(out, dir);
    const d0 = r(b).clone().sub(r(a));
    const d1 = r(c).clone().sub(r(b));
    const hinge0 = new THREE.Vector3().crossVectors(restPole, d0.clone().normalize());
    this.set(a, turn(d0, hinge0, mid.clone().sub(s), hinge));
    this.set(b, turn(d1, hinge0, end.sub(mid), hinge));
  }

  pose(p: Pose) {
    const k = 1 / this.scale;
    const inFigure = (v: THREE.Vector3) => v.clone().multiplyScalar(k);
    this.set("Root", new THREE.Quaternion());
    this.bones.get("pelvis")!.position.copy(p.pelvis).multiplyScalar(k);
    const hips = eulerQ(p.tilt, p.yaw, p.lean);
    this.set("pelvis", hips);

    // the back bends a third at each of its three joints
    let q = hips;
    const bend = eulerQ(p.chest.tilt / 3, p.chest.yaw / 3, p.chest.lean / 3);
    for (const b of ["spine_01", "spine_02", "spine_03"]) {
      q = q.clone().multiply(bend);
      this.set(b, q);
    }
    const chest = q;
    const look = (f: number) => eulerQ(p.head.tilt * f, p.head.yaw * f, p.head.lean * f);
    this.set("neck_01", chest.clone().multiply(look(0.4)));
    this.set("head", this.q.get("neck_01")!.clone().multiply(look(0.6)));

    const ahead = new THREE.Vector3(0, 0, 1).applyAxisAngle(new THREE.Vector3(0, 1, 0), p.yaw);
    for (const s of [0, 1] as Side[]) {
      const x = SFX[s];
      const sign = s === 0 ? 1 : -1;
      this.foot(s, p.feet[s], ahead, sign * p.splay);
      const h = p.hands[s];
      // the shoulder lifts a little with the breath and when the arm goes up
      this.set(`clavicle_${x}`, chest.clone().multiply(eulerQ(0, 0, sign * (p.breath * 1.6))));
      const goal = inFigure(h.at);
      this.limb(`upperarm_${x}`, `lowerarm_${x}`, `hand_${x}`, goal, h.elbow, new THREE.Vector3(0, 0, -1));
      this.hand(s, h);
    }
  }

  private foot(s: Side, f: FootPose, ahead: THREE.Vector3, splay: number) {
    const x = SFX[s];
    const k = 1 / this.scale;
    const yawQ = new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), f.yaw);
    const turned = yawQ.clone().multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), f.pitch));
    const ankle = f.at.clone();
    if (!f.free && Math.abs(f.pitch) > 1e-4) {
      // roll over the ball of the foot (heel up) or on the heel (toes up): that point stays on the floor
      const pivot = new THREE.Vector3(0, -this.build.ankle, f.pitch > 0 ? this.build.ball : -this.build.ball * 0.45);
      ankle.add(pivot.clone().applyQuaternion(yawQ)).sub(pivot.clone().applyQuaternion(turned));
    }
    const pole = ahead.clone().applyAxisAngle(new THREE.Vector3(0, 1, 0), splay);
    pole.y += 0.02;
    this.limb(`thigh_${x}`, `calf_${x}`, `foot_${x}`, ankle.multiplyScalar(k), pole, new THREE.Vector3(0, 0, 1));
    this.set(`foot_${x}`, turned);
    // the toes stay flat while the heel lifts
    this.set(`ball_${x}`, !f.free && f.pitch > 0 ? yawQ.clone().multiply(new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), f.pitch * 0.15)) : turned);
  }

  private hand(s: Side, h: HandPose) {
    const x = SFX[s];
    const r = (n: string) => this.rest.get(n)!;
    const wrist = r(`hand_${x}`);
    const f0 = r(`middle_01_${x}`).clone().sub(wrist).normalize();
    const idx = r(`index_01_${x}`).clone().sub(wrist);
    const pky = r(`pinky_01_${x}`).clone().sub(wrist);
    const n0 = (s === 0 ? new THREE.Vector3().crossVectors(pky, idx) : new THREE.Vector3().crossVectors(idx, pky)).normalize();
    const q = h.fingers && h.palm ? turn(f0, n0, h.fingers, h.palm) : this.q.get(`lowerarm_${x}`)!.clone();
    this.set(`hand_${x}`, q);
    const axis = new THREE.Vector3().crossVectors(f0, n0).normalize();
    FINGERS.forEach((name, i) => {
      // the model's hand is spread wide; at ease the fingers lie nearly side by side
      const own = r(`${name}_02_${x}`).clone().sub(r(`${name}_01_${x}`));
      own.addScaledVector(n0, -own.dot(n0)).normalize();
      const close = new THREE.Quaternion().slerp(new THREE.Quaternion().setFromUnitVectors(own, f0), 0.8);
      const c = h.curl * (0.75 + 0.12 * i);
      [0.45, 1.1, 1.55].forEach((f, j) => {
        this.set(`${name}_0${j + 1}_${x}`, q.clone().multiply(new THREE.Quaternion().setFromAxisAngle(axis, c * f)).multiply(close));
      });
    });
    for (let j = 1; j <= 3; j++) this.set(`thumb_0${j}_${x}`, q.clone().multiply(new THREE.Quaternion().setFromAxisAngle(axis, h.curl * 0.18 * j)));
  }

  /** A joint's place in the last pose, world. */
  joint(name: string): THREE.Vector3 {
    return (this.p.get(name) ?? new THREE.Vector3()).clone().multiplyScalar(this.scale);
  }
}
