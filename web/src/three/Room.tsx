import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef } from "react";
import * as THREE from "three";
import { SKIRTING, sunPosition, windowBox, type RoomFrame, type RoomLook } from "./room";
import { pieceCentres, TEX_LENGTH_M, texWidth, woodMaterials } from "./wood";

/**
 * The room a piece is shown in: a floor (planks drawn with the same generated wood as the furniture, or
 * tiles, screed or carpet), four painted walls with skirting boards, a window with daylight, and a
 * ceiling. Walls between the camera and the room fade out, so the view from outside looks into the room
 * like a model, and the view from inside looks like a photo. Room-local coordinates (see roomFrame): x
 * along the wall the piece stands at, z from that wall into the room, y up; everything in metres.
 */

const WALL_T = 0.1; // wall thickness, seen as the dark cut along the top
const CUT = "#8b867e";

// ---- textures, made once on a canvas -------------------------------------------------------------

const cache = new Map<string, THREE.Texture>();

function canvasTexture(key: string, size: number, draw: (ctx: CanvasRenderingContext2D, n: number) => void, srgb = true) {
  let t = cache.get(key);
  if (t) return t;
  const c = document.createElement("canvas");
  c.width = c.height = size;
  draw(c.getContext("2d")!, size);
  t = new THREE.CanvasTexture(c);
  t.wrapS = t.wrapT = THREE.RepeatWrapping;
  t.anisotropy = 8;
  if (srgb) t.colorSpace = THREE.SRGBColorSpace;
  cache.set(key, t);
  return t;
}

function rng(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6d2b79f5) >>> 0;
    let t = s;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function speckle(ctx: CanvasRenderingContext2D, n: number, count: number, alpha: number, r: () => number, size = 1.4) {
  for (let i = 0; i < count; i++) {
    const v = r() < 0.5 ? 0 : 255;
    ctx.fillStyle = `rgba(${v},${v},${v},${alpha * r()})`;
    ctx.fillRect(r() * n, r() * n, size, size);
  }
}

function clouds(ctx: CanvasRenderingContext2D, n: number, count: number, alpha: number, r: () => number) {
  for (let i = 0; i < count; i++) {
    const x = r() * n;
    const y = r() * n;
    const rad = n * (0.05 + r() * 0.18);
    const v = r() < 0.5 ? 0 : 255;
    for (const [dx, dy] of [[0, 0], [n, 0], [-n, 0], [0, n], [0, -n]]) {
      const g = ctx.createRadialGradient(x + dx, y + dy, 0, x + dx, y + dy, rad);
      g.addColorStop(0, `rgba(${v},${v},${v},${alpha * (0.4 + r() * 0.6)})`);
      g.addColorStop(1, `rgba(${v},${v},${v},0)`);
      ctx.fillStyle = g;
      ctx.fillRect(x + dx - rad, y + dy - rad, rad * 2, rad * 2);
    }
  }
}

/** Painted plaster: a faint, even roughness for the bump map. One texture is 1 m. */
const plasterBump = () =>
  canvasTexture("plaster", 256, (ctx, n) => {
    ctx.fillStyle = "#808080";
    ctx.fillRect(0, 0, n, n);
    const r = rng(7);
    clouds(ctx, n, 26, 0.05, r);
    speckle(ctx, n, 9000, 0.22, r, 1.2);
  }, false);

/** Large stone tiles: 2 x 2 tiles of 60 cm with grout, each tile its own shade. */
const TILE_M = 1.2;
const tileMap = (colour: string) =>
  canvasTexture(`tiles${colour}`, 1024, (ctx, n) => {
    const r = rng(11);
    const base = new THREE.Color(colour);
    const half = n / 2;
    for (let i = 0; i < 2; i++) {
      for (let j = 0; j < 2; j++) {
        const c = base.clone().offsetHSL(0, (r() - 0.5) * 0.02, (r() - 0.5) * 0.035);
        ctx.fillStyle = `#${c.getHexString()}`;
        ctx.fillRect(i * half, j * half, half, half);
      }
    }
    clouds(ctx, n, 40, 0.035, r);
    speckle(ctx, n, 26000, 0.12, r, 1.5);
    ctx.fillStyle = "#a8a197";
    const g = 3;
    for (const k of [0, half]) {
      ctx.fillRect(k - g / 2, 0, g, n);
      ctx.fillRect(0, k - g / 2, n, g);
    }
    ctx.fillRect(n - g / 2, 0, g, n);
    ctx.fillRect(0, n - g / 2, n, g);
  });

