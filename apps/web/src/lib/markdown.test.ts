import { describe, expect, it } from "vitest";
import { inline, markdownToHtml } from "./markdown";

describe("markdownToHtml", () => {
  it("renders headings, paragraphs and lists", () => {
    const html = markdownToHtml("Intro line\nsame para\n\n## Plans\n- 5 GB\n- 10 GB\n\n1. Buy\n2. Scan\n\n# Big");
    expect(html).toBe(
      "<p>Intro line same para</p>\n<h2>Plans</h2>\n<ul><li>5 GB</li><li>10 GB</li></ul>\n<ol><li>Buy</li><li>Scan</li></ol>\n<h2>Big</h2>",
    );
  });

  it("escapes HTML and only links safe URLs", () => {
    expect(markdownToHtml("<script>alert(1)</script>")).toBe("<p>&lt;script&gt;alert(1)&lt;/script&gt;</p>");
    expect(inline("[Japan](/products/japan-esim?x=1&y=2)")).toBe('<a href="/products/japan-esim?x=1&amp;y=2">Japan</a>');
    expect(inline("[x](javascript:alert(1))")).toBe("x)");
    expect(inline("[x](//evil.com)")).toBe("x");
    expect(inline('[x](https://a.com/"onmouseover=)')).toBe('<a href="https://a.com/&quot;onmouseover=">x</a>');
  });

  it("formats bold and italic", () => {
    expect(inline("**Fast** and *simple*")).toBe("<strong>Fast</strong> and <em>simple</em>");
  });
});
