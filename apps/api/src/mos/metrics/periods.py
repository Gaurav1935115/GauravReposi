"""Reporting periods. Ranges are inclusive, in the brand's reporting timezone, and end yesterday by
default: today's warehouse data is partial (GA4 and Google Ads arrive about a day late)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

PeriodKey = Literal["last_7", "last_30", "mtd", "prev_month"]
PERIOD_KEYS: tuple[PeriodKey, ...] = ("last_7", "last_30", "mtd", "prev_month")


@dataclass(frozen=True)
class Range:
    start: date
    end: date

    @property
    def days(self) -> int:
        return (self.end - self.start).days + 1


def period_range(key: PeriodKey, today: date) -> tuple[Range, Range]:
    """(current, comparison). Rolling windows compare with the window just before; month-based
    periods compare with the same days of the previous month."""
    end = today - timedelta(days=1)
    if key in ("last_7", "last_30"):
        n = 7 if key == "last_7" else 30
        cur = Range(end - timedelta(days=n - 1), end)
        prev_end = cur.start - timedelta(days=1)
        return cur, Range(prev_end - timedelta(days=n - 1), prev_end)
    if key == "mtd":
        start = end.replace(day=1)
        cur = Range(start, end)
        prev_month_end = start - timedelta(days=1)
        prev_start = prev_month_end.replace(day=1)
        prev_end = min(prev_start + timedelta(days=cur.days - 1), prev_month_end)
        return cur, Range(prev_start, prev_end)
    # prev_month: the last complete month, compared with the month before it.
    this_month = today.replace(day=1)
    cur_end = this_month - timedelta(days=1)
    cur = Range(cur_end.replace(day=1), cur_end)
    prev_end = cur.start - timedelta(days=1)
    return cur, Range(prev_end.replace(day=1), prev_end)
