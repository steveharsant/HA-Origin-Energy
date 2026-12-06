"""Hourly long-term statistics from Origin's meter data.

Origin's meter data arrives one to two days late. Sensors cannot record past
hours, so the integration writes external statistics with the real hour of
each reading. The Energy dashboard reads cost and feed-in earnings from them.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
import logging

from homeassistant.components.recorder.models import (
    StatisticData,
    StatisticMeanType,
    StatisticMetaData,
)
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.recorder import get_instance

from .api import Agreement, OriginApiClient, UsagePoint
from .const import DOMAIN, HOURLY_CHUNK, STATISTICS_OVERLAP

_LOGGER = logging.getLogger(__name__)

CURRENCY = "AUD"


@dataclass(frozen=True, slots=True)
class HourlyStatistic:
    statistic_id: str
    name: str
    unit: str
    unit_class: str | None
    field: str


HOURLY_STATISTICS: tuple[HourlyStatistic, ...] = (
    HourlyStatistic(
        f"{DOMAIN}:grid_consumption",
        "Origin grid consumption",
        UnitOfEnergy.KILO_WATT_HOUR,
        "energy",
        "consumed_kwh",
    ),
    HourlyStatistic(
        f"{DOMAIN}:grid_feed_in",
        "Origin grid feed-in",
        UnitOfEnergy.KILO_WATT_HOUR,
        "energy",
        "feed_in_kwh",
    ),
    HourlyStatistic(f"{DOMAIN}:grid_cost", "Origin grid cost", CURRENCY, None, "cost"),
    HourlyStatistic(
        f"{DOMAIN}:feed_in_earnings",
        "Origin feed-in earnings",
        CURRENCY,
        None,
        "earnings",
    ),
)
# All statistics are written together, so one of them marks the progress.
PROGRESS_STATISTIC = HOURLY_STATISTICS[0].statistic_id


def _metadata(stat: HourlyStatistic) -> StatisticMetaData:
    return StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        name=stat.name,
        source=DOMAIN,
        statistic_id=stat.statistic_id,
        unit_class=stat.unit_class,
        unit_of_measurement=stat.unit,
    )


def _floor_hour(value: datetime) -> datetime:
    return value.astimezone(UTC).replace(minute=0, second=0, microsecond=0)


async def _async_window(
    hass: HomeAssistant, agreement: Agreement
) -> tuple[datetime, dict[str, float]]:
    """Return where to start fetching and each statistic's sum before that hour."""
    recorder = get_instance(hass)
    last = await recorder.async_add_executor_job(
        get_last_statistics, hass, 1, PROGRESS_STATISTIC, True, {"sum"}
    )
    if not last.get(PROGRESS_STATISTIC):
        return _floor_hour(agreement.valid_from), {
            s.statistic_id: 0.0 for s in HOURLY_STATISTICS
        }

    last_start = datetime.fromtimestamp(last[PROGRESS_STATISTIC][0]["start"], UTC)
    start = max(last_start - STATISTICS_OVERLAP, _floor_hour(agreement.valid_from))
    ids = {s.statistic_id for s in HOURLY_STATISTICS}
    before = await recorder.async_add_executor_job(
        statistics_during_period,
        hass,
        start - timedelta(hours=1),
        start,
        ids,
        "hour",
        None,
        {"sum"},
    )
    found = {sid: rows[-1].get("sum") for sid, rows in before.items() if rows}
    if set(found) == ids and all(v is not None for v in found.values()):
        return start, {sid: float(v or 0.0) for sid, v in found.items()}

    # No row just before the overlap (for example, a new contract or a gap):
    # continue after the last hour instead of rewriting history.
    sums: dict[str, float] = {}
    for sid in ids:
        rows = await recorder.async_add_executor_job(
            get_last_statistics, hass, 1, sid, True, {"sum"}
        )
        sums[sid] = float((rows.get(sid) or [{"sum": 0.0}])[0]["sum"] or 0.0)
    return last_start + timedelta(hours=1), sums


async def _async_fetch_hours(
    client: OriginApiClient, agreement_id: str, start: datetime, end: datetime
) -> list[UsagePoint]:
    points: dict[datetime, UsagePoint] = {}
    chunk_start = start
    while chunk_start < end:
        chunk_end = min(chunk_start + HOURLY_CHUNK, end)
        usage = await client.async_get_usage(
            agreement_id, "HOURLY", chunk_start, chunk_end - timedelta(seconds=1)
        )
        for point in usage.points:
            hour = point.start.astimezone(UTC)
            if start <= hour < end:
                points[hour] = point
        chunk_start = chunk_end
    return [points[hour] for hour in sorted(points)]


async def async_update_statistics(
    hass: HomeAssistant,
    client: OriginApiClient,
    agreement: Agreement,
    last_reading: datetime | None,
) -> None:
    """Write every hour that has meter data and is not stored yet."""
    if last_reading is None:
        return
    end = _floor_hour(last_reading)
    start, sums = await _async_window(hass, agreement)
    if start >= end:
        return

    points = await _async_fetch_hours(client, agreement.agreement_id, start, end)
    rows: dict[str, list[StatisticData]] = {
        s.statistic_id: [] for s in HOURLY_STATISTICS
    }
    for point in points:
        hour = point.start.astimezone(UTC)
        # Stop at the first hour without a reading; a later poll fetches it again.
        if point.consumed_kwh is None:
            break
        for stat in HOURLY_STATISTICS:
            value = getattr(point, stat.field) or 0.0
            sums[stat.statistic_id] += value
            rows[stat.statistic_id].append(
                StatisticData(start=hour, state=value, sum=sums[stat.statistic_id])
            )

    for stat in HOURLY_STATISTICS:
        if rows[stat.statistic_id]:
            async_add_external_statistics(
                hass, _metadata(stat), rows[stat.statistic_id]
            )
    _LOGGER.debug(
        "Wrote %d hours of Origin statistics from %s",
        len(rows[PROGRESS_STATISTIC]),
        start,
    )
