import * as THREE from "three";
import type { Build, FootPose, HandPose, Pose, Side } from "./rig";

/**
 * How a figure stands, walks to a seat, sits down and gets up again. Everything is worked out from the seat's
 * real height and depth and the person's own legs: feet reach the floor or dangle, knees come up on a low
 * bench, as they would on the real piece. World metres, y up; yaw 0 looks to the front (+z).
 */

export interface Place {
  x: number;
  z: number;
  yaw: number;
}

/** A seat: the middle of where the person sits, and how far the board runs in front of and behind that. */
export interface Seat extends Place {
  height: number;
  /** From the seat's front edge to its back edge. */
  depth: number;
  /** What stands behind the seat's back edge stops the person there; without it they may sit further back. */
  frontAt: { x: number; z: number };
  /** Pushed forward this far once seated (a chair to a table), metres. */
  slide?: number;
}

export type Activity = "stand" | "sit";

const v3 = (x: number, y: number, z: number) => new THREE.Vector3(x, y, z);
const clamp = THREE.MathUtils.clamp;
const lerp = THREE.MathUtils.lerp;
const smooth = (t: number) => {
  const u = clamp(t, 0, 1);
  return u * u * (3 - 2 * u);
};
const bump = (t: number) => Math.sin(Math.PI * clamp(t, 0, 1));
const Y = v3(0, 1, 0);

/** A point given in a person's own frame (x their left, z ahead of them) in the world. */
function at(p: Place, x: number, y: number, z: number) {
  return v3(x, y, z).applyAxisAngle(Y, p.yaw).add(v3(p.x, 0, p.z));
}
const dirAt = (yaw: number, x: number, y: number, z: number) => v3(x, y, z).applyAxisAngle(Y, yaw).normalize();
const turnTo = (a: number, b: number, t: number) => {
  let d = (b - a) % (2 * Math.PI);
  if (d > Math.PI) d -= 2 * Math.PI;
  if (d < -Math.PI) d += 2 * Math.PI;
  return a + d * t;
};

/** Slow, never quite repeating drift for looking about and shifting weight: -1..1. */
function drift(t: number, seed: number) {
  return 0.55 * Math.sin(t * 0.37 + seed * 1.7) + 0.3 * Math.sin(t * 0.83 + seed * 4.1) + 0.15 * Math.sin(t * 1.61 + seed * 2.3);
}
/** Looks one way for a while, then another: held values with quick turns between them, -1..1. */
function glance(t: number, seed: number) {
  const span = 3.4;
  const k = Math.floor(t / span);
  const pick = (n: number) => {
    const s = Math.sin((n + 1) * 127.1 + seed * 311.7) * 43758.5453;
    return (s - Math.floor(s)) * 2 - 1;
  };
  return lerp(pick(k - 1), pick(k), smooth((t / span - k) * 5));
}

const mix3 = (a: THREE.Vector3, b: THREE.Vector3, t: number) => a.clone().lerp(b, t);

function mixHand(a: HandPose, b: HandPose, t: number): HandPose {
  return {
    at: mix3(a.at, b.at, t),
    elbow: mix3(a.elbow, b.elbow, t).normalize(),
    fingers: a.fingers && b.fingers ? mix3(a.fingers, b.fingers, t).normalize() : (t < 0.5 ? a.fingers : b.fingers),
    palm: a.palm && b.palm ? mix3(a.palm, b.palm, t).normalize() : (t < 0.5 ? a.palm : b.palm),
    curl: lerp(a.curl, b.curl, t),
  };
}

/** Hands hanging at the sides: worked out from where the shoulders are. */
function hanging(b: Build, p: Place, pelvis: THREE.Vector3, swing: [number, number] = [0, 0]): [HandPose, HandPose] {
  const drop = pelvis.y - b.hipY; // the whole body is this much lower than standing straight
  const reach = (b.upperArm + b.foreArm) * 0.975;
  return ([0, 1] as Side[]).map((s) => {
    const sign = s === 0 ? 1 : -1;
    const a = swing[s];
    const local = v3(sign * (b.shoulderX + reach * 0.13), b.shoulderY + drop - reach * Math.cos(a), reach * (Math.sin(a) + 0.05));
    const fwd = Math.sin(a);
    return {
      at: local.applyAxisAngle(Y, p.yaw).add(v3(pelvis.x, 0, pelvis.z)),
      elbow: dirAt(p.yaw, sign * 0.25, 0, -1),
      fingers: dirAt(p.yaw, -sign * 0.05, -1, 0.12 + fwd * 0.5),
      palm: dirAt(p.yaw, -sign, -0.05, 0.05 + (fwd > 0 ? fwd * 0.1 : 0)),
      curl: 0.42,
    };
  }) as [HandPose, HandPose];
}

