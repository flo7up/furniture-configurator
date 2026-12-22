// The build film: planned from the design's own build steps, it must end with the piece as it was designed.
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { buildFilm, type Film } from "../film/plan";
import { FilmPlayer } from "../film/player";
import type { ModelResult } from "../types";
import bench from "./designs/bench.json";
import desk from "./designs/desk-drawers.json";
import playTable from "./designs/play-table.json";
import sideboard from "./designs/sideboard.json";
import wallShelf from "./designs/wall-shelf.json";

const pieces: [string, ModelResult, boolean][] = [
  ["play table", playTable, false],
  ["desk with drawers", desk, false],
  ["bench", bench, false],
  ["sideboard", sideboard, true],
  ["wall shelf", wallShelf, true],
].map(([name, d, wall]) => [name as string, d as unknown as ModelResult, wall as boolean]);

const still = new THREE.Quaternion();
const up = (film: Film, t: number) => new THREE.Vector3(0, 1, 0).applyQuaternion(film.sample(t).group.q).y;
const chapter = (film: Film, id: string) => film.chapters.find((c) => c.id === id)!;

describe.each(pieces)("the build film of a %s", (_, d, wall) => {
  const film = buildFilm(d, wall);

  it("ends with every part and every fitting where the design has it", () => {
    const f = film.sample(film.duration);
    expect(f.group.p.length()).toBeLessThan(2e-3);
    expect(f.group.q.angleTo(still)).toBeLessThan(1e-3);
    for (const p of d.parts) {
      const at = f.parts.get(p.id)!;
      const want = new THREE.Vector3(p.center[0], p.center[2], -p.center[1]).multiplyScalar(0.001);
      expect(at.p.distanceTo(want), p.id).toBeLessThan(1e-4);
      expect(at.scale, p.id).toBe(1);
      expect(at.bare, p.id).toBe(0);
    }
    for (const j of d.joints) expect(f.joints.get(j.id)?.length(), j.id).toBeLessThan(1e-4);
    expect(Math.max(0, ...f.open)).toBe(0);
  });

  it("follows the build steps in their order, one after the other, in about a minute", () => {
    const order = film.chapters.map((c) => c.step);
    expect(order).toEqual([...order].sort((a, b) => a - b));
    expect(new Set(order).size).toBe(order.length);
    film.chapters.forEach((c, i) => {
      expect(c.title).toBe(d.steps![c.step].title);
      expect(c.t1).toBeGreaterThan(c.t0);
      if (i) expect(c.t0).toBeGreaterThanOrEqual(film.chapters[i - 1].t1);
    });
    expect(film.duration).toBeGreaterThan(15);
    expect(film.duration).toBeLessThan(75);
  });

  it("puts no part through the floor and lets nothing jump", () => {
    const size = new Map(d.parts.map((p) => [p.id, new THREE.Vector3(p.size[0], p.size[2], p.size[1]).multiplyScalar(0.0005)]));
    const before = new Map<string, THREE.Vector3>();
    const m = new THREE.Matrix4();
    for (let t = 0; t <= film.duration; t += 1 / 20) {
      const f = film.sample(t);
      for (const [id, part] of f.parts) {
        const at = part.p.clone().applyQuaternion(f.group.q).add(f.group.p);
        const e = m.makeRotationFromQuaternion(f.group.q.clone().multiply(part.q)).elements;
        const h = size.get(id)!;
        const low = at.y - Math.abs(e[1]) * h.x - Math.abs(e[5]) * h.y - Math.abs(e[9]) * h.z;
        if (part.scale > 0.5) expect(low, `${id} at ${t.toFixed(1)} s`).toBeGreaterThan(-0.025);
        const last = before.get(id);
        if (last && part.scale > 0.8) expect(last.distanceTo(at), `${id} at ${t.toFixed(1)} s`).toBeLessThan(0.45);
        before.set(id, at);
      }
    }
  });
});

describe("how the piece lies in the film", () => {
  it("joins a table's frame upside down and shows it on its legs in the end", () => {
    const film = buildFilm(playTable as unknown as ModelResult, false);
    const frame = chapter(film, "frame");
    expect(up(film, (frame.t0 + frame.t1) / 2)).toBeCloseTo(-1, 3);
    expect(up(film, film.duration)).toBeCloseTo(1, 3);
  });

  it("turns a desk over before its drawers go in", () => {
    const film = buildFilm(desk as unknown as ModelResult, false);
    const drawers = chapter(film, "drawer-boxes");
    expect(up(film, drawers.t0 + 0.1)).toBeCloseTo(1, 2);
    expect(up(film, chapter(film, "frame").t1 - 0.1)).toBeCloseTo(-1, 2);
  });

  it("glues a cabinet lying on its side and opens its doors at the end", () => {
    const film = buildFilm(sideboard as unknown as ModelResult, true);
    const carcass = chapter(film, "carcass");
    expect(Math.abs(up(film, (carcass.t0 + carcass.t1) / 2))).toBeLessThan(0.01);
    let open = 0;
    const last = film.chapters[film.chapters.length - 1];
    for (let t = last.t0; t < last.t1; t += 0.1) open = Math.max(open, ...film.sample(t).open);
    expect(open).toBeCloseTo(1, 1);
  });
});

describe("the film's player", () => {
  const film = buildFilm(bench as unknown as ModelResult, false);

  it("runs to the end, stops there and starts over", () => {
    const p = new FilmPlayer(film);
    let told = 0;
    p.subscribe(() => told++);
    for (let t = 0; t < film.duration + 1; t += 0.1) p.tick(0.1);
    expect(p.ended).toBe(true);
    expect(p.playing).toBe(false);
    expect(told).toBe(film.chapters.length); // once for each new step and once for the end
    p.toggle();
    expect(p.playing).toBe(true);
    expect(p.t).toBe(0);
  });

  it("skips to the next step, back to the start of this one, then to the one before", () => {
    const p = new FilmPlayer(film);
    p.skip(1);
    expect(p.t).toBe(film.chapters[1].t0);
    p.tick(1.5);
    p.skip(-1);
    expect(p.t).toBe(film.chapters[1].t0);
    p.skip(-1);
    expect(p.t).toBe(film.chapters[0].t0);
    p.seek(film.duration - 0.01);
    p.skip(1);
    expect(p.ended).toBe(true);
  });

  it("runs twice as fast when asked", () => {
    const p = new FilmPlayer(film);
    p.faster(2);
    p.tick(1);
    expect(p.t).toBe(2);
  });
});
