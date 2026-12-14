// The browser's back button on the guided path: back goes to the step before, not out of the designer.
import { describe, expect, it } from "vitest";
import { backInDesigner, keepAddress, navOf, record, type HistoryLike, type Nav } from "../nav";

/** A tab's history: entries with a state and an address, and back and forward that move between them. */
class Tab implements HistoryLike {
  entries: { state: unknown; url: string }[] = [{ state: null, url: "/" }];
  at = 0;
  get state() {
    return this.entries[this.at].state;
  }
  get url() {
    return this.entries[this.at].url;
  }
  pushState(data: unknown, _: string, url?: string | null) {
    this.entries = [...this.entries.slice(0, this.at + 1), { state: data, url: url ?? this.url }];
    this.at++;
  }
  replaceState(data: unknown, _: string, url?: string | null) {
    this.entries[this.at] = { state: data, url: url ?? this.url };
  }
  back() {
    this.at = Math.max(0, this.at - 1);
    return navOf(this.state);
  }
}

const gallery: Nav = { step: "piece", view: "steps", gallery: true };
const piece: Nav = { step: "piece", view: "steps", gallery: false };
const size: Nav = { step: "size", view: "steps", gallery: false };
const chat: Nav = { step: "size", view: "chat", gallery: false };

describe("browser history of the guided path", () => {
  it("goes back step by step, to the gallery and then out of the designer", () => {
    const tab = new Tab();
    expect(record(tab, gallery, true, "/")).toBe("replace"); // the page opens: no entry of its own
    expect(record(tab, piece, false, "/#d=a")).toBe("push");
    expect(record(tab, size, false, "/#d=b")).toBe("push");
    expect(record(tab, chat, false, "/#d=b")).toBe("push");
    expect(tab.back()).toEqual(size);
    expect(tab.back()).toEqual(piece);
    expect(tab.back()).toEqual(gallery);
    expect(tab.entries).toHaveLength(4);
  });

  it("adds no entry where nothing moved, nor for a reload", () => {
    const tab = new Tab();
    record(tab, piece, true, "/");
    expect(record(tab, piece, false, "/")).toBeNull();
    expect(record(tab, size, true, "/")).toBe("replace"); // a reload that opens on another step
    expect(tab.entries).toHaveLength(1);
  });

  it("knows the gallery opened over a piece can be closed by going back", () => {
    const tab = new Tab();
    record(tab, piece, true, "/");
    expect(backInDesigner(tab.state)).toBe(false);
    record(tab, gallery, false, "/");
    expect(backInDesigner(tab.state)).toBe(true);
  });

  it("keeps the step of an entry while the address follows the design", () => {
    const tab = new Tab();
    record(tab, size, true, "/#d=a");
    keepAddress(tab, "/#d=b");
    expect(tab.url).toBe("/#d=b");
    expect(navOf(tab.state)).toEqual(size);
  });

  it("ignores entries that are not the designer's", () => {
    expect(navOf(null)).toBeNull();
    expect(navOf({ fc: { step: 3 } })).toBeNull();
    expect(navOf({ other: true })).toBeNull();
  });
});
