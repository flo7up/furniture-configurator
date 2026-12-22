import * as THREE from "three";

/**
 * A sitting house cat, 46 cm to the tips of its ears, looking to +z. Its body and head are smooth blends of
 * simple solids turned into a mesh once, on first use; the head turns, the ears twitch, the tail curls round and
 * flicks. Metres, y up, standing at the origin.
 */

type V = [number, number, number];
type Field = (x: number, y: number, z: number) => number;

const len = Math.hypot;
/** An ellipsoid (near enough to its true distance for blending). */
const egg = (c: V, r: V): Field => (x, y, z) => {
  const [a, b, d] = [(x - c[0]) / r[0], (y - c[1]) / r[1], (z - c[2]) / r[2]];
  const k0 = len(a, b, d);
  const k1 = len(a / r[0], b / r[1], d / r[2]);
  return k1 < 1e-9 ? -Math.min(...r) : (k0 * (k0 - 1)) / k1;
};
/** A limb: a line with one radius at each end. */
const limb = (a: V, ra: number, b: V, rb: number): Field => {
  const [dx, dy, dz] = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const l2 = dx * dx + dy * dy + dz * dz;
  return (x, y, z) => {
    const t = Math.min(1, Math.max(0, ((x - a[0]) * dx + (y - a[1]) * dy + (z - a[2]) * dz) / l2));
    return len(x - a[0] - dx * t, y - a[1] - dy * t, z - a[2] - dz * t) - (ra + (rb - ra) * t);
  };
};
const blend = (k: number, ...fs: Field[]): Field => (x, y, z) => {
  let d = fs[0](x, y, z);
  for (let i = 1; i < fs.length; i++) {
    const e = fs[i](x, y, z);
    const h = Math.max(k - Math.abs(d - e), 0) / k;
    d = Math.min(d, e) - h * h * k * 0.25;
  }
  return d;
};
const mirror = (f: Field): Field => (x, y, z) => f(Math.abs(x), y, z);

const body = blend(0.034,
  limb([0, 0.092, -0.062], 0.081, [0, 0.262, 0.03], 0.055),
  mirror(egg([0.052, 0.078, -0.045], [0.048, 0.076, 0.082])),
  egg([0, 0.222, 0.048], [0.052, 0.078, 0.045]),
  limb([0, 0.27, 0.036], 0.05, [0, 0.345, 0.05], 0.04),
  mirror(limb([0.032, 0.2, 0.052], 0.024, [0.029, 0.022, 0.082], 0.0155)),
  mirror(egg([0.029, 0.014, 0.096], [0.019, 0.0145, 0.027])),
  mirror(egg([0.068, 0.014, 0.045], [0.02, 0.0145, 0.05])),
);

/** The head about its own turning point, at the top of the neck. */
const HEAD: V = [0, 0.352, 0.048];
const head = blend(0.016,
  egg([0, 0.026, 0.016], [0.054, 0.046, 0.05]),
  mirror(egg([0.022, 0.012, 0.034], [0.03, 0.026, 0.028])),
  egg([0, 0.008, 0.058], [0.022, 0.0165, 0.017]),
  egg([0, 0.024, 0.056], [0.0115, 0.02, 0.014]),
);
/** An ear: a thin leaf of a cone, hollow to the front. */
const ear: Field = (x, y, z) => {
  const t = Math.min(1, Math.max(0, y / 0.05));
  const w = 0.0215 * (1 - t) ** 0.8 + 0.0022;
  const d = len(x / w, (z + 0.002) / (w * 0.42)) - 1;
  const outer = Math.max(d * w * 0.42, y - 0.05, -y - 0.012);
  const hollow = len(x / (w * 0.72), (z - w * 0.42) / (w * 0.42)) - 1;
  return Math.max(outer, -hollow * w * 0.3);
};