export function standing(b: Build, p: Place, t: number, seed: number, life = 1): Pose {
  const w = drift(t * 0.8, seed) * life; // weight from one leg to the other
  const breath = (Math.sin(t * 1.55 + seed) * 0.5 + 0.5) * 0.012 * life;
  const pelvis = at(p, w * 0.014 * b.stature, b.tall * 0.994, -0.004 * b.stature);
  const footX = b.hipX * 0.92;
  const feet = ([0, 1] as Side[]).map((s): FootPose => {
    const sign = s === 0 ? 1 : -1;
    return { at: at(p, sign * footX, b.ankle, s === 0 ? 0.012 : -0.012), yaw: p.yaw + sign * 0.14, pitch: 0 };
  }) as [FootPose, FootPose];
  const hands = hanging(b, p, pelvis);
  hands.forEach((h, s) => h.at.addScaledVector(dirAt(p.yaw, 0, 0, 1), drift(t * 0.9, seed + 3 + s) * 0.012 * life));
  const g = glance(t, seed) * life;
  return {
    pelvis, tilt: 0.02, yaw: p.yaw, lean: w * 0.028,
    chest: { tilt: -0.01 + breath * 0.8, yaw: g * 0.08, lean: -w * 0.045 },
    head: { tilt: 0.04 + 0.07 * drift(t * 0.7, seed + 9) * life, yaw: g * 0.4, lean: 0.03 * w },
    feet, hands, splay: 0.16, breath,
  };
}

/** Where a person's hips and feet go on a seat. */
export function sitting(b: Build, seat: Seat) {
  const flesh = 0.05 * b.stature; // hip joint above the board
  const hipY = seat.height + flesh;
  const local = (p: { x: number; z: number }) => v3(p.x - seat.x, 0, p.z - seat.z).applyAxisAngle(Y, -seat.yaw);
  const front = local(seat.frontAt).z;
  // the hollow of the knee just clears the front edge, if the seat is deep enough behind the person
  const deepest = front - seat.depth + 0.075 * b.stature;
  const hipZ = Math.max(deepest, front + 0.035 * b.stature - b.thigh * 0.9);
  const dangle = hipY - b.ankle > b.shin * 1.02;
  let ankleY = b.ankle;
  let ankleZ: number;
  let kneeY: number;
  if (dangle) {
    kneeY = hipY - 0.03 * b.thigh;
    ankleY = kneeY - b.shin * 0.995;
    ankleZ = hipZ + b.thigh + 0.02;
  } else {
    // the shin stands nearly upright; on a low seat the feet come a little forward and the knees go up
    kneeY = Math.min(b.ankle + b.shin * 0.985, hipY + b.thigh * 0.62);
    const thighAhead = Math.sqrt(Math.max(0.05, b.thigh ** 2 - (kneeY - hipY) ** 2));
    ankleZ = hipZ + thighAhead + Math.sqrt(Math.max(0, b.shin ** 2 - (kneeY - b.ankle) ** 2)) * 0.9;
  }
  const kneeZ = hipZ + Math.sqrt(Math.max(0.01, b.thigh ** 2 - (kneeY - hipY) ** 2));
  return { hipY, hipZ, kneeY, kneeZ, ankleY, ankleZ, front, dangle };
}

