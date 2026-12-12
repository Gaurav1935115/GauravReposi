"""Deterministic reading of AI answers: brand mentions, position, citations, share of voice."""

from typing import Any

from mos.ai_visibility import analysis as av

COMPETITORS = av.DEFAULT_COMPETITORS["etravelsim"]


def result(text: str, urls: list[str]) -> dict[str, Any]:
    return {
        "model_name": "gpt-4.1-mini-2025-04-14",
        "items": [
            {
                "type": "message",
                "sections": [
                    {
                        "type": "text",
                        "text": text,
                        "annotations": [{"url": u, "title": f"T {i}"} for i, u in enumerate(urls)],
                    }
                ],
            }
        ],
    }


def reading(text: str, urls: list[str] | None = None, **kw: Any) -> av.Reading:
    r = result(text, urls or [])
    return av.read(
        av.answer_text(r),
        av.citations(r),
        brand_name=kw.get("brand_name", "ETravelSim"),
        brand_terms=kw.get("brand_terms", ["eTravel Sim"]),
        brand_domain="etravelsim.com",
        competitors=COMPETITORS,
    )


def test_answer_text_and_citations_are_deduplicated() -> None:
    r = result("Hello", ["https://www.airalo.com/japan", "https://www.airalo.com/japan", "https://x.io"])
    assert av.answer_text(r) == "Hello"
    cites = av.citations(r)
    assert [c["domain"] for c in cites] == ["airalo.com", "x.io"]
    assert av.answer_text({"items": [{"text": "plain"}]}) == "plain"
    assert av.answer_text({}) == "" and av.citations({}) == []


def test_position_is_order_of_first_mention() -> None:
    r = reading(
        "Top picks: **Airalo** for coverage, Holafly for unlimited data, and ETravelSim for price.",
        ["https://shop.etravelsim.com/products/japan", "https://www.holafly.com/esim-japan"],
    )
    assert r.mentioned and r.position == 3
    assert r.brands_in_order == ["Airalo", "Holafly", "ETravelSim"]
    assert r.cited and r.cited_urls == ["https://shop.etravelsim.com/products/japan"]
    assert r.competitors_cited == ["Holafly"]


def test_brand_terms_and_domain_count_as_mentions_case_insensitive() -> None:
    assert reading("Try etravel sim, it's cheap.").position == 1
    assert reading("See etravelsim.com for plans.").mentioned
    assert reading("ETRAVELSIM is fine").mentioned


def test_no_partial_word_matches() -> None:
    r = reading("Nomadic travellers like Sailyx and Airalos. Visit notetravelsim.com.")
    assert not r.mentioned and r.position is None
    assert r.brands_in_order == []
    assert not reading("x", ["https://etravelsim.com.evil.io/a"]).cited


def test_not_mentioned_but_cited() -> None:
    r = reading("Airalo is the usual choice.", ["https://www.etravelsim.com/blogs/japan"])
    assert not r.mentioned and r.position is None and r.cited and r.brands_in_order == ["Airalo"]


def test_summary_and_share_of_voice() -> None:
    rows = [
        {"engine": "chatgpt", "mentioned": True, "cited": True, "position": 1,
         "brands_in_order": ["ETravelSim", "Airalo"]},
        {"engine": "chatgpt", "mentioned": True, "cited": False, "position": 3,
         "brands_in_order": ["Airalo", "Holafly", "ETravelSim"]},
        {"engine": "perplexity", "mentioned": False, "cited": False, "position": None,
         "brands_in_order": ["Airalo"]},
        {"engine": "gemini", "mentioned": False, "cited": False, "position": None,
         "brands_in_order": [], "error": "timeout"},
    ]  # fmt: skip
    s = av.summarise(rows)
    assert [x.engine for x in s] == ["chatgpt", "perplexity"]
    assert (s[0].answers, s[0].mentioned, s[0].cited, s[0].mention_rate, s[0].avg_position) == (
        2, 2, 1, 1.0, 2.0)  # fmt: skip
    assert s[1].mention_rate == 0.0 and s[1].avg_position is None
    v = av.share_of_voice(rows, ["ETravelSim", "Airalo", "Holafly", "Saily"])
    assert [(x["name"], x["answers"], x["first"]) for x in v] == [
        ("Airalo", 3, 2), ("ETravelSim", 2, 1), ("Holafly", 1, 0), ("Saily", 0, 0)]  # fmt: skip
    assert v[0]["share"] == 1.0
    assert av.share_of_voice([], ["X"])[0]["share"] is None
