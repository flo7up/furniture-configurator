import * as THREE from "three";

/**
 * Procedural solid wood, generated once per species on the GPU.
 *
 * The model is a sawn log. Every lamella of a glued panel (Leimholz) is a board cut from its own log:
 * its pith runs along the board at a set position across the width and depth below the face. The
 * face shows where the growth rings meet the cut plane, so the classic arches (flat-sawn), comb grain
 * (rift) and straight stripes (quarter-sawn) all come from the same geometry, and the end grain uses
 * the very same rings, so the two meet at the arris. On top of the rings sit the species features:
 * the open early-wood pores and broad rays of oak, the ray flecks of beech, the knots and resin
 * pockets of spruce, fibre streaks, lamella-to-lamella colour and the glue lines.
 *
 * Output per species and form ("panel" glued from lamellae, "solid" for planed timber):
 * - face colour (sRGB storage, mipmapped, anisotropic),
 * - face normal map with the roughness in alpha,
 * - the same two for the end grain.
 *
 * Texture space in millimetres: faces are TEX_LENGTH_M along the grain (u) by texWidth(form) across
 * it (v); the end grain is texWidth(form) across (u, the same lamellae as the face's v) by END_V_M
 * through the thickness (v, centred on the board).
 */
export const TEX_LENGTH_M = 1.6;
export const END_V_M = 0.2;
export type WoodForm = "panel" | "solid";

const WIDTH_M: Record<WoodForm, number> = { panel: 0.8, solid: 0.4 };
const LOGS = 3; // planed timber: three logs side by side across the solid texture
const SOLID_FACE_Z_MM = 22; // a 44 mm leg: the face sits 22 mm above the section centre
const PANEL_FACE_Z_MM = 13.5; // a 27 mm board

export function texWidth(form: WoodForm) {
  return WIDTH_M[form];
}

/** Stock category from the catalog: planed timber is one piece; boards are glued from lamellae. */
export function woodForm(category?: string): WoodForm {
  return category === "Timber" ? "solid" : "panel";
}

export const SPECIES_SWATCH: Record<string, string> = {
  Fichte: "#e6cb9b",
  Buche: "#d6a47c",
  Eiche: "#a87a4a",
};

interface Look {
  early: string; // early wood, oiled
  late: string; // late wood
  pore: string;
  ray: string; // rays seen on flat-sawn faces and end grain
  rayLight: string; // quarter-sawn ray flakes (oak "silver grain")
  knot: string;
  profile: [number, number, number, number]; // late-wood start, end, contrast, sharp edge width
  ringMm: [number, number];
  lamellaMm: [number, number];
  tone: number; // lamella-to-lamella brightness
  hue: number; // lamella-to-lamella warmth
  pores: [number, number, number]; // type (0 none, 1 ring-porous, 2 diffuse), strength, early band
  rays: [number, number]; // type (0 none, 1 flecks, 2 broad rays), strength
  fibre: number;
  mottle: number;
  endDark: number; // end grain soaks up more oil
  rough: [number, number, number, number]; // base, late-wood delta, pore delta, ray delta
  knots: { p: number; r: [number, number]; dead: number; pockets: number };
  figure: { quarter: number; rift: number };
  clearcoat: number;
}

/**
 * Oiled colours, sampled from photos of hardwax-oiled boards (sRGB). Ring widths, lamella widths and
 * ray sizes from wood anatomy references and Hornbach CH Leimholz listings.
 */
const LOOKS: Record<string, Look> = {
  Fichte: {
    early: "#edc68b", late: "#bc7c3c", pore: "#a87a48", ray: "#c79a62", rayLight: "#e8cfa2", knot: "#6c3a1a",
    profile: [0.48, 0.93, 0.78, 0.05], ringMm: [2.4, 4.6], lamellaMm: [38, 46],
    tone: 0.06, hue: 0.03, pores: [0, 0, 0], rays: [0, 0], fibre: 0.05, mottle: 0.05, endDark: 0.74,
    rough: [0.56, -0.1, 0, 0], knots: { p: 0.32, r: [3.5, 10], dead: 0.25, pockets: 0.22 },
    figure: { quarter: 0.15, rift: 0.25 }, clearcoat: 0.2,
  },
  Buche: {
    early: "#d7a171", late: "#bc8253", pore: "#9a5e3c", ray: "#a5673f", rayLight: "#c98a62", knot: "#6b3a22",
    profile: [0.55, 0.97, 0.8, 0.05], ringMm: [1.8, 3.4], lamellaMm: [38, 48],
    tone: 0.05, hue: 0.025, pores: [2, 0.25, 0], rays: [1, 0.5], fibre: 0.035, mottle: 0.06, endDark: 0.7,
    rough: [0.5, -0.04, 0.12, -0.1], knots: { p: 0.06, r: [1.4, 3], dead: 0.5, pockets: 0 },
    figure: { quarter: 0.2, rift: 0.25 }, clearcoat: 0.24,
  },
  Eiche: {
    early: "#bc8a57", late: "#8f5f35", pore: "#3d2816", ray: "#6e4a2c", rayLight: "#d1aa78", knot: "#4a2e18",
    profile: [0.3, 0.85, 0.62, 0.04], ringMm: [1.6, 3.0], lamellaMm: [46, 70],
    tone: 0.08, hue: 0.03, pores: [1, 1, 0.24], rays: [2, 0.85], fibre: 0.06, mottle: 0.07, endDark: 0.68,
    rough: [0.6, -0.06, 0.3, -0.18], knots: { p: 0.12, r: [2, 6], dead: 0.4, pockets: 0 },
    figure: { quarter: 0.3, rift: 0.3 }, clearcoat: 0.22,
  },
};

function lookFor(species: string): Look {
  return LOOKS[species] ?? LOOKS.Fichte;
}