function seated(b: Build, seat: Seat, t: number, seed: number, life = 1): Pose {
  const k = sitting(b, seat);
  const breath = (Math.sin(t * 1.5 + seed) * 0.5 + 0.5) * 0.012 * life;
  const w = drift(t * 0.7, seed) * life;
  const pelvis = at(seat, w * 0.006, k.hipY, k.hipZ);
  const young = clamp((1.45 - b.stature) / 0.5, 0, 1);
  const footX = b.hipX * (1.02 + 0.1 * young);
  const swing = k.dangle ? 0.05 + young * 0.2 : 0;
  // children let their legs swing for a while, then hold them still
  const mood = smooth(drift(t * 0.6, seed + 5) * 1.6 + 0.6);
  const feet = ([0, 1] as Side[]).map((s): FootPose => {
    const sign = s === 0 ? 1 : -1;
    if (!k.dangle) return { at: at(seat, sign * footX, k.ankleY, k.ankleZ + (s === 0 ? 0.02 : -0.02)), yaw: seat.yaw + sign * 0.12, pitch: 0 };
    const a = swing * mood * Math.sin(t * 3.1 + s * Math.PI) * life + 0.06;
    return {
      at: at(seat, sign * footX * 0.92, k.kneeY - b.shin * Math.cos(a), k.kneeZ + b.shin * Math.sin(a)),
      yaw: seat.yaw + sign * 0.08, pitch: 0.32 - a * 0.5, free: true,
    };
  }) as [FootPose, FootPose];
  const g = glance(t, seed + 2) * life;
  const hands = ([0, 1] as Side[]).map((s): HandPose => {
    const sign = s === 0 ? 1 : -1;
    const f = 0.56 + 0.05 * drift(t * 0.5, seed + 7 + s) * life;
    const y = lerp(k.hipY, k.kneeY, f) + 0.052 * b.stature;
    const slope = (k.kneeY - k.hipY) / Math.max(0.1, k.kneeZ - k.hipZ);
    return {
      at: at(seat, sign * footX * 0.98, y, lerp(k.hipZ, k.kneeZ, f)),
      elbow: dirAt(seat.yaw, sign * 0.55, -0.35, -1),
      fingers: dirAt(seat.yaw, -sign * 0.22, slope - 0.12, 1),
      palm: dirAt(seat.yaw, 0, -1, slope),
      curl: 0.2,
    };
  }) as [HandPose, HandPose];
  return {
    pelvis, tilt: -0.13, yaw: seat.yaw, lean: w * 0.012,
    chest: { tilt: 0.16 + breath, yaw: g * 0.1, lean: -w * 0.03 },
    head: { tilt: 0.02 + 0.08 * drift(t * 0.6, seed + 11) * life, yaw: g * 0.42, lean: 0.03 * w },
    feet, hands, splay: 0.12 + 0.08 * young, breath,
  };
}

/** Where someone stands right before sitting down: heels where the feet will rest, or just in front of a high seat. */
export function before(b: Build, seat: Seat): Place {
  const k = sitting(b, seat);
  const z = k.dangle ? k.front + 0.05 * b.stature : Math.max(k.ankleZ, k.front + 0.02 * b.stature);
  const p = at(seat, 0, 0, z);
  return { x: p.x, z: p.z, yaw: seat.yaw };
}

/** Going down (u 0..1) from standing in front of the seat: hips back, chest forward for balance, then upright. */
function lowering(b: Build, seat: Seat, u: number, t: number, seed: number): Pose {
  const from = standing(b, before(b, seat), t, seed, 1 - smooth(u * 3));
  const to = seated(b, seat, t, seed, smooth(u * 3 - 2));
  const down = smooth((u - 0.08) / 0.8);
  const back = smooth(u / 0.72);
  const k = sitting(b, seat);
  const pelvis = v3(lerp(from.pelvis.x, to.pelvis.x, back), 0, lerp(from.pelvis.z, to.pelvis.z, back));
  // a seat higher than the hips can lower themselves onto: up on the toes, then onto the board
  const hop = Math.max(0, k.hipY - from.pelvis.y + 0.02) * bump(u) * 0.6;
  pelvis.y = lerp(from.pelvis.y, to.pelvis.y, down) + hop;
  const lean = bump(smooth(u)) * (0.3 + 0.4 * clamp((from.pelvis.y - to.pelvis.y) / b.thigh, 0, 1));
  const lift = k.dangle ? smooth((u - 0.62) / 0.38) : 1;
  const feet = ([0, 1] as Side[]).map((s): FootPose => {
    const a = from.feet[s];
    const c = to.feet[s];
    if (!k.dangle) {
      const m = smooth(u * 1.4);
      return { at: mix3(a.at, c.at, m), yaw: turnTo(a.yaw, c.yaw, m), pitch: 0 };
    }
    return { at: mix3(a.at, c.at, lift), yaw: turnTo(a.yaw, c.yaw, lift), pitch: lerp(Math.min(0.5, hop * 6), c.pitch, lift), free: lift > 0.02 };
  }) as [FootPose, FootPose];
  const m = smooth((u - 0.15) / 0.75);
  // while going down the arms come forward with the chest
  const hands = ([0, 1] as Side[]).map((s) => {
    const h = mixHand(from.hands[s], to.hands[s], m);
    const drop = pelvis.y - lerp(from.pelvis.y, to.pelvis.y, m);
    h.at.y += drop * 0.6;
    h.at.addScaledVector(dirAt(seat.yaw, 0, 0, 1), lean * b.foreArm * 0.9);
    return h;
  }) as [HandPose, HandPose];
  const mixA = (x: number, y: number) => lerp(x, y, m);
  return {
    pelvis, tilt: mixA(from.tilt, to.tilt) + lean * 0.75, yaw: seat.yaw, lean: mixA(from.lean, to.lean),
    chest: { tilt: mixA(from.chest.tilt, to.chest.tilt) + lean * 0.35, yaw: mixA(from.chest.yaw, to.chest.yaw), lean: mixA(from.chest.lean, to.chest.lean) },
    head: { tilt: mixA(from.head.tilt, to.head.tilt) - lean * 0.65, yaw: mixA(from.head.yaw, to.head.yaw), lean: 0 },
    feet, hands, splay: mixA(from.splay, to.splay), breath: mixA(from.breath, to.breath),
  };
}

