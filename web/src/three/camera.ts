import * as THREE from "three";

/** room: a photo from inside the room the piece is shown in (only while the room is on). */
export type CameraPreset = "persp" | "front" | "side" | "top" | "room";

export const PRESETS: { id: CameraPreset; label: string }[] = [
  { id: "persp", label: "3D" },
  { id: "front", label: "Front" },
  { id: "side", label: "Side" },
  { id: "top", label: "Top" },
];

/** Unit vectors from the target towards the camera; front is +z, the right-hand side +x. */
export const PRESET_DIRS: Record<CameraPreset, THREE.Vector3> = {
  persp: new THREE.Vector3(1.15, 0.8, 1.6).normalize(),
  front: new THREE.Vector3(0, 0.12, 1).normalize(),
  side: new THREE.Vector3(1, 0.12, 0).normalize(),
  top: new THREE.Vector3(0, 1, 0.025).normalize(),
  room: new THREE.Vector3(1.15, 0.8, 1.6).normalize(), // used only while no room is shown
};

/**
 * Distance from `center` along `dir` at which every corner of `box` is inside the view, with
 * `margin` of the frame kept clear for the controls that float over the canvas; `vScale` is the share
 * of the height left when a message covers the top.
 */
export function fitDistance(
  box: THREE.Box3, center: THREE.Vector3, dir: THREE.Vector3, fovDeg: number, aspect: number, margin = 0.78,
  vScale = 1,
): number {
  const tan = Math.tan(THREE.MathUtils.degToRad(fovDeg) / 2) * margin;
  const tanV = tan * vScale;
  const tanH = tan * aspect;
  const forward = dir.clone().negate();
  let right = new THREE.Vector3().crossVectors(forward, new THREE.Vector3(0, 1, 0));
  if (right.lengthSq() < 1e-6) right = new THREE.Vector3(1, 0, 0);
  right.normalize();
  const up = new THREE.Vector3().crossVectors(right, forward).normalize();
  let d = 0.3;
  const c = new THREE.Vector3();
  for (let i = 0; i < 8; i++) {
    c.set(i & 1 ? box.max.x : box.min.x, i & 2 ? box.max.y : box.min.y, i & 4 ? box.max.z : box.min.z).sub(center);
    const z = c.dot(dir);
    d = Math.max(d, z + Math.abs(c.dot(right)) / tanH, z + Math.abs(c.dot(up)) / tanV);
  }
  return d;
}

export const easeInOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2);