/** The surface where `f` is zero, one vertex per crossed cell (surface nets), smooth normals from the field. */
function surface(f: Field, lo: V, hi: V, step: number, colour: (p: THREE.Vector3, n: THREE.Vector3, out: THREE.Color) => void) {
  const n = lo.map((l, i) => Math.ceil((hi[i] - l) / step) + 1);
  const at = (i: number, j: number, k: number) => i + n[0] * (j + n[1] * k);
  const v = new Float32Array(n[0] * n[1] * n[2]);
  for (let k = 0; k < n[2]; k++) for (let j = 0; j < n[1]; j++) for (let i = 0; i < n[0]; i++) {
    v[at(i, j, k)] = f(lo[0] + i * step, lo[1] + j * step, lo[2] + k * step);
  }
  const id = new Int32Array(v.length).fill(-1);
  const pos: number[] = [];
  for (let k = 0; k < n[2] - 1; k++) for (let j = 0; j < n[1] - 1; j++) for (let i = 0; i < n[0] - 1; i++) {
    let c = 0;
    const s: V = [0, 0, 0];
    for (let a = 0; a < 3; a++) for (let q = 0; q < 4; q++) {
      const o = [0, 0, 0];
      o[(a + 1) % 3] = q & 1;
      o[(a + 2) % 3] = q >> 1;
      const p0 = v[at(i + o[0], j + o[1], k + o[2])];
      const e = [...o];
      e[a] = 1;
      const p1 = v[at(i + e[0], j + e[1], k + e[2])];
      if (p0 < 0 === p1 < 0) continue;
      const t = p0 / (p0 - p1);
      for (let b = 0; b < 3; b++) s[b] += b === a ? t : o[b];
      c++;
    }
    if (!c) continue;
    id[at(i, j, k)] = pos.length / 3;
    pos.push(lo[0] + (i + s[0] / c) * step, lo[1] + (j + s[1] / c) * step, lo[2] + (k + s[2] / c) * step);
  }
  const idx: number[] = [];
  for (let k = 1; k < n[2] - 1; k++) for (let j = 1; j < n[1] - 1; j++) for (let i = 1; i < n[0] - 1; i++) {
    const inside = v[at(i, j, k)] < 0;
    for (let a = 0; a < 3; a++) {
      const o = [0, 0, 0];
      o[a] = 1;
      if (inside === v[at(i + o[0], j + o[1], k + o[2])] < 0) continue;
      const u = [0, 0, 0];
      const w = [0, 0, 0];
      u[(a + 1) % 3] = 1;
      w[(a + 2) % 3] = 1;
      const q = [
        id[at(i - u[0] - w[0], j - u[1] - w[1], k - u[2] - w[2])], id[at(i - w[0], j - w[1], k - w[2])],
        id[at(i, j, k)], id[at(i - u[0], j - u[1], k - u[2])],
      ];
      if (q.some((x) => x < 0)) continue;
      if (inside) idx.push(q[0], q[1], q[2], q[0], q[2], q[3]);
      else idx.push(q[0], q[2], q[1], q[0], q[3], q[2]);
    }
  }
  const normal = new Float32Array(pos.length);
  const col = new Float32Array(pos.length);
  const p = new THREE.Vector3();
  const g = new THREE.Vector3();
  const c = new THREE.Color();
  const h = step * 0.6;
  for (let i = 0; i < pos.length; i += 3) {
    p.set(pos[i], pos[i + 1], pos[i + 2]);
    g.set(
      f(p.x + h, p.y, p.z) - f(p.x - h, p.y, p.z), f(p.x, p.y + h, p.z) - f(p.x, p.y - h, p.z), f(p.x, p.y, p.z + h) - f(p.x, p.y, p.z - h),
    ).normalize();
    normal.set([g.x, g.y, g.z], i);
    colour(p, g, c);
    col.set([c.r, c.g, c.b], i);
  }
  const geo = new THREE.BufferGeometry();
  geo.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  geo.setAttribute("normal", new THREE.BufferAttribute(normal, 3));
  geo.setAttribute("color", new THREE.BufferAttribute(col, 3));
  geo.setIndex(idx);
  return geo;
}

