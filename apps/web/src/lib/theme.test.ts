import { describe, expect, it } from "vitest";
import { nextChoice, parseChoice, resolveTheme, THEME_BOOT_SCRIPT } from "./theme";

describe("theme", () => {
  it("defaults to following the system", () => {
    expect(parseChoice(null)).toBe("system");
    expect(parseChoice("purple")).toBe("system");
    expect(parseChoice("dark")).toBe("dark");
  });
  it("resolves system to the OS setting", () => {
    expect(resolveTheme("system", true)).toBe("dark");
    expect(resolveTheme("system", false)).toBe("light");
    expect(resolveTheme("light", true)).toBe("light");
  });
  it("cycles light, dark, system", () => {
    expect(nextChoice("light")).toBe("dark");
    expect(nextChoice("dark")).toBe("system");
    expect(nextChoice("system")).toBe("light");
  });
  it("boot script reads the same storage key", () => {
    expect(THEME_BOOT_SCRIPT).toContain('"mos-theme"');
  });
});
