import { describe, expect, it } from "vitest";
import {
  draftToHtml, draftToMarkdown, faqToText, lengthHint, outlineToText, statusLabel, textToFaq, textToOutline, type Draft,
} from "./content";

const DRAFT: Draft = {
  meta_title: 'Japan eSIM "plans"',
  meta_description: "d",
  slug: "japan-esim",
  h1: "Japan eSIM",
  body_markdown: "Intro\n\n## Plans\n- 5 GB",
  faq: [{ question: "Does it <work>?", answer: "Yes." }],
};

describe("content helpers", () => {
  it("round-trips the outline and FAQ text", () => {
    const outline = [{ heading: "Plans", points: ["5 GB", "10 GB"] }, { heading: "Setup", points: [] }];
    expect(textToOutline(outlineToText(outline))).toEqual(outline);
    expect(textToOutline("Loose point\n- a")).toEqual([{ heading: "Loose point", points: ["a"] }]);
    expect(textToFaq(faqToText(DRAFT.faq))).toEqual(DRAFT.faq);
    expect(textToFaq("Q: One\ncontinued\nA: Ans\nmore\n\nQ: Two\nA:")).toEqual([
      { question: "One continued", answer: "Ans more" },
      { question: "Two", answer: "" },
    ]);
  });

  it("exports Markdown and escaped HTML", () => {
    const md = draftToMarkdown(DRAFT);
    expect(md).toContain('title: "Japan eSIM \\"plans\\""');
    expect(md).toContain("# Japan eSIM\n\nIntro");
    expect(md).toContain("### Does it <work>?");
    expect(draftToHtml(DRAFT)).toBe("<p>Intro</p>\n<h2>Plans</h2>\n<ul><li>5 GB</li></ul>\n<h2>FAQ</h2>\n<h3>Does it &lt;work&gt;?</h3>\n<p>Yes.</p>");
  });

  it("labels status and lengths", () => {
    expect(statusLabel({ status: "new", job: "brief" })).toBe("Writing brief…");
    expect(statusLabel({ status: "draft_ready", job: null })).toBe("Draft ready for review");
    expect(lengthHint(20, 30, 60)).toBe("20 characters (aim for 30-60)");
    expect(lengthHint(70, 30, 60)).toBe("70 characters (over 60)");
  });
});
