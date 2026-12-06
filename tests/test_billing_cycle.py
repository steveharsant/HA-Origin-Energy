"""Tests for the billing cycle calculations."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from custom_components.origin_energy.api import UsagePoint
from custom_components.origin_energy.coordinator import (
    billing_cycle_dates,
    summarise_cycle,
)

AEDT = timezone(timedelta(hours=11))


def bill(start: date, end: date) -> UsagePoint:
    return UsagePoint(
        start=datetime(start.year, start.month, start.day, tzinfo=AEDT),
        end=datetime(end.year, end.month, end.day, 23, 59, 59, tzinfo=AEDT),
        consumed_kwh=None,
        feed_in_kwh=None,
        cost=None,
        usage_cost=None,
        supply_cost=None,
        earnings=None,
    )


@pytest.mark.parametrize(
    ("last_bill", "today", "expected"),
    [
        # Latest issued bill ended 4 Nov; the 5 Nov cycle is not billed yet.
        (
            bill(date(2026, 10, 5), date(2026, 11, 4)),
            date(2026, 12, 7),
            (date(2026, 12, 5), date(2027, 1, 4)),
        ),
        (
            bill(date(2026, 10, 5), date(2026, 11, 4)),
            date(2026, 11, 20),
            (date(2026, 11, 5), date(2026, 12, 4)),
        ),
        # Monthly anchor on the 31st clamps to short months.
        (
            bill(date(2026, 12, 31), date(2027, 1, 30)),
            date(2027, 2, 10),
            (date(2027, 1, 31), date(2027, 2, 27)),
        ),
        # Quarterly bills step by their own length.
        (
            bill(date(2026, 1, 1), date(2026, 3, 31)),
            date(2026, 8, 1),
            (date(2026, 6, 30), date(2026, 9, 27)),
        ),
    ],
)
def test_billing_cycle_dates(
    last_bill: UsagePoint, today: date, expected: tuple[date, date]
) -> None:
    assert billing_cycle_dates(last_bill, date(2026, 3, 12), today) == expected


def test_billing_cycle_without_bills_uses_contract_start() -> None:
    assert billing_cycle_dates(None, date(2026, 3, 12), date(2026, 5, 1)) == (
        date(2026, 4, 12),
        date(2026, 5, 11),
    )


def day(d: int, cost: float | None, earnings: float | None = 1.0) -> UsagePoint:
    return UsagePoint(
        start=datetime(2026, 12, d, tzinfo=AEDT),
        end=datetime(2026, 12, d, 23, 59, 59, 999000, tzinfo=AEDT),
        consumed_kwh=None if cost is None else 2.0,
        feed_in_kwh=None if cost is None else 10.0,
        cost=cost,
        usage_cost=None if cost is None else cost - 2,
        supply_cost=None if cost is None else 2.0,
        earnings=earnings,
    )


def test_summarise_cycle_only_counts_read_data() -> None:
    last_reading = datetime(2026, 12, 7, 1, tzinfo=AEDT)
    cycle = summarise_cycle(
        date(2026, 12, 5),
        date(2027, 1, 4),
        date(2026, 12, 7),
        [day(5, 3.0), day(6, 4.0), day(7, 0.5, 0.0), day(8, None, None)],
        last_reading,
    )
    assert cycle.cost == pytest.approx(7.5)
    assert cycle.earnings == pytest.approx(2.0)
    assert cycle.net == pytest.approx(5.5)
    assert cycle.complete_days == 2
    assert cycle.net_per_day == pytest.approx(2.5)
    assert cycle.predicted_net == pytest.approx(2.5 * 31)
    assert cycle.days_elapsed == 2
    assert cycle.days_remaining == 29


def test_summarise_cycle_without_reading() -> None:
    cycle = summarise_cycle(
        date(2026, 12, 5), date(2027, 1, 4), date(2026, 12, 5), [day(5, 3.0)], None
    )
    assert cycle.cost is None
    assert cycle.net is None
    assert cycle.net_per_day is None
    assert cycle.predicted_net is None