const FUR = new THREE.Color("#b08a62");
const STRIPE = new THREE.Color("#6e4e33");
const WHITE = new THREE.Color("#f1ebe0");
const PINK = new THREE.Color("#c98f82");
/** Smooth from 0 at `a` to 1 at `b`, whichever is larger. */
const step01 = (a: number, b: number, x: number) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
};

function furBody(p: THREE.Vector3, n: THREE.Vector3, c: THREE.Color) {
  const along = p.y * 0.85 - p.z * 0.75;
  const wave = Math.sin(along * 128 + Math.sin(p.x * 60 + p.y * 25) * 0.9 + Math.abs(p.x) * 22);
  const flank = step01(-0.25, 0.25, -n.z + 0.2) * step01(0.02, 0.07, p.y);
  c.copy(FUR).lerp(STRIPE, step01(0.3, 0.72, wave) * flank * 0.8);
  c.lerp(STRIPE, step01(0.022, 0.006, Math.abs(p.x)) * step01(0.2, 0.7, -n.z) * 0.7); // the dark line down the back
  const bib = step01(0.05, 0.028, Math.abs(p.x) + Math.max(0, 0.19 - p.y) * 0.25) * step01(0.15, 0.55, n.z) * step01(0.13, 0.19, p.y);
  c.lerp(WHITE, Math.max(bib, step01(0.05, 0.03, p.y)));
}
function furHead(p: THREE.Vector3, n: THREE.Vector3, c: THREE.Color) {
  const brow = Math.sin(Math.abs(p.x) * 430) * step01(0.044, 0.056, p.y) * step01(0.035, 0.02, Math.abs(p.x));
  const cheek = Math.sin((p.y - p.z * 0.2) * 420) * step01(0.034, 0.046, Math.abs(p.x)) * step01(0.05, 0.02, p.y);
  c.copy(FUR).lerp(STRIPE, step01(0.2, 0.7, Math.max(brow, cheek)) * 0.75);
  const muzzle = step01(0.034, 0.022, len(p.x, (p.y - 0.002) * 1.05)) * step01(0.03, 0.045, p.z);
  const blaze = step01(0.0095, 0.004, Math.abs(p.x) + Math.max(0, p.y - 0.04) * 0.25) * step01(0.2, 0.5, n.z);
  const chin = step01(-0.004, -0.016, p.y) * step01(0, 0.03, p.z);
  c.lerp(WHITE, Math.max(muzzle, blaze, chin));
}

interface Geometries {
  body: THREE.BufferGeometry;
  head: THREE.BufferGeometry;
  ear: THREE.BufferGeometry;
}
let made: Geometries | null = null;
function geometries(): Geometries {
  made ??= {
    body: surface(body, [-0.115, -0.006, -0.16], [0.115, 0.4, 0.135], 0.0056, furBody),
    head: surface(head, [-0.065, -0.03, -0.045], [0.065, 0.085, 0.085], 0.0036, furHead),
    ear: surface(ear, [-0.028, -0.016, -0.016], [0.028, 0.056, 0.016], 0.0024, (p, n, c) => {
      c.copy(FUR).lerp(PINK, step01(0.25, 0.6, n.z) * step01(0.017, 0.01, Math.abs(p.x)) * step01(0.046, 0.036, p.y));
    }),
  };
  return made;
}

const fur = new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.92 });
const eyeMat = new THREE.MeshStandardMaterial({ color: "#a8b04e", roughness: 0.12 });
const darkMat = new THREE.MeshStandardMaterial({ color: "#1c1714", roughness: 0.2 });
const noseMat = new THREE.MeshStandardMaterial({ color: "#b06a5e", roughness: 0.5 });
const whiskerMat = new THREE.LineBasicMaterial({ color: "#f5f0e6", transparent: true, opacity: 0.65 });

const TAIL_N = 26;
const TAIL_R = 9;

