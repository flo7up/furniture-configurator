// A handle being pulled in the 3D view: the piece is built again and again along the way, so what is under the
// hand is always a real design with its price and its checks. Only letting go changes the design (one step to undo).
import { useCallback, useEffect, useRef, useState } from "react";
import { fetchDesign, fetchProbes } from "./api";
import {
  goodSpans, nearestBuilt, refineValues, sampleValues, settle, verdictOf, type Grip, type Probe,
} from "./grips";
import { hasModel, isGood, type DesignResult, type DesignSpec, type ModelResult, type Verdict } from "./types";

/**
 * One request under way at a time; of those asked for meanwhile only the newest is sent, once it is back. So a slow
 * connection shows fewer steps along the way, never old ones, and the server is never asked for a queue of designs
 * nobody will see.
 */
export class Newest<T> {
  private busy = false;
  private next: { job: T } | null = null;
  private closed = false;
  constructor(private readonly run: (job: T) => Promise<void>) {}

  ask(job: T): void {
    if (this.closed) return;
    if (this.busy) this.next = { job };
    else void this.go(job);
  }

  close(): void {
    this.closed = true;
    this.next = null;
  }

  private async go(job: T): Promise<void> {
    this.busy = true;
    try {
      await this.run(job);
    } catch {
      // a step along the way that got no answer: the next one, or letting go, asks again
    }
    this.busy = false;
    const next = this.next;
    this.next = null;
    if (next && !this.closed) void this.go(next.job);
  }
}

/** What the 3D view and the label beside the handle show while it is pulled. */
export interface Pull {
  grip: Grip;
  value: number;
  /** The value of the piece on screen: the last one along the way that could be built. */
  shown: number;
  /** How the piece came out at `value`; null while that is being worked out. */
  verdict: Verdict | null;
  /** The checks it fails, or why it cannot be built. */
  why: string[];
  /** The price at `value`, and against the design before the pull. */
  total: number | null;
  delta: number | null;
  currency: string;
  /** Where along the way the piece passes every check; null until known. */
  spans: [number, number][] | null;
}

interface Session {
  grip: Grip;
  spec: DesignSpec;
  value: number;
  shown: number;
  before: { result: DesignResult | null; model: ModelResult | null };
  seen: Map<number, DesignResult>;
  probes: Map<number, Probe>;
  probed: boolean;
  queue: Newest<number>;
  ctrl: AbortController;
}

const totalOf = (r: DesignResult | null) => (isGood(r) ? r.purchase.totals.total : null);

export function usePull(o: {
  spec: DesignSpec;
  result: DesignResult | null;
  model: ModelResult | null;
  /** Show a design built along the way (or the one from before, when the pull is called off). */
  show: (result: DesignResult | null, model: ModelResult | null) => void;
  /** The handle was let go: put this change into the design. */
  onDone: (patch: Partial<DesignSpec>) => void;
  /** It was let go where the piece cannot be built, and went back to the nearest value where it can. */
  onSprung: (grip: Grip, value: number) => void;
}) {
  const [pull, setPull] = useState<Pull | null>(null);
  const live = useRef<Session | null>(null);
  const now = useRef(o);
  now.current = o;

  const tell = useCallback((s: Session) => {
    const r = s.seen.get(s.value);
    const total = r ? totalOf(r) : (s.probes.get(s.value)?.total ?? null);
    const was = totalOf(s.before.result);
    const failing = r?.checks?.filter((c) => c.status === "fail").map((c) => c.title) ?? [];
    const good = isGood(r ?? null) ? r : isGood(s.before.result) ? s.before.result : null;
    setPull({
      grip: s.grip, value: s.value, shown: s.shown, verdict: r ? verdictOf(r) : (s.probes.get(s.value)?.verdict ?? null),
      why: failing.length ? failing : (r?.errors ?? []),
      total, delta: total !== null && was !== null ? total - was : null,
      currency: good?.purchase?.currency ?? "CHF",
      spans: s.probed ? goodSpans([...s.probes.values()]) : null,
    });
  }, []);

  const start = useCallback(
    (grip: Grip) => {
      const { spec, result, model } = now.current;
      const ctrl = new AbortController();
      const at = (v: number): DesignSpec => ({ ...spec, ...grip.patch(v) });
      const s: Session = {
        grip, spec, value: grip.value, shown: grip.value, before: { result, model }, seen: new Map(), probes: new Map(), probed: false, ctrl,
        queue: new Newest<number>(async (v) => {
          const r = s.seen.get(v) ?? (await fetchDesign(at(v), ctrl.signal, false));
          s.seen.set(v, r);
          s.probes.set(v, { value: v, verdict: verdictOf(r) });
          if (live.current !== s) return;
          if (hasModel(r)) {
            s.shown = v;
            now.current.show(r, r);
          }
          tell(s);
        }),
      };
      if (result) s.seen.set(grip.value, result);
      live.current = s;
      tell(s);
      // Where along its way the piece can be built: tried at a few values first, then closer where it changes.
      const probe = async (values: number[]): Promise<void> => {
        const ask = values.filter((v) => !s.probes.has(v));
        if (!ask.length || ctrl.signal.aborted) return;
        const { probes } = await fetchProbes(spec, ask.map((v) => grip.patch(v)), ctrl.signal);
        probes.forEach((p, i) => s.probes.set(ask[i], { value: ask[i], ...p }));
        s.probed = true;
        if (live.current === s) tell(s);
        return probe(refineValues(grip, [...s.probes.values()]));
      };
      probe(sampleValues(grip)).catch(() => undefined); // a help along the way, not a must
    },
    [tell],
  );

  /** The handle is under a finger that stands for `raw`; it stops on a snap within `magnet`. */
  const move = useCallback(
    (raw: number, magnet: number) => {
      const s = live.current;
      if (!s) return;
      const v = settle(s.grip, raw, magnet);
      if (v === s.value) return;
      s.value = v;
      tell(s);
      s.queue.ask(v);
    },
    [tell],
  );

  const end = useCallback((keep: boolean) => {
    const s = live.current;
    if (!s) return;
    live.current = null;
    s.ctrl.abort();
    s.queue.close();
    setPull(null);
    const { show, onDone, onSprung } = now.current;
    let v = keep ? s.value : s.grip.value;
    if (v !== s.grip.value && s.probes.get(v)?.verdict === "error") {
      v = nearestBuilt(v, [...s.probes.values()]) ?? s.grip.value;
      onSprung(s.grip, v);
    }
    if (v === s.grip.value) {
      show(s.before.result, s.before.model);
      return;
    }
    // what was built for this value is what the design request will bring: no step back to the old piece meanwhile
    const r = s.seen.get(v);
    if (r && hasModel(r)) show(r, r);
    onDone(s.grip.patch(v));
  }, []);

  const pulling = pull !== null;
  useEffect(() => {
    if (!pulling) return;
    const esc = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      end(false);
    };
    window.addEventListener("keydown", esc, true);
    return () => window.removeEventListener("keydown", esc, true);
  }, [pulling, end]);
  useEffect(() => () => {
    live.current?.ctrl.abort();
    live.current = null;
  }, []);

  return { pull, start, move, end };
}
