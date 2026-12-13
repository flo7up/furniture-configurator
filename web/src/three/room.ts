/**
 * How a piece meets the wall behind it, by family (and product where a family mixes both).
 *
 * - "none": stands free; no wall is drawn behind it unless the room view puts it against one.
 * - "stands": stands on the floor with its back to a wall (shelves and cabinets are anchored to it).
 * - "hangs": is fixed to the wall above the floor (wall shelves); the room never offers the middle.
 *
 * The piece's back face is at three z = -width / 2 and y = 0 is the floor, so the wall plane sits there.
 */
export type WallMode = "none" | "stands" | "hangs";

export function wallMode(family: string, product?: string): WallMode {
  void product;
  if (family === "carcass") return "stands";
  if (family === "wall") return "hangs";
  return "none";
}
