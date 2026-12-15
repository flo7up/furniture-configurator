import type { SavedChat } from "./assistant";
import type { DesignSpec } from "./types";

/** Designs saved in this browser, plus share links and JSON files that carry a spec. */
export interface SavedDesign {
  id: string;
  name: string;
  spec: DesignSpec;
  savedAt: string;
  thumb?: string;
  total?: number;
  currency?: string;
  summary?: string;
  /** The chat this design was made in, so opening it later picks the conversation up again. */
  chat?: SavedChat;
}

const LIST_KEY = "fc.designs.v1";
const CURRENT_KEY = "fc.current.v1";
export const FILE_FORMAT = "furniture-configurator/design";

function read<T>(key: string, fallback: T): T {
  try {
    const raw = localStorage.getItem(key);
    return raw ? (JSON.parse(raw) as T) : fallback;
  } catch {
    return fallback;
  }
}

export function listDesigns(): SavedDesign[] {
  return read<SavedDesign[]>(LIST_KEY, []).sort((a, b) => b.savedAt.localeCompare(a.savedAt));
}

export function putDesign(d: SavedDesign): SavedDesign[] {
  const list = listDesigns().filter((x) => x.id !== d.id);
  list.unshift(d);
  try {
    localStorage.setItem(LIST_KEY, JSON.stringify(list));
  } catch {
    // Storage full: retry without thumbnails of older designs, then without their chats.
    const slim = list.map((x, i) => (i === 0 ? x : { ...x, thumb: undefined }));
    try {
      localStorage.setItem(LIST_KEY, JSON.stringify(slim));
      return slim;
    } catch {
      const bare = slim.map((x, i) => (i === 0 ? x : { ...x, chat: undefined }));
      localStorage.setItem(LIST_KEY, JSON.stringify(bare));
      return bare;
    }
  }
  return list;
}

export function deleteDesign(id: string): SavedDesign[] {
  const list = listDesigns().filter((x) => x.id !== id);
  localStorage.setItem(LIST_KEY, JSON.stringify(list));
  return list;
}

export interface CurrentDraft {
  spec: DesignSpec;
  name: string;
  savedId: string | null;
}

export function loadDraft(): CurrentDraft | null {
  return read<CurrentDraft | null>(CURRENT_KEY, null);
}

export function storeDraft(d: CurrentDraft) {
  try {
    localStorage.setItem(CURRENT_KEY, JSON.stringify(d));
  } catch {
    /* ignore */
  }
}

export function clearDraft() {
  try {
    localStorage.removeItem(CURRENT_KEY);
  } catch {
    /* ignore */
  }
}

export function newId(): string {
  return Math.random().toString(36).slice(2, 10) + Date.now().toString(36).slice(-4);
}

// ---- share links ------------------------------------------------------------------------------

/** Keep only fields that differ from "not set", so links stay short. */
export function compactSpec(spec: DesignSpec): DesignSpec {
  const out: Record<string, unknown> = {};
  for (const [k, v] of Object.entries(spec)) {
    if (v === null || v === undefined) continue;
    if ((k === "species" || k === "thickness") && Object.keys(v as object).length === 0) continue;
    if (k === "shop" && v === "hornbach-ch") continue;
    out[k] = v;
  }
  return out as unknown as DesignSpec;
}

function b64urlEncode(s: string): string {
  const bytes = new TextEncoder().encode(s);
  let bin = "";
  bytes.forEach((b) => (bin += String.fromCharCode(b)));
  return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
}

function b64urlDecode(s: string): string {
  const bin = atob(s.replace(/-/g, "+").replace(/_/g, "/"));
  return new TextDecoder().decode(Uint8Array.from(bin, (c) => c.charCodeAt(0)));
}

export function encodeHash(spec: DesignSpec, name: string): string {
  const payload = { ...compactSpec(spec), ...(name ? { name } : {}) };
  return "#d=" + b64urlEncode(JSON.stringify(payload));
}

export function decodeHash(hash: string): { spec: DesignSpec; name: string } | null {
  const m = hash.match(/[#&]d=([A-Za-z0-9_-]+)/);
  if (!m) return null;
  try {
    const { name = "", ...spec } = JSON.parse(b64urlDecode(m[1]));
    if (typeof spec.option !== "string") return null;
    return { spec: spec as DesignSpec, name: String(name) };
  } catch {
    return null;
  }
}

export function shareUrl(spec: DesignSpec, name: string): string {
  return location.origin + location.pathname + encodeHash(spec, name);
}

// ---- files ------------------------------------------------------------------------------------

export function download(filename: string, content: string | Blob, type = "application/json") {
  const blob = content instanceof Blob ? content : new Blob([content], { type });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function slug(name: string): string {
  return (name || "design").toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || "design";
}

export function designFile(name: string, spec: DesignSpec): string {
  return JSON.stringify(
    { format: FILE_FORMAT, version: 1, name, spec: compactSpec(spec), savedAt: new Date().toISOString() },
    null,
    2,
  );
}

export async function readDesignFile(file: File): Promise<{ name: string; spec: DesignSpec }> {
  const data = JSON.parse(await file.text());
  if (data?.format !== FILE_FORMAT || typeof data?.spec?.option !== "string") {
    throw new Error("This file is not a saved design from this designer.");
  }
  return { name: String(data.name ?? ""), spec: data.spec as DesignSpec };
}