// ---- walking ----------------------------------------------------------------------------------------------

interface Footfall {
  side: Side;
  at: THREE.Vector3;
  yaw: number;
  lift: number; // the foot leaves its last place
  land: number; // and comes down here
}

/** A walk from one place to another along a soft curve, with every footfall planned so no foot slides. */
export class Walk {
  readonly duration: number;
  private curve: THREE.CubicBezierCurve3;
  private falls: [Footfall[], Footfall[]] = [[], []];
  private period: number;

  constructor(private b: Build, readonly from: Place, readonly to: Place) {
    const a = v3(from.x, 0, from.z);
    const c = v3(to.x, 0, to.z);
    const d = a.distanceTo(c);
    // out in the direction the person looks, and round to the front of the seat
    const out = Math.min(0.45, d * 0.35);
    this.curve = new THREE.CubicBezierCurve3(
      a,
      a.clone().addScaledVector(dirAt(from.yaw, 0, 0, 1), out).lerp(c, 0.12),
      c.clone().addScaledVector(dirAt(to.yaw, 0, 0, 1), out * 0.7).lerp(a, 0.25),
      c,
    );
    const speed = 0.82 * Math.sqrt(b.hipY / 0.88);
    this.period = 0.56 * Math.sqrt(b.hipY / 0.88);
    const n = Math.max(2, Math.round((this.curve.getLength() / speed + 0.5) / this.period));
    this.duration = (n + 1) * this.period;
    // footfalls: each foot lands under where the hips will be half a step later
    const swing = this.period * 0.78;
    const foot = (s: Side, p: Place): THREE.Vector3 => at(p, (s === 0 ? 1 : -1) * b.hipX * 0.92, b.ankle, s === 0 ? 0.012 : -0.012);
    for (const s of [0, 1] as Side[]) {
      const sign = s === 0 ? 1 : -1;
      this.falls[s].push({ side: s, at: foot(s, from), yaw: from.yaw + sign * 0.14, lift: -1, land: -1 });
    }
    const first: Side = this.at(0.5).yaw - from.yaw > 0 ? 0 : 1; // step off with the foot on the side of the turn
    for (let i = 0; i <= n; i++) {
      const s = ((first + i) % 2) as Side;
      const land = Math.min(this.duration, (i + 1) * this.period);
      const last = i >= n - 1;
      const p = last ? to : this.at(Math.min(1, (land + this.period * 0.5) / this.duration));
      this.falls[s].push({ side: s, at: foot(s, p), yaw: p.yaw + (s === 0 ? 1 : -1) * (last ? 0.14 : 0.06), lift: land - swing, land });
    }
  }

