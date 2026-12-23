import { Line } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, type MutableRefObject } from "react";
import * as THREE from "three";
import { gripPoint, type Grip } from "../grips";
import type { Pull } from "../pull";
import type { ModelResult, Vec3 } from "../types";
import { M, toThree, type LiveState } from "./Model";

/**
 * The handles pulled in the 3D view. They are plain buttons over the canvas (so they can be reached with the
 * keyboard, and a pull on one never turns the view); GripScene, inside the canvas, puts them on the piece every
 * frame and turns a finger's place on the page into a place along a handle's way.
 */

/** Filled by GripScene: what a place on the page means for a handle. */
export interface Ruler {
  /** The handle's value under a point of the page; null when its way points straight at the viewer. */
  valueAt: (g: Grip, x: number, y: number) => number | null;
  /** How much of its value a handle covers per pixel on the screen. */
  perPixel: (g: Grip) => number;
}

const dirThree = (v: Vec3) => new THREE.Vector3(v[0], v[2], -v[1]).normalize();
/** A way seen this much end-on (cosine) cannot be pulled along: the handle is put away until the view turns. */
const END_ON = 0.955;
/** From here on a handle that has another way to be pulled takes that. */
const ASIDE = 0.86;
const BUBBLE_GAP = 30;
const BUBBLE_GAP_TOUCH = 58; // above the finger
const BESIDE_GAP = 34; // to the left of a handle that goes up and down
const EDGE_GAP = 8; // from the edges of the stage (its tools step aside during a pull)

export function GripScene({
  grips, pull, result, nodes, bubble, ruler, spots, live, touch,
}: {
  grips: Grip[];
  pull: Pull | null;
  result: ModelResult;
  nodes: MutableRefObject<Map<string, HTMLElement>>;
  bubble: MutableRefObject<HTMLDivElement | null>;
  ruler: MutableRefObject<Ruler | null>;
  /** Filled with where the handles in view are (pixels), for the labels to keep clear of them. */
  spots: MutableRefObject<Map<string, { x: number; y: number }>>;
  live: MutableRefObject<LiveState>;
  /** The pull is a finger's: the label goes higher, clear of the hand. */
  touch: boolean;
}) {
  const gl = useThree((s) => s.gl);
  const camera = useThree((s) => s.camera);
  const size = useThree((s) => s.size);
  const invalidate = useThree((s) => s.invalidate);
  const ray = useMemo(() => new THREE.Raycaster(), []);
  const v = useMemo(() => new THREE.Vector3(), []);
  const w = useMemo(() => new THREE.Vector3(), []);
  // The way each handle is pulled along as the view is now; one that is being pulled keeps the way it began with.
  const ways = useRef(new Map<string, { dir: Vec3; gain: number }>());
  const wayOf = (g: Grip) => ways.current.get(g.key) ?? g;

  ruler.current = {
    valueAt: (g, x, y) => {
      const r = gl.domElement.getBoundingClientRect();
      camera.updateMatrixWorld();
      ray.setFromCamera(new THREE.Vector2(((x - r.left) / r.width) * 2 - 1, 1 - ((y - r.top) / r.height) * 2), camera);
      // the point of the handle's line nearest to the line of sight
      const from = toThree(g.at);
      from.y += live.current.lift;
      const way = wayOf(g);
      const d = dirThree(way.dir);
      const s = ray.ray.direction;
      const gap = from.sub(ray.ray.origin);
      const b = d.dot(s);
      const den = 1 - b * b;
      if (den < 1e-3) return null;
      const t = (b * s.dot(gap) - d.dot(gap)) / den;
      return g.value + (t / M) * way.gain;
    },
    perPixel: (g) => {
      const way = wayOf(g);
      const a = toThree(g.at).project(camera);
      const b = toThree(g.at).addScaledVector(dirThree(way.dir), 0.05).project(camera);
      const px = Math.hypot(((b.x - a.x) * size.width) / 2, ((b.y - a.y) * size.height) / 2);
      return px > 0.5 ? (50 / px) * way.gain : g.step;
    },
  };

  useFrame(() => {
    camera.updateMatrixWorld();
    spots.current.clear();
    for (const g of grips) {
      const el = nodes.current.get(g.key);
      if (!el) continue;
      const active = pull?.grip.key === g.key;
      const p = toThree(gripPoint(g, active ? pull.value : g.value));
      p.y += live.current.lift;
      w.copy(p).sub(camera.position).normalize();
      if (!active) ways.current.set(g.key, g.aside && Math.abs(w.dot(dirThree(g.dir))) > ASIDE ? g.aside : g);
      const d = dirThree(wayOf(g).dir);
      const endOn = Math.abs(w.dot(d)) > END_ON;
      v.copy(p).project(camera);
      const x = ((v.x + 1) / 2) * size.width;
      const y = ((1 - v.y) / 2) * size.height;
      w.copy(p).addScaledVector(d, 0.05).project(camera);
      const turn = Math.atan2(((1 - w.y) / 2) * size.height - y, ((w.x + 1) / 2) * size.width - x);
      const off = v.z > 1 || v.z < -1 || x < 0 || y < 0 || x > size.width || y > size.height;
      el.style.transform = `translate3d(${x.toFixed(1)}px, ${y.toFixed(1)}px, 0) translate(-50%, -50%)`;
      el.style.setProperty("--turn", `${((turn * 180) / Math.PI).toFixed(1)}deg`);
      const seen = active || !(off || endOn);
      el.style.visibility = seen ? "visible" : "hidden";
      if (seen) spots.current.set(g.key, { x, y });
      const b = bubble.current;
      if (active && b) {
        const bw = b.offsetWidth;
        const bh = b.offsetHeight;
        const gap = touch ? BUBBLE_GAP_TOUCH : BUBBLE_GAP;
        const clampX = (v: number) => Math.min(size.width - bw - EDGE_GAP, Math.max(EDGE_GAP, v));
        const clampY = (v: number) => Math.min(size.height - bh - EDGE_GAP, Math.max(EDGE_GAP, v));
        let bx = clampX(x - bw / 2);
        // above the handle; lower down only where there is no room for it between the handle and the top
        let by = y - BUBBLE_GAP - bh >= EDGE_GAP ? clampY(y - gap - bh) : clampY(y + gap);
        if (g.dir[2] !== 0 && x - BESIDE_GAP - bw >= EDGE_GAP) {
          // a handle that goes up and down has its stops to the right: the label stands on its left
          bx = x - BESIDE_GAP - bw;
          by = clampY(y - bh / 2);
        }
        b.style.transform = `translate3d(${bx.toFixed(1)}px, ${by.toFixed(1)}px, 0)`;
        b.style.visibility = "visible";
      }
    }
  });
  useEffect(() => invalidate(), [grips, pull, invalidate]);

  if (!pull) return null;
  return (
    <>
      <Way pull={pull} />
      <Outline pull={pull} result={result} />
    </>
  );
}

