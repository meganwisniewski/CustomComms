import { describe, expect, it } from "vitest";
import { headerDate, msUntilMidnight } from "./date";

describe("headerDate", () => {
  it("gives the weekday and month/day, with no numbers beyond the date", () => {
    expect(headerDate(new Date(2026, 11, 21, 9, 30), "en-US")).toEqual({
      weekday: "Monday",
      date: "December 21",
    });
  });
});

describe("msUntilMidnight", () => {
  it("counts down to the next local midnight", () => {
    expect(msUntilMidnight(new Date(2026, 11, 21, 23, 0, 0))).toBe(60 * 60 * 1000);
  });
  it("never returns less than a second", () => {
    expect(msUntilMidnight(new Date(2026, 11, 21, 23, 59, 59, 999))).toBe(1000);
  });
});
