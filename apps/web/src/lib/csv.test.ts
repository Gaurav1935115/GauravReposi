import { describe, expect, it } from "vitest";
import { csvCell, csvFileName, toCsv } from "./csv";

describe("csv", () => {
  it("quotes and escapes cells", () => {
    expect(csvCell('say "hi", ok')).toBe('"say ""hi"", ok"');
    expect(csvCell(12.5)).toBe("12.5");
    expect(csvCell(-3)).toBe("-3");
    expect(csvCell(null)).toBe("");
  });
  it("neutralises spreadsheet formulas in text", () => {
    expect(csvCell("=HYPERLINK(\"x\")")).toBe("\"'=HYPERLINK(\"\"x\"\")\"");
    expect(csvCell("-esim")).toBe("'-esim");
    expect(csvCell("@cmd")).toBe("'@cmd");
  });
  it("builds rows and a dated file name", () => {
    expect(toCsv(["a", "b"], [[1, "x"]])).toBe("a,b\r\n1,x\r\n");
    expect(csvFileName("ETravelSim Google Ads: keywords", new Date("2026-12-12T08:00:00Z"))).toBe("etravelsim-google-ads-keywords-2026-12-12.csv");
  });
});
