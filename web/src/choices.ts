// Choice cards: a few ways to go, offered by the design team in the chat (the offer_choices tool). Each card
// carries the change it makes and a picture of the person's own piece with that change, drawn by the 3D view.
import type { DesignSpec } from "./types";

/** A drawn stand-in for the picture, where the browser cannot draw 3D. */
export type ChoiceGlyph =
  | { kind: "handle"; shape: string; finish: string }
  | { kind: "colour"; colour: string }
  | { kind: "wood"; species: string };

export interface Choice {
  id: string;
  label: string;
  why: string;
  /** A second line under the name on a step's card: a size, the wood, the height. */
  detail?: string;
  /** The fields this choice changes; fittings and species key by key (null removes a key). */
  patch: Record<string, unknown>;
  /** The values those fields had when the choice was offered: a second tap takes the change back. */
  revert: Record<string, unknown>;
  /** The whole design with the choice, for its picture. */
  spec: DesignSpec;
  /** The design already is this choice. */
  current: boolean;
  ok: boolean;
  failed: string[];
  delta: number | null;
  currency: string;
  /** Parts the picture is framed on (none: the whole piece), the camera, and fronts shown open. */
  focus: string[];
  view: "persp" | "front" | "high";
  opened: boolean;
  glyph: ChoiceGlyph | null;
}

export interface ChoiceSet {
  id: string;
  question: string;
  choices: Choice[];
  /** Where the cards stand in the reply: the length of its text when they arrived. */
  at: number;
}

const DICT_FIELDS = new Set(["hardware", "species", "thickness"]);

/** The spec with a card's change (or its revert) applied; fittings, species and thicknesses are merged key by key. */
export function applyPatch(spec: DesignSpec, patch: Record<string, unknown>): DesignSpec {
  const out: Record<string, unknown> = { ...spec };
  for (const [k, v] of Object.entries(patch)) {
    if (DICT_FIELDS.has(k) && v && typeof v === "object" && !Array.isArray(v)) {
      const merged: Record<string, unknown> = { ...((out[k] as Record<string, unknown>) ?? {}) };
      for (const [sub, value] of Object.entries(v as Record<string, unknown>)) {
        if (value === null || value === undefined) delete merged[sub];
        else merged[sub] = value;
      }
      out[k] = merged;
    } else {
      out[k] = v;
    }
  }
  return out as unknown as DesignSpec;
}

/** "+ CHF 12", "– CHF 4", "Same price"; null when the price is not known (a check fails). */
export function priceLabel(c: Choice): string | null {
  if (c.delta === null) return null;
  const v = Math.round(c.delta);
  if (Math.abs(c.delta) < 0.5) return "Same price";
  return `${v > 0 ? "+" : "−"} ${c.currency} ${Math.abs(v)}`;
}

/** JSON with sorted keys, to compare values that went through storage. */
function stable(v: unknown): string {
  if (v && typeof v === "object" && !Array.isArray(v)) {
    const o = v as Record<string, unknown>;
    return `{${Object.keys(o).sort().map((k) => `${JSON.stringify(k)}:${stable(o[k])}`).join(",")}}`;
  }
  return Array.isArray(v) ? `[${v.map(stable).join(",")}]` : JSON.stringify(v ?? null);
}

/** Whether the design has this card's change in it now (a card that changes nothing never counts). */
export function patchIsIn(spec: DesignSpec, patch: Record<string, unknown>): boolean {
  const keys = Object.keys(patch);
  if (!keys.length) return false;
  const cur = spec as unknown as Record<string, unknown>;
  return keys.every((k) => {
    const v = patch[k];
    if (DICT_FIELDS.has(k) && v && typeof v === "object" && !Array.isArray(v)) {
      const have = (cur[k] ?? {}) as Record<string, unknown>;
      return Object.entries(v as Record<string, unknown>).every(([sub, val]) => (have[sub] ?? null) === (val ?? null));
    }
    return stable(cur[k]) === stable(v);
  });
}
