"""Polls Origin Energy and shares the result with every entity."""

from __future__ import annotations

import asyncio
import calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import Agreement, OriginApiClient, UsagePoint, current_agreement
from .auth import OriginAuthError, OriginError
from .const import DOMAIN, UPDATE_INTERVAL
from .statistics import async_update_statistics

_LOGGER = logging.getLogger(__name__)

type OriginConfigEntry = ConfigEntry[OriginCoordinator]


@dataclass(frozen=True, slots=True)
class BillingCycle:
    """Totals so far for the billing cycle that contains today."""

    start: date
    end: date
    today: date
    consumed_kwh: float | None
    feed_in_kwh: float | None
    cost: float | None
    usage_cost: float | None
    supply_cost: float | None
    earnings: float | None
    # Net cost of the whole days that already have meter data.
    complete_days: int
    complete_days_net: float | None

    @property
    def net(self) -> float | None:
        if self.cost is None:
            return None
        return self.cost - (self.earnings or 0)

    @property
    def length_days(self) -> int:
        return (self.end - self.start).days + 1

    @property
    def days_elapsed(self) -> int:
        return max(0, min((self.today - self.start).days, self.length_days))

    @property
    def days_remaining(self) -> int:
        return max(0, (self.end - self.today).days + 1)

    @property
    def net_per_day(self) -> float | None:
        if self.complete_days_net is None or self.complete_days == 0:
            return None
        return self.complete_days_net / self.complete_days

    @property
    def predicted_net(self) -> float | None:
        per_day = self.net_per_day
        return per_day * self.length_days if per_day is not None else None


@dataclass(frozen=True, slots=True)
class OriginData:
    """One poll of Origin Energy."""

    agreement: Agreement
    cycle: BillingCycle
    last_reading: datetime | None


def _next_monthly(day: date, anchor_day: int) -> date:
    year, month = (day.year + 1, 1) if day.month == 12 else (day.year, day.month + 1)
    return date(year, month, min(anchor_day, calendar.monthrange(year, month)[1]))


def billing_cycle_dates(
    last_bill: UsagePoint | None, agreement_start: date, today: date
) -> tuple[date, date]:
    """Return the first and last day of the billing cycle that contains today.

    Origin's BILLING query only returns bills that were already issued, so the
    current cycle is projected forward from the latest bill.
    """
    if last_bill is None:
        start, length = agreement_start, 0
    else:
        start = last_bill.end.date() + timedelta(days=1)
        length = (last_bill.end.date() - last_bill.start.date()).days + 1
    # Without a bill, assume monthly cycles from the contract start.
    monthly = last_bill is None or 27 <= length <= 32
    anchor_day = start.day

    def following(day: date) -> date:
        if monthly:
            return _next_monthly(day, anchor_day)
        return day + timedelta(days=length)

    while following(start) <= today:
        start = following(start)
    return start, following(start) - timedelta(days=1)


def _total(points: list[UsagePoint], field: str) -> float | None:
    values = [v for p in points if (v := getattr(p, field)) is not None]
    return sum(values) if values else None


def summarise_cycle(
    start: date,
    end: date,
    today: date,
    daily: list[UsagePoint],
    last_reading: datetime | None,
) -> BillingCycle:
    """Add up the daily points that have meter data."""
    if last_reading is None:
        read: list[UsagePoint] = []
        complete: list[UsagePoint] = []
    else:
        read = [p for p in daily if p.start < last_reading]
        complete = [p for p in read if p.end < last_reading]
    complete_cost = _total(complete, "cost")
    return BillingCycle(
        start=start,
        end=end,
        today=today,
        consumed_kwh=_total(read, "consumed_kwh"),
        feed_in_kwh=_total(read, "feed_in_kwh"),
        cost=_total(read, "cost"),
        usage_cost=_total(read, "usage_cost"),
        supply_cost=_total(read, "supply_cost"),
        earnings=_total(read, "earnings"),
        complete_days=len(complete),
        complete_days_net=(
            complete_cost - (_total(complete, "earnings") or 0)
            if complete_cost is not None
            else None
        ),
    )


class OriginCoordinator(DataUpdateCoordinator[OriginData]):
    """Fetches the current billing cycle and keeps the hourly statistics filled."""

    config_entry: OriginConfigEntry

    def __init__(
        self, hass: HomeAssistant, entry: OriginConfigEntry, client: OriginApiClient
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=DOMAIN,
            update_interval=UPDATE_INTERVAL,
        )
        self.client = client
        self._statistics_task: asyncio.Task[None] | None = None

    async def _async_update_data(self) -> OriginData:
        try:
            data = await self._async_fetch()
        except OriginAuthError as err:
            raise ConfigEntryAuthFailed(f"Origin login expired: {err}") from err
        except OriginError as err:
            raise UpdateFailed(f"Error fetching Origin Energy data: {err}") from err
        self._schedule_statistics(data)
        return data

    async def _async_fetch(self) -> OriginData:
        agreement = current_agreement(await self.client.async_get_agreements())
        if agreement is None:
            raise UpdateFailed("The Origin account has no electricity contract")

        now = dt_util.now()
        today = now.date()
        agreement_start = dt_util.as_local(agreement.valid_from)
        bills = await self.client.async_get_usage(
            agreement.agreement_id, "BILLING", agreement_start, now
        )
        start, end = billing_cycle_dates(
            bills.points[-1] if bills.points else None, agreement_start.date(), today
        )
        cycle_start = dt_util.start_of_local_day(start)
        daily = await self.client.async_get_usage(
            agreement.agreement_id, "DAILY", cycle_start, now
        )
        return OriginData(
            agreement=agreement,
            cycle=summarise_cycle(start, end, today, daily.points, daily.last_reading),
            last_reading=daily.last_reading,
        )

    def _schedule_statistics(self, data: OriginData) -> None:
        """Update the hourly statistics in the background.

        The first run back-fills the whole contract, which takes a minute, so it
        must not hold up setup.
        """
        if self._statistics_task is not None and not self._statistics_task.done():
            return
        self._statistics_task = self.config_entry.async_create_background_task(
            self.hass,
            self._async_update_statistics(data),
            name=f"{DOMAIN} statistics",
        )

    async def _async_update_statistics(self, data: OriginData) -> None:
        try:
            await async_update_statistics(
                self.hass, self.client, data.agreement, data.last_reading
            )
        except OriginError as err:
            _LOGGER.warning("Could not update the Origin Energy statistics: %s", err)
