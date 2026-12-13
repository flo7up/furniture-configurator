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

export function fetchDesign(spec: DesignSpec, signal?: AbortSignal): Promise<DesignResult> {
  return post("/api/design", spec, "Design", signal);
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
  change: { edit?: string; value?: string | number | null; patch?: Partial<DesignSpec> },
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
