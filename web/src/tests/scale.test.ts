// People and everyday things beside the piece: where they go, and that they sit, walk and stay out of the wood.
import { describe, expect, it } from "vitest";
import { Actor } from "../three/people/motion";
import { boardsOf, overlaps, planScale, type PersonWish, type ThingKind } from "../three/people/scale";
import type { ModelResult } from "../types";
import benchJson from "./designs/bench.json";
import deskJson from "./designs/desk-drawers.json";
import playTableJson from "./designs/play-table.json";
import sideboardJson from "./designs/sideboard.json";
import wallShelfJson from "./designs/wall-shelf.json";

const [bench, desk, playTable, sideboard, wallShelf] =
  [benchJson, deskJson, playTableJson, sideboardJson, wallShelfJson].map((d) => d as unknown as ModelResult);
const woman: PersonWish = { kind: "woman", stature: 1.66, label: "Woman", sit: true };
const child: PersonWish = { kind: "child", stature: 1.05, label: "Child", sit: true };
const ALL: ThingKind[] = ["shoes", "plates", "books", "laptop", "mug", "plant", "toys", "cat", "chair"];

describe("people beside the piece", () => {
  it("sit on a bench, at its real height", () => {
    const [w, c] = planScale(bench, [woman, child], [], { family: "seat" }).people;
    const top = Math.max(...boardsOf(bench).map((b) => b.y1));
    for (const p of [w, c]) {
      expect(p.seat?.height, p.kind).toBeCloseTo(top, 3);
      expect(p.own, p.kind).toBeNull();
    }
    expect(Math.abs(w.seat!.x - c.seat!.x)).toBeGreaterThan(0.25); // side by side, not in each other's lap
  });

  it("bring a chair to a desk and stand beside a cabinet", () => {
    expect(planScale(desk, [woman], [], { family: "table", product: "desk" }).people[0].own?.kind).toBe("chair");
    const beside = planScale(sideboard, [woman], [], { family: "carcass" }).people[0];
    expect(beside.seat).toBeNull();
    const x = Math.max(...boardsOf(sideboard).map((b) => b.x1));
    expect(Math.abs(beside.stand.x)).toBeGreaterThan(x);
  });

  it("stay standing while the seat's lid is open", () => {
    expect(planScale(bench, [woman], [], { family: "seat", seatTaken: true }).people[0].seat).toBeNull();
  });
});

describe("everyday things", () => {
  it.each([
    ["bench", bench, "seat"], ["desk", desk, "table"], ["play table", playTable, "table"],
    ["sideboard", sideboard, "carcass"], ["wall shelf", wallShelf, "wall"],
  ] as const)("on, in and beside a %s stand in no board and not in each other", (_, d, family) => {
    const { things, notes } = planScale(d, [], ALL, { family });
    const boards = boardsOf(d);
    const inset = (b: (typeof things)[number]["box"]) => ({
      x0: b.x0 + 0.004, x1: b.x1 - 0.004, y0: b.y0 + 0.004, y1: b.y1 - 0.004, z0: b.z0 + 0.004, z1: b.z1 - 0.004,
    });
    for (const t of things) {
      expect(t.box.y0, t.key).toBeGreaterThan(-0.001);
      for (const b of boards) expect(overlaps(inset(t.box), b), `${t.key} in ${b.id}`).toBe(false);
      for (const o of things) if (o !== t) expect(overlaps(inset(t.box), inset(o.box)), `${t.key} in ${o.key}`).toBe(false);
    }
    // what was asked for is there, or it says why not
    for (const k of ALL) expect(things.some((t) => t.kind === k) || !!notes[k], k).toBe(true);
  });

  it("lays a place before everyone who sits at the table", () => {
    const table = { ...desk, dimensions: { ...desk.dimensions, length_mm: 1400 } } as ModelResult;
    table.parts = desk.parts.map((p) => (p.kind === "surface" ? { ...p, size: [1400, p.size[1], p.size[2]] as typeof p.size } : p));
    const man: PersonWish = { ...woman, kind: "man", stature: 1.78 };
    const { people, things } = planScale(table, [woman, man, child], ["plates"], { family: "table" });
    for (const { kind, seat } of people) {
      const near = things.filter((t) => t.model === "setting" && Math.abs(t.yaw - seat!.yaw) < 0.01);
      expect(near.some((t) => Math.abs(seat!.yaw) < 0.1 ? Math.abs(t.x - seat!.x) < 0.01 : Math.abs(t.z - seat!.z) < 0.01), kind).toBe(true);
    }
  });

  it("puts cutlery in a desk's drawer, where it moves with the drawer", () => {
    const { things } = planScale(desk, [], ["plates"], { family: "table", product: "desk" });
    const inside = things.find((t) => t.model === "cutlery")!;
    expect(inside.hidden).not.toBeNull();
    expect(desk.movers!.some((m) => m.parts.includes(inside.on!))).toBe(true);
  });
});

describe("a person on the way to the seat", () => {
  const plan = planScale(bench, [woman], [], { family: "seat" }).people[0];
  const build = {} as ConstructorParameters<typeof Actor>[0];

  it("needs a seat to sit down", () => {
    const a = new Actor(build, plan.stand, null, 1);
    a.want = "sit";
    a.settle();
    expect(a.sitting).toBe(false);
  });

  it("is seated at once when nothing may move", () => {
    const a = new Actor(build, plan.stand, plan.seat, 1);
    a.want = "sit";
    a.settle();
    expect(a.sitting).toBe(true);
    expect(a.moving).toBe(false);
    expect(a.slid).toBe(1);
  });
});
