import { describe, expect, it } from "vitest";
import { hasPermission, readCookie, type Me } from "./api";

describe("readCookie", () => {
  it("finds and decodes a cookie by exact name", () => {
    expect(readCookie("mos_csrf", "a=1; mos_csrf=abc%3D; mos_csrf_x=no")).toBe("abc=");
    expect(readCookie("missing", "a=1")).toBeUndefined();
  });
});

describe("hasPermission", () => {
  const me: Me = {
    id: "u", email: "e", name: "n",
    brands: [
      { id: "m", slug: "matrix", name: "Matrix", base_currency: "INR", reporting_currency: "INR",
        timezone: "Asia/Kolkata", roles: ["admin"], permissions: ["users.manage"] },
      { id: "e", slug: "etravelsim", name: "ETravelSim", base_currency: "USD", reporting_currency: "USD",
        timezone: "Asia/Kolkata", roles: ["viewer"], permissions: ["dashboard.view"] },
    ],
  };
  it("is brand-scoped", () => {
    expect(hasPermission(me, "users.manage", "m")).toBe(true);
    expect(hasPermission(me, "users.manage", "e")).toBe(false);
    expect(hasPermission(me, "users.manage")).toBe(true);
    expect(hasPermission(null, "dashboard.view")).toBe(false);
  });
});
