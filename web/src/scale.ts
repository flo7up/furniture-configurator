import * as THREE from "three";
import type { RoomLook } from "./three/room";
import { roomFrame } from "./three/room";
import { boardsOf, planScale, type PersonKind, type PersonWish, type ScalePlan, type ThingKind } from "./three/people/scale";
import type { ModelResult, SizeMark } from "./types";

/** Who and what stands with the piece for scale, kept in this browser. */
export interface ScaleChoice {
  people: PersonKind[];
  things: ThingKind[];
  /** Those asked to stand up; everyone else sits when there is a seat for them. */
  standing: PersonKind[];
  /** Size mark the child is shown for; null follows the design's own size mark. */
  mark: number | null;
}

export const NOBODY: ScaleChoice = { people: [], things: [], standing: [], mark: null };
export const PEOPLE: { kind: PersonKind; name: string; stature: number }[] = [
  { kind: "woman", name: "Woman", stature: 1.66 },
  { kind: "man", name: "Man", stature: 1.78 },
  { kind: "child", name: "Child", stature: 1.16 },
];
export const THINGS: { kind: ThingKind; name: string; size: string }[] = [
  { kind: "shoes", name: "Shoes", size: "30 cm" },
  { kind: "plates", name: "Plates", size: "27 cm" },
  { kind: "books", name: "Books", size: "24 cm" },
  { kind: "laptop", name: "Laptop", size: "32 cm" },
  { kind: "mug", name: "Mug", size: "9 cm" },
  { kind: "plant", name: "Plant", size: "46 cm" },
  { kind: "toys", name: "Toys", size: "4 cm cubes" },
  { kind: "cat", name: "Cat", size: "46 cm" },
  { kind: "chair", name: "Chair", size: "seat 45 cm" },
];

const KEY = "fc.scale.v1";

export function loadScale(): ScaleChoice {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) ?? "null") as Partial<ScaleChoice> | null;
    if (!raw) return NOBODY;
    const people = PEOPLE.map((p) => p.kind);
    const things = THINGS.map((t) => t.kind);
    return {
      people: people.filter((k) => raw.people?.includes(k)),
      things: things.filter((k) => raw.things?.includes(k)),
      standing: people.filter((k) => raw.standing?.includes(k)),
      mark: typeof raw.mark === "number" ? raw.mark : null,
    };
  } catch {
    return NOBODY;
  }
}

export function storeScale(c: ScaleChoice) {
  try {
    localStorage.setItem(KEY, JSON.stringify(c));
  } catch {
    // storage full or blocked: the choice lasts for this visit only
  }
}

export const childMarks = (marks: SizeMark[]) => marks.filter((m) => m.stature_mm && m.size_mark >= 1 && m.size_mark <= 6);
export const statureOf = (m: SizeMark) => (m.stature_mm ? (m.stature_mm[0] + m.stature_mm[1]) / 2000 : 1.16);
export const ageOf = (m: SizeMark) => m.age_indication.replace(/-/g, "–");

/** The size mark the child is shown for: the person's pick, else the design's (when it is a child's), else 3. */
export function childMark(mark: number | null, marks: SizeMark[], designMark: number | null | undefined): SizeMark | undefined {
  const offered = childMarks(marks);
  const want = mark ?? (designMark != null && designMark <= 6 ? designMark : 3);
  return offered.find((m) => m.size_mark === want) ?? offered.find((m) => m.size_mark === 3) ?? offered[0];
}

export function wishes(c: ScaleChoice, marks: SizeMark[], designMark: number | null | undefined): PersonWish[] {
  return PEOPLE.filter((p) => c.people.includes(p.kind)).map(({ kind, name, stature }) => {
    const m = kind === "child" ? childMark(c.mark, marks, designMark) : undefined;
    const h = m ? statureOf(m) : stature;
    return { kind, stature: h, label: `${name}${m ? `, ${ageOf(m)}` : ""} · ${h.toFixed(2)} m`, sit: !c.standing.includes(kind) };
  });
}

export interface Scene {
  people: PersonKind[];
  things: ThingKind[];
  text: string;
}

/** A scene that suits this kind of piece, offered as one tap. */
export function sceneFor(family: string, product: string, seatMm: number | null | undefined, wardrobe: boolean): Scene {
  const small = !!seatMm && seatMm < 400;
  if (family === "seat") return { people: small ? ["child", "woman"] : ["woman", "man"], things: ["shoes"], text: "Two people on it, shoes beside it" };
  if (product === "desk") return { people: ["woman"], things: ["laptop", "mug", "books", "plant"], text: "Someone at work, laptop and books" };
  if (family === "table") {
    return small
      ? { people: ["child"], things: ["toys", "cat"], text: "A child at play, blocks and a drawing" }
      : { people: ["woman", "man", "child"], things: ["plates"], text: "The family at the laid table" };
  }
  if (family === "bed") return { people: ["child"], things: ["books", "shoes", "cat"], text: "A child on the edge, shoes and books" };
  if (family === "wall") return { people: ["woman"], things: ["books", "plant", "mug"], text: "Someone beside it, books and a plant" };
  return wardrobe
    ? { people: ["man", "child"], things: ["shoes", "plant"], text: "A man and a child beside it, shoes" }
    : { people: ["woman"], things: ["books", "plates", "plant"], text: "Someone beside it, books and plates" };
}

/** Everyone's and everything's place round this piece, inside the room when one is shown. */
export function scalePlan(
  model: ModelResult, people: PersonWish[], things: ThingKind[],
  at: { family: string; product: string; room: RoomLook | null; seatTaken: boolean },
): ScalePlan {
  let room = null;
  if (at.room) {
    const box = new THREE.Box3();
    for (const b of boardsOf(model)) box.union(new THREE.Box3(new THREE.Vector3(b.x0, b.y0, b.z0), new THREE.Vector3(b.x1, b.y1, b.z1)));
    const { matrix } = roomFrame(at.room, box);
    const w = at.room.width / 2 - 0.05;
    const floor = new THREE.Box3(new THREE.Vector3(-w, 0, 0.05), new THREE.Vector3(w, 0.01, at.room.depth - 0.05)).applyMatrix4(matrix);
    room = { x0: floor.min.x, x1: floor.max.x, z0: floor.min.z, z1: floor.max.z };
  }
  return planScale(model, people, things, { family: at.family, product: at.product, room, seatTaken: at.seatTaken });
}
