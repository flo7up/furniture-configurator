// Line drawings for the printed build manual, made from three passes of the 3D view: which object each pixel
// shows, its surface normal and its depth. Lines go where the object changes, where the surface folds and where
// a surface steps away from the one behind it; faces get a flat fill in three tones. Pure pixel work on typed
// arrays (no shaders of our own beyond the depth pass), so it draws the same on every graphics card.

/** How an object is filled. */
export type FillKind = "part" | "focus" | "metal" | "hole";

export interface ObjStyle {
  kind: FillKind;
  /** Base fill, 0..255 each. */
  rgb: [number, number, number];
}

/** The three passes, read back from WebGL: bottom row first, RGBA each. */
export interface Passes {
  w: number;
  h: number;
  id: Uint8Array;
  normal: Uint8Array;
  depth: Uint8Array;
  /** Metres from the near plane to the far plane: what a depth value of 1 means. */
  range: number;
  /** Metres one pixel covers on the picture plane. */
  pixel: number;
}

export const INK: [number, number, number] = [34, 34, 32];
const PAPER: [number, number, number] = [255, 255, 255];

/** The object index a pixel shows (0: nothing). */
export function idAt(id: Uint8Array, i: number): number {
  return id[i * 4] | (id[i * 4 + 1] << 8);
}

/** Depth in metres from the near plane (16 bits in red and green, see DEPTH_FRAGMENT). */
function depthAt(d: Uint8Array, i: number, range: number): number {
  return ((d[i * 4] * 256 + d[i * 4 + 1]) / 65535) * range;
}

/** Grow a mask by `r` pixels (a square), in place through a scratch buffer. */
function dilate(mask: Uint8Array, w: number, h: number, r: number): Uint8Array {
  if (r <= 0) return mask;
  const tmp = new Uint8Array(mask.length);
  for (let y = 0; y < h; y++) {
    const row = y * w;
    let run = -1e9; // last x with a mark
    for (let x = 0; x < w; x++) {
      if (mask[row + x]) run = x;
      if (x - run <= r) tmp[row + x] = 1;
    }
    run = 1e9;
    for (let x = w - 1; x >= 0; x--) {
      if (mask[row + x]) run = x;
      if (run - x <= r) tmp[row + x] = 1;
    }
  }
  const out = new Uint8Array(mask.length);
  for (let x = 0; x < w; x++) {
    let run = -1e9;
    for (let y = 0; y < h; y++) {
      if (tmp[y * w + x]) run = y;
      if (y - run <= r) out[y * w + x] = 1;
    }
    run = 1e9;
    for (let y = h - 1; y >= 0; y--) {
      if (tmp[y * w + x]) run = y;
      if (run - y <= r) out[y * w + x] = 1;
    }
  }
  return out;
}

/**
 * The drawing at the passes' size divided by `ss` (the passes are drawn `ss` times larger and averaged down,
 * which smooths the lines). Rows come out top first, ready for a canvas.
 */
export function drawLines(p: Passes, styles: ObjStyle[], ss: number, weights = { inner: 1, outer: 2 }): ImageData {
  const { w, h, id, normal, depth, range } = p;
  const n = w * h;
  const ids = new Uint32Array(n);
  for (let i = 0; i < n; i++) ids[i] = idAt(id, i);
  const z = new Float32Array(n);
  for (let i = 0; i < n; i++) z[i] = ids[i] ? depthAt(depth, i, range) : Infinity;
  const nx = new Float32Array(n);
  const ny = new Float32Array(n);
  const nz = new Float32Array(n);
  for (let i = 0; i < n; i++) {
    const a = normal[i * 4] / 127.5 - 1;
    const b = normal[i * 4 + 1] / 127.5 - 1;
    const c = normal[i * 4 + 2] / 127.5 - 1;
    const l = Math.hypot(a, b, c) || 1;
    nx[i] = a / l;
    ny[i] = b / l;
    nz[i] = c / l;
  }

  // A step in depth counts as a gap once it is clearly more than the surface's own slope across a pixel.
  const gap = Math.max(0.006, p.pixel * 6);
  const crease = Math.cos((28 * Math.PI) / 180);
  const inner = new Uint8Array(n);
  const outer = new Uint8Array(n);
  const slope = (i: number, back: number) => {
    // how much the depth changes per pixel on this surface, from the neighbour on the far side
    const j = i - back;
    if (j < 0 || j >= n || ids[j] !== ids[i]) return 0;
    return Math.abs(z[i] - z[j]);
  };
  const compare = (i: number, j: number, step: number) => {
    const a = ids[i];
    const b = ids[j];
    if (a === b) {
      if (!a) return;
      const dot = nx[i] * nx[j] + ny[i] * ny[j] + nz[i] * nz[j];
      if (dot < crease) inner[i] = 1;
      else {
        // the same object, but the surface jumps (a part seen through its own opening)
        const expect = Math.max(slope(i, step), slope(j, -step));
        if (Math.abs(z[i] - z[j]) - 2 * expect > gap) {
          if (z[i] < z[j]) outer[i] = 1;
          else outer[j] = 1;
        }
      }
      return;
    }
    if (!a || !b) {
      outer[a ? i : j] = 1; // the outline against the paper
      return;
    }
    // two objects: the line goes on the nearer one; heavier where it stands clear of the one behind
    const front = z[i] <= z[j] ? i : j;
    const back = front === i ? j : i;
    const expect = slope(front, front === i ? step : -step);
    if (Math.abs(z[i] - z[j]) - 2 * expect > gap * 1.5) outer[front] = 1;
    else inner[front] = 1;
    void back;
  };
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = y * w + x;
      if (x + 1 < w) compare(i, i + 1, 1);
      if (y + 1 < h) compare(i, i + w, w);
    }
  }
  const lineIn = dilate(inner, w, h, weights.inner);
  const lineOut = dilate(outer, w, h, weights.outer);

  // Fills: three tones from a light above-left, so the drawing keeps its depth without photo shading.
  const L = [-0.38, 0.62, 0.69];
  const tone = (i: number) => {
    const k = nx[i] * L[0] + ny[i] * L[1] + nz[i] * L[2];
    return k > 0.62 ? 1 : k > 0.2 ? 0.95 : 0.9;
  };
  const W = Math.floor(w / ss);
  const H = Math.floor(h / ss);
  const img = new ImageData(W, H);
  const out = img.data;
  const area = ss * ss;
  for (let Y = 0; Y < H; Y++) {
    for (let X = 0; X < W; X++) {
      let r = 0;
      let g = 0;
      let b = 0;
      for (let sy = 0; sy < ss; sy++) {
        const y = Y * ss + sy;
        for (let sx = 0; sx < ss; sx++) {
          const i = y * w + X * ss + sx;
          let c: [number, number, number];
          if (lineIn[i] || lineOut[i]) c = INK;
          else if (!ids[i]) c = PAPER;
          else {
            const st = styles[ids[i]];
            const t = st ? (st.kind === "hole" ? 1 : tone(i)) : 1;
            const base = st ? st.rgb : PAPER;
            r += base[0] * t;
            g += base[1] * t;
            b += base[2] * t;
            continue;
          }
          r += c[0];
          g += c[1];
          b += c[2];
        }
      }
      // WebGL rows run bottom up: write them top down
      const o = ((H - 1 - Y) * W + X) * 4;
      out[o] = r / area;
      out[o + 1] = g / area;
      out[o + 2] = b / area;
      out[o + 3] = 255;
    }
  }
  return img;
}

