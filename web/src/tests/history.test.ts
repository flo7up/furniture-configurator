// Undo and redo: every way of going back a step must bring the design before it back.
import { describe, expect, it } from "vitest";
import { MERGE_MS, sameDesign, Trail } from "../history";
import type { DesignSpec } from "../types";

const sideboard = { option: "CB-A" } as DesignSpec;
const dresser = { option: "CB-B", length_mm: 800, height_mm: 900, fronts: ["drawer", "drawer", "drawer", "drawer"] } as DesignSpec;
const nightstand = { option: "CB-C" } as DesignSpec;

/** A trail driven like the hook drives it: each change of the design is told, an undo puts its design in place. */
function drive() {
  const t = new Trail();
  let now = 10_000;
  let spec: DesignSpec = sideboard;
  const set = (next: DesignSpec, { hold = false, idle = false, after = 2000 } = {}) => {
    now += after;
    t.seen(spec, next, hold, idle, now);
    spec = next;
  };
  const undo = () => {
    const next = t.undo(spec);
    if (next) set(next, { after: 10 });
    return next;
  };
  const redo = () => {
    const next = t.redo(spec);
    if (next) set(next, { after: 10 });
    return next;
  };
  return { t, set, undo, redo, spec: () => spec };
}

describe("undo", () => {
  it("takes a tap on another style back, and redo puts it in again", () => {
    const d = drive();
    d.set(dresser);
    expect(d.undo()).toBe(sideboard);
    expect(d.spec()).toBe(sideboard);
    expect(d.redo()).toBe(dresser);
    expect(d.t.future).toHaveLength(0);
  });

  it("keeps two quick taps apart when each is marked as a tap", () => {
    const d = drive();
    d.t.boundary();
    d.set(dresser, { after: 100 });
    d.t.boundary();
    d.set(nightstand, { after: 100 }); // well inside the time that runs typing together
    expect(d.undo()).toBe(dresser);
    expect(d.undo()).toBe(sideboard);
  });

  it("still runs typing and dragging together into one step", () => {
    const d = drive();
    d.set({ ...sideboard, length_mm: 1 } as DesignSpec, { after: 2000 });
    d.set({ ...sideboard, length_mm: 12 } as DesignSpec, { after: MERGE_MS / 3 });
    d.set({ ...sideboard, length_mm: 120 } as DesignSpec, { after: MERGE_MS / 3 });
    expect(d.undo()).toBe(sideboard);
  });

  it("never spends a press on a step that looks like the design as it is", () => {
    const d = drive();
    d.set(dresser);
    // the same design written out in full by the server: no step of its own
    d.set({ ...dresser, species: {}, shop: "hornbach-ch", drawer_banks: undefined } as DesignSpec);
    expect(d.t.past).toHaveLength(1);
    // and a step that looks like the design (left in an older trail) is skipped, not taken
    d.t.past.push({ ...dresser });
    expect(d.undo()).toBe(sideboard);
  });

  it("can take a reply of the design team back even when pressed while the team is still at work", () => {
    const d = drive();
    const s1 = { ...sideboard, length_mm: 1200 } as DesignSpec;
    const s2 = { ...s1, height_mm: 800 } as DesignSpec;
    d.set(s1, { hold: true }); // the team's first change
    const back = d.t.undo(s1); // the person presses undo while the team works
    expect(back).toBe(sideboard);
    d.set(back!, { hold: true, after: 10 });
    d.set(s2, { hold: true }); // the team changes the design once more
    d.t.release(); // the reply is over
    // the design before the reply is still one press away
    expect(d.undo()).toBe(sideboard);
  });

  it("does not record the change that starts a design, nor the one that opens a saved design", () => {
    const d = drive();
    d.set(dresser, { idle: true });
    expect(d.t.past).toHaveLength(0);
    d.t.clear(nightstand);
    d.set(nightstand);
    expect(d.t.past).toHaveLength(0);
    d.set(sideboard);
    expect(d.undo()).toBe(nightstand);
  });

  it("does not swallow the next change when a design that is already in place is opened again", () => {
    const d = drive();
    d.set(dresser);
    d.t.clear(dresser); // opening the design that is open: React does not report a change at all
    d.set(nightstand);
    expect(d.undo()).toBe(dresser);
  });
});

describe("sameDesign", () => {
  it("reads the short and the long form of a design as one", () => {
    expect(sameDesign({ option: "PT-A" } as DesignSpec, { option: "PT-A", species: {}, tier: null } as unknown as DesignSpec)).toBe(true);
    expect(sameDesign({ option: "PT-A", length_mm: 800 } as DesignSpec, { length_mm: 800, option: "PT-A" } as DesignSpec)).toBe(true);
    expect(sameDesign({ option: "PT-A" } as DesignSpec, { option: "PT-B" } as DesignSpec)).toBe(false);
  });
});
