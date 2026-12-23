import type { CatalogInfo, DesignResult, DesignSpec, PartInfo, PartPreview, RoomFit, RoomSettings, Verdict } from "./types";

export async function fetchCatalog(): Promise<CatalogInfo> {
  const r = await fetch("/api/catalog");
  if (!r.ok) throw new Error(`Catalog request failed (${r.status})`);
  return r.json();
}

async function post<T>(url: string, body: unknown, what: string, signal?: AbortSignal): Promise<T> {
  const r = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok) {
    let detail = "";
    try {
      const j = await r.json();
      detail = typeof j.detail === "string" ? j.detail : "";
    } catch {
      /* no JSON body */
    }
    throw new HttpError(detail || `${what} request failed (${r.status})`, r.status);
  }
  return r.json();
}

/** A request the server answered with an error: `status` tells a wrong request (4xx) from a server that had
 * trouble (5xx), which may answer the same request a moment later. */
export class HttpError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

const abortError = () => new DOMException("The request was cancelled", "AbortError");

/**
 * A request sent again when it fails or gets no answer: a server waking up (the demo sleeps when nobody uses
 * it) or being replaced by a new version answers a moment later. A wrong request (4xx) is not sent again.
 * `onRetry` hears of each new try, so the page can say it is still working; the caller's `signal` ends it all.
 */
export async function retrying<T>(
  run: (signal: AbortSignal) => Promise<T>,
  signal: AbortSignal,
  { tries = 4, timeoutMs = 15000, pauseMs = 1000, onRetry }: {
    tries?: number;
    timeoutMs?: number;
    pauseMs?: number;
    onRetry?: (attempt: number, error: unknown) => void;
  } = {},
): Promise<T> {
  for (let attempt = 1; ; attempt++) {
    if (signal.aborted) throw abortError();
    const ctrl = new AbortController();
    const stop = () => ctrl.abort();
    signal.addEventListener("abort", stop);
    let timedOut = false;
    const timer = setTimeout(() => {
      timedOut = true;
      ctrl.abort();
    }, timeoutMs);
    try {
      return await run(ctrl.signal);
    } catch (e) {
      if (signal.aborted) throw abortError();
      const wrong = e instanceof HttpError && e.status >= 400 && e.status < 500 && e.status !== 408 && e.status !== 429;
      if (wrong || attempt >= tries) throw timedOut ? new Error("The server did not answer in time") : e;
      onRetry?.(attempt, e);
    } finally {
      clearTimeout(timer);
      signal.removeEventListener("abort", stop);
    }
    // wait a little longer each time: 1 s, 2 s, 4 s
    await new Promise<void>((resolve, reject) => {
      const t = setTimeout(() => {
        signal.removeEventListener("abort", cancel);
        resolve();
      }, pauseMs * 2 ** (attempt - 1));
      const cancel = () => {
        clearTimeout(t);
        reject(abortError());
      };
      signal.addEventListener("abort", cancel, { once: true });
    });
  }
}

/**
 * Text without the project's rule numbers. The build guide and the checks cite the rule behind a sentence
 * ("... with a sanding block (SF-04)."); a home builder has no use for the number, and each check and step
 * names its rule in words where it matters.
 */
export const plain = (s: string) => s.replace(/\s*\((?:SF|FR)-\d+\)/g, "").replace(/\b(?:SF|FR)-\d+:\s*/g, "");

function scrub<T>(v: T): T {
  if (typeof v === "string") return plain(v) as T;
  if (Array.isArray(v)) return v.map(scrub) as T;
  if (v && typeof v === "object") {
    const out: Record<string, unknown> = {};
    for (const [k, x] of Object.entries(v)) out[k] = scrub(x);
    return out as T;
  }
  return v;
}

/** The design as built. Without its cost levels (`tiers`) it comes back faster, for a handle that is being pulled. */
export async function fetchDesign(spec: DesignSpec, signal?: AbortSignal, tiers = true): Promise<DesignResult> {
  return scrub(await post<DesignResult>(`/api/design${tiers ? "" : "?tiers=false"}`, spec, "Design", signal));
}

/** One change that makes a failing design pass every check, with what the piece then costs. */
export interface Fix {
  label: string;
  patch: Partial<DesignSpec>;
  total: number | null;
  currency: string;
}

/** Single changes that fix a design that fails a check or cannot be built. */
export function fetchFixes(spec: DesignSpec, signal?: AbortSignal): Promise<{ fixes: Fix[] }> {
  return post("/api/design/fixes", spec, "Fixes", signal);
}

/** How the design comes out with each of a few changes: for the handles in the 3D view, which show how far they go. */
export function fetchProbes(
  spec: DesignSpec, patches: Partial<DesignSpec>[], signal?: AbortSignal,
): Promise<{ probes: { verdict: Verdict; total: number | null }[] }> {
  return post("/api/design/probe", { spec, patches }, "Probe", signal);
}

/** Only what the 3D view draws: for the pictures on the chat's choice cards. */
export function fetchModel(spec: DesignSpec, signal?: AbortSignal): Promise<DesignResult> {
  return post("/api/design/model", spec, "Model", signal);
}

/** A clicked part: what can change, and suggestions. */
export function fetchPart(spec: DesignSpec, part: string, signal?: AbortSignal): Promise<PartInfo> {
  return post("/api/part", { spec, part }, "Part", signal);
}

/** What one change to a part does, with every way to apply it. */
export function fetchPartPreview(
  spec: DesignSpec,
  part: string,
  change: { edit?: string; value?: string | number | null; patch?: Partial<DesignSpec>; free?: boolean },
  signal?: AbortSignal,
): Promise<PartPreview> {
  return post("/api/part/preview", { spec, part, ...change }, "Preview", signal);
}

/** Whether a piece of this plan size and top suits the room. */
export function fetchRoomFit(
  room: RoomSettings,
  piece: { family: string; product: string; length_mm: number; width_mm: number; top_mm: number },
  signal?: AbortSignal,
): Promise<{ room: RoomSettings; fit: RoomFit }> {
  return post("/api/room/fit", { room, ...piece }, "Room", signal);
}
