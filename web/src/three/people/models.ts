import * as THREE from "three";
import { RoundedBoxGeometry } from "three/examples/jsm/geometries/RoundedBoxGeometry.js";
import { mergeGeometries } from "three/examples/jsm/utils/BufferGeometryUtils.js";
import type { ModelKind } from "./scale";

/**
 * The everyday things shown for scale, built from their real sizes (metres, y up, standing at the origin).
 * Each is a few merged meshes: matt, glazed, metal, glass. People face +z; a place setting is laid for someone
 * at -z, a laptop for someone at +z.
 */

const mats = {
  matt: new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.82 }),
  glaze: new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.22, side: THREE.DoubleSide }),
  metal: new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.28, metalness: 0.75, side: THREE.DoubleSide }),
  leaf: new THREE.MeshStandardMaterial({ vertexColors: true, roughness: 0.6, side: THREE.DoubleSide }),
  glass: new THREE.MeshStandardMaterial({
    color: "#e4eeee", roughness: 0.06, transparent: true, opacity: 0.3, side: THREE.DoubleSide, depthWrite: false,
  }),
};
type Mat = keyof typeof mats;

/** Small repeatable randomness, so a shelf's books look the same every time. */
function rng(seed: number) {
  let s = (seed * 7919 + 13) % 2147483647;
  return () => ((s = (s * 48271) % 2147483647) - 1) / 2147483646;
}

class Kit {
  private sets = new Map<Mat, THREE.BufferGeometry[]>();
  readonly group = new THREE.Group();

  add(mat: Mat, geo: THREE.BufferGeometry, colour: THREE.ColorRepresentation, at: THREE.Matrix4 | [number, number, number] = [0, 0, 0]) {
    const g = geo.index ? geo.toNonIndexed() : geo.clone();
    g.applyMatrix4(Array.isArray(at) ? new THREE.Matrix4().makeTranslation(...at) : at);
    for (const k of Object.keys(g.attributes)) if (k !== "position" && k !== "normal") g.deleteAttribute(k);
    const c = new THREE.Color(colour);
    const n = g.getAttribute("position").count;
    const col = new Float32Array(n * 3);
    for (let i = 0; i < n; i++) col.set([c.r, c.g, c.b], i * 3);
    g.setAttribute("color", new THREE.BufferAttribute(col, 3));
    if (!this.sets.has(mat)) this.sets.set(mat, []);
    this.sets.get(mat)!.push(g);
    return this;
  }

  done(): THREE.Group {
    for (const [mat, list] of this.sets) {
      const mesh = new THREE.Mesh(mergeGeometries(list)!, mats[mat]);
      mesh.castShadow = mat !== "glass";
      mesh.receiveShadow = mat !== "glass";
      this.group.add(mesh);
    }
    return this.group;
  }
}

const move = (x: number, y: number, z: number, ry = 0, rx = 0, rz = 0) =>
  new THREE.Matrix4().makeRotationFromEuler(new THREE.Euler(rx, ry, rz, "YXZ")).setPosition(x, y, z);

const lathe = (pts: [number, number][], n = 40) => new THREE.LatheGeometry(pts.map(([x, y]) => new THREE.Vector2(x, y)), n);

// ---- on the table ----------------------------------------------------------------------------------------------

const PLATE: [number, number][] = [
  [0, 0.004], [0.06, 0.004], [0.082, 0.006], [0.095, 0.0125], [0.12, 0.0185], [0.1345, 0.0215], [0.135, 0.0225],
  [0.134, 0.0235], [0.118, 0.0205], [0.094, 0.0145], [0.08, 0.008], [0.06, 0.0065], [0, 0.0065],
];
const BOWL: [number, number][] = [
  [0, 0.004], [0.035, 0.003], [0.045, 0.006], [0.066, 0.026], [0.076, 0.05], [0.077, 0.052], [0.075, 0.052],
  [0.064, 0.028], [0.043, 0.01], [0, 0.008],
];
const TUMBLER: [number, number][] = [
  [0, 0], [0.029, 0], [0.031, 0.002], [0.0355, 0.105], [0.0345, 0.105], [0.0295, 0.008], [0, 0.008],
];

