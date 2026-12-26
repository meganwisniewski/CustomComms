import { describe, expect, it } from "vitest";
import { EFFECTS, effectFor } from "./effects";

describe("effects", () => {
  it("finds effects by Apple id or by name", () => {
    expect(effectFor("com.apple.messages.effect.CKConfettiEffect")?.label).toBe("Confetti");
    expect(effectFor("slam")?.kind).toBe("bubble");
    expect(effectFor("com.apple.unknown")).toBeUndefined();
    expect(effectFor(null)).toBeUndefined();
  });
  it("has unique names and ids", () => {
    expect(new Set(EFFECTS.map((e) => e.name)).size).toBe(EFFECTS.length);
    expect(new Set(EFFECTS.map((e) => e.id)).size).toBe(EFFECTS.length);
  });
});
