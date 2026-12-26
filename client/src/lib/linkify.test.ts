import { describe, expect, it } from "vitest";
import { linkParts } from "./linkify";

describe("linkParts", () => {
  it("leaves plain text alone", () => {
    expect(linkParts("hello there")).toEqual([{ text: "hello there" }]);
  });
  it("links http(s) URLs and keeps trailing punctuation outside", () => {
    expect(linkParts("see https://example.com/a?b=1, ok")).toEqual([
      { text: "see " }, { text: "https://example.com/a?b=1", href: "https://example.com/a?b=1" }, { text: ", ok" },
    ]);
  });
  it("never links other schemes", () => {
    expect(linkParts("javascript:alert(1) and www.example.com")).toEqual([{ text: "javascript:alert(1) and www.example.com" }]);
  });
  it("handles several links and parentheses", () => {
    const p = linkParts("(http://a.com) then https://b.org.");
    expect(p.filter((x) => x.href).map((x) => x.href)).toEqual(["http://a.com", "https://b.org"]);
  });
});
