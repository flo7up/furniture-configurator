import { useEffect, useRef, useState } from "react";
import type { FigureSpec } from "../three/Figures";
import type { SizeMark } from "../types";

/** Which size figures stand beside the furniture, kept in this browser. */
export interface FigureChoice {
  child: boolean;
  adult: boolean;
  chair: boolean;
  cat: boolean;
  /** Size mark the child is drawn for; null follows the design's own size mark. */
  mark: number | null;
}

const KEY = "fc.figures";
const NONE: FigureChoice = { child: false, adult: false, chair: false, cat: false, mark: null };
const ADULT_M = 1.75;

export function loadFigureChoice(): FigureChoice {
  try {
    const raw = localStorage.getItem(KEY);
    return raw ? { ...NONE, ...JSON.parse(raw) } : NONE;
  } catch {
    return NONE;
  }
}

function storeFigureChoice(c: FigureChoice) {
  try {
    localStorage.setItem(KEY, JSON.stringify(c));
  } catch {
    // storage full or blocked: the choice lasts for this visit only
  }
}

const childMarks = (marks: SizeMark[]) => marks.filter((m) => m.stature_mm && m.size_mark >= 1 && m.size_mark <= 6);

/** The size mark the child figure shows: the user's pick, else the design's (when it is a child's), else 3. */
export function childMark(choice: FigureChoice, marks: SizeMark[], designMark: number | null | undefined): SizeMark | undefined {
  const offered = childMarks(marks);
  const want = choice.mark ?? (designMark != null && designMark <= 6 ? designMark : 3);
  return offered.find((m) => m.size_mark === want) ?? offered.find((m) => m.size_mark === 3) ?? offered[0];
}

const stature = (m: SizeMark) => (m.stature_mm ? (m.stature_mm[0] + m.stature_mm[1]) / 2000 : 1.2);
const age = (m: SizeMark) => m.age_indication.replace(/-/g, "–");

export function figureSpecs(choice: FigureChoice, marks: SizeMark[], designMark: number | null | undefined): FigureSpec[] {
  const out: FigureSpec[] = [];
  const m = childMark(choice, marks, designMark);
  if (choice.child && m) {
    const h = stature(m);
    out.push({ kind: "child", height: h, label: `Child, ${age(m)} · ${h.toFixed(2)} m` });
  }
  if (choice.adult) out.push({ kind: "adult", height: ADULT_M, label: `Adult · ${ADULT_M.toFixed(2)} m` });
  if (choice.chair) out.push({ kind: "chair", height: 0.86, label: "Chair · seat 45 cm" });
  if (choice.cat) out.push({ kind: "cat", height: 0.25, label: "Cat" });
  return out;
}

export const anyFigure = (c: FigureChoice) => c.child || c.adult || c.chair || c.cat;

const PersonIcon = () => (
  <svg viewBox="0 0 24 24" width="16" height="16" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    <circle cx="9" cy="5" r="2" />
    <path d="M9 8v6M6 21l3-7 3 7M6 11h6" />
    <circle cx="17.5" cy="11.5" r="1.4" />
    <path d="M17.5 13.5v3.5M15.5 21l2-4 2 4M15.8 15h3.4" />
  </svg>
);

export function FiguresMenu({
  value, onChange, sizeMarks, designMark,
}: {
  value: FigureChoice;
  onChange: (c: FigureChoice) => void;
  sizeMarks: SizeMark[];
  designMark: number | null | undefined;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (box.current && !box.current.contains(e.target as Node)) setOpen(false);
    };
    const esc = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", close);
    document.addEventListener("keydown", esc);
    return () => {
      document.removeEventListener("mousedown", close);
      document.removeEventListener("keydown", esc);
    };
  }, [open]);
  const set = (patch: Partial<FigureChoice>) => {
    const next = { ...value, ...patch };
    storeFigureChoice(next);
    onChange(next);
  };
  const marks = childMarks(sizeMarks);
  const current = childMark(value, sizeMarks, designMark);
  return (
    <div className="fig-wrap" ref={box}>
      <button
        className={"toggle" + (anyFigure(value) ? " on" : "")}
        onClick={() => setOpen(!open)}
        title="Size figures"
        aria-label="Size figures"
        aria-expanded={open}
      >
        <PersonIcon />
      </button>
      {open && (
        <div className="fig-menu" role="group" aria-label="Show for scale">
          <div className="fig-title">Show for scale</div>
          <label className="fig-row">
            <input type="checkbox" checked={value.child} onChange={(e) => set({ child: e.target.checked })} />
            <span>Child</span>
            <select
              value={current?.size_mark ?? ""}
              onChange={(e) => set({ child: true, mark: Number(e.target.value) })}
              aria-label="Child's age"
            >
              {marks.map((m) => (
                <option key={m.size_mark} value={m.size_mark}>
                  {age(m)} · {stature(m).toFixed(2)} m
                </option>
              ))}
            </select>
          </label>
          <label className="fig-row">
            <input type="checkbox" checked={value.adult} onChange={(e) => set({ adult: e.target.checked })} />
            <span>Adult</span>
            <span className="fig-note">{ADULT_M.toFixed(2)} m</span>
          </label>
          <label className="fig-row">
            <input type="checkbox" checked={value.chair} onChange={(e) => set({ chair: e.target.checked })} />
            <span>Chair</span>
            <span className="fig-note">seat 45 cm</span>
          </label>
          <label className="fig-row">
            <input type="checkbox" checked={value.cat} onChange={(e) => set({ cat: e.target.checked })} />
            <span>Cat</span>
            <span className="fig-note">25 cm</span>
          </label>
          {value.mark !== null && designMark != null && (
            <button className="fig-reset" onClick={() => set({ mark: null })}>
              Child to match the design
            </button>
          )}
        </div>
      )}
    </div>
  );
}