  /** Where the hips are (over the ground) at a share of the walk, and which way they face. */
  at(u: number): Place {
    const e = smooth(u) * 0.65 + clamp(u, 0, 1) * 0.35;
    const p = this.curve.getPointAt(clamp(e, 0, 1));
    const g = this.curve.getTangentAt(clamp(e, 0.01, 0.99));
    const along = Math.atan2(g.x, g.z);
    let yaw = turnTo(this.from.yaw, along, smooth(u / 0.22));
    yaw = turnTo(yaw, this.to.yaw, smooth((u - 0.74) / 0.26));
    return { x: p.x, z: p.z, yaw };
  }

  pose(time: number, clock: number, seed: number): Pose {
    const b = this.b;
    const u = clamp(time / this.duration, 0, 1);
    const p = this.at(u);
    const rest = standing(b, p, clock, seed, 1 - smooth(Math.min(u, 1 - u) * 6));
    const going = smooth(Math.min(time, this.duration - time) / (this.period * 0.9));
    let push = 0;
    const phase: [number, number] = [0, 0];
    const feet = ([0, 1] as Side[]).map((s): FootPose => {
      const falls = this.falls[s];
      let i = 0;
      while (i + 1 < falls.length && time >= falls[i + 1].lift) i++;
      const now = falls[i];
      const prev = falls[Math.max(0, i - 1)];
      const next = falls[Math.min(falls.length - 1, i + 1)];
      if (time < now.land && i > 0) {
        const f = (time - now.lift) / (now.land - now.lift);
        const stride = now.at.distanceTo(prev.at);
        const pos = mix3(prev.at, now.at, smooth(f) * 0.6 + f * 0.4);
        pos.y += bump(f) ** 0.9 * Math.min(0.055, 0.03 + stride * 0.06) * (b.stature / 1.7);
        phase[s] = (f - 0.5) * Math.min(1, stride / 0.7);
        return { at: pos, yaw: turnTo(prev.yaw, now.yaw, smooth(f)), pitch: lerp(0.55 * Math.min(1, stride * 2), -0.2 * Math.min(1, stride * 1.6), smooth(f * 1.15)) };
      }
      // on the floor: flat after landing, then the heel lifts as the weight moves on
      const stay = next.lift - now.land;
      const g = i === 0 ? clamp(1 - (next.lift - time) / 0.18, 0, 1) : clamp((time - now.land) / Math.max(0.05, stay), 0, 1);
      const ahead = next.at.distanceTo(now.at);
      const toe = next === now ? 0 : smooth((g - 0.55) / 0.45) * 0.55 * Math.min(1, ahead * 2);
      const heel = i === 0 ? 0 : -0.2 * (1 - smooth(g * 6)) * Math.min(1, prev.at.distanceTo(now.at) * 1.6);
      push = Math.max(push, toe);
      phase[s] = (0.5 - g) * Math.min(1, ahead / 0.7);
      return { at: now.at.clone(), yaw: now.yaw, pitch: toe + heel };
    }) as [FootPose, FootPose];
    const gap = feet[0].at.distanceTo(feet[1].at) - 2 * b.hipX;
    const pelvis = v3(p.x, b.tall * (0.994 - 0.018 * going * clamp(gap / 0.45, 0, 1)), p.z);
    const sway = (feet[0].at.y - feet[1].at.y) * 0.25 * going;
    pelvis.add(dirAt(p.yaw, 1, 0, 0).multiplyScalar(-sway));
    const twist = (phase[0] - phase[1]) * 0.12 * going;
    // each arm swings against the leg on its side
    const arms = hanging(b, p, pelvis, [-phase[0] * 0.75 * going, -phase[1] * 0.75 * going]);
    const hands = ([0, 1] as Side[]).map((s) => mixHand(rest.hands[s], arms[s], going)) as [HandPose, HandPose];
    return {
      ...rest, pelvis, tilt: 0.02 + 0.03 * going, yaw: p.yaw - twist * 0.5, lean: sway * 0.6,
      chest: { tilt: 0.02, yaw: twist * 1.3, lean: -sway * 0.5 },
      head: { tilt: 0.05, yaw: -twist * 0.7 + rest.head.yaw * (1 - going), lean: 0 },
      feet, hands, splay: lerp(0.16, 0.06, going),
    };
  }
}

// ---- one person's life beside the furniture ------------------------------------------------------------------

const DOWN_S = 1.5;
const UP_S = 1.35;
const SLIDE_S = 0.9;