/** Trowelled screed: cloudy, with fine grit. One texture is 2 m. */
const screedMap = (colour: string) =>
  canvasTexture(`screed${colour}`, 1024, (ctx, n) => {
    const r = rng(23);
    ctx.fillStyle = colour;
    ctx.fillRect(0, 0, n, n);
    clouds(ctx, n, 90, 0.06, r);
    speckle(ctx, n, 40000, 0.1, r, 1.3);
  });

/** A short-pile wool carpet: dense fibre speckle over a soft mottle. One texture is 0.5 m. */
const carpetMap = (colour: string) =>
  canvasTexture(`carpet${colour}`, 512, (ctx, n) => {
    const r = rng(31);
    ctx.fillStyle = colour;
    ctx.fillRect(0, 0, n, n);
    clouds(ctx, n, 30, 0.04, r);
    speckle(ctx, n, 60000, 0.16, r, 1);
  });

/** Dark at one edge, clear at the other: the soft shade where floor and wall meet. */
const aoMap = () =>
  canvasTexture("ao", 128, (ctx, n) => {
    const g = ctx.createLinearGradient(0, 0, 0, n);
    g.addColorStop(0, "#fff");
    g.addColorStop(0.25, "#8a8a8a");
    g.addColorStop(0.6, "#262626");
    g.addColorStop(1, "#000");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, n, n);
  }, false);

/** The sky behind the window. */
const skyMap = () =>
  canvasTexture("sky", 256, (ctx, n) => {
    const g = ctx.createLinearGradient(0, 0, 0, n);
    g.addColorStop(0, "#b9d2e8");
    g.addColorStop(0.55, "#e3edf3");
    g.addColorStop(1, "#f3efe6");
    ctx.fillStyle = g;
    ctx.fillRect(0, 0, n, n);
  });

/**
 * Where the sun falls through the window onto the floor: two bright panes with soft edges and the frame's
 * shadow between them. Blurred by drawing small and scaling up, which every browser can do.
 */
const sunPatchMap = () =>
  canvasTexture("sunpatch", 256, (ctx, n) => {
    const small = document.createElement("canvas");
    small.width = small.height = 40;
    const c = small.getContext("2d")!;
    c.fillStyle = "#000";
    c.fillRect(0, 0, 40, 40);
    c.fillStyle = "#fff";
    c.fillRect(3, 3, 15.5, 34);
    c.fillRect(21.5, 3, 15.5, 34);
    ctx.imageSmoothingEnabled = true;
    ctx.imageSmoothingQuality = "high";
    ctx.drawImage(small, 0, 0, n, n);
  }, false);

function SunPatch({ look, frame }: { look: RoomLook; frame: RoomFrame }) {
  const geo = useMemo(() => {
    const win = windowBox(look, frame);
    const sun = sunPosition(look, frame).applyMatrix4(frame.matrix.clone().invert());
    const mid = new THREE.Vector3(win.x, (win.y0 + win.y1) / 2, (win.z0 + win.z1) / 2);
    const d = mid.clone().sub(sun).normalize();
    if (d.y > -0.05) return null;
    const W = look.width;
    const D = look.depth;
    // the window's corners, carried along the light down to the floor and kept on it
    const corner = (z: number, y: number) => {
      const p = new THREE.Vector3(win.x, y, z);
      const q = p.addScaledVector(d, -y / d.y);
      return [THREE.MathUtils.clamp(q.x, -W / 2, W / 2), 0.0025, THREE.MathUtils.clamp(q.z, 0, D)];
    };
    const a = corner(win.z0, win.y0);
    const b = corner(win.z1, win.y0);
    const c = corner(win.z1, win.y1);
    const e = corner(win.z0, win.y1);
    const g = new THREE.BufferGeometry();
    g.setAttribute("position", new THREE.Float32BufferAttribute([...a, ...b, ...c, ...a, ...c, ...e], 3));
    g.setAttribute("uv", new THREE.Float32BufferAttribute([0, 0, 1, 0, 1, 1, 0, 0, 1, 1, 0, 1], 2));
    return g;
  }, [look, frame]);
  useEffect(() => () => geo?.dispose(), [geo]);
  const mat = useMemo(
    () => new THREE.MeshBasicMaterial({
      color: "#ffe6bf", alphaMap: sunPatchMap(), transparent: true, opacity: 0.3, depthWrite: false,
      blending: THREE.AdditiveBlending, side: THREE.DoubleSide,
    }),
    [],
  );
  useEffect(() => () => mat.dispose(), [mat]);
  return geo ? <mesh geometry={geo} material={mat} renderOrder={2} /> : null;
}

