import { describe, expect, it } from "vitest";
import type { Contact } from "../types";
import { pickerPeople, placedPeople } from "./circles";

const c = (id: string, name: string, lastDate: number, lane: Contact["lane"] = "people"): Contact => ({
  id, name, lane, closeness: 3, age: 0, lastDate, last: "them", unread: false, snippet: "", thread: [],
});
const all = [c("a", "Alex Kim", 300), c("b", "Book Club", 900, "feed"), c("j", "Jordan Lee", 500), c("m", "Mom", 100)];

describe("placedPeople", () => {
  it("is empty until the user opts someone in", () => {
    expect(placedPeople(all, {})).toEqual([]);
  });
  it("shows only placed people, never groups", () => {
    const pos = { j: { c: 1 as const, a: 0 }, b: { c: 2 as const, a: 0 } };
    expect(placedPeople(all, pos).map((x) => x.id)).toEqual(["j"]);
  });
});

describe("pickerPeople", () => {
  it("lists people most recent first, without groups", () => {
    expect(pickerPeople(all, "").map((x) => x.id)).toEqual(["j", "a", "m"]);
  });
  it("filters by name, case-insensitively", () => {
    expect(pickerPeople(all, "  KIM ").map((x) => x.id)).toEqual(["a"]);
  });
});
