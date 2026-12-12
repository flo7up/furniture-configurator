import type { CatalogInfo, DesignResult, DesignSpec } from "./types";

export async function fetchCatalog(): Promise<CatalogInfo> {
  const r = await fetch("/api/catalog");
  if (!r.ok) throw new Error(`Catalog request failed (${r.status})`);
  return r.json();
}

export async function fetchDesign(spec: DesignSpec, signal?: AbortSignal): Promise<DesignResult> {
  const r = await fetch("/api/design", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(spec),
    signal,
  });
  if (!r.ok) throw new Error(`Design request failed (${r.status})`);
  return r.json();
}