// ---- floor ---------------------------------------------------------------------------------------

const PLANK = 0.15; // plank pitch across the room
const SEAM = 0.0016;

/** Solid wood planks running away from the wall, each a band of one log of the generated wood. */
function plankGeometry(W: number, D: number, species: string): THREE.BufferGeometry {
  const r = rng(Math.round(W * 1000) * 31 + Math.round(D * 1000));
  const Wt = texWidth("solid");
  const centres = pieceCentres(species, "solid");
  const pos: number[] = [];
  const uv: number[] = [];
  const quad = (x0: number, x1: number, z0: number, z1: number, u0: number, vc: number, start: number) => {
    const vs = (x: number) => vc + ((x - (x0 + x1) / 2) * 0.8) / Wt;
    const us = (z: number) => u0 + (z - start) / TEX_LENGTH_M;
    const a = [x0, 0, z0, us(z0), vs(x0)];
    const b = [x0, 0, z1, us(z1), vs(x0)];
    const c = [x1, 0, z1, us(z1), vs(x1)];
    const d = [x1, 0, z0, us(z0), vs(x1)];
    for (const p of [a, b, c, a, c, d]) {
      pos.push(p[0], p[1], p[2]);
      uv.push(p[3], p[4]);
    }
  };
  for (let x = -W / 2; x < W / 2 - 0.005; x += PLANK) {
    const x1 = Math.min(W / 2, x + PLANK - SEAM);
    let z = -r() * 1.2;
    while (z < D) {
      const len = 0.9 + r() * 0.7;
      const z0 = Math.max(0, z);
      const z1 = Math.min(D, z + len - SEAM);
      if (z1 > z0 + 0.01) quad(x, x1, z0, z1, r(), centres[Math.floor(r() * centres.length)] ?? 0.5, z);
      z += len;
    }
  }
  const g = new THREE.BufferGeometry();
  g.setAttribute("position", new THREE.Float32BufferAttribute(pos, 3));
  g.setAttribute("uv", new THREE.Float32BufferAttribute(uv, 2));
  g.computeVertexNormals();
  return g;
}

function Planks({ W, D, species }: { W: number; D: number; species: string }) {
  const gl = useThree((s) => s.gl);
  const geo = useMemo(() => plankGeometry(W, D, species), [W, D, species]);
  useEffect(() => () => geo.dispose(), [geo]);
  const mat = useMemo(() => {
    const [face] = woodMaterials(species, "solid", gl);
    face.clearcoat = 0.12; // a lacquered or oiled floor has a little more sheen than furniture
    face.envMapIntensity = 0.7;
    return face;
  }, [species, gl]);
  useEffect(() => () => mat.dispose(), [mat]);
  return (
    <>
      <mesh geometry={geo} material={mat} receiveShadow />
      {/* what shows through the seams */}
      <mesh rotation-x={-Math.PI / 2} position={[0, -0.0015, D / 2]}>
        <planeGeometry args={[W, D]} />
        <meshBasicMaterial color="#2e241b" />
      </mesh>
    </>
  );
}

function SurfaceFloor({ W, D, map, metres, roughness, bump }: {
  W: number; D: number; map: THREE.Texture; metres: number; roughness: number; bump: number;
}) {
  const tex = useMemo(() => {
    const t = map.clone();
    t.repeat.set(W / metres, D / metres);
    t.needsUpdate = true;
    return t;
  }, [map, W, D, metres]);
  useEffect(() => () => tex.dispose(), [tex]);
  return (
    <mesh rotation-x={-Math.PI / 2} position={[0, 0, D / 2]} receiveShadow>
      <planeGeometry args={[W, D]} />
      <meshStandardMaterial map={tex} bumpMap={tex} bumpScale={bump} roughness={roughness} metalness={0} envMapIntensity={0.6} />
    </mesh>
  );
}

