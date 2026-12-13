import type { DrillRow, Sketch, SketchShape, Step } from "../types";

const n = (v: number) => (Math.abs(v - Math.round(v)) > 0.05 ? String(Math.round(v * 10) / 10) : String(Math.round(v)));

/** "Ø 6 mm · 30 mm deep · 45° …" or "Kerf 3 mm wide · 8 mm deep". */
export function drillSize(d: DrillRow): string {
  if (d.kind === "kerf") return `Kerf ${n(d.d_mm)} mm wide · ${n(d.depth_mm ?? 0)} mm deep`;
  return `Ø ${n(d.d_mm)} mm · ${d.depth_mm ? `${n(d.depth_mm)} mm deep` : "through"}`;
}

function totals(rows: DrillRow[]): string {
  const holes = rows.filter((r) => r.kind !== "kerf").reduce((a, r) => a + r.count, 0);
  const kerfs = rows.filter((r) => r.kind === "kerf").reduce((a, r) => a + r.count, 0);
  return [holes ? `${holes} hole${holes > 1 ? "s" : ""}` : "", kerfs ? `${kerfs} kerf${kerfs > 1 ? "s" : ""}` : ""]
    .filter(Boolean)
    .join(" · ");
}

const FILL: Record<string, string> = {
  wood: "#ead6b4",
  wood2: "#dfc59c",
  cut: "#3b322b",
  hole: "#fbf8f2",
  steel: "#9aa3ab",
  screw: "#59616a",
  bolt: "#c2c8ce",
  nut: "#7f8790",
};
const STROKE: Record<string, string> = { steel: "#5f6870", centre: "#a19a8e", line: "#3d3c37" };

/** A dimension: extension lines from a and b, a line between them `off` to the side, the value in the middle. */
function Dim({ a, b, off, text, sw, fs }: { a: number[]; b: number[]; off: number; text: string; sw: number; fs: number }) {
  const dx = b[0] - a[0];
  const dy = b[1] - a[1];
  const len = Math.hypot(dx, dy) || 1;
  const nx = -dy / len;
  const ny = dx / len;
  const A = [a[0] + nx * off, a[1] + ny * off];
  const B = [b[0] + nx * off, b[1] + ny * off];
  const ext = Math.sign(off) * 1.5;
  const tick = fs * 0.32;
  const tx = (A[0] + B[0]) / 2 + nx * Math.sign(off || 1) * fs * 0.55;
  const ty = (A[1] + B[1]) / 2 + ny * Math.sign(off || 1) * fs * 0.55 + fs * 0.35;
  const ux = dx / len;
  const uy = dy / len;
  return (
    <g stroke="#8a8378" strokeWidth={sw} fill="none">
      <line x1={a[0]} y1={a[1]} x2={A[0] + nx * ext} y2={A[1] + ny * ext} strokeDasharray={`${sw * 3} ${sw * 2}`} />
      <line x1={b[0]} y1={b[1]} x2={B[0] + nx * ext} y2={B[1] + ny * ext} strokeDasharray={`${sw * 3} ${sw * 2}`} />
      <line x1={A[0]} y1={A[1]} x2={B[0]} y2={B[1]} />
      {[A, B].map((p, i) => (
        <line
          key={i}
          x1={p[0] - (ux + nx) * tick * 0.5}
          y1={p[1] - (uy + ny) * tick * 0.5}
          x2={p[0] + (ux + nx) * tick * 0.5}
          y2={p[1] + (uy + ny) * tick * 0.5}
          strokeWidth={sw * 1.6}
        />
      ))}
      <text x={tx} y={ty} fontSize={fs} textAnchor="middle" fill="#5c564d" stroke="none" fontWeight={600}>
        {text}
      </text>
    </g>
  );
}

