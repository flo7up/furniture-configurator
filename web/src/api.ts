import type { CatalogInfo, DesignResult, DesignSpec, PartInfo, PartPreview, RoomFit, RoomSettings } from "./types";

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
    throw new Error(detail || `${what} request failed (${r.status})`);
  }
  return r.json();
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

export async function fetchDesign(spec: DesignSpec, signal?: AbortSignal): Promise<DesignResult> {
  return scrub(await post<DesignResult>("/api/design", spec, "Design", signal));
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
