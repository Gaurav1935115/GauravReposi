"""Knowledge Base product facts: reading plans from Shopify titles without guessing."""

from decimal import Decimal

import pytest

from mos.knowledge.products import data_label, destination, facts, parse_variant, validity_label


@pytest.mark.parametrize(
    ("title", "data", "validity", "calls", "sim", "readable"),
    [
        ("5 GB - 30 Days", "5 GB", "30 days", None, None, "complete"),
        ("Unlimited - 28 Days / Data Only", "Unlimited", "28 days", "Data only", None, "complete"),
        ("Trial eSIM (512 MB - 30 Days) / Data Only", "512 MB", "30 days", "Data only", "esim", "complete"),
        (
            "1 GB - 30 Days / 100 Minutes + UK Number",
            "1 GB",
            "30 days",
            "100 Minutes + UK Number",
            None,
            "complete",
        ),
        ("12 GB per month / 2 months / eSIM", "12 GB per month", "2 months", None, "esim", "complete"),
        (
            "25 GB / Unlimited Local / 200 mins India / 8 weeks / eSIM",
            "25 GB",
            "56 days",
            "Unlimited Local, 200 mins India",
            "esim",
            "complete",
        ),
        ("20 GB - 30 Days / Unlimited / 30 Minutes", "20 GB", "30 days", "30 Minutes", None, "complete"),
        (
            "Unlimited - 100 minutes / 14 days / eSIM",
            "Unlimited",
            "14 days",
            "100 minutes",
            "esim",
            "complete",
        ),
        (
            "15 GB - 200 minutes / 7 Days / Physical SIM",
            "15 GB",
            "7 days",
            "200 minutes",
            "physical",
            "complete",
        ),
        (
            "30 GB + Unlimited Calls - 30 Days / Physical SIM",
            "30 GB",
            "30 days",
            "Unlimited Calls",
            "physical",
            "complete",
        ),
        ("7.5 GB - 10 Days / eSIM", "7.5 GB", "10 days", None, "esim", "complete"),
        # Not stated in the title: left empty, never filled in.
        ("Germany / 15 Days / eSIM", None, "15 days", None, "esim", "partial"),
        (
            "12 GB + Unlimited Local & India Calls",
            "12 GB",
            None,
            "Unlimited Local & India Calls",
            None,
            "partial",
        ),
        ("1", None, None, None, None, "unreadable"),
        ("250k / USA/Canada", None, None, None, None, "unreadable"),
    ],
)
def test_parse_variant(
    title: str, data: str | None, validity: str | None, calls: str | None, sim: str | None, readable: str
) -> None:
    p = parse_variant(title)
    assert (data_label(p), validity_label(p), p.calls, p.sim_type, p.readable) == (
        data,
        validity,
        calls,
        sim,
        readable,
    )


def test_data_is_stored_in_mb() -> None:
    assert parse_variant("2 GB - 30 Days").data_mb == Decimal(2048)
    assert parse_variant("500 MB / 10 Days").data_mb == Decimal(500)
    assert parse_variant("Unlimited - 7 Days").data_mb is None


@pytest.mark.parametrize(
    ("title", "dest"),
    [
        ("Truly Unlimited Data for India", "India"),
        ("Egypt eSIM (Phonepe)", "Egypt"),
        ("Jordan SIM Card (POS)", "Jordan"),
        ("WS - Japan Data eSIM", "Japan"),
        ("Travel eSIM for Europe (Recharge)", "Europe"),
        ("Malaysia eSIM Recharge", "Malaysia"),
        ("USA Travel eSIM - 5G Data", "USA"),
        ("Global eSIM (60 countries)", "Global (60 countries)"),
        ("Philippines Prepaid SIM", "Philippines"),
        ("ICICI Lombard Travel Insurance", "ICICI Lombard Travel Insurance"),
    ],
)
def test_destination(title: str, dest: str) -> None:
    assert destination(title) == dest


def test_facts_rows() -> None:
    [row] = facts(
        [
            {
                "product_id": "1",
                "variant_id": "11",
                "product_title": "Malaysia eSIM Recharge",
                "variant_title": "5 GB - 30 Days",
                "product_status": "ACTIVE",
                "price": Decimal("7.99"),
            }
        ]
    )
    assert row["destination"] == "Malaysia" and row["recharge"] and row["sim_type"] == "esim"
    assert row["status"] == "active" and row["price"] == Decimal("7.99") and row["readable"] == "complete"