function Floor({ look }: { look: RoomLook }) {
  const { width: W, depth: D, floor } = look;
  const colour = floor.colour ?? "#c9c2b5";
  if (floor.kind === "planks") return <Planks W={W} D={D} species={floor.species ?? "Eiche"} />;
  if (floor.kind === "tiles") return <SurfaceFloor W={W} D={D} map={tileMap(colour)} metres={TILE_M} roughness={0.5} bump={0.6} />;
  if (floor.kind === "carpet") return <SurfaceFloor W={W} D={D} map={carpetMap(colour)} metres={0.5} roughness={1} bump={1.2} />;
  return <SurfaceFloor W={W} D={D} map={screedMap(colour)} metres={2} roughness={0.62} bump={0.3} />;
}

// ---- walls ---------------------------------------------------------------------------------------

type Side = "back" | "front" | "left" | "right";

interface Fade {
  side: Side;
  opacity: number;
  /** Materials and their full opacity. */
  mats: [THREE.Material, number][];
  group: THREE.Group | null;
}

/** A box from its min and max corner. */
function Block({ min, max, mats }: { min: [number, number, number]; max: [number, number, number]; mats: THREE.Material[] }) {
  const size: [number, number, number] = [max[0] - min[0], max[1] - min[1], max[2] - min[2]];
  if (size.some((v) => v <= 0.0005)) return null;
  return (
    <mesh position={[(min[0] + max[0]) / 2, (min[1] + max[1]) / 2, (min[2] + max[2]) / 2]} material={mats} receiveShadow>
      <boxGeometry args={size} />
    </mesh>
  );
}

/** A strip of soft shade lying on a surface, dark at the edge that meets the other surface. */
function Shade({ position, rotation, size, mat }: {
  position: [number, number, number]; rotation: [number, number, number]; size: [number, number]; mat: THREE.Material;
}) {
  return (
    <mesh position={position} rotation={rotation} material={mat} renderOrder={1}>
      <planeGeometry args={size} />
    </mesh>
  );
}

function makeWallMaterials(colour: string) {
  const bump = plasterBump().clone();
  bump.needsUpdate = true;
  bump.repeat.set(1, 1);
  // A little of the paint's own colour as emissive stands in for the light the room bounces onto its walls.
  const paint = new THREE.MeshStandardMaterial({
    color: colour, roughness: 0.93, metalness: 0, bumpMap: bump, bumpScale: 0.35, transparent: true, envMapIntensity: 0.55,
    emissive: colour, emissiveIntensity: 0.16,
  });
  const cut = new THREE.MeshStandardMaterial({ color: CUT, roughness: 1, transparent: true });
  const skirting = new THREE.MeshStandardMaterial({ color: "#f5f3ee", roughness: 0.55, transparent: true });
  const shade = new THREE.MeshBasicMaterial({
    color: "#000", alphaMap: aoMap(), transparent: true, opacity: 0.2, depthWrite: false,
  });
  const frame = new THREE.MeshStandardMaterial({ color: "#f7f6f2", roughness: 0.45, transparent: true });
  const sky = new THREE.MeshBasicMaterial({ map: skyMap(), color: new THREE.Color(1.35, 1.35, 1.35), transparent: true });
  return { paint, cut, skirting, shade, frame, sky };
}

type WallMats = ReturnType<typeof makeWallMaterials>;