export class Cat {
  readonly root = new THREE.Group();
  private head = new THREE.Group();
  private ears: THREE.Mesh[] = [];
  private lids: THREE.Mesh[] = [];
  private torso: THREE.Mesh;
  private tail: THREE.BufferGeometry;
  private clock: number;

  constructor(private seed: number) {
    this.clock = seed * 5;
    const g = geometries();
    const mesh = (geo: THREE.BufferGeometry, mat: THREE.Material, up: THREE.Object3D, shadow = true) => {
      const m = new THREE.Mesh(geo, mat);
      m.castShadow = m.receiveShadow = shadow;
      up.add(m);
      return m;
    };
    this.torso = mesh(g.body, fur, this.root);
    this.head.position.set(...HEAD);
    this.root.add(this.head);
    mesh(g.head, fur, this.head);
    for (const s of [1, -1]) {
      const e = mesh(g.ear, fur, this.head);
      e.position.set(s * 0.0325, 0.054, 0.012);
      this.ears.push(e);
      const eye = mesh(new THREE.SphereGeometry(0.0092, 18, 14), eyeMat, this.head, false);
      eye.position.set(s * 0.0205, 0.0305, 0.0592);
      eye.scale.set(1.06, 0.98, 0.62);
      eye.rotation.y = s * 0.28;
      const pupil = mesh(new THREE.SphereGeometry(0.0062, 14, 10), darkMat, this.head, false);
      pupil.position.set(s * 0.0212, 0.0305, 0.0621);
      pupil.scale.set(0.62, 1.1, 0.55);
      const lid = mesh(new THREE.SphereGeometry(0.0101, 18, 8, 0, Math.PI * 2, 0, Math.PI / 2), new THREE.MeshStandardMaterial({ color: "#8d6b49", roughness: 0.9 }), this.head, false);
      lid.position.copy(eye.position);
      lid.scale.set(1, 1, 0.68);
      lid.rotation.set(-1.1, s * 0.28, 0);
      this.lids.push(lid);
    }
    const nose = mesh(new THREE.SphereGeometry(0.0055, 12, 8), noseMat, this.head, false);
    nose.position.set(0, 0.0165, 0.0735);
    nose.scale.set(1.1, 0.7, 0.6);
    const pts: number[] = [];
    for (const s of [1, -1]) for (let i = 0; i < 4; i++) pts.push(s * 0.014, 0.008 - i * 0.003, 0.068, s * 0.068, 0.02 - i * 0.011, 0.05);
    const w = new THREE.LineSegments(new THREE.BufferGeometry().setAttribute("position", new THREE.Float32BufferAttribute(pts, 3)), whiskerMat);
    this.head.add(w);

    this.tail = new THREE.BufferGeometry();
    const rings = (TAIL_N + 1) * TAIL_R;
    this.tail.setAttribute("position", new THREE.BufferAttribute(new Float32Array(rings * 3), 3));
    this.tail.setAttribute("normal", new THREE.BufferAttribute(new Float32Array(rings * 3), 3));
    const col = new Float32Array(rings * 3);
    const c = new THREE.Color();
    for (let i = 0; i <= TAIL_N; i++) {
      const u = i / TAIL_N;
      c.copy(FUR).lerp(STRIPE, u > 0.9 ? 1 : step01(0.2, 0.7, Math.sin(u * 52)) * 0.8);
      for (let j = 0; j < TAIL_R; j++) col.set([c.r, c.g, c.b], (i * TAIL_R + j) * 3);
    }
    this.tail.setAttribute("color", new THREE.BufferAttribute(col, 3));
    const idx: number[] = [];
    for (let i = 0; i < TAIL_N; i++) for (let j = 0; j < TAIL_R; j++) {
      const a = i * TAIL_R + j;
      const b = i * TAIL_R + ((j + 1) % TAIL_R);
      idx.push(a, b, a + TAIL_R, b, b + TAIL_R, a + TAIL_R);
    }
    this.tail.setIndex(idx);
    const t = mesh(this.tail, fur, this.root);
    t.frustumCulled = false;
    this.step(0);
  }

