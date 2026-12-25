import { describe, expect, it } from "vitest";
import { meaningful, reconcile, remoteChanges } from "./uisync";

describe("reconcile (first contact)", () => {
  it("uploads this device's setup when the hub has none", () => {
    const local = { circlePos: { a: { c: 1, a: 0 } }, board: null };
    expect(reconcile(local, {})).toEqual({ apply: {}, push: { circlePos: { a: { c: 1, a: 0 } } } });
  });
  it("takes the hub's setup on a fresh device", () => {
    const remote = { circlePos: { a: { c: 2, a: 0 } }, board: [{ name: "Family", ids: ["a"] }] };
    expect(reconcile({ circlePos: {}, board: null }, remote)).toEqual({ apply: remote, push: {} });
  });
  it("changes nothing when both already match", () => {
    const same = { circlePos: { a: { c: 1, a: 0 } } };
    expect(reconcile(same, same)).toEqual({ apply: {}, push: {} });
  });
});

describe("remoteChanges (later refreshes)", () => {
  it("takes other devices' edits but never overwrites an unsent local change", () => {
    const local = { circlePos: { a: { c: 1, a: 0 } }, board: [{ name: "A", ids: [] }] };
    const remote = { circlePos: { b: { c: 3, a: 0 } }, board: [{ name: "B", ids: [] }] };
    expect(remoteChanges(local, remote, new Set(["board"] as const))).toEqual({ circlePos: { b: { c: 3, a: 0 } } });
  });
});

describe("meaningful", () => {
  it("treats empty things as nothing", () => {
    expect([null, undefined, {}, []].map(meaningful)).toEqual([false, false, false, false]);
    expect([{ a: 1 }, [1], "x"].map(meaningful)).toEqual([true, true, true]);
  });
});
