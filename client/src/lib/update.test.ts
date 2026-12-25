import { describe, expect, it } from "vitest";
import { bundleFrom } from "./update";

describe("bundleFrom", () => {
  it("finds the hashed bundle in index.html", () => {
    const html = '<script type="module" crossorigin src="/assets/index-B1swQM8x.js"></script><link href="/assets/index-d15XF7cu.css">';
    expect(bundleFrom(html)).toBe("/assets/index-B1swQM8x.js");
  });
  it("returns null when there is none (e.g. the login page)", () => {
    expect(bundleFrom("<html><body>Sign in</body></html>")).toBeNull();
  });
});
