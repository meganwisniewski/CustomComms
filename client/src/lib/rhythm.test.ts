import { describe, expect, it } from "vitest";
import { birthdayLine, rhythmLine } from "./rhythm";

describe("rhythmLine", () => {
  it("states the wish and the fact, without judgement", () => {
    expect(rhythmLine("2w", 21)).toBe("You'd like to talk every 2 weeks · last message 3w ago");
    expect(rhythmLine(undefined, 0)).toBe("Last message today");
    expect(rhythmLine("none", 40)).toBe("Last message 1mo ago");
  });
  it("never says overdue", () => {
    expect(rhythmLine("weekly", 300)).not.toMatch(/overdue|late|behind/i);
  });
});

describe("birthdayLine", () => {
  const now = new Date(2026, 11, 25);
  it("counts days to the next birthday, ignoring the year", () => {
    expect(birthdayLine("1990-03-04", now, "en-US")).toBe("March 4 · in 69 days");
    expect(birthdayLine("1990-12-26", now, "en-US")).toBe("December 26 · in 1 day");
    expect(birthdayLine("2001-12-25", now, "en-US")).toBe("December 25 · today");
  });
  it("is empty without a valid date", () => {
    expect(birthdayLine(undefined, now)).toBe("");
    expect(birthdayLine("soon", now)).toBe("");
  });
});
