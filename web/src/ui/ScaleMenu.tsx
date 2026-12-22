import { useEffect, useRef, useState, type ReactNode } from "react";
import { ageOf, childMark, childMarks, NOBODY, PEOPLE, statureOf, THINGS, type Scene, type ScaleChoice } from "../scale";
import type { PersonKind, ScalePlan, ThingKind } from "../three/people/scale";
import type { SizeMark } from "../types";

const svg = (children: ReactNode, size = 18) => (
  <svg viewBox="0 0 24 24" width={size} height={size} fill="none" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" aria-hidden>
    {children}
  </svg>
);
const PersonIcon = () => svg(
  <>
    <circle cx="9" cy="5" r="2" />
    <path d="M9 8v6M6 21l3-7 3 7M6 11h6" />
    <circle cx="17.5" cy="11.5" r="1.4" />
    <path d="M17.5 13.5v3.5M15.5 21l2-4 2 4M15.8 15h3.4" />
  </>, 16);

const PERSON_ICON: Record<PersonKind, ReactNode> = {
  woman: svg(<><circle cx="12" cy="5" r="2.3" /><path d="M12 8.5c-1.8 0-2.6 1-3 2.6L7.6 16h8.8L15 11.1c-.4-1.6-1.2-2.6-3-2.6zM10.3 16v5M13.7 16v5" /></>),
  man: svg(<><circle cx="12" cy="4.7" r="2.3" /><path d="M8.5 14v-3.5a2 2 0 0 1 2-2h3a2 2 0 0 1 2 2V14M10 11v10M14 11v10M12 15v6" /></>),
  child: svg(<><circle cx="12" cy="9" r="2.3" /><path d="M9 16v-1.8a2 2 0 0 1 2-2h2a2 2 0 0 1 2 2V16M10.5 14.5V21M13.5 14.5V21" /></>),
};
const THING_ICON: Record<ThingKind, ReactNode> = {
  shoes: svg(<path d="M3 17.5h18v-1.7c0-1.6-1.2-2.3-2.8-2.7-2.6-.6-4-1.8-5.2-4.6L6.5 9.5 6 8H3.5zM3 14.8h9M11.5 12l1.8-.9M12.8 13.8l1.7-1" />),
  plates: svg(<><circle cx="12.5" cy="12" r="5.8" /><circle cx="12.5" cy="12" r="3.2" /><path d="M3 5v4.2c0 1 .6 1.5 1.2 1.5s1.2-.5 1.2-1.5V5M4.2 10.7V19M21 19V5c-1.3.9-1.8 3-1.8 5.5V13H21" /></>),
  books: svg(<path d="M4.5 4.5h4v15h-4zM8.5 7h3.5v12.5H8.5zM13.2 6.2l3.5-1 3.9 13.6-3.5 1zM3.5 19.5h9" />),
  laptop: svg(<path d="M5.5 6h13v9h-13zM3 18.5h18l-1.5-3.5h-15z" />),
  mug: svg(<path d="M5 6.5h10.5v10a2.5 2.5 0 0 1-2.5 2.5H7.5A2.5 2.5 0 0 1 5 16.5zM15.5 9h1.7a2.6 2.6 0 0 1 0 5.2h-1.7" />),
  plant: svg(<path d="M8 15.5h8l-1 5H9zM12 15.5V9M12 11c-4 0-5.5-2.2-5.5-5C10 6 12 7.5 12 11zM12 9c0-3.5 1.8-5.5 5.2-5.8C17.5 6.5 15.7 9 12 9z" />),
  toys: svg(<path d="M4 13h7v7H4zM13 13h7v7h-7zM8.5 12.5v-7h7v7" />),
  cat: svg(<path d="M6 20c-.3-4 .4-6.5 2-8.5V5.5l2.2 1.7h2.6L15 5.5v4.7c0 1.6-.8 2.5-1.5 3 1.5 1.7 2.2 4 2 6.8zM15.5 20c2.5 0 4-1.2 4-3s-1.3-2.3-1.3-3.7" />),
  chair: svg(<path d="M7 3.5v17M7 12.5h9.5v8M7 5h1.5v7.5" />),
};