/** A wall centred on its own x, inner face at local z = 0 facing +z, with an opening if any. */
function WallBody({ length, H, mats, opening, ends = false }: {
  length: number; H: number; mats: WallMats; opening?: { a0: number; a1: number; y0: number; y1: number };
  /** Reach over the corners by the wall's thickness. */
  ends?: boolean;
}) {
  const side = [mats.paint, mats.paint, mats.cut, mats.paint, mats.paint, mats.paint];
  const L0 = -length / 2 - (ends ? WALL_T : 0);
  const L1 = length / 2 + (ends ? WALL_T : 0);
  const z: [number, number] = [-WALL_T, 0];
  const blocks: [[number, number, number], [number, number, number]][] = opening
    ? [
        [[L0, 0, z[0]], [opening.a0, H, z[1]]],
        [[opening.a1, 0, z[0]], [L1, H, z[1]]],
        [[opening.a0, 0, z[0]], [opening.a1, opening.y0, z[1]]],
        [[opening.a0, opening.y1, z[0]], [opening.a1, H, z[1]]],
      ]
    : [[[L0, 0, z[0]], [L1, H, z[1]]]];
  const sk = SKIRTING;
  return (
    <>
      {blocks.map(([min, max], i) => (
        <Block key={i} min={min} max={max} mats={side} />
      ))}
      <mesh position={[0, sk.h / 2, sk.t / 2]} material={mats.skirting} receiveShadow>
        <boxGeometry args={[length, sk.h, sk.t]} />
      </mesh>
      {/* shade on the wall above the floor, and on the floor in front of the wall */}
      <Shade position={[0, 0.16, 0.0015]} rotation={[0, 0, Math.PI]} size={[length, 0.32]} mat={mats.shade} />
      <Shade position={[0, 0.0012, 0.17]} rotation={[-Math.PI / 2, 0, 0]} size={[length, 0.34]} mat={mats.shade} />
      {/* and under the ceiling */}
      <Shade position={[0, H - 0.14, 0.0015]} rotation={[0, 0, 0]} size={[length, 0.28]} mat={mats.shade} />
      {opening && <Window o={opening} mats={mats} />}
    </>
  );
}

/** A two-sash window with a sill board; the sky shows through the glass. */
function Window({ o, mats }: { o: { a0: number; a1: number; y0: number; y1: number }; mats: WallMats }) {
  const f = 0.055; // frame width
  const d = 0.07; // frame depth
  const zc = -WALL_T * 0.55;
  const w = o.a1 - o.a0;
  const h = o.y1 - o.y0;
  const cx = (o.a0 + o.a1) / 2;
  const cy = (o.y0 + o.y1) / 2;
  const bar = (x: number, y: number, sx: number, sy: number, key: string) => (
    <mesh key={key} position={[x, y, zc]} material={mats.frame} receiveShadow>
      <boxGeometry args={[sx, sy, d]} />
    </mesh>
  );
  return (
    <>
      <mesh position={[cx, cy, -WALL_T + 0.002]} material={mats.sky}>
        <planeGeometry args={[w, h]} />
      </mesh>
      {bar(cx, o.y0 + f / 2, w, f, "b")}
      {bar(cx, o.y1 - f / 2, w, f, "t")}
      {bar(o.a0 + f / 2, cy, f, h, "l")}
      {bar(o.a1 - f / 2, cy, f, h, "r")}
      {bar(cx, cy, f * 1.2, h, "m")}
      {/* the inside window sill */}
      <mesh position={[cx, o.y0 - 0.012, 0.03]} material={mats.frame} receiveShadow>
        <boxGeometry args={[w + 0.08, 0.024, 0.16]} />
      </mesh>
    </>
  );
}