/** A flat piece of cutlery along z (tip at +z), gently bowed, from its outline. */
function cutlery(kind: "fork" | "knife" | "spoon"): THREE.BufferGeometry {
  const s = new THREE.Shape();
  const L = kind === "knife" ? 0.225 : 0.205;
  const h = L / 2;
  s.moveTo(-0.0085, -h);
  s.quadraticCurveTo(0, -h - 0.004, 0.0085, -h);
  if (kind === "knife") {
    s.lineTo(0.0065, 0.005);
    s.lineTo(0.0095, 0.02);
    s.quadraticCurveTo(0.012, h - 0.02, 0.002, h);
    s.quadraticCurveTo(-0.006, h - 0.004, -0.0065, h - 0.03);
    s.lineTo(-0.0065, 0.005);
  } else if (kind === "spoon") {
    s.lineTo(0.0036, h - 0.055);
    s.lineTo(-0.0036, h - 0.055);
  } else {
    const w = 0.0125;
    const neck = h - 0.075;
    s.lineTo(0.0034, neck);
    s.quadraticCurveTo(w, neck + 0.008, w, neck + 0.024);
    s.lineTo(w * 0.94, h);
    // four tines
    for (let i = 3; i > 0; i--) {
      const x = (i / 2 - 1) * w;
      s.lineTo(x + 0.0019, h);
      s.lineTo(x + 0.0016, h - 0.042);
      s.lineTo(x - 0.0016, h - 0.042);
      s.lineTo(x - 0.0019, h);
    }
    s.lineTo(-w * 0.94, h);
    s.lineTo(-w, neck + 0.024);
    s.quadraticCurveTo(-w, neck + 0.008, -0.0034, neck);
  }
  s.closePath();
  const g = new THREE.ExtrudeGeometry(s, { depth: 0.0014, bevelEnabled: true, bevelThickness: 0.0004, bevelSize: 0.0004, bevelSegments: 1, curveSegments: 10 });
  g.rotateX(Math.PI / 2); // flat: outline y -> z
  const p = g.getAttribute("position") as THREE.BufferAttribute;
  for (let i = 0; i < p.count; i++) {
    const z = p.getZ(i) / h;
    p.setY(i, p.getY(i) + 0.0022 + (kind === "knife" ? 0 : 0.009 * Math.max(0, 1 - Math.abs(z - 0.28) / 0.55) ** 1.5));
  }
  g.computeVertexNormals();
  if (kind !== "spoon") return g;
  const bowl = new THREE.SphereGeometry(1, 28, 10, 0, 2 * Math.PI, Math.PI / 2, Math.PI / 2);
  bowl.applyMatrix4(new THREE.Matrix4().compose(
    new THREE.Vector3(0, 0.0088, h - 0.03), new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(1, 0, 0), 0.06), new THREE.Vector3(0.0205, 0.0078, 0.031),
  ));
  bowl.computeVertexNormals();
  return mergeGeometries([g, bowl.toNonIndexed()])!;
}
const steel = "#c9cbcc";

function setting(): THREE.Group {
  const k = new Kit();
  k.add("glaze", lathe(PLATE, 56), "#f6f3ec", [0, 0, 0]);
  k.add("matt", new RoundedBoxGeometry(0.085, 0.006, 0.17, 2, 0.003), "#9fb0a3", move(0.19, 0.003, 0.0));
  k.add("metal", cutlery("fork"), steel, [0.19, 0.006, 0]);
  k.add("metal", cutlery("knife"), steel, [-0.165, 0, 0]);
  k.add("metal", cutlery("spoon"), steel, [-0.195, 0, -0.008]);
  k.add("glass", lathe(TUMBLER), "#fff", [-0.17, 0, 0.165 - 0.036]);
  return k.done();
}