export function ScaleMenu({
  value, onChange, sizeMarks, designMark, plan, scene, pair,
}: {
  value: ScaleChoice;
  onChange: (c: ScaleChoice) => void;
  sizeMarks: SizeMark[];
  designMark: number | null | undefined;
  /** Where everyone and everything ended up, and what could not be placed. */
  plan: ScalePlan | null;
  /** A scene that suits this piece. */
  scene: Scene;
  /** The see-through seat or table that goes with the piece (drawn with the sizes in Plan). */
  pair?: { on: boolean; label: string; set: (on: boolean) => void };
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
  const flip = <T,>(list: T[], k: T) => (list.includes(k) ? list.filter((x) => x !== k) : [...list, k]);
  const any = value.people.length + value.things.length > 0;
  const marks = childMarks(sizeMarks);
  const mark = childMark(value.mark, sizeMarks, designMark);
  const seated = plan?.people.filter((p) => p.seat) ?? [];
  const allUp = seated.length > 0 && seated.every((p) => !p.sit);
  return (
    <div className="fig-wrap" ref={box}>
      <button
        className={"toggle" + (any ? " on" : "")}
        onClick={() => setOpen(!open)}
        title="People and things for scale"
        aria-label="People and things for scale"
        aria-expanded={open}
      >
        <PersonIcon />
      </button>
      {open && (
        <div className="fig-menu scale-menu" role="group" aria-label="People and things for scale">
          <div className="scale-head">
            <b>How big is it?</b>
            {any && (
              <button className="link" onClick={() => onChange({ ...NOBODY, mark: value.mark })}>
                Clear all
              </button>
            )}
          </div>
          {!any && (
            <button className="scale-scene" onClick={() => onChange({ ...value, people: scene.people, things: scene.things, standing: [] })}>
              <b>Set the scene</b>
              <small>{scene.text}</small>
            </button>
          )}
          <div className="scale-people">
            {PEOPLE.map((p) => (
              <button
                key={p.kind}
                className={"scale-chip" + (value.people.includes(p.kind) ? " active" : "")}
                aria-pressed={value.people.includes(p.kind)}
                onClick={() => onChange({ ...value, people: flip(value.people, p.kind) })}
              >
                {PERSON_ICON[p.kind]}
                <span>{p.name}</span>
                <small>{(p.kind === "child" && mark ? statureOf(mark) : p.stature).toFixed(2)} m</small>
              </button>
            ))}
          </div>
          {value.people.includes("child") && mark && (
            <label className="fig-row">
              <span>Child's age</span>
              <select value={mark.size_mark} onChange={(e) => onChange({ ...value, mark: Number(e.target.value) })} aria-label="Child's age">
                {marks.map((m) => (
                  <option key={m.size_mark} value={m.size_mark}>
                    {ageOf(m)} · {statureOf(m).toFixed(2)} m
                  </option>
                ))}
              </select>
            </label>
          )}
          {seated.length > 0 && (
            <div className="scale-sit">
              <div className="seg small" role="radiogroup" aria-label="Sit or stand">
                <button role="radio" aria-checked={!allUp} className={allUp ? "" : "active"} onClick={() => onChange({ ...value, standing: [] })}>
                  Sit
                </button>
                <button role="radio" aria-checked={allUp} className={allUp ? "active" : ""} onClick={() => onChange({ ...value, standing: PEOPLE.map((p) => p.kind) })}>
                  Stand
                </button>
              </div>
              <small>Or tap a person</small>
            </div>
          )}
          {plan?.notes.people && value.people.length > 0 && <p className="scale-note">{plan.notes.people}</p>}
          <div className="scale-things">
            {THINGS.map((t) => {
              const on = value.things.includes(t.kind);
              const no = on ? plan?.notes[t.kind] : undefined;
              return (
                <button
                  key={t.kind}
                  className={"scale-chip" + (on ? " active" : "") + (no ? " none" : "")}
                  aria-pressed={on}
                  title={no ? `${t.name}: ${no}` : undefined}
                  onClick={() => onChange({ ...value, things: flip(value.things, t.kind) })}
                >
                  {THING_ICON[t.kind]}
                  <span>{t.name}</span>
                  <small>{no ?? t.size}</small>
                </button>
              );
            })}
          </div>
          {pair && (
            <label className="fig-row">
              <input type="checkbox" checked={pair.on} onChange={(e) => pair.set(e.target.checked)} />
              <span>{pair.label}</span>
            </label>
          )}
        </div>
      )}
    </div>
  );
}
