// A request that gets no answer or fails on the server is sent again; a wrong request is not.
import { describe, expect, it } from "vitest";
import { HttpError, retrying } from "../api";

const fast = { pauseMs: 1, timeoutMs: 50 };

describe("retrying", () => {
  it("sends a request again after a server error and returns the answer", async () => {
    let calls = 0;
    const seen: number[] = [];
    const out = await retrying(
      async () => {
        calls++;
        if (calls < 3) throw new HttpError("Design request failed (503)", 503);
        return "built";
      },
      new AbortController().signal,
      { ...fast, onRetry: (n) => seen.push(n) },
    );
    expect(out).toBe("built");
    expect(calls).toBe(3);
    expect(seen).toEqual([1, 2]);
  });

  it("gives up on a request that never gets an answer, after a few tries", async () => {
    let calls = 0;
    const hang = (signal: AbortSignal) =>
      new Promise<string>((_, reject) => {
        calls++;
        signal.addEventListener("abort", () => reject(new DOMException("aborted", "AbortError")));
      });
    await expect(retrying(hang, new AbortController().signal, { ...fast, tries: 3 })).rejects.toThrow("did not answer");
    expect(calls).toBe(3);
  });

  it("does not send a wrong request again", async () => {
    let calls = 0;
    const wrong = async () => {
      calls++;
      throw new HttpError("Unknown option", 404);
    };
    await expect(retrying(wrong, new AbortController().signal, fast)).rejects.toThrow("Unknown option");
    expect(calls).toBe(1);
  });

  it("stops at once when the design changed and the answer is no longer wanted", async () => {
    const ctrl = new AbortController();
    let calls = 0;
    const p = retrying(
      async () => {
        calls++;
        throw new HttpError("Design request failed (502)", 502);
      },
      ctrl.signal,
      { pauseMs: 1000, timeoutMs: 50 },
    );
    setTimeout(() => ctrl.abort(), 20);
    await expect(p).rejects.toMatchObject({ name: "AbortError" });
    expect(calls).toBe(1);
  });
});