function plateStack(): THREE.Group {
  const k = new Kit();
  for (let i = 0; i < 5; i++) k.add("glaze", lathe(PLATE, 48), i % 2 ? "#f4f1ea" : "#f7f5ef", [0, i * 0.0075, 0]);
  for (let i = 0; i < 2; i++) k.add("glaze", lathe(BOWL, 40), "#a9bab6", [0, 0.034 + i * 0.011, 0]);
  return k.done();
}

function glasses(): THREE.Group {
  const k = new Kit();
  for (let i = 0; i < 6; i++) k.add("glass", lathe(TUMBLER), "#fff", [((i % 3) - 1) * 0.08, 0, i < 3 ? -0.04 : 0.04]);
  return k.done();
}

function cutleryRow(): THREE.Group {
  const k = new Kit();
  (["fork", "knife", "spoon"] as const).forEach((c, i) => {
    for (let n = 0; n < 2; n++) k.add("metal", cutlery(c), steel, [(i - 1) * 0.058 + n * 0.024 - 0.012, n * 0.0005, 0]);
  });
  return k.done();
}

function mug(): THREE.Group {
  const k = new Kit();
  k.add("glaze", lathe([[0, 0], [0.036, 0], [0.04, 0.003], [0.041, 0.09], [0.0405, 0.092], [0.038, 0.09], [0.037, 0.006], [0, 0.006]]), "#7f98a8");
  k.add("matt", new THREE.CircleGeometry(0.0378, 28).rotateX(-Math.PI / 2), "#4a2f1d", [0, 0.078, 0]);
  const handle = new THREE.TubeGeometry(new THREE.CatmullRomCurve3([
    new THREE.Vector3(0.039, 0.074, 0), new THREE.Vector3(0.062, 0.073, 0), new THREE.Vector3(0.069, 0.048, 0),
    new THREE.Vector3(0.06, 0.024, 0), new THREE.Vector3(0.039, 0.02, 0),
  ]), 20, 0.0052, 8);
  k.add("glaze", handle, "#7f98a8");
  return k.done();
}

// ---- books and work --------------------------------------------------------------------------------------------

const COVERS = ["#8c4a3a", "#d9c9a8", "#3f5a63", "#b7834f", "#5d6e58", "#e6ded0", "#2f3b4a", "#a8a18f", "#c26d4b", "#6f4d5e", "#8fa3a8", "#d8b25c"];

/** One book: covers and spine round a paper block. Spine to +z, standing. */
function book(k: Kit, t: number, h: number, d: number, colour: string, at: THREE.Matrix4) {
  const c = 0.0025;
  const put = (g: THREE.BufferGeometry, col: string, x: number, y: number, z: number) =>
    k.add("matt", g, col, at.clone().multiply(new THREE.Matrix4().makeTranslation(x, y, z)));
  for (const s of [-1, 1]) put(new THREE.BoxGeometry(c, h, d), colour, s * (t / 2 - c / 2), h / 2, 0);
  put(new RoundedBoxGeometry(t, h, 0.008, 2, 0.0038), colour, 0, h / 2, d / 2 - 0.002);
  put(new THREE.BoxGeometry(t - 2 * c, h - 0.008, d - 0.008), "#efe8d8", 0, h / 2, -0.001);
  if (t > 0.018) {
    // a band on the spine, where the title is
    put(new THREE.BoxGeometry(t * 0.99, h * 0.09, 0.001), "#efe6d2", 0, h * 0.72, d / 2 + 0.0022);
  }
}

function bookRow(width: number, seed: number): THREE.Group {
  const k = new Kit();
  const r = rng(seed);
  let x = -width / 2;
  const depth = 0.175;
  let last = -1;
  while (x < width / 2 - 0.014) {
    const left = width / 2 - x;
    let t = 0.014 + r() * r() * 0.034;
    if (left - t < 0.014) t = Math.min(left, 0.048);
    const h = 0.175 + r() * 0.068;
    const d = Math.min(depth, h * (0.66 + r() * 0.1));
    let c = Math.floor(r() * COVERS.length);
    if (c === last) c = (c + 1) % COVERS.length;
    last = c;
    book(k, t - 0.0006, h, d, COVERS[c], move(x + t / 2, 0, depth / 2 - d / 2 - r() * 0.006));
    x += t;
  }
  return k.done();
}

