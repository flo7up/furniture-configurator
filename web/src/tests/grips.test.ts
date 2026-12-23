// The handles in the 3D view, on real designs from before and after each pull (scripts/web_fixtures.py).
import { describe, expect, it } from "vitest";
import {
  goodSpans, gripPoint, nearestBuilt, nudge, partGrips, refineValues, sampleValues, settle, sizeGrips, type Grip, type Probe,
} from "../grips";
import type { DesignSpec, ModelResult, OptionInfo, SizeMark } from "../types";
import data from "./designs/handles.json";

interface PullCase {
  spec: DesignSpec;
  part: string | null;
  key: string;
  value: number;
  change: Partial<DesignSpec>;
  before: number;
  after: number;
}
const { options, size_marks: marks, designs, pulls } = data as unknown as {
  options: OptionInfo[]; size_marks: SizeMark[]; designs: ModelResult[]; pulls: PullCase[];
};

const handles = (r: ModelResult, spec: DesignSpec, part: string | null): Grip[] => {
  const o = options.find((x) => x.id === spec.option)!;
  return part ? partGrips(r, o, r.spec!, spec, part) : sizeGrips(r, o, r.spec!, marks);
};
const name = (c: PullCase) => `${c.spec.option} ${c.part ?? "piece"} ${c.key} ${JSON.stringify(c.spec)}`;

describe.each(pulls.map((c) => [name(c), c] as const))("%s", (_, c) => {
  const grip = handles(designs[c.before], c.spec, c.part).find((g) => g.key === c.key)!;

  it("changes the design to what the value stands for", () => {
    expect(grip, "there is such a handle").toBeDefined();
    expect(c.value).toBeGreaterThanOrEqual(grip.min);
    expect(c.value).toBeLessThanOrEqual(grip.max);
    expect(grip.patch(c.value)).toEqual(c.change);
  });

  it("is on the piece where it was let go", () => {
    const after = handles(designs[c.after], { ...c.spec, ...c.change }, c.part).find((g) => g.key === c.key)!;
    expect(after.value).toBe(c.value);
    const along = (p: number[]) => p.reduce((sum, x, i) => sum + x * grip.dir[i], 0);
    // 2 mm: compartments and drawers are whole millimetres, shared out over the row
    expect(Math.abs(along(after.at) - along(gripPoint(grip, c.value)))).toBeLessThan(2);
    // a leg goes in from both sides: the handle stays on its edge
    if (c.key === "part:inset") gripPoint(grip, c.value).forEach((x, i) => expect(Math.abs(x - after.at[i])).toBeLessThan(2));
  });

  it("sits on a part, not in the air", () => {
    const r = designs[c.before];
    const on = r.parts.some((p) => p.center.every((x, i) => Math.abs(grip.at[i] - x) <= p.size[i] / 2 + 0.2));
    expect(on).toBe(true);
  });
});

const grip: Grip = {
  key: "len", title: "Length", at: [400, 0, 500], dir: [1, 0, 0], gain: 2, value: 800, min: 605, max: 1400, step: 10,
  snaps: [{ value: 1000, label: "1000" }], text: String, patch: (x) => ({ length_mm: x }),
};

describe("where a pull comes to rest", () => {
  it("moves a side by half of what the piece grows", () => {
    expect(gripPoint(grip, 1000)).toEqual([500, 0, 500]);
  });
  it("goes in steps, stops at the piece's own sizes and stays in the range", () => {
    expect(settle(grip, 853, 12)).toBe(850);
    expect(settle(grip, 989, 12)).toBe(1000);
    expect(settle(grip, 985, 12)).toBe(990);
    expect(settle(grip, 100, 12)).toBe(605);
    expect(settle(grip, 9999, 12)).toBe(1400);
  });
  it("steps with the arrow keys", () => {
    expect(nudge(grip, 800, 1)).toBe(810);
    expect(nudge(grip, 605, -1)).toBe(605);
    expect(nudge(grip, 1400, 1)).toBe(1400);
  });
});

describe("where the piece can be built", () => {
  const probes: Probe[] = [
    { value: 605, verdict: "error" }, { value: 700, verdict: "pass" }, { value: 800, verdict: "warn" },
    { value: 1000, verdict: "fail" }, { value: 1400, verdict: "pass" },
  ];
  it("tries the ends, the stops and where the handle is, and no more than the server takes at once", () => {
    const v = sampleValues(grip);
    for (const x of [605, 800, 1000, 1400]) expect(v).toContain(x);
    expect(v.length).toBeLessThanOrEqual(24);
    expect([...v].sort((a, b) => a - b)).toEqual(v);
  });
  it("finds where passing turns into failing in a few tries", () => {
    const passes = (x: number) => x >= 730 && x <= 1110;
    const tried = new Map(sampleValues(grip).map((x) => [x, passes(x)]));
    let rounds = 0;
    for (;;) {
      const found: Probe[] = [...tried].map(([value, ok]) => ({ value, verdict: ok ? "pass" : "fail" }));
      const next = refineValues(grip, found).filter((x) => !tried.has(x));
      if (!next.length) {
        expect(goodSpans(found)).toEqual([[730, 1110]]);
        break;
      }
      expect(next.length).toBeLessThanOrEqual(2);
      for (const x of next) tried.set(x, passes(x));
      expect(++rounds).toBeLessThan(6);
    }
  });
  it("marks the stretches that pass", () => {
    expect(goodSpans(probes)).toEqual([[700, 800], [1400, 1400]]);
  });
  it("goes back to the nearest value that can be built", () => {
    expect(nearestBuilt(620, probes)).toBe(700);
    expect(nearestBuilt(1100, probes)).toBe(1000);
    expect(nearestBuilt(620, [{ value: 605, verdict: "error" }])).toBeNull();
  });
});
