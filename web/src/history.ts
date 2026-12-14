// Undo and redo for the whole design: every change, whoever made it (the chat, a card, a part, a control),
// is a step that can be taken back.
import { useCallback, useEffect, useRef, useState } from "react";
import type { DesignSpec } from "./types";

const KEY = "fc.history.v1";
const MAX_STEPS = 60;
/** Changes closer together than this are one step: a number typed digit by digit, a value dragged. */
export const MERGE_MS = 700;

interface Stacks {
  past: DesignSpec[];
  future: DesignSpec[];
}

/** JSON with sorted keys and without empty values: one design written two ways (the browser's short form, the
 * server's long one) is the same design. */
function canonical(v: unknown): string {
  if (Array.isArray(v)) return `[${v.map(canonical).join(",")}]`;
  if (v && typeof v === "object") {
    const o = v as Record<string, unknown>;
    const keys = Object.keys(o)
      .filter((k) => o[k] !== null && o[k] !== undefined)
      .filter((k) => !(k === "species" && typeof o[k] === "object" && Object.keys(o[k] as object).length === 0))
      .filter((k) => !(k === "shop" && o[k] === "hornbach-ch"))
      .sort();
    return `{${keys.map((k) => `${JSON.stringify(k)}:${canonical(o[k])}`).join(",")}}`;
  }
  return JSON.stringify(v ?? null);
}

export const sameDesign = (a: DesignSpec, b: DesignSpec) => a === b || canonical(a) === canonical(b);

/**
 * The steps that led to the design, without React: what the hook below keeps, and what the tests drive.
 * `seen` is told every change of the design; `undo` and `redo` give the design to go to, and the change that
 * puts it in place is then not a step of its own.
 */
export class Trail {
  past: DesignSpec[];
  future: DesignSpec[];
  private stamp = 0;
  /** This hold (a reply of the design team) already has its step. */
  private held = false;
  /** The design an undo, a redo or an opened design is about to put in place: that change is no step. */
  private expect: DesignSpec | null = null;
  /** The next change is a step of its own, however soon it comes (a tap, not a drag). */
  private cut = false;

  constructor(stacks?: Stacks) {
    this.past = stacks?.past ?? [];
    this.future = stacks?.future ?? [];
  }

  /** A change of the design from `before` to `spec`. `hold`: the design team is at work, its whole reply is one
   * step. `idle`: nothing is designed yet, so the change that starts a design is no step. */
  seen(before: DesignSpec, spec: DesignSpec, hold: boolean, idle: boolean, now = Date.now()): void {
    if (this.expect !== null) {
      const landed = this.expect === spec;
      this.expect = null;
      if (landed) return;
    }
    if (idle) {
      this.stamp = now;
      if (hold) this.held = true;
      return;
    }
    if (sameDesign(spec, before)) return;
    const merge = hold ? this.held : !this.cut && now - this.stamp < MERGE_MS;
    if (!merge) {
      this.past.push(before);
      if (this.past.length > MAX_STEPS) this.past.shift();
    }
    if (hold) this.held = true;
    this.cut = false;
    this.stamp = now;
    this.future = [];
  }

  /** The hold is over: the team's next reply is a step of its own. */
  release(): void {
    this.held = false;
  }

  /** The next change is a step of its own, even right after another one. */
  boundary(): void {
    this.cut = true;
  }

  private move(from: Stacks["past"], to: Stacks["past"], current: DesignSpec): DesignSpec | null {
    // a step that looks like the design as it is would take nothing back: go on to the one before it
    let next = from.pop();
    while (next && sameDesign(next, current)) next = from.pop();
    if (!next) return null;
    to.push(current);
    this.expect = next;
    this.stamp = 0;
    // a change of the team after this (it is still at work) is a step again, so this one can be taken back
    this.held = false;
    return next;
  }

  undo(current: DesignSpec): DesignSpec | null {
    return this.move(this.past, this.future, current);
  }

  redo(current: DesignSpec): DesignSpec | null {
    return this.move(this.future, this.past, current);
  }

  /** Another design was opened: its steps start here. `next` is the design about to be put in place. */
  clear(next: DesignSpec | null = null): void {
    this.past = [];
    this.future = [];
    this.expect = next;
    this.stamp = 0;
    this.cut = false;
  }
}

/** The steps of this tab, if they belong to the design it opens with (a reload keeps them). */
function load(current: DesignSpec): Stacks {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (raw) {
      const data = JSON.parse(raw) as Stacks & { at: DesignSpec };
      if (Array.isArray(data.past) && Array.isArray(data.future) && sameDesign(data.at, current)) {
        return { past: data.past, future: data.future };
      }
    }
  } catch {
    /* a broken entry starts without steps */
  }
  return { past: [], future: [] };
}

function store(at: DesignSpec, s: Stacks) {
  try {
    sessionStorage.setItem(KEY, JSON.stringify({ at, past: s.past, future: s.future }));
  } catch {
    /* storage full: the steps still work until the tab reloads */
  }
}

/**
 * Watches the design and keeps the steps that led to it. While `hold` is true (the design team is working)
 * every change belongs to one step, so one undo takes back a whole reply. While `idle` is true there is no
 * design yet, so the change that starts one is not a step: there is nothing to go back to.
 */
export function useSpecHistory(spec: DesignSpec, setSpec: (s: DesignSpec) => void, hold: boolean, idle = false) {
  const trail = useRef<Trail | null>(null);
  if (!trail.current) trail.current = new Trail(load(spec));
  const last = useRef(spec);
  const [, bump] = useState(0);

  useEffect(() => {
    if (!hold) trail.current!.release();
  }, [hold]);

  useEffect(() => {
    const before = last.current;
    if (spec === before) return;
    last.current = spec;
    const t = trail.current!;
    t.seen(before, spec, hold, idle);
    store(spec, t);
    bump((n) => n + 1);
  }, [spec, hold, idle]);

  const step = useCallback(
    (back: boolean) => {
      const t = trail.current!;
      const next = back ? t.undo(last.current) : t.redo(last.current);
      if (!next) {
        bump((n) => n + 1); // steps that looked like the design were dropped: the buttons follow
        return false;
      }
      setSpec(next);
      return true;
    },
    [setSpec],
  );
  const undo = useCallback(() => step(true), [step]);
  const redo = useCallback(() => step(false), [step]);
  /** Another design was opened: its steps start here (pass the design about to be opened). */
  const clear = useCallback((next: DesignSpec | null = null) => {
    trail.current!.clear(next);
    bump((n) => n + 1);
  }, []);
  /** The next change is a step of its own: a tap on a card or a button, however soon after the last one. */
  const boundary = useCallback(() => trail.current!.boundary(), []);

  return {
    undo, redo, clear, boundary,
    canUndo: trail.current.past.length > 0,
    canRedo: trail.current.future.length > 0,
  };
}