function bookStack(seed: number): THREE.Group {
  const k = new Kit();
  const r = rng(seed + 3);
  let y = 0;
  for (let i = 0; i < 4; i++) {
    const t = 0.018 + r() * 0.01;
    const h = 0.235 - i * 0.012;
    const m = move(0, y + t / 2, 0, (r() - 0.5) * 0.22).multiply(new THREE.Matrix4().makeRotationZ(Math.PI / 2)).multiply(new THREE.Matrix4().makeTranslation(0, -h / 2, 0));
    book(k, t, h, 0.165 - i * 0.006, COVERS[(i * 5 + seed) % COVERS.length], m);
    y += t;
  }
  return k.done();
}

let screenMat: THREE.MeshStandardMaterial | null = null;
function laptop(): THREE.Group {
  const k = new Kit();
  const [w, d, t] = [0.318, 0.222, 0.011];
  const alu = "#b9bcbf";
  const dz = 0.036; // the lid leans back behind the base
  k.add("metal", new RoundedBoxGeometry(w, t, d, 3, 0.005), alu, [0, t / 2 + 0.001, dz]);
  k.add("matt", new THREE.BoxGeometry(w - 0.036, 0.0008, 0.1), "#2b2d30", [0, t + 0.0012, dz - 0.036]);
  for (let i = 0; i < 5; i++) for (let j = 0; j < 13; j++) {
    k.add("matt", new THREE.BoxGeometry(0.0182, 0.0014, 0.0158), "#3a3d41", [(j - 6) * 0.0212, t + 0.002, dz - 0.076 + i * 0.0192]);
  }
  k.add("matt", new THREE.BoxGeometry(0.11, 0.0006, 0.066), "#a9acb0", [0, t + 0.0012, dz + 0.062]);
  const lean = -0.33;
  const hinge = move(0, t, dz - d / 2 + 0.004, 0, lean);
  const lid = (g: THREE.BufferGeometry, m: Mat, c: string, y: number, z: number) =>
    k.add(m, g, c, hinge.clone().multiply(new THREE.Matrix4().makeTranslation(0, y, z)));
  lid(new RoundedBoxGeometry(w, 0.212, 0.006, 3, 0.0028), "metal", alu, 0.106, -0.003);
  lid(new THREE.BoxGeometry(w - 0.008, 0.2, 0.0006), "matt", "#17181a", 0.106, 0.0003);
  const g = k.done();
  if (!screenMat) {
    const c = document.createElement("canvas");
    c.width = 320;
    c.height = 200;
    const x = c.getContext("2d")!;
    const grad = x.createLinearGradient(0, 0, 320, 200);
    grad.addColorStop(0, "#dfe6e3");
    grad.addColorStop(0.6, "#b9cbc6");
    grad.addColorStop(1, "#d9b98c");
    x.fillStyle = grad;
    x.fillRect(0, 0, 320, 200);
    x.fillStyle = "rgba(255,255,255,.82)";
    x.beginPath();
    x.roundRect(56, 32, 208, 136, 8);
    x.fill();
    x.fillStyle = "#8d8778";
    for (let i = 0; i < 6; i++) x.fillRect(76, 56 + i * 16, [120, 168, 150, 164, 90, 130][i], 5);
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    screenMat = new THREE.MeshStandardMaterial({ color: "#000", emissive: "#fff", emissiveMap: tex, emissiveIntensity: 0.62, roughness: 0.3 });
  }
  const screen = new THREE.Mesh(new THREE.PlaneGeometry(w - 0.022, 0.186), screenMat);
  screen.applyMatrix4(hinge.clone().multiply(new THREE.Matrix4().makeTranslation(0, 0.107, 0.0009)));
  g.add(screen);
  return g;
}

