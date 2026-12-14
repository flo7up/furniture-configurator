// The browser's back and forward buttons on the guided path: each step, the chat and the gallery of pieces is an
// entry in the tab's history, so "back" goes to the step before instead of leaving the designer. The design
// itself is not in it: undo takes changes back, and the address always holds the design as it is now.

/** Where the person is: the step in view (or the chat) and whether the gallery of pieces is open. */
export interface Nav {
  step: string;
  view: "steps" | "chat";
  gallery: boolean;
}

/** The part of the browser's history this needs (window.history; a stand-in in the tests). */
export interface HistoryLike {
  readonly state: unknown;
  pushState(data: unknown, unused: string, url?: string | null): void;
  replaceState(data: unknown, unused: string, url?: string | null): void;
}

export function navOf(state: unknown): Nav | null {
  const fc = (state as { fc?: unknown } | null)?.fc as Partial<Nav> | undefined;
  if (!fc || typeof fc.step !== "string" || (fc.view !== "steps" && fc.view !== "chat")) return null;
  return { step: fc.step, view: fc.view, gallery: !!fc.gallery };
}

export const sameNav = (a: Nav | null, b: Nav | null) =>
  !!a && !!b && a.step === b.step && a.view === b.view && a.gallery === b.gallery;

/**
 * Put where the person is now into the history: a new entry when they moved (so back returns here), the same
 * entry where nothing changed or on the first call of a page (a reload is not a move).
 */
export function record(h: HistoryLike, nav: Nav, first: boolean, url: string): "push" | "replace" | null {
  const at = navOf(h.state);
  if (sameNav(at, nav)) return null;
  if (first || !at) {
    h.replaceState({ ...((h.state as object | null) ?? {}), fc: nav }, "", url);
    return "replace";
  }
  // `back`: the entry before this one is a place in the designer too, so leaving this one can be a step back
  h.pushState({ fc: nav, back: true }, "", url);
  return "push";
}

/** Whether the entry before this one is a place in the designer (closing the gallery can then go back to it). */
export const backInDesigner = (state: unknown) => !!(state as { back?: unknown } | null)?.back;

/** The address bar follows the design without adding an entry, and keeps where the person is. */
export function keepAddress(h: HistoryLike, url: string): void {
  h.replaceState(h.state ?? null, "", url);
}
