import * as THREE from "three";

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

// ---- the room the piece is shown in ------------------------------------------------------------------


export type RoomPlace = "wall" | "left" | "right" | "middle";

export interface FloorLook {
  id: string;
  label: string;
  kind: "planks" | "tiles" | "screed" | "carpet";
  species?: string;
  colour?: string;
}

/** What the 3D view draws: sizes in metres, the floor, the wall paint and where the piece stands. */
export interface RoomLook {
  width: number;
  depth: number;
  height: number;
  place: RoomPlace;
  floor: FloorLook;
  wall: string;
  mode: WallMode;
  /** The piece stands with its -x end at the wall (a bed's head end), not its back. */
  turned: boolean;
}

/** Where the room stands round the piece: its group's position and turn, and the wall with the window. */
export interface RoomFrame {
  position: THREE.Vector3;
  rotation: number;
  window: "left" | "right";
  /** Room-local to world. */
  matrix: THREE.Matrix4;
}

const SKIRTING_T = 0.012;
export const SKIRTING = { t: SKIRTING_T, h: 0.06 };

/**
 * Room-local coordinates: x along the wall the piece stands at (-width/2..width/2, left to right seen from
 * inside), z from that wall (0) to the wall opposite (depth), y up. `footprint` is the assembled piece in
 * world coordinates. A piece standing on the floor touches the skirting; one that hangs touches the wall.
 */
export function roomFrame(look: RoomLook, footprint: THREE.Box3): RoomFrame {
  // the piece's plan extent along the wall (a) and away from it (o), in the turned frame
  const [a0, a1, o0, o1] = look.turned
    ? [-footprint.max.z, -footprint.min.z, footprint.min.x, footprint.max.x]
    : [footprint.min.x, footprint.max.x, footprint.min.z, footprint.max.z];
  const gap = look.mode === "hangs" ? 0 : SKIRTING_T;
  const W = look.width;
  let u = (a0 + a1) / 2;
  let back = o0 - gap;
  if (look.place === "left") u = a0 - gap + W / 2;
  else if (look.place === "right") u = a1 + gap - W / 2;
  else if (look.place === "middle") back = (o0 + o1) / 2 - look.depth / 2;
  const rotation = look.turned ? Math.PI / 2 : 0;
  const position = look.turned ? new THREE.Vector3(back, 0, -u) : new THREE.Vector3(u, 0, back);
  const matrix = new THREE.Matrix4().compose(
    position, new THREE.Quaternion().setFromAxisAngle(new THREE.Vector3(0, 1, 0), rotation), new THREE.Vector3(1, 1, 1),
  );
  // the window goes in the side wall the usual 3D view looks at (it comes from the front right)
  return { position, rotation, window: look.turned ? "right" : "left", matrix };
}

/** The window in room-local coordinates: x of its wall, its span along z and up y, kept inside the wall. */
export function windowBox(look: RoomLook, frame: RoomFrame) {
  const D = look.depth;
  const H = look.height;
  const w = Math.max(0.6, Math.min(1.3, D - 0.9));
  const top = Math.min(H - 0.28, 2.2);
  const sill = Math.max(0.55, Math.min(0.9, top - 0.9));
  const zc = Math.min(D - 0.45 - w / 2, Math.max(0.45 + w / 2, D * 0.58));
  const x = frame.window === "left" ? -look.width / 2 : look.width / 2;
  return { x, z0: zc - w / 2, z1: zc + w / 2, y0: sill, y1: top };
}

/**
 * Daylight through the window: a point outside it, high up and a little toward the front, so the light
 * falls into the room across the piece's front. World coordinates.
 */
export function sunPosition(look: RoomLook, frame: RoomFrame): THREE.Vector3 {
  const win = windowBox(look, frame);
  const out = frame.window === "left" ? -1 : 1;
  const local = new THREE.Vector3(win.x + out * 3.2, win.y1 + 2.4, (win.z0 + win.z1) / 2 + 1.4);
  return local.applyMatrix4(frame.matrix);
}

/**
 * A photo from inside the room: standing in a front corner at eye height, looking at the piece.
 * `aspect` is the canvas' width over height; the lens is a phone's main camera.
 */
export function eyeView(look: RoomLook, frame: RoomFrame, target: THREE.Vector3, aspect: number) {
  // the front corner farther from the piece, so a piece in a corner is seen across the room; a piece in
  // the middle of its wall is seen from the corner across from the window
  const centre = target.clone().applyMatrix4(frame.matrix.clone().invert());
  const side = Math.abs(centre.x) > look.width * 0.12 ? -Math.sign(centre.x) : frame.window === "left" ? 1 : -1;
  const inset = Math.min(0.45, look.width / 4);
  const local = new THREE.Vector3(side * (look.width / 2 - inset), Math.min(1.5, look.height - 0.3), look.depth - Math.min(0.4, look.depth / 4));
  const pos = local.applyMatrix4(frame.matrix);
  // about 70 degrees across, as a phone held sideways; narrower canvases keep a sensible height
  const hfov = THREE.MathUtils.degToRad(70);
  const fov = THREE.MathUtils.clamp(THREE.MathUtils.radToDeg(2 * Math.atan(Math.tan(hfov / 2) / Math.max(0.3, aspect))), 40, 62);
  return { pos, target, fov };
}