// ---- plant and play ---------------------------------------------------------------------------------------------

/** A leaf `l` long and `w` wide, cupped along its middle and bending down to its tip, growing along +z. */
function leaf(l: number, w: number, droop: number): THREE.BufferGeometry {
  const [nx, nz] = [4, 8];
  const pos: number[] = [];
  const idx: number[] = [];
  for (let j = 0; j <= nz; j++) for (let i = 0; i <= nx; i++) {
    const v = j / nz;
    const u = (i / nx) * 2 - 1;
    const half = (w / 2) * Math.sin(Math.PI * Math.min(0.999, 0.03 + v * 0.97) ** 0.75) ** 0.8;
    pos.push(u * half, Math.abs(u) ** 1.6 * w * 0.16 - droop * v * v * l, v * l);
  }
  for (let j = 0; j < nz; j++) for (let i = 0; i < nx; i++) {
    const a = j * (nx + 1) + i;
    idx.push(a, a + nx + 1, a + 1, a + 1, a + nx + 1, a + nx + 2);
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setIndex(idx);
  g.computeVertexNormals();
  return g;
}

function plant(seed: number): THREE.Group {
  const k = new Kit();
  const r = rng(seed + 40);
  k.add("glaze", lathe([[0, 0], [0.052, 0], [0.056, 0.004], [0.068, 0.118], [0.069, 0.122], [0.0655, 0.122], [0.063, 0.108], [0, 0.108]]), "#d8cfc0");
  k.add("matt", new THREE.CircleGeometry(0.064, 28).rotateX(-Math.PI / 2), "#4b3a2c", [0, 0.11, 0]);
  const greens = ["#4f7a4a", "#5d8a53", "#46693f", "#6b9660"];
  const n = 17;
  for (let i = 0; i < n; i++) {
    const a = i * 2.39996 + r() * 0.4;
    const f = i / (n - 1); // outer leaves low, inner ones upright
    const tall = 0.13 + 0.17 * f + r() * 0.03;
    const out = 0.062 * (1 - f * 0.8) + 0.008;
    const base = new THREE.Vector3(Math.sin(a) * 0.012, 0.108, Math.cos(a) * 0.012);
    const top = new THREE.Vector3(Math.sin(a) * out, 0.108 + tall * 0.75, Math.cos(a) * out);
    const mid = base.clone().lerp(top, 0.55).add(new THREE.Vector3(-Math.sin(a) * 0.006, 0.02, -Math.cos(a) * 0.006));
    k.add("leaf", new THREE.TubeGeometry(new THREE.QuadraticBezierCurve3(base, mid, top), 6, 0.0021, 5), "#6d8a56");
    const l = Math.min(0.13, 0.1 + r() * 0.03 + f * 0.01);
    k.add("leaf", leaf(l * (0.72 + 0.2 * f), l * 0.56, 0.35 - 0.2 * f), greens[i % 4], move(top.x, top.y, top.z, a, -(0.25 + 0.75 * f)));
  }
  return k.done();
}

function blocks(): THREE.Group {
  const k = new Kit();
  const b = 0.04;
  const cube = () => new RoundedBoxGeometry(b, b, b, 2, 0.0035);
  const wood = "#d9b98a";
  const put = (c: string, x: number, y: number, z: number, ry = 0) => k.add("matt", cube(), c, move(x, y * b + b / 2, z, ry));
  put("#c96f4f", -0.055, 0, 0.0, 0.05);
  put(wood, -0.012, 0, 0.004, -0.04);
  put("#6f8fa0", 0.031, 0, 0.0, 0.06);
  put("#e0b54f", -0.034, 1, 0.002, 0.08);
  put(wood, 0.01, 1, 0.003, -0.1);
  const roof = new THREE.CylinderGeometry(0.0231 * 1.1, 0.0231 * 1.1, b, 3, 1).rotateX(-Math.PI / 2);
  k.add("matt", roof.toNonIndexed(), "#7d9a77", move(-0.012, 2 * b + 0.0125, 0.002, 0.03));
  put("#7d9a77", 0.078, 0, 0.034, 0.6);
  k.add("matt", new THREE.CylinderGeometry(0.017, 0.017, 0.06, 24), "#c96f4f", move(-0.075, 0.017, 0.043, 0.5, 0, Math.PI / 2));
  return k.done();
}

let drawingMat: THREE.MeshStandardMaterial | null = null;
/** An A4 sheet with a child's drawing, and three pencils. */
function crayons(): THREE.Group {
  const k = new Kit();
  const pencils: [string, number, number, number][] = [["#c96f4f", 0.09, 0.075, 1.35], ["#6f8fa0", 0.02, 0.088, 1.62], ["#7d9a77", 0.118, -0.02, 0.5]];
  for (const [c, x, z, ry] of pencils) {
    const m = move(x, 0.0047, z, ry, Math.PI / 2);
    k.add("matt", new THREE.CylinderGeometry(0.0038, 0.0038, 0.15, 6), c, m);
    k.add("matt", new THREE.ConeGeometry(0.0038, 0.018, 12), "#e2c597", m.clone().multiply(new THREE.Matrix4().makeTranslation(0, 0.084, 0)));
  }
  const g = k.done();
  if (!drawingMat) {
    const c = document.createElement("canvas");
    c.width = 594;
    c.height = 420;
    const x = c.getContext("2d")!;
    x.fillStyle = "#fbfaf5";
    x.fillRect(0, 0, 594, 420);
    x.lineWidth = 7;
    x.lineCap = x.lineJoin = "round";
    const line = (col: string, pts: number[][]) => {
      x.strokeStyle = col;
      x.beginPath();
      pts.forEach(([a, b], i) => (i ? x.lineTo(a, b) : x.moveTo(a, b)));
      x.stroke();
    };
    line("#c96f4f", [[190, 330], [186, 210], [330, 206], [334, 332], [188, 331]]);
    line("#c96f4f", [[168, 214], [258, 128], [352, 209]]);
    line("#6f8fa0", [[240, 330], [242, 268], [280, 266], [282, 331]]);
    line("#7d9a77", [[40, 338], [130, 330], [220, 338], [400, 330], [556, 340]]);
    x.strokeStyle = "#e0b54f";
    x.beginPath();
    x.arc(478, 92, 34, 0, 7);
    x.stroke();
    for (let i = 0; i < 9; i++) {
      const a = (i / 9) * 2 * Math.PI;
      line("#e0b54f", [[478 + Math.cos(a) * 48, 92 + Math.sin(a) * 48], [478 + Math.cos(a) * 68, 92 + Math.sin(a) * 68]]);
    }
    for (const [px, h] of [[420, 90], [470, 62]]) {
      x.strokeStyle = "#5b5f63";
      x.beginPath();
      x.arc(px, 330 - h, 14, 0, 7);
      x.stroke();
      line("#5b5f63", [[px, 344 - h], [px, 306], [px - 13, 334]]);
      line("#5b5f63", [[px, 306], [px + 13, 334]]);
      line("#5b5f63", [[px - 18, 360 - h], [px + 18, 360 - h]]);
    }
    const tex = new THREE.CanvasTexture(c);
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.anisotropy = 4;
    drawingMat = new THREE.MeshStandardMaterial({ map: tex, roughness: 0.9 });
  }
  const sheet = new THREE.Mesh(new THREE.PlaneGeometry(0.297, 0.21).rotateX(-Math.PI / 2), drawingMat);
  sheet.position.y = 0.0009;
  sheet.receiveShadow = true;
  g.add(sheet);
  return g;
}

// ---- seats that come with a person at a table ------------------------------------------------------------------

/** A plain dining chair facing +z, its seat board `seat` above the floor. Painted, so it is not taken for the piece. */
export function chair(seat: number): THREE.Group {
  const k = new Kit();
  const c = "#c4bcae";
  const [w, d, t] = [0.43, 0.42, 0.024];
  const back = seat + 0.41;
  const leg = (x: number, z: number, h: number, lean: number) => {
    const g = new THREE.CylinderGeometry(0.0165, 0.0125, h, 14);
    k.add("matt", g, c, move(x, h / 2, z, 0, lean));
  };
  k.add("matt", new RoundedBoxGeometry(w, t, d, 3, 0.01), c, [0, seat - t / 2, 0]);
  for (const s of [-1, 1]) {
    leg(s * (w / 2 - 0.035), d / 2 - 0.04, seat - t * 0.6, 0);
    leg(s * (w / 2 - 0.035), -d / 2 + 0.03, back, -0.05);
    k.add("matt", new THREE.BoxGeometry(0.018, 0.034, d - 0.09), c, [s * (w / 2 - 0.035), seat - t - 0.022, -0.004]);
  }
  k.add("matt", new THREE.BoxGeometry(w - 0.09, 0.034, 0.018), c, [0, seat - t - 0.022, d / 2 - 0.04]);
  // a softly curved top rail and one below it
  for (const [y, h] of [[back - 0.055, 0.085], [seat + 0.2, 0.04]]) {
    const n = 12;
    const s = new THREE.Shape();
    s.moveTo(-w / 2 + 0.02, 0);
    for (let i = 0; i <= n; i++) s.lineTo((-0.5 + i / n) * (w - 0.04), -0.022 * Math.sin((Math.PI * i) / n));
    for (let i = n; i >= 0; i--) s.lineTo((-0.5 + i / n) * (w - 0.04), 0.016 - 0.022 * Math.sin((Math.PI * i) / n));
    const g = new THREE.ExtrudeGeometry(s, { depth: h, bevelEnabled: true, bevelSize: 0.003, bevelThickness: 0.003, bevelSegments: 2 });
    g.rotateX(-Math.PI / 2);
    k.add("matt", g, c, move(0, y - h / 2, -d / 2 + 0.02 - (y - back / 2) * 0.05));
  }
  return k.done();
}

export function stool(seat: number): THREE.Group {
  const k = new Kit();
  const c = "#c4bcae";
  k.add("matt", lathe([[0, -0.022], [0.128, -0.022], [0.138, -0.016], [0.14, -0.008], [0.136, -0.001], [0.125, 0], [0, -0.003]]), c, [0, seat, 0]);
  for (let i = 0; i < 4; i++) {
    const a = Math.PI / 4 + (i * Math.PI) / 2;
    const [x, z] = [Math.sin(a), Math.cos(a)];
    const h = seat - 0.02;
    const top = new THREE.Vector3(x * 0.09, h, z * 0.09);
    const foot = new THREE.Vector3(x * 0.135, 0, z * 0.135);
    const dir = top.clone().sub(foot);
    const q = new THREE.Quaternion().setFromUnitVectors(new THREE.Vector3(0, 1, 0), dir.clone().normalize());
    k.add("matt", new THREE.CylinderGeometry(0.0145, 0.0115, dir.length(), 12), c,
      new THREE.Matrix4().compose(top.add(foot).multiplyScalar(0.5), q, new THREE.Vector3(1, 1, 1)));
  }
  return k.done();
}

/** Models that are built here; shoes are loaded and the cat moves, so they have their own components. */
export function buildModel(kind: ModelKind, seed: number, width = 0.3): THREE.Group | null {
  switch (kind) {
    case "setting": return setting();
    case "plate-stack": return plateStack();
    case "glasses": return glasses();
    case "cutlery": return cutleryRow();
    case "mug": return mug();
    case "book-row": return bookRow(width, seed);
    case "book-stack": return bookStack(seed);
    case "laptop": return laptop();
    case "plant": return plant(seed);
    case "blocks": return blocks();
    case "crayons": return crayons();
    case "chair": return chair(0.45);
    default: return null;
  }
}

export function disposeModel(g: THREE.Object3D) {
  g.traverse((o) => {
    if (o instanceof THREE.Mesh) o.geometry.dispose();
  });
}