/** The way a handle can go: thin where a check fails or the piece cannot be built, strong and green where it passes. */
function Way({ pull }: { pull: Pull }) {
  const g = pull.grip;
  const at = (x: number) => toThree(gripPoint(g, x));
  const spans = (pull.spans ?? []).filter(([a, b]) => b > a);
  return (
    <group>
      <Line points={[at(g.min), at(g.max)]} color={pull.spans ? "#b9583f" : "#7d837f"} lineWidth={1.6} depthTest={false}
        transparent opacity={0.75} renderOrder={3} />
      {spans.map(([a, b]) => (
        <Line key={`${a}-${b}`} points={[at(a), at(b)]} color="#2f7a5a" lineWidth={4} depthTest={false} transparent renderOrder={4} />
      ))}
    </group>
  );
}

const dashes = (color: string) =>
  new THREE.LineDashedMaterial({ color, dashSize: 0.018, gapSize: 0.012, transparent: true, depthTest: false });
const EDGE = dashes("#2f7a5a");
const EDGE_BAD = dashes("#b9583f");

/** The size being pulled to, drawn at once: the piece itself follows as soon as it has been worked out. */
function Outline({ pull, result }: { pull: Pull; result: ModelResult }) {
  const { key } = pull.grip;
  const d = result.dimensions;
  const lift = result.hung?.mount_height_mm ?? 0;
  const by = pull.value - pull.shown; // how far the hand is ahead of the piece on screen
  const round = result.spec?.top_shape === "round";
  const line = useMemo(() => {
    if (by === 0 || (key !== "len" && key !== "wid" && key !== "hgt")) return null;
    const size = [
      d.length_mm + (key === "len" ? by : 0),
      d.height_mm + (key === "hgt" ? by : 0),
      d.width_mm + (key === "wid" || (round && key === "len") ? by : 0),
    ].map((v) => Math.max(1, v) * M);
    const box = new THREE.BoxGeometry(...(size as [number, number, number]));
    const out = new THREE.LineSegments(new THREE.EdgesGeometry(box), pull.verdict === "error" ? EDGE_BAD : EDGE);
    box.dispose();
    out.position.set(0, lift * M + size[1] / 2, 0);
    out.computeLineDistances();
    out.renderOrder = 3;
    return out;
  }, [key, by, lift, round, d.length_mm, d.width_mm, d.height_mm, pull.verdict]);
  useEffect(() => () => line?.geometry.dispose(), [line]);
  return line ? <primitive object={line} /> : null;
}

