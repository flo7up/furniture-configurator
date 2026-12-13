/**
 * What the 3D view draws over the piece, kept in this browser:
 * - view: the piece alone; a part's details come up when it is tapped (the part pane);
 * - sizes: the dimension lines (width, depth, height, knee room, shelf gaps), no part details on hover;
 * - plan: everything: sizes, the matching seat or table, figures for scale, a part's details on hover.
 */
export type ViewMode = "view" | "sizes" | "plan";

export const VIEW_MODES: { id: ViewMode; label: string; title: string }[] = [
  { id: "view", label: "View", title: "Just the piece. Tap a part to see what it is." },
  { id: "sizes", label: "Sizes", title: "Width, depth, height and the room underneath" },
  { id: "plan", label: "Plan", title: "Sizes, things to compare with, and part details when you point at a part" },
];

const KEY = "fc.viewmode.v1";

export function loadViewMode(): ViewMode {
  try {
    const m = localStorage.getItem(KEY);
    return m === "sizes" || m === "plan" ? m : "view";
  } catch {
    return "view";
  }
}

export function storeViewMode(m: ViewMode) {
  try {
    localStorage.setItem(KEY, m);
  } catch {
    // storage full or blocked: the mode lasts for this visit only
  }
}
