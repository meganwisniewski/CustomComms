import { describe, expect, it } from "vitest";
import type { Contact } from "../types";
import { isArchived, isSetAside, laterToday, shortTime, snoozedUntil, tomorrowMorning } from "./setaside";

const c = (id: string, lastDate: number): Contact => ({
  id, name: id, lane: "people", closeness: 3, age: 0, lastDate, last: "them", unread: false, snippet: "", thread: [],
});

describe("snooze times", () => {
  it("Later today is 6 pm before 5 pm, else three hours from now", () => {
    expect(laterToday(new Date(2026, 11, 25, 10, 0))).toBe(new Date(2026, 11, 25, 18, 0).getTime());
    expect(laterToday(new Date(2026, 11, 25, 19, 30))).toBe(new Date(2026, 11, 25, 22, 30).getTime());
  });
  it("Tomorrow is 9 am the next day, across month ends", () => {
    expect(tomorrowMorning(new Date(2026, 11, 31, 23, 0))).toBe(new Date(2027, 0, 1, 9, 0).getTime());
  });
  it("formats short chip times", () => {
    expect(shortTime(new Date(2026, 11, 25, 18, 0).getTime(), "en-US")).toBe("6 pm");
    expect(shortTime(new Date(2026, 11, 25, 20, 30).getTime(), "en-US")).toBe("8:30 pm");
  });
});

describe("set aside", () => {
  const now = new Date(2026, 11, 25, 12).getTime();
  it("a snooze lasts until its time, then the chat is back", () => {
    expect(snoozedUntil(c("a", 1), { a: now + 1000 }, now)).toBe(now + 1000);
    expect(snoozedUntil(c("a", 1), { a: now - 1000 }, now)).toBeNull();
  });
  it("archive holds until a new message arrives", () => {
    expect(isArchived(c("a", 500), { a: 500 })).toBe(true);
    expect(isArchived(c("a", 900), { a: 500 })).toBe(false);
  });
  it("combines both", () => {
    expect(isSetAside(c("a", 1), {}, {}, now)).toBe(false);
    expect(isSetAside(c("a", 1), { a: now + 5 }, {}, now)).toBe(true);
    expect(isSetAside(c("b", 7), {}, { b: 7 }, now)).toBe(true);
  });
});