export interface PullHandlers {
  start: (g: Grip) => void;
  move: (raw: number, magnet: number) => void;
  end: (keep: boolean) => void;
  /** An arrow key on a handle: one step on. */
  step: (g: Grip, by: 1 | -1) => void;
  /** A tap on a handle that is not a pull: type the size instead, where it can be typed. */
  tap: (g: Grip, at: DOMRect) => void;
}

/** A press becomes a pull once it has moved this far (pixels); before that it is a tap. */
const SLACK = 4;
const MAGNET = 11; // pixels within which a handle goes to one of its stops

export function GripButtons({
  grips, pull, soft, nodes, ruler, on, onTouch,
}: {
  grips: Grip[];
  pull: Pull | null;
  /** Only while the mouse is over the 3D view: the piece alone is what View shows. */
  soft: boolean;
  nodes: MutableRefObject<Map<string, HTMLElement>>;
  ruler: MutableRefObject<Ruler | null>;
  on: PullHandlers;
  onTouch: (touch: boolean) => void;
}) {
  const press = useRef<{ id: number; x: number; y: number; from: number | null; pulling: boolean; magnet: number } | null>(null);
  const value = (g: Grip) => (pull?.grip.key === g.key ? pull.value : g.value);
  return (
    <div className={"grips" + (soft && !pull ? " soft" : "") + (pull ? " pulling" : "")}>
      {grips.map((g) => (
        <button
          key={g.key}
          type="button"
          role="slider"
          className={"grip" + (g.key.startsWith("part:") ? " of-part" : "") + (pull?.grip.key === g.key ? " active" : "")}
          data-grip={g.key}
          aria-label={g.title}
          aria-valuemin={g.min}
          aria-valuemax={g.max}
          aria-valuenow={value(g)}
          aria-valuetext={g.text(value(g))}
          style={{ visibility: "hidden" }}
          ref={(el) => {
            if (el) nodes.current.set(g.key, el);
            else nodes.current.delete(g.key);
          }}
          onPointerDown={(e) => {
            if (e.button !== 0 || press.current) return;
            e.currentTarget.setPointerCapture(e.pointerId);
            onTouch(e.pointerType === "touch");
            const r = ruler.current;
            press.current = {
              id: e.pointerId, x: e.clientX, y: e.clientY, pulling: false,
              from: r?.valueAt(g, e.clientX, e.clientY) ?? null,
              magnet: Math.min(g.step * 2.4, Math.max(g.step * 0.6, (r?.perPixel(g) ?? 0) * MAGNET)),
            };
          }}
          onPointerMove={(e) => {
            const p = press.current;
            if (!p || p.id !== e.pointerId) return;
            if (!p.pulling) {
              if (Math.hypot(e.clientX - p.x, e.clientY - p.y) < SLACK) return;
              p.pulling = true;
              on.start(g);
            }
            const here = ruler.current?.valueAt(g, e.clientX, e.clientY) ?? null;
            if (here !== null && p.from !== null) on.move(g.value + here - p.from, p.magnet);
          }}
          onPointerUp={(e) => {
            const p = press.current;
            if (!p || p.id !== e.pointerId) return;
            press.current = null;
            if (p.pulling) on.end(true);
            else on.tap(g, e.currentTarget.getBoundingClientRect());
          }}
          onPointerCancel={() => {
            if (press.current?.pulling) on.end(false);
            press.current = null;
          }}
          onKeyDown={(e) => {
            const by = e.key === "ArrowUp" || e.key === "ArrowRight" ? 1 : e.key === "ArrowDown" || e.key === "ArrowLeft" ? -1 : 0;
            if (by) {
              e.preventDefault();
              e.stopPropagation(); // the arrow keys fly the camera otherwise
              on.step(g, by);
            } else if (e.key === "Enter" || e.key === " ") {
              e.preventDefault();
              on.tap(g, e.currentTarget.getBoundingClientRect());
            }
          }}
        >
          <span className="grip-dot" aria-hidden>
            <svg viewBox="0 0 34 14" width="34" height="14">
              <path d="M6 2.5 1.5 7 6 11.5M28 2.5 32.5 7 28 11.5" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" />
            </svg>
          </span>
          <span className="grip-name" aria-hidden>
            {g.title}
          </span>
        </button>
      ))}
    </div>
  );
}
