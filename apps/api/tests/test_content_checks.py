"""Content Studio: deterministic fact and SEO checks, and context selection."""

from datetime import date
from decimal import Decimal
from typing import Any

from mos.content import checks
from mos.content.generate import keyword_tokens, query_window, relevant_facts, relevant_queries, trim_kb

FACTS: list[dict[str, Any]] = [
    {"product_title": "Japan eSIM", "destination": "Japan", "status": "active", "data_mb": Decimal(5120),
     "validity_days": 30, "price": Decimal("12.50"), "data_unlimited": False},
    {"product_title": "Japan eSIM", "destination": "Japan", "status": "active", "data_mb": None,
     "validity_days": 7, "price": Decimal("19"), "data_unlimited": True},
    {"product_title": "France eSIM", "destination": "France", "status": "active", "data_mb": Decimal(512),
     "validity_days": 15, "price": Decimal("4"), "data_unlimited": False},
    {"product_title": "Japan eSIM (old)", "destination": "Japan", "status": "archived", "data_mb": Decimal(1024),
     "validity_days": 3, "price": Decimal("2"), "data_unlimited": False},
]  # fmt: skip


def draft(body: str, **kw: Any) -> dict[str, Any]:
    base = {
        "meta_title": "Japan eSIM: plans and prices for your trip",
        "meta_description": "Compare Japan eSIM plans, see what each includes and how to install it before you fly. "
        "Simple steps for travellers in Japan.",
        "slug": "japan-esim-guide",
        "h1": "Japan eSIM guide",
        "body_markdown": body,
        "faq": [{"question": "q1", "answer": "a"}, {"question": "q2", "answer": "a"}, {"question": "q3", "answer": "a"}],
    }  # fmt: skip
    return base | kw


def levels(cs: list[checks.Check]) -> dict[str, str]:
    return {c.id: c.level for c in cs}


def test_numbers_from_facts_pass_and_invented_ones_fail() -> None:
    allowed = checks.allowed_from(FACTS, ["Refunds within 30 days. 99% of orders arrive in 5 minutes."])
    ok = checks.fact_checks(
        draft("Get 5 GB for 30 days at $12.50, or unlimited data for 7 days at US$19."), allowed
    )
    assert all(c.level == "ok" for c in ok), ok

    bad = checks.fact_checks(draft("Get 10GB for 30-day trips at $9.99. Works 100% of the time."), allowed)
    by = {c.id: c for c in bad}
    assert by["facts.data"].level == "error" and by["facts.data"].items == ("10240 MB",)
    assert by["facts.price"].items == ("9.99",)
    assert by["facts.percent"].items == ("100%",) and by["facts.validity"].level == "ok"


def test_gb_and_mb_are_compared_in_the_same_unit() -> None:
    allowed = checks.allowed_from(FACTS, [])
    assert (
        levels(checks.fact_checks(draft("France: 512 MB, Japan: 5GB, also 5120 MB."), allowed))["facts.data"]
        == "ok"
    )
    assert (
        levels(checks.fact_checks(draft("Japan: 1 GB for 3 days."), allowed))["facts.data"] == "ok"
    )  # facts list


def test_unlimited_needs_a_source_and_superlatives_warn() -> None:
    limited = checks.allowed_from(FACTS[2:3], [])
    cs = {
        c.id: c for c in checks.fact_checks(draft("Unlimited data, the cheapest eSIM, guaranteed."), limited)
    }
    assert cs["facts.unlimited"].level == "error"
    assert cs["claims.risky"].level == "warning" and "cheapest" in cs["claims.risky"].items


def test_prices_with_rupee_and_commas() -> None:
    allowed = checks.allowed_from([{"price": Decimal("1499"), "data_mb": None, "validity_days": None}], [])
    assert (
        levels(checks.fact_checks(draft("Just ₹1,499 or Rs. 1499 or INR 1499."), allowed))["facts.price"]
        == "ok"
    )
    assert levels(checks.fact_checks(draft("Now ₹999."), allowed))["facts.price"] == "error"


def test_seo_checks() -> None:
    body = "Japan eSIM plans keep you online.\n\n## One\n\n## Two\n\n## Three\n\n" + "word " * 600
    cs = levels(checks.seo_checks(draft(body), "japan esim"))
    assert set(cs.values()) == {"ok"}, cs
    short = levels(
        checks.seo_checks(draft("No keyword.\n## Only one", slug="Bad Slug", faq=[]), "japan esim")
    )
    assert (
        short["seo.keyword_intro"]
        == short["seo.headings"]
        == short["seo.slug"]
        == short["seo.faq"]
        == "warning"
    )


def test_run_and_blocking() -> None:
    out = checks.run(draft("10 GB"), "japan esim", checks.allowed_from(FACTS, []))
    assert [c["id"] for c in checks.blocking(out)] == ["facts.data"]
    assert isinstance(out[0]["items"], list)


def test_context_selection() -> None:
    assert keyword_tokens("Best eSIM for Japan travel 10 days") == ["japan"]
    hits = relevant_facts(FACTS, "japan esim")
    assert len(hits) == 2 and all(f["status"] == "active" for f in hits)
    assert relevant_facts(FACTS, "best esim") == []  # generic keyword: no product numbers
    rows = [
        {"key": "japan esim", "clicks": 3, "impressions": 900, "position": 6.23},
        {"key": "esim usa", "clicks": 9, "impressions": 5000, "position": 4.0},
        {"key": "esim for japan trip", "clicks": 1, "impressions": 1200, "position": 11.0},
    ]
    assert [q["query"] for q in relevant_queries(rows, "japan esim")] == ["esim for japan trip", "japan esim"]
    assert query_window(date(2026, 12, 12)) == (date(2026, 11, 12), date(2026, 12, 9), date(2026, 10, 15))
    kb = trim_kb([{"body": "x" * 3500}] * 10)
    assert len(kb) == 6 and len(kb[0]["body"]) == 3000