function mulberry32(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const MAXL = 32;
const MAXK = 16;

interface Layout {
  lamA: THREE.Vector4[]; // start, end, pith across (mm), pith depth below the face (mm)
  lamB: THREE.Vector4[]; // ring width (mm), tone, hue, seed
  lamC: THREE.Vector4[]; // sweep amplitude (mm), sweep phase, sweep cycles (integer), 0
  knotA: THREE.Vector4[]; // x, y (mm), radius (mm), lamella
  knotB: THREE.Vector4[]; // seed, kind (0 sound, 1 dead, 2 resin pocket), elongation, ring push
  count: number;
  knots: number;
}

const layouts = new Map<string, Layout>();

/** Lamellae (or logs) across the texture, deterministic per species and form. */
function layout(species: string, form: WoodForm): Layout {
  const key = `${species}|${form}`;
  const cached = layouts.get(key);
  if (cached) return cached;
  const look = lookFor(species);
  const seed = [...key].reduce((s, c) => (s * 31 + c.charCodeAt(0)) | 0, 7);
  const rand = mulberry32(seed);
  const between = (a: number, b: number) => a + rand() * (b - a);
  const W = WIDTH_M[form] * 1000;
  const L = TEX_LENGTH_M * 1000;

  // Widths that fill the texture exactly, so the glue lines wrap around seamlessly.
  let widths: number[];
  if (form === "solid") widths = Array(LOGS).fill(W / LOGS);
  else {
    const mean = (look.lamellaMm[0] + look.lamellaMm[1]) / 2;
    const n = Math.min(MAXL, Math.max(2, Math.round(W / mean)));
    widths = Array.from({ length: n }, () => between(look.lamellaMm[0], look.lamellaMm[1]));
    const k = W / widths.reduce((s, w) => s + w, 0);
    widths = widths.map((w) => w * k);
  }

  const out: Layout = { lamA: [], lamB: [], lamC: [], knotA: [], knotB: [], count: widths.length, knots: 0 };
  let a = 0;
  widths.forEach((w, i) => {
    const b = i === widths.length - 1 ? W : a + w;
    const pick = rand();
    const side = rand() < 0.5 ? -1 : 1;
    let yc: number;
    let depth: number;
    let sweep: number;
    if (form === "solid") {
      // planed timber: boxed heart (pith inside the section) or cut just off it
      const boxed = rand() < 0.45;
      yc = (a + b) / 2 + between(-8, 8);
      depth = boxed ? SOLID_FACE_Z_MM + between(-6, 6) : between(38, 90);
      sweep = between(2, 7);
    } else if (pick < look.figure.quarter) {
      // quarter-sawn: pith far to one side, rings almost square to the face
      yc = side < 0 ? a - between(60, 150) : b + between(60, 150);
      depth = between(3, 14);
      sweep = between(0.8, 2.5);
    } else if (pick < look.figure.quarter + look.figure.rift) {
      yc = side < 0 ? a - between(12, 45) : b + between(12, 45);
      depth = between(14, 40);
      sweep = between(2, 6);
    } else {
      // flat-sawn: pith under the lamella, arches where the face climbs through the rings
      yc = a + (b - a) * between(0.2, 0.8);
      depth = between(26, 110);
      sweep = between(5, 16);
    }
    out.lamA.push(new THREE.Vector4(a, b, yc, depth));
    out.lamB.push(
      new THREE.Vector4(
        between(look.ringMm[0], look.ringMm[1]),
        1 + (rand() * 2 - 1) * look.tone,
        (rand() * 2 - 1) * look.hue,
        Math.floor(rand() * 100000),
      ),
    );
    out.lamC.push(new THREE.Vector4(sweep, rand() * Math.PI * 2, 1 + Math.floor(rand() * 2.4), 0));

    // knots and resin pockets
    const knotP = form === "solid" ? Math.min(0.9, look.knots.p * 1.8) : look.knots.p;
    const addKnot = (kind: number) => {
      if (out.knotA.length >= MAXK) return;
      const r = kind === 2 ? between(3, 9) : between(look.knots.r[0], look.knots.r[1]);
      const y = a + (b - a) * between(0.22, 0.78);
      out.knotA.push(new THREE.Vector4(between(0, L), y, r, i));
      out.knotB.push(new THREE.Vector4(Math.floor(rand() * 100000), kind, between(1.0, 1.3), between(2.5, 5)));
    };
    if (rand() < knotP) addKnot(rand() < look.knots.dead ? 1 : 0);
    if (rand() < look.knots.pockets) addKnot(2);
    a = b;
  });
  out.knots = out.knotA.length;
  layouts.set(key, out);
  return out;
}

/** Centres (0..1 across the texture) of the lamellae or logs, for UVs that stay inside one piece. */
export function pieceCentres(species: string, form: WoodForm): number[] {
  const l = layout(species, form);
  const W = WIDTH_M[form] * 1000;
  return l.lamA.map((v) => (v.x + v.y) / 2 / W);
}

// ---------------------------------------------------------------------------------------------
// Shaders

const VERT = /* glsl */ `
in vec3 position;
void main() { gl_Position = vec4(position.xy, 0.0, 1.0); }
`;

const COMMON = /* glsl */ `
precision highp float;
precision highp int;

uint pcg(uint v) {
  uint s = v * 747796405u + 2891336453u;
  uint w = ((s >> ((s >> 28u) + 4u)) ^ s) * 277803737u;
  return (w >> 22u) ^ w;
}
uint hash2(ivec2 c, uint s) { return pcg(uint(c.x + 1048576) + pcg(uint(c.y + 1048576) + pcg(s))); }
float h1(uint a) { return float(a) * (1.0 / 4294967295.0); }
vec2 h22(ivec2 c, uint s) { uint a = hash2(c, s); return vec2(h1(a), h1(pcg(a))); }
vec4 h24(ivec2 c, uint s) { uint a = hash2(c, s); uint b = pcg(a); uint d = pcg(b); return vec4(h1(a), h1(b), h1(d), h1(pcg(d))); }
// Never divide by a zero that is known when the shader compiles. Edge and Chrome on Windows hand the
// shader to Direct3D's compiler, which rejects "% 0" even in a branch that never runs (error X4010)
// and then drops the page's WebGL context. A ternary does not help: HLSL evaluates both sides.
int imod(int a, int m) {
  int n = max(m, 1);
  return int(mod(float(a), float(n)) + 0.5) % n;
}
ivec2 wrapc(ivec2 c, int px) {
  if (px > 0) c.x = imod(c.x, px);
  return c;
}

// Gradient noise, periodic along x with period px lattice cells (px <= 0: no wrap). About -0.7..0.7.
float gnoise(vec2 p, int px, uint s) {
  vec2 i = floor(p);
  vec2 f = p - i;
  ivec2 c = ivec2(i);
  vec2 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  float a00 = h1(hash2(wrapc(c, px), s)) * 6.2831853;
  float a10 = h1(hash2(wrapc(c + ivec2(1, 0), px), s)) * 6.2831853;
  float a01 = h1(hash2(wrapc(c + ivec2(0, 1), px), s)) * 6.2831853;
  float a11 = h1(hash2(wrapc(c + ivec2(1, 1), px), s)) * 6.2831853;
  float n00 = dot(vec2(cos(a00), sin(a00)), f);
  float n10 = dot(vec2(cos(a10), sin(a10)), f - vec2(1.0, 0.0));
  float n01 = dot(vec2(cos(a01), sin(a01)), f - vec2(0.0, 1.0));
  float n11 = dot(vec2(cos(a11), sin(a11)), f - vec2(1.0, 1.0));
  return mix(mix(n00, n10, u.x), mix(n01, n11, u.x), u.y);
}

float vnoise1(float x, uint s) {
  float i = floor(x);
  float f = x - i;
  float a = h1(pcg(uint(int(i) + 1048576) + s));
  float b = h1(pcg(uint(int(i) + 1048577) + s));
  return mix(a, b, f * f * (3.0 - 2.0 * f)) * 2.0 - 1.0;
}
`;

const WOOD = /* glsl */ `
${COMMON}
#define MAXL ${MAXL}
#define MAXK ${MAXK}
#define TAU 6.2831853

layout(location = 0) out vec4 outColor;
layout(location = 1) out vec4 outSurface;

uniform vec2 uSizeMm;     // size of this texture in mm
uniform vec2 uRes;        // size in pixels
uniform int uSamples;     // 1, 2 or 4 per pixel
uniform float uFaceZ;     // end grain: height of the face above the section centre, mm
uniform float uFaceLen;   // face texture length in mm (for the sweep phase on the end)
uniform int uGlue;

uniform int uCount;
uniform vec4 uLamA[MAXL];
uniform vec4 uLamB[MAXL];
uniform vec4 uLamC[MAXL];
uniform int uKnots;
uniform vec4 uKnotA[MAXK];
uniform vec4 uKnotB[MAXK];

uniform vec3 uEarly, uLate, uPore, uRay, uRayLight, uKnot;
uniform vec4 uProfile;    // late start, late end, contrast, edge width
uniform vec3 uPores;      // type, strength, early band
uniform vec2 uRays;       // type, strength
uniform vec3 uTex;        // fibre, mottle, end darkening
uniform vec4 uRough;      // base, late, pore, ray

struct S { vec3 col; float h; float r; };

// Loops run to a count from a uniform, so Direct3D's compiler keeps them as loops instead of copying
// the body out 16 or 32 times (which made the shader take seconds to compile on Windows).
int lamAt(float y) {
  int li = 0;
  int n = min(uCount, MAXL);
  for (int i = 1; i < n; i++) {
    if (y >= uLamA[i].x) li = i;
  }
  return li;
}

// Ring number at radius r (mm). Year-to-year ring widths vary; the face and the end share this.
float ringIndex(float r, vec4 B) {
  return r / B.x + 0.85 * vnoise1(r / (B.x * 5.0), uint(B.w) + 11u);
}

float lateWood(float f) {
  return smoothstep(uProfile.x, uProfile.y, f) * (1.0 - smoothstep(1.0 - uProfile.w, 1.0, f));
}

// Spindle-shaped marks along the grain (pores, ray flecks): one per cell, three cells along x checked.
float dashes(vec2 p, vec2 cell, int px, uint s, float prob, vec2 len, vec2 wid) {
  ivec2 c = ivec2(floor(p / cell));
  float m = 0.0;
  for (int k = -1; k <= 1; k++) {
    ivec2 cc = ivec2(c.x + k, c.y);
    vec4 h = h24(wrapc(cc, px), s);
    if (h.x > prob) continue;
    float cx = (float(cc.x) + h.y) * cell.x;
    float cy = (float(cc.y) + 0.3 + 0.4 * h.z) * cell.y;
    float l = mix(len.x, len.y, h.w);
    float w = mix(wid.x, wid.y, fract(h.w * 7.13 + h.z));
    float ax = abs(p.x - cx) / (0.5 * l);
    if (ax >= 1.0) continue;
    float half_w = 0.5 * w * sqrt(1.0 - ax * ax);
    m = max(m, 1.0 - smoothstep(half_w, half_w + 0.05, abs(p.y - cy)));
  }
  return m;
}

// Irregular flakes (oak silver grain, beech mirror flecks on quarter-sawn faces).
float flakes(vec2 p, vec2 cell, int px, uint s, float prob, vec2 len, vec2 hgt) {
  ivec2 c = ivec2(floor(p / cell));
  float m = 0.0;
  for (int k = -1; k <= 1; k++) {
    for (int j = -1; j <= 1; j++) {
      ivec2 cc = c + ivec2(k, j);
      vec4 h = h24(wrapc(cc, px), s);
      if (h.x > prob) continue;
      vec2 ctr = (vec2(cc) + vec2(h.y, h.z)) * cell;
      vec2 sz = vec2(mix(len.x, len.y, h.w), mix(hgt.x, hgt.y, fract(h.w * 5.3 + h.y)));
      vec2 q = (p - ctr) / (0.5 * sz);
      float e = length(q) + 0.42 * gnoise(p / vec2(4.0, 0.6), 0, s + uint(cc.x * 7 + cc.y + 4096));
      m = max(m, 1.0 - smoothstep(0.82, 1.0, e));
    }
  }
  return m;
}

S faceAt(vec2 p) {
  float X = p.x;
  float Y = p.y;
  int li = lamAt(Y);
  vec4 A = uLamA[li];
  vec4 B = uLamB[li];
  vec4 C = uLamC[li];
  uint seed = uint(B.w);
  int PX = int(uSizeMm.x + 0.5);

  // Distance from the pith to the cut plane along the board: taper and sweep, periodic over the tile.
  float t = X / uSizeMm.x;
  float d = A.w + C.x * sin(TAU * C.z * t + C.y) + 0.35 * C.x * sin(TAU * (C.z + 1.0) * t + 2.3 * C.y)
          + 0.9 * C.x * gnoise(vec2(X / 200.0, float(li) * 3.7), PX / 200, seed + 17u);
  float yc = A.z + 2.0 * sin(TAU * t + 0.7 * C.y);
  float dy = Y - yc;
  float wob = gnoise(vec2(X / 400.0, dy / 30.0), PX / 400, seed) * 1.2
            + gnoise(vec2(X / 100.0, dy / 10.0), PX / 100, seed + 7u) * 0.25;
  float r = sqrt(dy * dy + d * d) + wob * B.x * 0.9;

  // Knots push the rings around them; resin pockets are small lenses along the grain.
  float knotD = 9.0;
  float knotR = 1.0;
  float knotKind = 0.0;
  float knotSeed = 0.0;
  vec2 knotV = vec2(0.0);
  float pocket = 0.0;
  int nk = min(uKnots, MAXK);
  for (int k = 0; k < nk; k++) {
    vec4 K = uKnotA[k];
    if (int(K.w) != li) continue;
    vec4 KB = uKnotB[k];
    float dx = X - K.x;
    dx -= uSizeMm.x * floor(dx / uSizeMm.x + 0.5);
    float ky = Y - K.y;
    if (KB.y > 1.5) {
      float lens = length(vec2(dx / K.z, ky / (0.16 * K.z)));
      pocket = max(pocket, 1.0 - smoothstep(0.75, 1.0, lens));
      continue;
    }
    float e = KB.z;
    r += KB.w * B.x * exp(-(dx * dx) / (K.z * K.z * 6.0 * e * e) - (ky * ky) / (K.z * K.z * 2.4));
    float kd = length(vec2(dx / e, ky)) / K.z;
    if (kd < knotD) { knotD = kd; knotR = K.z; knotKind = KB.y; knotSeed = KB.x; knotV = vec2(dx / e, ky); }
  }

  float ri = ringIndex(r, B);
  float f = fract(ri);
  float late = lateWood(f);
  vec3 col = mix(uEarly, uLate, late * uProfile.z);
  float h = 0.5 + 0.05 * late;
  float rough = uRough.x + uRough.y * late;

  // fibre streaks and slow mottling along the grain
  float fib = gnoise(vec2(X / 16.0, Y / 0.45), PX / 16, seed + 3u) + 0.5 * gnoise(vec2(X / 4.0, Y / 0.2), PX / 4, seed + 5u);
  float mot = gnoise(vec2(X / 200.0, Y / 30.0), PX / 200, seed + 9u) + 0.5 * gnoise(vec2(X / 50.0, Y / 6.0), PX / 50, seed + 13u);
  col *= (1.0 + fib * uTex.x) * (1.0 + mot * uTex.y);
  h += 0.02 * fib;

  // how steeply the rings meet the face: 0 at the crown of an arch, 1 on quarter-sawn stripes
  float steep = abs(dy) / max(1e-3, sqrt(dy * dy + d * d));

  // pores
  float pore = 0.0;
  if (uPores.x > 0.5 && uPores.x < 1.5) {
    float band = 1.0 - smoothstep(uPores.z * 0.55, uPores.z, f);
    band = max(band, smoothstep(0.985, 1.0, f));
    float big = dashes(vec2(X, Y), vec2(6.4, 0.3), PX * 5 / 32, seed + 21u, 0.62, vec2(3.0, 14.0), vec2(0.1, 0.24));
    float small = dashes(vec2(X, Y), vec2(3.2, 0.25), PX * 5 / 16, seed + 23u, 0.2, vec2(0.6, 2.4), vec2(0.04, 0.08));
    pore = uPores.y * max(big * band, small * late * 0.3);
  } else if (uPores.x > 1.5) {
    pore = uPores.y * dashes(vec2(X, Y), vec2(1.6, 0.18), PX * 5 / 8, seed + 25u, 0.5, vec2(0.3, 1.1), vec2(0.05, 0.1));
  }
  col = mix(col, uPore, pore * 0.7);
  h -= 0.45 * pore;
  rough += uRough.z * pore;

  // rays: short flecks where the face crosses them, wide flakes on quarter-sawn faces
  float ray = 0.0;
  float flake = 0.0;
  if (uRays.x > 0.5) {
    float flat_ = 1.0 - smoothstep(0.55, 0.85, steep);
    float quarter = smoothstep(0.6, 0.92, steep);
    if (uRays.x < 1.5) {
      ray = dashes(vec2(X, Y), vec2(3.2, 0.8), PX * 5 / 16, seed + 31u, 0.5, vec2(0.6, 2.6), vec2(0.1, 0.26)) * flat_;
      flake = flakes(vec2(X, Y), vec2(8.0, 2.5), PX / 8, seed + 33u, 0.45, vec2(2.5, 8.0), vec2(0.6, 1.8)) * quarter;
      col = mix(col, uRay, uRays.y * max(ray, flake * 0.8));
    } else {
      ray = dashes(vec2(X, Y), vec2(16.0, 2.6), PX / 16, seed + 35u, 0.45, vec2(5.0, 26.0), vec2(0.25, 0.55)) * flat_;
      flake = flakes(vec2(X, Y), vec2(32.0, 6.0), PX / 32, seed + 37u, 0.6, vec2(14.0, 56.0), vec2(1.2, 4.0)) * quarter;
      col = mix(col, uRay, uRays.y * ray * 0.8);
      col = mix(col, uRayLight, uRays.y * flake * 0.5);
    }
    h += 0.03 * max(ray, flake);
    rough += uRough.w * max(ray, flake);
  }

  // knots: own little rings, a dark rim and checks when dead, darker wood around
  if (knotD < 1.7) {
    knotD += 0.09 * gnoise(knotV / (0.4 * knotR), 0, uint(knotSeed) + 3u);
    float kr = knotD * knotR;
    float kring = fract(kr / 0.7 + 0.5 * gnoise(vec2(X, Y) / 2.0, 0, uint(knotSeed)));
    vec3 kc = uKnot * (0.7 + 0.45 * smoothstep(0.2, 0.85, kring)) * (0.75 + 0.35 * smoothstep(0.0, 0.8, knotD));
    kc = mix(kc, uKnot * 0.55, 0.6 * smoothstep(0.86, 0.95, knotD) * (1.0 - smoothstep(0.97, 1.03, knotD)));
    if (knotKind > 0.5) {
      float rim = smoothstep(0.8, 0.92, knotD) * (1.0 - smoothstep(0.98, 1.06, knotD));
      kc = mix(kc, uKnot * 0.3, rim);
      float a = atan(knotV.y, knotV.x);
      float check = pow(abs(sin(2.5 * a + knotSeed)), 60.0) * smoothstep(0.15, 0.5, knotD);
      kc *= 1.0 - 0.6 * check * step(knotD, 0.9);
    }
    float inside = 1.0 - smoothstep(0.9, 1.0, knotD);
    col = mix(col, col * vec3(0.8, 0.7, 0.62), 1.0 - smoothstep(0.95, 1.7, knotD));
    col = mix(col, kc, inside);
    h += 0.03 * inside;
    rough -= 0.12 * inside;
  }
  col = mix(col, uKnot * 0.75, pocket * 0.9);
  rough -= 0.2 * pocket;
  h -= 0.08 * pocket;

  // lamella colour and the glue lines
  col *= B.y * vec3(1.0 + B.z, 1.0, 1.0 - B.z);
  if (uGlue == 1) {
    float g = min(Y - A.x, A.y - Y);
    float glue = 1.0 - smoothstep(0.06, 0.32, g);
    col *= 1.0 - 0.12 * glue;
    h -= 0.05 * glue;
  }
  return S(col, h, rough);
}

S endAt(vec2 p) {
  float Y = p.x;
  float Z = p.y - 0.5 * uSizeMm.y;
  int li = lamAt(Y);
  vec4 A = uLamA[li];
  vec4 B = uLamB[li];
  vec4 C = uLamC[li];
  uint seed = uint(B.w);
  // the same log as the face at its start (t = 0)
  int PX = int(uFaceLen + 0.5);
  float d0 = A.w + C.x * sin(C.y) + 0.35 * C.x * sin(2.3 * C.y)
           + 0.9 * C.x * gnoise(vec2(0.0, float(li) * 3.7), PX / 200, seed + 17u);
  float yc = A.z + 2.0 * sin(0.7 * C.y);
  vec2 q = vec2(Y - yc, Z - (uFaceZ - d0));
  float r = length(q);
  float wob = gnoise(vec2(0.0, q.x / 30.0), PX / 400, seed) * 1.2
            + gnoise(vec2(q.y / 10.0, q.x / 10.0), 0, seed + 7u) * 0.25;
  float rr = r + wob * B.x * 0.9;
  float ri = ringIndex(rr, B);
  float f = fract(ri);
  float late = lateWood(f);
  vec3 col = mix(uEarly, uLate, min(1.0, late * (uProfile.z + 0.15)));
  float h = 0.5 - 0.06 * (1.0 - late);
  float rough = 0.86;

  // early-wood pores as dots (oak) or a fine speckle (beech)
  float pore = 0.0;
  if (uPores.x > 0.5) {
    bool ringPorous = uPores.x < 1.5;
    float cell = ringPorous ? 0.42 : 0.2;
    ivec2 c = ivec2(floor(vec2(Y, Z) / cell));
    for (int j = -1; j <= 1; j++) for (int k = -1; k <= 1; k++) {
      ivec2 cc = c + ivec2(k, j);
      vec4 hh = h24(cc, seed + 41u);
      vec2 ctr = (vec2(cc) + 0.2 + 0.6 * hh.yz) * cell;
      float rad = ringPorous ? mix(0.09, 0.19, hh.w) : mix(0.03, 0.05, hh.w);
      float on = ringPorous ? (1.0 - smoothstep(uPores.z * 0.55, uPores.z, f)) * step(hh.x, 0.8) : step(hh.x, 0.45);
      pore = max(pore, on * (1.0 - smoothstep(rad, rad + 0.05, length(vec2(Y, Z) - ctr))));
    }
    pore *= ringPorous ? 1.0 : 0.5;
  }
  col = mix(col, uPore, pore * 0.85);
  h -= 0.5 * pore;

  // rays run out from the pith
  if (uRays.x > 0.5) {
    bool broad = uRays.x > 1.5;
    float R0 = 120.0;
    float spacing = broad ? 3.2 : 1.1;
    float ang = atan(q.x, q.y);
    float s = ang * R0 / spacing;
    float n = floor(s);
    float best = 0.0;
    for (int k = -1; k <= 1; k++) {
      vec4 hh = h24(ivec2(int(n) + k, 3), seed + 51u);
      float ca = (n + float(k) + 0.2 + 0.6 * hh.x) * spacing / R0;
      float dist = abs(ang - ca) * r;
      float w = broad ? mix(0.25, 0.9, hh.y * hh.y) : mix(0.1, 0.22, hh.y);
      float start = hh.z * 60.0;
      best = max(best, (1.0 - smoothstep(0.5 * w, 0.5 * w + 0.06, dist)) * smoothstep(start, start + 2.0, r));
    }
    col = mix(col, broad ? uRayLight * 0.92 : uRay, best * uRays.y * 0.65);
  }

  // a dark pith if it is in the section
  col *= 1.0 - 0.4 * (1.0 - smoothstep(0.8, 1.6, r));

  float grit = gnoise(vec2(Y, Z) / 0.35, 0, seed + 61u);
  col *= (1.0 + grit * 0.05) * uTex.z * B.y * vec3(1.0 + B.z, 1.0, 1.0 - B.z);
  h += 0.04 * grit;
  if (uGlue == 1) {
    float g = min(Y - A.x, A.y - Y);
    col *= 1.0 - 0.18 * (1.0 - smoothstep(0.06, 0.3, g));
  }
  return S(col, h, rough);
}

// Face and end grain are separate programs (MODE), each half the size of one that holds both.
S sampleAt(vec2 p) {
#if MODE == 0
  return faceAt(p);
#else
  return endAt(p);
#endif
}

void main() {
  vec2 px = uSizeMm / uRes;
  vec2 base = gl_FragCoord.xy * px;
  S acc = S(vec3(0.0), 0.0, 0.0);
  // One call to sampleAt in one loop: the samples sit on a rotated grid, (0.125, 0.375) turned by a
  // quarter (4 samples) or a half (2 samples) each time.
  int n = clamp(uSamples, 1, 4);
  vec2 o = n == 1 ? vec2(0.0) : vec2(0.125, 0.375);
  for (int i = 0; i < n; i++) {
    S s = sampleAt(base + o * px);
    acc.col += s.col; acc.h += s.h; acc.r += s.r;
    o = n == 4 ? vec2(o.y, -o.x) : -o;
  }
  float inv = 1.0 / float(n);
  acc.col *= inv; acc.h *= inv; acc.r *= inv;
  outColor = vec4(max(acc.col, vec3(0.0)), 1.0);
  float h16 = floor(clamp(acc.h, 0.0, 1.0) * 65535.0 + 0.5);
  float hi = floor(h16 / 256.0);
  outSurface = vec4(hi / 255.0, clamp(acc.r, 0.04, 1.0), (h16 - hi * 256.0) / 255.0, 1.0);
}
`;

const NORMAL = /* glsl */ `
${COMMON}
layout(location = 0) out vec4 outColor;
uniform sampler2D uSurface;
uniform vec2 uPxMm;      // mm per pixel
uniform float uDepthMm;  // full height range in mm
uniform int uWrapY;

float hAt(ivec2 c) {
  ivec2 s = textureSize(uSurface, 0);
  c.x = imod(c.x, s.x);
  c.y = uWrapY == 1 ? imod(c.y, s.y) : clamp(c.y, 0, s.y - 1);
  vec4 t = texelFetch(uSurface, c, 0);
  return (floor(t.r * 255.0 + 0.5) * 256.0 + floor(t.b * 255.0 + 0.5)) / 65535.0;
}

void main() {
  ivec2 c = ivec2(gl_FragCoord.xy);
  float tl = hAt(c + ivec2(-1, 1)), t = hAt(c + ivec2(0, 1)), tr = hAt(c + ivec2(1, 1));
  float l = hAt(c + ivec2(-1, 0)), r = hAt(c + ivec2(1, 0));
  float bl = hAt(c + ivec2(-1, -1)), b = hAt(c + ivec2(0, -1)), br = hAt(c + ivec2(1, -1));
  float gx = (tr + 2.0 * r + br) - (tl + 2.0 * l + bl);
  float gy = (tl + 2.0 * t + tr) - (bl + 2.0 * b + br);
  vec2 g = vec2(gx / uPxMm.x, gy / uPxMm.y) * uDepthMm / 8.0;
  vec3 n = normalize(vec3(-g, 1.0));
  outColor = vec4(n * 0.5 + 0.5, texelFetch(uSurface, c, 0).g);
}
`;

const COPY = /* glsl */ `
precision highp float;
layout(location = 0) out vec4 outColor;
uniform sampler2D uSrc;
void main() { outColor = texelFetch(uSrc, ivec2(gl_FragCoord.xy), 0); }
`;

// ---------------------------------------------------------------------------------------------
// Generation

const HEIGHT_RANGE_MM = 0.3;

export interface WoodMaps {
  face: THREE.Texture;
  faceNormal: THREE.Texture;
  end: THREE.Texture;
  endNormal: THREE.Texture;
}

interface Quality {
  scale: number; // 1 = 0.39 mm per pixel; 0.5 = 0.78 mm
  samples: number;
  plain: boolean; // no GPU generation at all: simpler wood drawn on the CPU (safe mode)
}

let quality: Quality | null = null;

function param(name: string): string | null {
  return typeof location !== "undefined" ? new URLSearchParams(location.search).get(name) : null;
}

// After a page loses its WebGL context, Chrome and Edge may switch 3D off for the site, so a page must
// not repeat what it was doing. A loss is remembered on this device for a week, and until then the
// viewer runs in safe mode: wood drawn on the CPU, no shadows, no antialiasing, one pixel per CSS
// pixel, frames only when something changes. ?gpu=safe forces it, ?gpu=full turns it off again.
const SAFE_KEY = "fc.gpuSafeSince";
const SAFE_DAYS = 7;

export function safeMode(): boolean {
  const forced = param("gpu");
  try {
    if (forced === "full") localStorage.removeItem(SAFE_KEY);
    if (forced === "safe" || param("wood") === "plain") return true;
    if (forced === "full") return false;
    const since = Number(localStorage.getItem(SAFE_KEY) ?? 0) || 0;
    return since > 0 && Date.now() - since < SAFE_DAYS * 86_400_000;
  } catch {
    return forced === "safe" || lostThisPage;
  }
}

let lostThisPage = false;

/** Call when the WebGL context was lost: every generated texture went with it. */
export function noteContextLost() {
  lostThisPage = true;
  try {
    localStorage.setItem(SAFE_KEY, String(Date.now()));
  } catch {
    // storage blocked: safe mode then holds until the page is reloaded
  }
  quality = null;
  cache.clear();
}

/** Milliseconds per million shaded pixels on this GPU, from one small patch of oak. */
function probeSpeed(gl: THREE.WebGLRenderer): number {
  const w = 256;
  const h = 64;
  const mmPerPx = 0.390625;
  const material = woodShader("Eiche", "panel", "face", new THREE.Vector2(w * mmPerPx, h * mmPerPx), w, h, 4);
  const target = new THREE.WebGLRenderTarget(w, h, { count: 2, depthBuffer: false, generateMipmaps: false });
  const pixel = new Uint8Array(4);
  const q = fullscreen();
  q.mesh.material = material;
  const prev = gl.getRenderTarget();
  gl.setRenderTarget(target);
  try {
    gl.compile(q.scene, q.cam);
    target.scissor.set(0, 0, 1, 1);
    target.scissorTest = true;
    gl.setRenderTarget(target);
    gl.render(q.scene, q.cam); // warm-up: the shader compiles and links here
    gl.readRenderTargetPixels(target, 0, 0, 1, 1, pixel);
    target.scissorTest = false;
    gl.setRenderTarget(target);
    const t0 = performance.now();
    gl.render(q.scene, q.cam);
    gl.readRenderTargetPixels(target, 0, 0, 1, 1, pixel); // waits until the GPU is done
    return ((performance.now() - t0) * 1e6) / (w * h);
  } finally {
    gl.setRenderTarget(prev);
    target.dispose();
    material.dispose();
  }
}

// Pixels the first design needs (one species as glued panel and as planed timber, face and end grain)
// at scale 1; the GPU should get through them in about this many milliseconds.
const FIRST_DESIGN_MPX = 14;
const TIME_BUDGET_MS = 1500;

function pickQuality(gl: THREE.WebGLRenderer): Quality {
  if (quality) return quality;
  const forced = param("wood");
  if (safeMode() || lostThisPage) {
    quality = { scale: 0.5, samples: 1, plain: true };
    return quality;
  }
  const ctx = gl.getContext();
  const info = ctx.getExtension("WEBGL_debug_renderer_info");
  const name = String(info ? ctx.getParameter(info.UNMASKED_RENDERER_WEBGL) : ctx.getParameter(ctx.RENDERER));
  const software = /swiftshader|llvmpipe|softpipe|software|basic render/i.test(name);
  const small = typeof screen !== "undefined" && Math.min(screen.width, screen.height) < 700;
  const big = gl.capabilities.maxTextureSize >= 8192;
  let high = !software && !small && big;
  let samples = 4;
  if (!forced && !software) {
    // Measure instead of guessing from the GPU's name: office laptops with a weak integrated GPU
    // get smaller textures (a quarter of the pixels) and fewer samples per pixel if still slow.
    const msPerMpx = probeSpeed(gl);
    if (msPerMpx * FIRST_DESIGN_MPX > TIME_BUDGET_MS) high = false;
    if (msPerMpx * FIRST_DESIGN_MPX * 0.25 > TIME_BUDGET_MS) samples = 2;
    if (msPerMpx * FIRST_DESIGN_MPX * 0.125 > 4 * TIME_BUDGET_MS) {
      quality = { scale: 0.5, samples: 1, plain: true };
      return quality;
    }
    if (typeof window !== "undefined" && "__woodMaps" in window) {
      (window as unknown as { __woodProbe?: number }).__woodProbe = Math.round(msPerMpx);
    }
  }
  if (forced === "high") high = true;
  if (forced === "low") high = false;
  quality = { scale: high ? 1 : 0.5, samples, plain: false };
  return quality;
}

let quad: { scene: THREE.Scene; cam: THREE.Camera; mesh: THREE.Mesh } | null = null;

function fullscreen() {
  if (!quad) {
    const scene = new THREE.Scene();
    const mesh = new THREE.Mesh(new THREE.PlaneGeometry(2, 2));
    mesh.frustumCulled = false;
    scene.add(mesh);
    quad = { scene, cam: new THREE.OrthographicCamera(-1, 1, 1, -1, 0, 1), mesh };
  }
  return quad;
}

function linear(hex: string) {
  return new THREE.Color(hex); // THREE.Color parses sRGB hex into linear working space
}

/** Draw into a target in bands, so a slow GPU never stalls on one huge draw. */
function draw(gl: THREE.WebGLRenderer, material: THREE.Material, target: THREE.WebGLRenderTarget) {
  const q = fullscreen();
  q.mesh.material = material;
  const prevTarget = gl.getRenderTarget();
  const prevAuto = gl.autoClear;
  const prevXr = gl.xr.enabled;
  gl.autoClear = false;
  gl.xr.enabled = false;
  const mips = target.textures.map((t) => t.generateMipmaps);
  // Small bands, each sent to the GPU on its own: a driver resets the GPU (and the page loses its
  // WebGL context) when one piece of work runs for about two seconds.
  const band = Math.max(16, Math.min(64, Math.floor(262144 / target.width)));
  const ctx = gl.getContext();
  for (let y = 0; y < target.height; y += band) {
    const last = y + band >= target.height;
    target.textures.forEach((t, i) => (t.generateMipmaps = last && mips[i]));
    target.scissor.set(0, y, target.width, Math.min(band, target.height - y));
    target.scissorTest = true;
    gl.setRenderTarget(target);
    gl.render(q.scene, q.cam);
    ctx.flush();
  }
  target.scissorTest = false;
  gl.setRenderTarget(prevTarget);
  gl.autoClear = prevAuto;
  gl.xr.enabled = prevXr;
}

function woodShader(
  species: string,
  form: WoodForm,
  mode: "face" | "end",
  sizeMm: THREE.Vector2,
  w: number,
  h: number,
  samples: number,
) {
  const look = lookFor(species);
  const lay = layout(species, form);
  const L = TEX_LENGTH_M * 1000;
  const pad = <T,>(arr: T[], fill: () => T, n: number) => [...arr, ...Array.from({ length: n - arr.length }, fill)];
  const v4 = () => new THREE.Vector4();
  return new THREE.RawShaderMaterial({
    glslVersion: THREE.GLSL3,
    vertexShader: VERT,
    fragmentShader: `#define MODE ${mode === "face" ? 0 : 1}\n${WOOD}`,
    depthTest: false,
    depthWrite: false,
    uniforms: {
      uSizeMm: { value: sizeMm },
      uRes: { value: new THREE.Vector2(w, h) },
      uSamples: { value: samples },
      uFaceZ: { value: form === "solid" ? SOLID_FACE_Z_MM : PANEL_FACE_Z_MM },
      uFaceLen: { value: L },
      uGlue: { value: form === "panel" ? 1 : 0 },
      uCount: { value: lay.count },
      uLamA: { value: pad(lay.lamA, v4, MAXL) },
      uLamB: { value: pad(lay.lamB, v4, MAXL) },
      uLamC: { value: pad(lay.lamC, v4, MAXL) },
      uKnots: { value: lay.knots },
      uKnotA: { value: pad(lay.knotA, v4, MAXK) },
      uKnotB: { value: pad(lay.knotB, v4, MAXK) },
      uEarly: { value: linear(look.early) },
      uLate: { value: linear(look.late) },
      uPore: { value: linear(look.pore) },
      uRay: { value: linear(look.ray) },
      uRayLight: { value: linear(look.rayLight) },
      uKnot: { value: linear(look.knot) },
      uProfile: { value: new THREE.Vector4(...look.profile) },
      uPores: { value: new THREE.Vector3(...look.pores) },
      uRays: { value: new THREE.Vector2(...look.rays) },
      uTex: { value: new THREE.Vector3(look.fibre, look.mottle, look.endDark) },
      uRough: { value: new THREE.Vector4(...look.rough) },
    },
  });
}

function generate(gl: THREE.WebGLRenderer, species: string, form: WoodForm, mode: "face" | "end") {
  const q = pickQuality(gl);
  const W = WIDTH_M[form] * 1000;
  const L = TEX_LENGTH_M * 1000;
  const sizeMm = mode === "face" ? new THREE.Vector2(L, W) : new THREE.Vector2(W, END_V_M * 1000);
  const mmPerPx = 0.390625 / q.scale;
  const w = Math.round(sizeMm.x / mmPerPx);
  const h = Math.round(sizeMm.y / mmPerPx);
  const material = woodShader(species, form, mode, sizeMm, w, h, q.samples);

  // Pass 1: colour and packed height/roughness together into a scratch target.
  const src = new THREE.WebGLRenderTarget(w, h, {
    count: 2,
    depthBuffer: false,
    minFilter: THREE.NearestFilter,
    magFilter: THREE.NearestFilter,
    generateMipmaps: false,
  });
  src.textures[0].colorSpace = THREE.SRGBColorSpace;
  src.textures[1].colorSpace = THREE.NoColorSpace;
  draw(gl, material, src);
  material.dispose();

  const anisotropy = gl.capabilities.getMaxAnisotropy();
  const final = (colorSpace: THREE.ColorSpace) => {
    const rt = new THREE.WebGLRenderTarget(w, h, {
      depthBuffer: false,
      minFilter: THREE.LinearMipmapLinearFilter,
      magFilter: THREE.LinearFilter,
      generateMipmaps: true,
      wrapS: THREE.RepeatWrapping,
      wrapT: THREE.RepeatWrapping,
      anisotropy,
    });
    rt.texture.colorSpace = colorSpace;
    return rt;
  };
  const pass = (fragmentShader: string, uniforms: Record<string, THREE.IUniform>, target: THREE.WebGLRenderTarget) => {
    const m = new THREE.RawShaderMaterial({
      glslVersion: THREE.GLSL3, vertexShader: VERT, fragmentShader, uniforms, depthTest: false, depthWrite: false,
    });
    draw(gl, m, target);
    m.dispose();
  };

  // Pass 2: the colour into its own mipmapped, anisotropic texture.
  const col = final(THREE.SRGBColorSpace);
  pass(COPY, { uSrc: { value: src.textures[0] } }, col);
  // Pass 3: normals from the height, roughness carried along in alpha.
  const nrm = final(THREE.NoColorSpace);
  pass(
    NORMAL,
    {
      uSurface: { value: src.textures[1] },
      uPxMm: { value: new THREE.Vector2(sizeMm.x / w, sizeMm.y / h) },
      uDepthMm: { value: HEIGHT_RANGE_MM },
      uWrapY: { value: mode === "face" ? 1 : 0 },
    },
    nrm,
  );
  src.dispose();
  return { colour: col.texture, normal: nrm.texture };
}

const cache = new Map<string, WoodMaps>();

// ---- safe mode: simpler wood drawn on the CPU ---------------------------------------------------
// The same boards as the GPU generator (lamellae, pith positions, ring widths, colours) without
// knots, pores and rays, at 1.25 mm per pixel. Nothing runs on the GPU but the texture upload.

const CPU_MM_PER_PX = 1.25;

let srgbLut: Uint8ClampedArray | null = null;
/** Linear 0..1.5 (4096 steps) to 8-bit sRGB. */
function toSrgb8(v: number): number {
  if (!srgbLut) {
    srgbLut = new Uint8ClampedArray(4096);
    for (let i = 0; i < 4096; i++) {
      const c = Math.min(1, (i / 4095) * 1.5);
      srgbLut[i] = Math.round(255 * (c <= 0.0031308 ? 12.92 * c : 1.055 * Math.pow(c, 1 / 2.4) - 0.055));
    }
  }
  return srgbLut[Math.max(0, Math.min(4095, Math.round((v / 1.5) * 4095)))];
}

function smooth(a: number, b: number, x: number) {
  const t = Math.max(0, Math.min(1, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

function cpuTexture(data: Uint8Array, w: number, h: number, wrapY: boolean) {
  const t = new THREE.DataTexture(data, w, h);
  t.colorSpace = THREE.SRGBColorSpace;
  t.wrapS = THREE.RepeatWrapping;
  t.wrapT = wrapY ? THREE.RepeatWrapping : THREE.ClampToEdgeWrapping;
  t.magFilter = THREE.LinearFilter;
  t.minFilter = THREE.LinearMipmapLinearFilter;
  t.generateMipmaps = true;
  t.anisotropy = 4;
  t.needsUpdate = true;
  return t;
}

function cpuMaps(species: string, form: WoodForm): WoodMaps {
  const look = lookFor(species);
  const lay = layout(species, form);
  const L = TEX_LENGTH_M * 1000;
  const W = WIDTH_M[form] * 1000;
  const E = END_V_M * 1000;
  const early = linear(look.early);
  const late = linear(look.late);
  const [p0, p1, contrast, edge] = look.profile;
  const rand = mulberry32(lay.count * 7919 + species.length);
  const lam = (y: number) => {
    let li = 0;
    for (let i = 1; i < lay.count; i++) if (y >= lay.lamA[i].x) li = i;
    return li;
  };
  const lateAt = (f: number) => smooth(p0, p1, f) * (1 - smooth(1 - edge, 1, f));
  const ring = (r: number, ringMm: number, phase: number) => {
    const s = r / (ringMm * 5);
    return r / ringMm + 0.85 * (0.6 * Math.sin(s * 2.3 + phase) + 0.4 * Math.sin(s * 5.7 + 2 * phase));
  };

  // Face: L x W mm, tiles both ways.
  const fw = Math.round(L / CPU_MM_PER_PX);
  const fh = Math.round(W / CPU_MM_PER_PX);
  const face = new Uint8Array(fw * fh * 4);
  // Per lamella and column: where the pith sits under the face and how far (sweep and wobble).
  const cols = lay.lamA.map((A, li) => {
    const B = lay.lamB[li];
    const C = lay.lamC[li];
    const ph = [rand(), rand(), rand()].map((v) => v * Math.PI * 2);
    const d = new Float32Array(fw);
    const yc = new Float32Array(fw);
    const wob = new Float32Array(fw);
    for (let x = 0; x < fw; x++) {
      const t = x / fw;
      d[x] = A.w + C.x * Math.sin(2 * Math.PI * C.z * t + C.y) + 0.35 * C.x * Math.sin(2 * Math.PI * (C.z + 1) * t + 2.3 * C.y);
      yc[x] = A.z + 2 * Math.sin(2 * Math.PI * t + 0.7 * C.y);
      wob[x] = B.x * (0.7 * Math.sin(2 * Math.PI * 4 * t + ph[0]) + 0.3 * Math.sin(2 * Math.PI * 11 * t + ph[1]));
    }
    return { d, yc, wob, phase: ph[2] };
  });
  const rowFibre = new Float32Array(fh).map(() => (rand() * 2 - 1) * look.fibre);
  for (let y = 0; y < fh; y++) {
    const Y = (y + 0.5) * CPU_MM_PER_PX;
    const li = lam(Y);
    const A = lay.lamA[li];
    const B = lay.lamB[li];
    const c = cols[li];
    const tone = B.y;
    const tint = [1 + B.z, 1, 1 - B.z];
    const glue = form === "panel" ? 1 - 0.12 * (1 - smooth(0.6, 2.5, Math.min(Y - A.x, A.y - Y))) : 1;
    const fib = 1 + 0.6 * rowFibre[y] + 0.4 * rowFibre[(y + 1) % fh];
    for (let x = 0; x < fw; x++) {
      const dy = Y - c.yc[x];
      const r = Math.sqrt(dy * dy + c.d[x] * c.d[x]) + c.wob[x];
      const f = ring(r, B.x, c.phase);
      const lw = lateAt(f - Math.floor(f)) * contrast;
      const mot = 1 + look.mottle * 0.5 * Math.sin(2 * Math.PI * (3 * x / fw) + li) * Math.sin(Y / 9 + li);
      const k = tone * glue * fib * mot * (1 + (rand() - 0.5) * 0.03);
      const o = (y * fw + x) * 4;
      face[o] = toSrgb8((early.r + (late.r - early.r) * lw) * k * tint[0]);
      face[o + 1] = toSrgb8((early.g + (late.g - early.g) * lw) * k * tint[1]);
      face[o + 2] = toSrgb8((early.b + (late.b - early.b) * lw) * k * tint[2]);
      face[o + 3] = 255;
    }
  }

  // End grain: W x E mm, the rings round the same piths.
  const ew = Math.round(W / CPU_MM_PER_PX);
  const eh = Math.round(E / CPU_MM_PER_PX);
  const end = new Uint8Array(ew * eh * 4);
  const faceZ = form === "solid" ? SOLID_FACE_Z_MM : PANEL_FACE_Z_MM;
  for (let y = 0; y < eh; y++) {
    const Z = (y + 0.5) * CPU_MM_PER_PX - E / 2;
    for (let x = 0; x < ew; x++) {
      const Y = (x + 0.5) * CPU_MM_PER_PX;
      const li = lam(Y);
      const A = lay.lamA[li];
      const B = lay.lamB[li];
      const C = lay.lamC[li];
      const d0 = A.w + C.x * Math.sin(C.y) + 0.35 * C.x * Math.sin(2.3 * C.y);
      const qx = Y - (A.z + 2 * Math.sin(0.7 * C.y));
      const qy = Z - (faceZ - d0);
      const r = Math.sqrt(qx * qx + qy * qy);
      const f = ring(r, B.x, cols[li].phase);
      const lw = Math.min(1, lateAt(f - Math.floor(f)) * (contrast + 0.15));
      const glue = form === "panel" ? 1 - 0.18 * (1 - smooth(0.6, 2.5, Math.min(Y - A.x, A.y - Y))) : 1;
      const k = look.endDark * B.y * glue * (1 - 0.4 * (1 - smooth(0.8, 1.6, r))) * (1 + (rand() - 0.5) * 0.06);
      const o = (y * ew + x) * 4;
      end[o] = toSrgb8((early.r + (late.r - early.r) * lw) * k * (1 + B.z));
      end[o + 1] = toSrgb8((early.g + (late.g - early.g) * lw) * k);
      end[o + 2] = toSrgb8((early.b + (late.b - early.b) * lw) * k * (1 - B.z));
      end[o + 3] = 255;
    }
  }

  // Flat normals, roughness in alpha (as the generated normal maps carry it).
  const normal = () => {
    const t = new THREE.DataTexture(new Uint8Array([128, 128, 255, Math.round(look.rough[0] * 255)]), 1, 1);
    t.needsUpdate = true;
    return t;
  };
  return {
    face: cpuTexture(face, fw, fh, true),
    faceNormal: normal(),
    end: cpuTexture(end, ew, eh, false),
    endNormal: normal(),
  };
}

// The renderer the cached maps were drawn by. They are render-target textures: they live in that
// renderer's WebGL context and are blank in any other.
let owner: THREE.WebGLRenderer | null = null;

export function woodMaps(species: string, form: WoodForm, gl: THREE.WebGLRenderer): WoodMaps {
  if (owner !== gl) {
    // the 3D view was taken down and set up again (the gallery was open in between): draw the wood anew
    cache.clear();
    owner = gl;
  }
  const key = `${species}|${form}`;
  let m = cache.get(key);
  if (!m && pickQuality(gl).plain) {
    const t0 = performance.now();
    m = cpuMaps(species, form);
    if (typeof window !== "undefined" && "__woodMaps" in window) {
      const w = window as unknown as { __woodTimings?: Record<string, number> };
      (w.__woodTimings ??= {})[key] = Math.round(performance.now() - t0);
    }
    cache.set(key, m);
  }
  if (!m) {
    const t0 = performance.now();
    const face = generate(gl, species, form, "face");
    const end = generate(gl, species, form, "end");
    m = { face: face.colour, faceNormal: face.normal, end: end.colour, endNormal: end.normal };
    cache.set(key, m);
    if (typeof window !== "undefined" && "__woodMaps" in window) {
      const w = window as unknown as { __woodTimings?: Record<string, number> };
      (w.__woodTimings ??= {})[key] = Math.round(performance.now() - t0);
    }
  }
  return m;
}

/** Roughness comes from the normal map's alpha (one texture less per species). */
function roughnessFromNormalAlpha(m: THREE.MeshPhysicalMaterial) {
  m.onBeforeCompile = (shader) => {
    shader.fragmentShader = shader.fragmentShader.replace(
      "#include <roughnessmap_fragment>",
      "float roughnessFactor = roughness * texture2D( normalMap, vNormalMapUv ).a;",
    );
  };
  m.customProgramCacheKey = () => "wood-roughness-in-normal-alpha";
}

/**
 * Hardwax-oiled solid wood: a matt, open-pored surface with a thin satin sheen on top. Index 0 is
 * the face material, 1 the end grain, which drinks more oil and stays duller.
 */
export function woodMaterials(
  species: string,
  form: WoodForm,
  gl: THREE.WebGLRenderer,
  paint?: string | null,
): [THREE.MeshPhysicalMaterial, THREE.MeshPhysicalMaterial] {
  const m = woodMaps(species, form, gl);
  const look = lookFor(species);
  if (paint) {
    // Satin lacquer over the wood: the colour covers the grain, the wood's relief still shows faintly.
    const painted = (normal: THREE.Texture) => {
      const mat = new THREE.MeshPhysicalMaterial({
        color: new THREE.Color(paint),
        normalMap: normal,
        normalScale: new THREE.Vector2(0.35, 0.35),
        roughness: 0.58,
        metalness: 0,
        clearcoat: 0.22,
        clearcoatRoughness: 0.42,
        envMapIntensity: 0.85,
      });
      return mat;
    };
    return [painted(m.faceNormal), painted(m.endNormal)];
  }
  const face = new THREE.MeshPhysicalMaterial({
    map: m.face,
    normalMap: m.faceNormal,
    normalScale: new THREE.Vector2(1, 1),
    roughness: 1,
    metalness: 0,
    clearcoat: look.clearcoat,
    clearcoatRoughness: 0.36,
    envMapIntensity: 0.9,
  });
  roughnessFromNormalAlpha(face);
  const end = new THREE.MeshPhysicalMaterial({
    map: m.end,
    normalMap: m.endNormal,
    normalScale: new THREE.Vector2(1, 1),
    roughness: 1,
    metalness: 0,
    clearcoat: 0.05,
    clearcoatRoughness: 0.6,
    envMapIntensity: 0.75,
  });
  roughnessFromNormalAlpha(end);
  return [face, end];
}

// `?debug` in the address exposes the generator and generation times to test scripts.
if (typeof location !== "undefined" && new URLSearchParams(location.search).has("debug")) {
  Object.assign(window, { __woodMaps: woodMaps, __THREE: THREE });
}
