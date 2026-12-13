// Undo and redo for the whole design: every change, whoever made it (the chat, a card, a part, a control),
// is a step that can be taken back.
import { useCallback, useEffect, useRef, useState } from "react";
import type { DesignSpec } from "./types";

const KEY = "fc.history.v1";
const MAX_STEPS = 60;
/** Changes closer together than this are one step: a number typed digit by digit, a value dragged. */
const MERGE_MS = 700;

interface Stacks {
  past: DesignSpec[];
  future: DesignSpec[];
}

const same = (a: DesignSpec, b: DesignSpec) => JSON.stringify(a) === JSON.stringify(b);

/** The steps of this tab, if they belong to the design it opens with (a reload keeps them). */
function load(current: DesignSpec): Stacks {
  try {
    const raw = sessionStorage.getItem(KEY);
    if (raw) {
      const data = JSON.parse(raw) as Stacks & { at: DesignSpec };
      if (Array.isArray(data.past) && Array.isArray(data.future) && same(data.at, current)) {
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
  const stacks = useRef<Stacks | null>(null);
  if (!stacks.current) stacks.current = load(spec);
  const last = useRef(spec);
  const ours = useRef(false); // the next change is an undo or redo
  const stamp = useRef(0);
  const held = useRef(false); // this hold already has its step
  const [, bump] = useState(0);

  useEffect(() => {
    if (!hold) held.current = false;
  }, [hold]);

  useEffect(() => {
    const before = last.current;
    if (spec === before) return;
    last.current = spec;
    const s = stacks.current!;
    if (ours.current) {
      ours.current = false;
    } else if (idle) {
      stamp.current = Date.now();
      if (hold) held.current = true;
    } else if (!same(spec, before)) {
      const now = Date.now();
      const merge = hold ? held.current : now - stamp.current < MERGE_MS;
      if (!merge) {
        s.past.push(before);
        if (s.past.length > MAX_STEPS) s.past.shift();
      }
      if (hold) held.current = true;
      stamp.current = now;
      s.future = [];
    }
    store(spec, s);
    bump((n) => n + 1);
  }, [spec, hold, idle]);

  const step = useCallback(
    (from: "past" | "future") => {
      const s = stacks.current!;
      const next = s[from].pop();
      if (!next) return false;
      s[from === "past" ? "future" : "past"].push(last.current);
      ours.current = true;
      stamp.current = 0;
      setSpec(next);
      return true;
    },
    [setSpec],
  );
  const undo = useCallback(() => step("past"), [step]);
  const redo = useCallback(() => step("future"), [step]);
  /** Another design was opened: its steps start here. */
  const clear = useCallback(() => {
    stacks.current = { past: [], future: [] };
    ours.current = true;
    stamp.current = 0;
    bump((n) => n + 1);
  }, []);

  return {
    undo, redo, clear,
    canUndo: stacks.current.past.length > 0,
    canRedo: stacks.current.future.length > 0,
  };
}