type Phase =
  | { kind: "stand" }
  | { kind: "walk"; walk: Walk; t: number; then: Activity }
  | { kind: "down"; t: number }
  | { kind: "slide"; t: number }
  | { kind: "sit" }
  | { kind: "back"; t: number }
  | { kind: "up"; t: number };

/**
 * One figure's motion. `want` says what the person should be doing; the actor gets there by itself: over to
 * the seat, down, up again, back to where they stood.
 */
export class Actor {
  want: Activity = "stand";
  private phase: Phase = { kind: "stand" };
  private clock: number;
  private here: Place;

  constructor(private b: Build, public stand: Place, public seat: Seat | null, private seed: number) {
    this.here = stand;
    this.clock = seed * 11;
  }

  /** The piece changed under the person: new places at once, keeping what they are doing. */
  move(stand: Place, seat: Seat | null) {
    this.stand = stand;
    this.seat = seat;
    if (!seat && this.phase.kind !== "stand") this.phase = { kind: "stand" };
    if (this.phase.kind === "stand") this.here = stand;
    else if (this.phase.kind === "walk") this.settle();
  }

  /** Straight to where `want` leads, without the way there. */
  settle() {
    const sit = this.want === "sit" && !!this.seat;
    this.phase = { kind: sit ? "sit" : "stand" };
    this.here = this.stand;
  }

  get sitting() {
    return this.phase.kind === "sit" || this.phase.kind === "slide" || this.phase.kind === "back";
  }

  get moving() {
    return this.phase.kind !== "sit" && this.phase.kind !== "stand";
  }

  /** How far the chair is pushed in, 0..1. */
  get slid(): number {
    const p = this.phase;
    return p.kind === "sit" ? 1 : p.kind === "slide" ? smooth(p.t / SLIDE_S) : p.kind === "back" ? 1 - smooth(p.t / SLIDE_S) : 0;
  }

  step(dt: number): Pose {
    this.clock += dt;
    const c = this.clock;
    const seat = this.seat;
    const slide = !!seat?.slide;
    const p = this.phase;
    if ("t" in p) p.t += dt;
    switch (p.kind) {
      case "stand":
        if (this.want === "sit" && seat) this.phase = { kind: "walk", walk: new Walk(this.b, this.here, before(this.b, seat)), t: 0, then: "sit" };
        break;
      case "walk":
        if (p.t >= p.walk.duration) {
          this.here = p.walk.to;
          this.phase = p.then === "sit" && this.want === "sit" ? { kind: "down", t: 0 } : { kind: "stand" };
          if (this.phase.kind === "stand" && this.want === "stand" && p.then === "sit") {
            this.phase = { kind: "walk", walk: new Walk(this.b, this.here, this.stand), t: 0, then: "stand" };
          }
        }
        break;
      case "down":
        if (p.t >= DOWN_S) this.phase = slide ? { kind: "slide", t: 0 } : { kind: "sit" };
        break;
      case "slide":
        if (p.t >= SLIDE_S) this.phase = { kind: "sit" };
        break;
      case "sit":
        if (this.want === "stand" || !seat) this.phase = slide ? { kind: "back", t: 0 } : { kind: "up", t: 0 };
        break;
      case "back":
        if (p.t >= SLIDE_S) this.phase = { kind: "up", t: 0 };
        break;
      case "up":
        if (p.t >= UP_S && seat) {
          this.here = before(this.b, seat);
          this.phase = { kind: "walk", walk: new Walk(this.b, this.here, this.stand), t: 0, then: "stand" };
        }
        break;
    }
    return this.pose(c);
  }

  private pose(c: number): Pose {
    const p = this.phase;
    const seat = this.seat;
    if (p.kind === "walk") return p.walk.pose(p.t, c, this.seed);
    if (p.kind === "stand" || !seat) return standing(this.b, this.here, c, this.seed);
    if (p.kind === "down") return lowering(this.b, seat, p.t / DOWN_S, c, this.seed);
    if (p.kind === "up") return lowering(this.b, seat, 1 - p.t / UP_S, c, this.seed);
    const pose = seated(this.b, seat, c, this.seed);
    const s = (seat.slide ?? 0) * this.slid;
    if (s) {
      const d = dirAt(seat.yaw, 0, 0, 1).multiplyScalar(s);
      pose.pelvis.add(d);
      pose.feet.forEach((f) => f.at.add(d));
      pose.hands.forEach((h) => h.at.add(d));
    }
    return pose;
  }
}
