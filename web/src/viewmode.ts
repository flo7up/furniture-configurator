/**
 * What the 3D view draws over the piece, kept in this browser:
 * - view: the piece alone; a part's details come up when it is tapped (the part pane);
 * - sizes: the dimension lines (width, depth, height, knee room, shelf gaps), no part details on hover;
 * - plan: everything: sizes, the matching seat or table, a part's details on hover;
 * - holes: every drill hole on its part (the piece pulled apart, so the holes between parts show).
 *   Not kept for the next visit: it opens on View again.
 * People and things for scale (scale.ts) are a choice of their own and show in every mode but this last one.
 */
export type ViewMode = "view" | "sizes" | "plan" | "holes";

export const VIEW_MODES: { id: ViewMode; label: string; title: string }[] = [
  { id: "view", label: "View", title: "Just the piece. Tap a part to see what it is." },
  { id: "sizes", label: "Sizes", title: "Width, depth, height and the room underneath" },
  { id: "plan", label: "Plan", title: "Sizes, things to compare with, and part details when you point at a part" },
  { id: "holes", label: "Holes", title: "Every drill hole on its part. Point at one for its size and depth." },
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