/** Per object: how many pixels show it and where their middle is (passes' pixels, top-down rows). */
export interface Spot {
  count: number;
  x: number;
  y: number;
}

export function objectSpots(id: Uint8Array, w: number, h: number): Map<number, Spot> {
  const sums = new Map<number, { n: number; sx: number; sy: number }>();
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const k = idAt(id, y * w + x);
      if (!k) continue;
      let s = sums.get(k);
      if (!s) sums.set(k, (s = { n: 0, sx: 0, sy: 0 }));
      s.n += 1;
      s.sx += x;
      s.sy += h - 1 - y;
    }
  }
  const out = new Map<number, Spot>();
  for (const [k, s] of sums) out.set(k, { count: s.n, x: s.sx / s.n, y: s.sy / s.n });
  return out;
}

/** Pixels per object index: a cheap count for scoring a view. */
export function objectCounts(id: Uint8Array): Map<number, number> {
  const out = new Map<number, number>();
  for (let i = 0; i < id.length; i += 4) {
    const k = id[i] | (id[i + 1] << 8);
    if (k) out.set(k, (out.get(k) ?? 0) + 1);
  }
  return out;
}

/** The box of every drawn pixel (top-down rows), or null when nothing is drawn. */
export function drawnBox(id: Uint8Array, w: number, h: number): { x0: number; y0: number; x1: number; y1: number } | null {
  let x0 = w;
  let y0 = h;
  let x1 = -1;
  let y1 = -1;
  for (let y = 0; y < h; y++) {
    for (let x = 0; x < w; x++) {
      const i = (y * w + x) * 4;
      if (!(id[i] | id[i + 1])) continue;
      const yy = h - 1 - y;
      if (x < x0) x0 = x;
      if (x > x1) x1 = x;
      if (yy < y0) y0 = yy;
      if (yy > y1) y1 = yy;
    }
  }
  return x1 < 0 ? null : { x0, y0, x1, y1 };
}

/** Where on an object to pin its label: the middle of its pixels if that is on it, else its nearest pixel. */
export function anchorOn(id: Uint8Array, w: number, h: number, keys: Set<number>, near: { x: number; y: number }) {
  const at = (x: number, y: number) => {
    if (x < 0 || y < 0 || x >= w || y >= h) return false;
    return keys.has(idAt(id, (h - 1 - y) * w + x));
  };
  const cx = Math.round(near.x);
  const cy = Math.round(near.y);
  if (at(cx, cy)) return { x: cx, y: cy };
  for (let r = 1; r < Math.max(w, h); r += 1) {
    for (let k = -r; k <= r; k++) {
      for (const [x, y] of [
        [cx + k, cy - r],
        [cx + k, cy + r],
        [cx - r, cy + k],
        [cx + r, cy + k],
      ]) {
        if (at(x, y)) return { x, y };
      }
    }
  }
  return null;
}

/** The depth pass: 16 bits of linear depth between near and far, in red and green. */
export const DEPTH_VERTEX = /* glsl */ `
varying float vDepth;
void main() {
  vec4 mv = modelViewMatrix * vec4(position, 1.0);
  vDepth = -mv.z;
  gl_Position = projectionMatrix * mv;
}`;

export const DEPTH_FRAGMENT = /* glsl */ `
uniform float uNear;
uniform float uFar;
varying float vDepth;
void main() {
  float d = clamp((vDepth - uNear) / (uFar - uNear), 0.0, 1.0);
  float v = floor(d * 65535.0 + 0.5);
  float hi = floor(v / 256.0);
  float lo = v - hi * 256.0;
  gl_FragColor = vec4(hi / 255.0, lo / 255.0, 0.0, 1.0);
}`;