function Shape({ s, sw, fs }: { s: SketchShape; sw: number; fs: number }) {
  const edge = "#6f675c";
  switch (s.t) {
    case "rect":
      return (
        <rect x={s.x} y={s.y} width={s.w} height={s.h} fill={FILL[s.c] ?? "#ddd"} stroke={s.c === "cut" ? "none" : edge}
              strokeWidth={sw} />
      );
    case "poly":
      return (
        <polygon
          points={s.pts.map((p) => p.join(",")).join(" ")}
          fill={FILL[s.c] ?? "#ddd"}
          stroke={s.c === "hole" ? "#3d3c37" : edge}
          strokeWidth={sw}
          strokeDasharray={s.c === "hole" ? `${sw * 4} ${sw * 2.5}` : undefined}
        />
      );
    case "path":
      return (
        <polyline
          points={s.pts.map((p) => p.join(",")).join(" ")}
          fill="none"
          stroke={STROKE[s.c] ?? edge}
          strokeWidth={Math.max(s.w * 1.3, sw * 2.5)}
          strokeLinejoin="round"
          strokeDasharray={s.c === "centre" ? `${sw * 6} ${sw * 3}` : undefined}
        />
      );
    case "circle":
      return <circle cx={s.x} cy={s.y} r={s.r} fill={FILL[s.c] ?? "#ddd"} stroke="#3d3c37" strokeWidth={sw} />;
    case "dim":
      return <Dim a={s.a} b={s.b} off={s.off} text={s.text} sw={sw} fs={fs} />;
    case "text":
      return (
        <text x={s.x} y={s.y} fontSize={fs} textAnchor={s.anchor} fill="#3d3c37">
          {s.text}
        </text>
      );
  }
}

/** A small dimensioned drawing from the manual (mm, x right, y down). */
export function SketchView({ sketch }: { sketch: Sketch }) {
  const [x, y, w, h] = sketch.box;
  const sw = Math.max(w, h) / 320;
  const fs = Math.max(w, h) * 0.04;
  return (
    <figure className="sketch">
      <svg viewBox={`${x} ${y} ${w} ${h}`} role="img" aria-label={sketch.title}>
        {sketch.shapes.map((s, i) => (
          <Shape key={i} s={s} sw={sw} fs={fs} />
        ))}
      </svg>
      <figcaption>
        <b>{sketch.title}</b>
        {sketch.note && <span> · {sketch.note}</span>}
      </figcaption>
    </figure>
  );
}

function Rows({ rows }: { rows: DrillRow[] }) {
  return (
    <ul className="drill-list">
      {rows.map((d, i) => (
        <li key={i}>
          <div className="drill-head">
            <b>{drillSize(d)}</b>
            <span className="drill-count">
              {d.count}× · {d.parts}
            </span>
          </div>
          <div className="drill-what">
            {d.what}
            {d.angle ? `, ${d.angle}` : ""}
          </div>
          <div className="drill-at">{d.at}</div>
        </li>
      ))}
    </ul>
  );
}

/** The step's drill plan, folded away until asked for: sizes, depths, where, and the sketches. */
export function DrillPlan({ step }: { step: Step }) {
  const rows = step.drill ?? [];
  const sketches = step.sketches ?? [];
  if (!rows.length && !sketches.length) return null;
  return (
    <details className="disclose drill">
      <summary>
        Drill plan
        <span className="disclose-value">{totals(rows) || "sketch"}</span>
      </summary>
      {rows.length > 0 && <Rows rows={rows} />}
      {sketches.map((s, i) => (
        <SketchView key={i} sketch={s} />
      ))}
    </details>
  );
}

/** The same plan for the printed manual: a table and the sketches, always open. */
export function PrintDrillPlan({ step }: { step: Step }) {
  const rows = step.drill ?? [];
  const sketches = step.sketches ?? [];
  if (!rows.length && !sketches.length) return null;
  return (
    <div className="print-drill">
      {rows.length > 0 && (
        <table className="print-table list">
          <tbody>
            {rows.map((d, i) => (
              <tr key={i}>
                <td className="r">{d.count}×</td>
                <td>
                  <b>{drillSize(d)}</b>
                  {d.angle ? `, ${d.angle}` : ""}
                  <br />
                  {d.what} in {d.parts}: {d.at}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {sketches.map((s, i) => (
        <SketchView key={i} sketch={s} />
      ))}
    </div>
  );
}