export function Room({ look, frame }: { look: RoomLook; frame: RoomFrame }) {
  const { width: W, depth: D, height: H } = look;
  const camera = useThree((s) => s.camera);
  const invalidate = useThree((s) => s.invalidate);

  const mats = useMemo(
    () => ({ back: makeWallMaterials(look.wall), front: makeWallMaterials(look.wall), left: makeWallMaterials(look.wall), right: makeWallMaterials(look.wall) }),
    [look.wall],
  );
  useEffect(
    () => () => {
      for (const m of Object.values(mats)) for (const x of Object.values(m)) x.dispose();
    },
    [mats],
  );
  // Lit from below by the room itself: emissive, or it would show as a grey lid.
  const ceilingMat = useMemo(
    () => new THREE.MeshStandardMaterial({ color: "#f6f4ef", emissive: "#f6f4ef", emissiveIntensity: 0.42, roughness: 1, transparent: true }),
    [],
  );
  useEffect(() => () => ceilingMat.dispose(), [ceilingMat]);

  const fades = useRef<Record<Side, Fade>>({
    back: { side: "back", opacity: 1, mats: [], group: null },
    front: { side: "front", opacity: 1, mats: [], group: null },
    left: { side: "left", opacity: 1, mats: [], group: null },
    right: { side: "right", opacity: 1, mats: [], group: null },
  });
  useEffect(() => {
    for (const side of ["back", "front", "left", "right"] as Side[]) {
      const m = mats[side];
      fades.current[side].mats = [[m.paint, 1], [m.cut, 1], [m.skirting, 1], [m.shade, 0.2], [m.frame, 1], [m.sky, 1]];
    }
  }, [mats]);
  const ceiling = useRef<THREE.Mesh>(null);
  const ceilingFade = useRef(1);

  const inverse = useMemo(() => frame.matrix.clone().invert(), [frame.matrix]);
  const local = useMemo(() => new THREE.Vector3(), []);
  useFrame((_, dt) => {
    local.copy(camera.position).applyMatrix4(inverse);
    const m = 0.03;
    const outside: Record<Side, boolean> = {
      back: local.z < -m,
      front: local.z > D + m,
      left: local.x < -W / 2 - m,
      right: local.x > W / 2 + m,
    };
    const k = 1 - Math.exp(-Math.min(dt, 0.1) * 10);
    let moving = false;
    for (const f of Object.values(fades.current)) {
      const goal = outside[f.side] ? 0 : 1;
      const next = Math.abs(goal - f.opacity) < 0.02 ? goal : f.opacity + (goal - f.opacity) * k;
      if (next !== goal) moving = true;
      if (next === f.opacity && f.group?.visible === next > 0) continue;
      f.opacity = next;
      for (const [mat, full] of f.mats) {
        mat.opacity = full * next;
        // a solid wall writes depth; a fading one must not hide what is behind it
        mat.depthWrite = next > 0.98 && mat.type !== "MeshBasicMaterial";
      }
      if (f.group) f.group.visible = next > 0.01;
    }
    // the ceiling only from inside: seen from outside it would sit on the view like a lid
    const anyOut = Object.values(outside).some(Boolean) || local.y > H;
    const cg = anyOut ? 0 : 1;
    const c = Math.abs(cg - ceilingFade.current) < 0.02 ? cg : ceilingFade.current + (cg - ceilingFade.current) * k;
    if (c !== cg) moving = true;
    ceilingFade.current = c;
    ceilingMat.opacity = c;
    ceilingMat.depthWrite = c > 0.98;
    if (ceiling.current) ceiling.current.visible = c > 0.01;
    if (moving) invalidate();
  });

  const win = windowBox(look, frame);
  // The side walls run along room z. Turned to face into the room, the left wall's own x runs toward
  // the back wall (x = D/2 - z) and the right wall's toward the front (x = z - D/2).
  const leftOpening =
    frame.window === "left" ? { a0: D / 2 - win.z1, a1: D / 2 - win.z0, y0: win.y0, y1: win.y1 } : undefined;
  const rightOpening =
    frame.window === "right" ? { a0: win.z0 - D / 2, a1: win.z1 - D / 2, y0: win.y0, y1: win.y1 } : undefined;
  const ref = (side: Side) => (g: THREE.Group | null) => void (fades.current[side].group = g);

  return (
    <group position={frame.position} rotation-y={frame.rotation}>
      <Floor look={look} />
      <SunPatch look={look} frame={frame} />
      {/* back wall: inner face at z = 0; it and the front wall reach over the corners */}
      <group ref={ref("back")}>
        <WallBody length={W} H={H} mats={mats.back} ends />
      </group>
      <group ref={ref("front")} position={[0, 0, D]} rotation-y={Math.PI}>
        <WallBody length={W} H={H} mats={mats.front} ends />
      </group>
      <group ref={ref("left")} position={[-W / 2, 0, D / 2]} rotation-y={Math.PI / 2}>
        <WallBody length={D} H={H} mats={mats.left} opening={leftOpening} />
      </group>
      <group ref={ref("right")} position={[W / 2, 0, D / 2]} rotation-y={-Math.PI / 2}>
        <WallBody length={D} H={H} mats={mats.right} opening={rightOpening} />
      </group>
      <mesh ref={ceiling} position={[0, H, D / 2]} rotation-x={Math.PI / 2} material={ceilingMat}>
        <planeGeometry args={[W, D]} />
      </mesh>
    </group>
  );
}
