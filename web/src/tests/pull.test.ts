// While a handle is pulled the server is asked for one design at a time, and always for the newest one.
import { describe, expect, it } from "vitest";
import { Newest } from "../pull";

const tick = () => new Promise((r) => setTimeout(r, 0));

describe("Newest", () => {
  it("runs one job at a time and skips the ones that were overtaken", async () => {
    const ran: number[] = [];
    let free: () => void = () => undefined;
    const q = new Newest<number>((job) => {
      ran.push(job);
      return new Promise<void>((r) => (free = r));
    });
    q.ask(1);
    q.ask(2);
    q.ask(3);
    expect(ran).toEqual([1]);
    free();
    await tick();
    expect(ran).toEqual([1, 3]);
    free();
    await tick();
    expect(ran).toEqual([1, 3]);
  });

  it("goes on after a job that failed", async () => {
    const ran: number[] = [];
    const q = new Newest<number>(async (job) => {
      ran.push(job);
      if (job === 1) throw new Error("no answer");
    });
    q.ask(1);
    q.ask(2);
    await tick();
    expect(ran).toEqual([1, 2]);
  });

  it("asks for nothing once it is closed", async () => {
    const ran: number[] = [];
    let free: () => void = () => undefined;
    const q = new Newest<number>((job) => {
      ran.push(job);
      return new Promise<void>((r) => (free = r));
    });
    q.ask(1);
    q.ask(2);
    q.close();
    free();
    await tick();
    q.ask(3);
    expect(ran).toEqual([1]);
  });
});