  step(dt: number) {
    this.clock += dt;
    const t = this.clock;
    const s = this.seed;
    this.torso.scale.set(1 + 0.008 * Math.sin(t * 2.1), 1 + 0.003 * Math.sin(t * 2.1), 1);
    // looks one way for a while, then another
    const span = 3.8;
    const k = Math.floor(t / span);
    const pick = (n: number) => {
      const v = Math.sin((n + 1) * 91.7 + s * 47.3) * 43758.5453;
      return (v - Math.floor(v)) * 2 - 1;
    };
    const m = step01(0, 0.22, t / span - k);
    const yaw = THREE.MathUtils.lerp(pick(k - 1), pick(k), m);
    this.head.rotation.set(0.05 + 0.1 * pick(k + 7) * m, yaw * 0.62, yaw * 0.07);
    this.head.position.y = HEAD[1] + 0.001 * Math.sin(t * 2.1);
    const twitch = (o: number) => {
      const u = (t * 0.29 + o) % 1;
      return u < 0.05 ? Math.sin((u / 0.05) * Math.PI * 2) * 0.22 : 0;
    };
    this.ears.forEach((e, i) => e.rotation.set(-0.1, (i ? -1 : 1) * (0.35 + twitch(i * 0.47)), (i ? 1 : -1) * 0.2));
    const blink = (t * 0.21 + s * 0.3) % 1;
    const shut = blink < 0.045 ? Math.sin((blink / 0.045) * Math.PI) : 0;
    this.lids.forEach((l) => (l.rotation.x = -1.1 + 1.75 * shut));
    this.curl(t);
  }

  /** The tail lies round the cat's side; its tip lifts and flicks. */
  private curl(t: number) {
    const flick = Math.sin(t * 1.9) * (0.4 + 0.6 * Math.max(0, Math.sin(t * 0.43 + this.seed)));
    const curve = new THREE.CatmullRomCurve3([
      new THREE.Vector3(0.0, 0.05, -0.128), new THREE.Vector3(0.05, 0.024, -0.168), new THREE.Vector3(0.112, 0.018, -0.128),
      new THREE.Vector3(0.138, 0.017, -0.045), new THREE.Vector3(0.128 + flick * 0.006, 0.018 + Math.abs(flick) * 0.004, 0.04),
      new THREE.Vector3(0.1 + flick * 0.022, 0.022 + Math.max(0, flick) * 0.03, 0.105),
    ]);
    const pos = this.tail.getAttribute("position") as THREE.BufferAttribute;
    const nor = this.tail.getAttribute("normal") as THREE.BufferAttribute;
    const up = new THREE.Vector3(0, 1, 0);
    const p = new THREE.Vector3();
    const d = new THREE.Vector3();
    const side = new THREE.Vector3();
    const top = new THREE.Vector3();
    for (let i = 0; i <= TAIL_N; i++) {
      const u = i / TAIL_N;
      curve.getPoint(u, p);
      curve.getTangent(u, d);
      side.crossVectors(d, up).normalize();
      top.crossVectors(side, d);
      const r = 0.0165 * (1 - 0.25 * u) * Math.sqrt(Math.max(0, Math.min(1, (1 - u) * 14 + 0.0004)));
      for (let j = 0; j < TAIL_R; j++) {
        const a = (j / TAIL_R) * 2 * Math.PI;
        const [c, q] = [Math.cos(a), Math.sin(a)];
        const n = i * TAIL_R + j;
        nor.setXYZ(n, side.x * c + top.x * q, side.y * c + top.y * q, side.z * c + top.z * q);
        pos.setXYZ(n, p.x + nor.getX(n) * r, p.y + nor.getY(n) * r, p.z + nor.getZ(n) * r);
      }
    }
    pos.needsUpdate = nor.needsUpdate = true;
  }
}
