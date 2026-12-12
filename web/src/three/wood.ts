import * as THREE from "three";

/**
 * Procedural glued-laminated (Leimholz) wood textures, one per species, generated once on a canvas.
 * The texture shows 1.5 m of wood along the grain (u) and 0.75 m across it (v).
 */
export const TEX_LENGTH_M = 1.5;
export const TEX_WIDTH_M = 0.75;

interface Palette {
  base: [number, number, number];
  late: [number, number, number];
  contrast: number; // strength of the late-wood rings
  rings: number; // rings per lamella width
  warp: number;
  streak: number; // fine longitudinal streaks
  lamellaMm: [number, number]; // min/max lamella width
  toneJitter: number;
  flecks: number; // ray flecks (beech/oak)
}

const PALETTES: Record<string, Palette> = {
  Fichte: {
    base: [234, 206, 158], late: [196, 148, 88], contrast: 0.55, rings: 7, warp: 0.9,
    streak: 0.05, lamellaMm: [38, 46], toneJitter: 0.06, flecks: 0,
  },
  Buche: {
    base: [214, 164, 124], late: [192, 138, 98], contrast: 0.22, rings: 5, warp: 0.6,
    streak: 0.05, lamellaMm: [40, 60], toneJitter: 0.045, flecks: 0.35,
  },
  Eiche: {
    base: [176, 128, 78], late: [122, 82, 44], contrast: 0.62, rings: 9, warp: 1.1,
    streak: 0.08, lamellaMm: [55, 75], toneJitter: 0.07, flecks: 0.25,
  },
};

export const SPECIES_SWATCH: Record<string, string> = {
  Fichte: "#e6cb9b",
  Buche: "#d6a47c",
  Eiche: "#a87a4a",
};

function mulberry32(seed: number) {
  return () => {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function makeNoise(seed: number) {
  const rand = mulberry32(seed);
  const N = 256;
  const perm = new Uint8Array(N * 2);
  const vals = new Float32Array(N);
  for (let i = 0; i < N; i++) {
    perm[i] = i;
    vals[i] = rand();
  }
  for (let i = N - 1; i > 0; i--) {
    const j = Math.floor(rand() * (i + 1));
    [perm[i], perm[j]] = [perm[j], perm[i]];
  }
  for (let i = 0; i < N; i++) perm[i + N] = perm[i];
  const fade = (t: number) => t * t * (3 - 2 * t);
  const v = (x: number, y: number) => vals[perm[(x & 255) + perm[y & 255]]];
  return (x: number, y: number) => {
    const xi = Math.floor(x);
    const yi = Math.floor(y);
    const xf = fade(x - xi);
    const yf = fade(y - yi);
    const a = v(xi, yi) + (v(xi + 1, yi) - v(xi, yi)) * xf;
    const b = v(xi, yi + 1) + (v(xi + 1, yi + 1) - v(xi, yi + 1)) * xf;
    return a + (b - a) * yf;
  };
}

function smoothstep(a: number, b: number, x: number) {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)));
  return t * t * (3 - 2 * t);
}

function drawWood(species: string, w = 1024, h = 512): HTMLCanvasElement {
  const p = PALETTES[species] ?? PALETTES.Fichte;
  const seed = species.split("").reduce((s, c) => s * 31 + c.charCodeAt(0), 7);
  const noise = makeNoise(seed);
  const rand = mulberry32(seed + 11);
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d")!;
  const img = ctx.createImageData(w, h);
  const pxPerMm = h / (TEX_WIDTH_M * 1000);

  // Lamella strips across the width (v), each with its own tone and ring phase.
  const strips: { y0: number; y1: number; tone: number; phase: number; freq: number; tilt: number }[] = [];
  let y = 0;
  while (y < h) {
    const width = (p.lamellaMm[0] + rand() * (p.lamellaMm[1] - p.lamellaMm[0])) * pxPerMm;
    strips.push({
      y0: y, y1: Math.min(h, y + width), tone: 1 + (rand() * 2 - 1) * p.toneJitter,
      phase: rand() * 10, freq: p.rings * (0.7 + rand() * 0.6), tilt: (rand() * 2 - 1) * 0.6,
    });
    y += width;
  }

  let si = 0;
  for (let py = 0; py < h; py++) {
    while (si < strips.length - 1 && py >= strips[si].y1) si++;
    const s = strips[si];
    const local = (py - s.y0) / Math.max(1, s.y1 - s.y0);
    for (let px = 0; px < w; px++) {
      const nx = px / w;
      const warp =
        noise(nx * 4 + s.phase, local * 1.5 + si * 3.1) * p.warp +
        noise(nx * 16 + s.phase, local * 3 + si) * 0.25;
      const ring = local * s.freq + warp * 2 + s.tilt * nx * 3 + s.phase;
      const f = ring - Math.floor(ring);
      const late = smoothstep(0.62, 0.95, f) * (1 - smoothstep(0.95, 1.0, f));
      const streak = (noise(px * 0.02, py * 0.9) - 0.5) * p.streak;
      let fleck = 0;
      if (p.flecks > 0) {
        const n = noise(px * 0.35 + 50, py * 0.9 + 50);
        fleck = smoothstep(0.82, 0.92, n) * p.flecks * 0.25;
      }
      const t = late * p.contrast;
      const k = s.tone * (1 + streak) * (1 - fleck * 0.6);
      const i = (py * w + px) * 4;
      img.data[i] = Math.min(255, (p.base[0] * (1 - t) + p.late[0] * t) * k);
      img.data[i + 1] = Math.min(255, (p.base[1] * (1 - t) + p.late[1] * t) * k);
      img.data[i + 2] = Math.min(255, (p.base[2] * (1 - t) + p.late[2] * t) * k);
      img.data[i + 3] = 255;
    }
    // glue line between lamellas
    if (py === Math.floor(s.y1) - 1) {
      for (let px = 0; px < w; px++) {
        const i = (py * w + px) * 4;
        img.data[i] *= 0.9;
        img.data[i + 1] *= 0.9;
        img.data[i + 2] *= 0.9;
      }
    }
  }
  ctx.putImageData(img, 0, 0);
  return canvas;
}

const cache = new Map<string, THREE.CanvasTexture>();

export function woodTexture(species: string, maxAnisotropy = 8): THREE.CanvasTexture {
  let tex = cache.get(species);
  if (!tex) {
    tex = new THREE.CanvasTexture(drawWood(species));
    tex.colorSpace = THREE.SRGBColorSpace;
    tex.wrapS = THREE.RepeatWrapping;
    tex.wrapT = THREE.RepeatWrapping;
    tex.anisotropy = maxAnisotropy;
    cache.set(species, tex);
  }
  return tex;
}
