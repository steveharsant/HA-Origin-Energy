"""Tests for the hourly statistics writer."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from unittest.mock import patch

from homeassistant.components.recorder import Recorder
from homeassistant.components.recorder.statistics import (
    list_statistic_ids,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.components.recorder.common import (
    async_wait_recording_done,
)

from custom_components.origin_energy.api import Agreement, Usage, UsagePoint
from custom_components.origin_energy.statistics import async_update_statistics

START = datetime(2026, 12, 5, 13, tzinfo=UTC)
AGREEMENT = Agreement("10000001", True, START, None)


class FakeClient:
    """Returns one usage point per hour; kWh and cost depend on the hour."""

    def __init__(
        self, missing_from: datetime | None = None, scale: float = 1.0
    ) -> None:
        self.calls: list[tuple[datetime, datetime]] = []
        self.missing_from = missing_from
        self.scale = scale

    async def async_get_usage(self, agreement_id, time_unit, start, end):  # noqa: ANN001
        assert time_unit == "HOURLY"
        self.calls.append((start, end))
        points = []
        hour = start
        while hour < end:
            missing = self.missing_from is not None and hour >= self.missing_from
            points.append(
                UsagePoint(
                    start=hour,
                    end=hour + timedelta(minutes=59, seconds=59),
                    consumed_kwh=None if missing else 1.0 * self.scale,
                    feed_in_kwh=None if missing else 0.5,
                    cost=None if missing else 0.3 * self.scale,
                    usage_cost=None,
                    supply_cost=None,
                    earnings=None,
                )
            )
            hour += timedelta(hours=1)
        return Usage(points=points, last_reading=None)


async def _sums(hass: HomeAssistant, statistic_id: str) -> list[tuple[datetime, float]]:
    await async_wait_recording_done(hass)
    rows = await hass.async_add_executor_job(
        statistics_during_period,
        hass,
        START - timedelta(days=1),
        None,
        {statistic_id},
        "hour",
        None,
        {"sum", "state"},
    )
    return [
        (datetime.fromtimestamp(r["start"], UTC), round(r["sum"], 6))
        for r in rows.get(statistic_id, [])
    ]


async def test_backfill_in_chunks_then_overlap(
    recorder_mock: Recorder, hass: HomeAssistant
) -> None:
    client = FakeClient()
    with patch(
        "custom_components.origin_energy.statistics.HOURLY_CHUNK", timedelta(hours=4)
    ):
        await async_update_statistics(
            hass, client, AGREEMENT, START + timedelta(hours=10)
        )

    assert len(client.calls) == 3
    consumption = await _sums(hass, "origin_energy:grid_consumption")
    assert [s for _, s in consumption] == [float(n) for n in range(1, 11)]
    assert consumption[0][0] == START
    cost = await _sums(hass, "origin_energy:grid_cost")
    assert cost[-1][1] == pytest.approx(3.0)
    # Earnings are missing from Origin here, so they count as zero.
    earnings = await _sums(hass, "origin_energy:feed_in_earnings")
    assert earnings[-1][1] == 0

    ids = await hass.async_add_executor_job(list_statistic_ids, hass)
    meta = {i["statistic_id"]: i for i in ids}
    assert meta["origin_energy:grid_cost"]["statistics_unit_of_measurement"] == "AUD"
    assert meta["origin_energy:grid_feed_in"]["source"] == "origin_energy"

    # Origin revises recent hours: the overlap is written again from the right base.
    revised = FakeClient(scale=2.0)
    with patch(
        "custom_components.origin_energy.statistics.STATISTICS_OVERLAP",
        timedelta(hours=3),
    ):
        await async_update_statistics(
            hass, revised, AGREEMENT, START + timedelta(hours=12)
        )
    assert revised.calls[0][0] == START + timedelta(hours=6)
    consumption = await _sums(hass, "origin_energy:grid_consumption")
    assert [s for _, s in consumption] == [1, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 18]


async def test_stops_at_first_unread_hour(
    recorder_mock: Recorder, hass: HomeAssistant
) -> None:
    client = FakeClient(missing_from=START + timedelta(hours=3))
    await async_update_statistics(hass, client, AGREEMENT, START + timedelta(hours=6))
    consumption = await _sums(hass, "origin_energy:grid_consumption")
    assert [s for _, s in consumption] == [1, 2, 3]


async def test_nothing_to_do_without_reading(
    recorder_mock: Recorder, hass: HomeAssistant
) -> None:
    client = FakeClient()
    await async_update_statistics(hass, client, AGREEMENT, None)
    await async_update_statistics(hass, client, AGREEMENT, START)
    assert client.calls == []
