"""Product facts from Shopify product and variant titles.

Shopify has no structured fields for an eSIM plan, so the plan sits in the variant title
("5 GB - 30 Days / Data Only", "Unlimited / 7 Days / 200 Mins / eSIM"). This module reads only what
the title states. A value it can't read stays None and the row says so; nothing is guessed or
filled from another product (CLAUDE.md rule 1). Content generation may quote only these values.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Any, Literal

SimType = Literal["esim", "physical", "other"]

# Channel or campaign tags in product titles; they say where the product is sold, not where it works.
_CHANNEL_TAGS = re.compile(
    r"\s*\((?:phonepe|pos|recharge|reload|tc special|country specific)\)\s*", re.IGNORECASE
)
_DEST_PREFIXES = re.compile(
    r"^(?:truly unlimited data for|travel esim for|international sim for|ws\s*-)\s+", re.IGNORECASE
)
_DEST_SUFFIXES = re.compile(
    r"\s*(?:-?\s*(?:prepaid\s+)?(?:data\s+)?(?:e?sim(?:\s+card)?)(?:\s+recharge|\s+renewal)?)\s*$",
    re.IGNORECASE,
)
_RECHARGE = re.compile(r"\b(?:recharge|reload|renewal|add-on)\b", re.IGNORECASE)
_DATA = re.compile(r"(\d+(?:\.\d+)?)\s*(GB|MB)\b", re.IGNORECASE)
_DAYS = re.compile(r"(\d+)\s*(?:days?|da)\b", re.IGNORECASE)
_WEEKS = re.compile(r"(\d+)\s*weeks?\b", re.IGNORECASE)
_MONTHS = re.compile(r"(\d+)\s*months?\b", re.IGNORECASE)
_UNLIMITED_DATA = re.compile(r"^(?:corp\s*\d*\s*-\s*)?unlimited(?!\s+(?:local|calls|india))\b", re.IGNORECASE)
_DATA_ONLY = re.compile(r"\b(?:data[\s-]only|only data)\b", re.IGNORECASE)
_CALLS = re.compile(r"\bmins?\b|\bminutes\b|\bcalls?\b|unlimited local|uk number|with calls", re.IGNORECASE)


def destination(product_title: str) -> str:
    """Destination as named in the product title, without channel tags and the product type."""
    t = _CHANNEL_TAGS.sub(" ", product_title).strip()
    t = _DEST_PREFIXES.sub("", t)
    t = re.sub(r"\s*-\s*\d+G Data$", "", t, flags=re.IGNORECASE)  # "USA Travel eSIM - 5G Data"
    t = re.sub(r"\s+travel\s+esim$", "", t, flags=re.IGNORECASE)
    # "Global eSIM (60 countries)" -> "Global (60 countries)"
    t = re.sub(r"\s+(?:prepaid\s+)?e?sim(?:\s+card)?(?=\s*\()", "", t, flags=re.IGNORECASE)
    t = _DEST_SUFFIXES.sub("", t).strip(" -")
    return t or product_title.strip()


def product_sim_type(product_title: str) -> SimType:
    if re.search(r"\besim\b", product_title, re.IGNORECASE):
        return "esim"
    if re.search(r"\bsim\b", product_title, re.IGNORECASE):
        return "physical"
    return "other"


@dataclass(frozen=True)
class Plan:
    data_mb: Decimal | None  # allowance in MB (1 GB = 1024 MB); None when unlimited or not stated
    data_unlimited: bool
    data_per_month: bool  # allowance renews monthly ("12 GB per month")
    validity_days: int | None
    validity_months: int | None
    calls: str | None  # call allowance as written, or "Data only"
    sim_type: SimType | None  # only when the variant says so

    @property
    def readable(self) -> Literal["complete", "partial", "unreadable"]:
        has_data = self.data_unlimited or self.data_mb is not None
        has_validity = self.validity_days is not None or self.validity_months is not None
        if has_data and has_validity:
            return "complete"
        return "partial" if has_data or has_validity else "unreadable"


def parse_variant(title: str) -> Plan:
    t = " ".join(title.split())
    segments = [s.strip() for s in t.split("/") if s.strip()]

    data_mb: Decimal | None = None
    per_month = False
    m = _DATA.search(t)
    if m:
        amount = Decimal(m.group(1))
        data_mb = amount * 1024 if m.group(2).upper() == "GB" else amount
        per_month = bool(re.match(r"\s*per month", t[m.end() :], re.IGNORECASE))
    first = re.sub(r"^trial esim\s*", "", segments[0] if segments else "", flags=re.IGNORECASE)
    unlimited = data_mb is None and bool(_UNLIMITED_DATA.search(first))

    days: int | None = None
    months: int | None = None
    if (d := _DAYS.search(t)) is not None:
        days = int(d.group(1))
    elif (w := _WEEKS.search(t)) is not None:
        days = int(w.group(1)) * 7
    elif (mo := _MONTHS.search(t)) is not None:
        months = int(mo.group(1))

    calls: str | None = None
    if _DATA_ONLY.search(t) or re.search(r"no outgoing calls", t, re.IGNORECASE):
        calls = "Data only"
    else:
        found = [s for s in segments if _CALLS.search(s) and not _DATA.fullmatch(s.strip())]
        # "15 GB - 200 minutes": keep only the call part of a mixed segment.
        found = [
            re.sub(r"^.*?\d+(?:\.\d+)?\s*(?:GB|MB)\s*[-+]\s*", "", s, flags=re.IGNORECASE) for s in found
        ]
        found = [re.sub(r"^unlimited\s*-\s*", "", s, flags=re.IGNORECASE) if unlimited else s for s in found]
        found = [re.sub(r"\s*-\s*\d+\s*(?:days?|months?)\b.*$", "", s, flags=re.IGNORECASE) for s in found]
        calls = ", ".join(s for s in found if s) or None

    sim: SimType | None = None
    if re.search(r"physical sim", t, re.IGNORECASE):
        sim = "physical"
    elif re.search(r"\besim\b", t, re.IGNORECASE):
        sim = "esim"
    return Plan(data_mb, unlimited, per_month, days, months, calls, sim)


def data_label(p: Plan) -> str | None:
    if p.data_unlimited:
        return "Unlimited"
    if p.data_mb is None:
        return None
    gb = p.data_mb / 1024
    text = f"{gb.normalize():f} GB" if p.data_mb >= 1024 else f"{p.data_mb.normalize():f} MB"
    return text + (" per month" if p.data_per_month else "")


def validity_label(p: Plan) -> str | None:
    if p.validity_days is not None:
        return f"{p.validity_days} day{'s' if p.validity_days != 1 else ''}"
    if p.validity_months is not None:
        return f"{p.validity_months} month{'s' if p.validity_months != 1 else ''}"
    return None


def facts(rows: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """One fact row per variant: what Shopify says, plus what the titles state."""
    out: list[dict[str, Any]] = []
    for r in rows:
        title = r.get("product_title") or ""
        variant = r.get("variant_title") or ""
        plan = parse_variant(variant)
        out.append(
            {
                "product_id": r["product_id"],
                "variant_id": r["variant_id"],
                "product_title": title,
                "variant_title": variant,
                "handle": r.get("handle"),
                "status": (r.get("product_status") or "").lower() or None,
                "destination": destination(title) if title else None,
                "sim_type": plan.sim_type or product_sim_type(title),
                "recharge": bool(_RECHARGE.search(title)),
                "data": data_label(plan),
                "data_mb": plan.data_mb,
                "data_unlimited": plan.data_unlimited,
                "validity": validity_label(plan),
                "validity_days": plan.validity_days,
                "calls": plan.calls,
                "price": r.get("price"),
                "sku": r.get("sku"),
                "readable": plan.readable,
                "updated_at": r.get("updated_at"),
            }
        )
    return out
