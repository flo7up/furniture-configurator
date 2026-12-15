// The guided path: the steps a person is led through (catalog/steps.yaml), each a few questions answered by
// tapping a card. The cards come from the catalog and are built by the server for the design as it stands, so
// no chat turn is needed; the chat stays one line below for everything a card does not offer.
import { HttpError } from "./api";
import type { ChoiceSet } from "./choices";
import type { DesignSpec, OptionInfo } from "./types";

export interface StepData {
  steps: { id: string; title: string; open: boolean }[];
  step: string;
  title: string;
  intro: string;
  hint: string;
  sets: (Omit<ChoiceSet, "at"> & { key: string })[];
  piece: { product: string; style: string; ok: boolean };
}

export async function fetchStep(spec: DesignSpec, step: string, signal?: AbortSignal): Promise<StepData> {
  const r = await fetch(`/api/design/steps?step=${encodeURIComponent(step)}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(spec),
    signal,
  });
  if (!r.ok) throw new HttpError(`Steps request failed (${r.status})`, r.status);
  return r.json();
}

/** Where the person is on the path. `on` is theirs to switch off; the chat alone is the other way to work. */
export interface Guide {
  on: boolean;
  step: string;
  /** What the left column shows: the step's cards, or the chat. */
  view: "steps" | "chat";
}

const KEY = "fc.steps.v1";

export function loadGuide(): Guide {
  try {
    const g = JSON.parse(localStorage.getItem(KEY) ?? "null");
    if (g && typeof g.on === "boolean" && typeof g.step === "string") {
      return { on: g.on, step: g.step, view: g.view === "chat" ? "chat" : "steps" };
    }
  } catch {
    /* not stored, or storage is off */
  }
  return { on: true, step: "piece", view: "steps" };
}

export function saveGuide(g: Guide) {
  try {
    localStorage.setItem(KEY, JSON.stringify(g));
  } catch {
    /* storage is off */
  }
}

/** The step to show for a style: the one asked for, or the nearest one before it that the style has. */
export function stepFor(option: OptionInfo | undefined, order: string[], wanted: string): string {
  const has = option?.steps ?? order;
  if (has.includes(wanted)) return wanted;
  const at = order.indexOf(wanted);
  for (let i = at - 1; i >= 0; i--) if (has.includes(order[i])) return order[i];
  return has[0] ?? wanted;
}
