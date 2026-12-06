"""Origin Energy GraphQL client."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import logging
from typing import Any, Literal
import uuid

import aiohttp

from .auth import OriginAuth, OriginAuthError, OriginConnectionError, OriginError
from .const import GRAPHQL_URL, WEB_ORIGIN

_LOGGER = logging.getLogger(__name__)

REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=60)

TimeUnit = Literal["BILLING", "MONTHLY", "DAILY", "HOURLY"]

AGREEMENTS_QUERY = """
query OriginAgreements {
  viewer { kraken { services(type: ELECTRICITY) {
    ... on ElectricityService { agreementId active validFrom validTo }
  } } }
}
"""

USAGE_QUERY = """
query OriginUsage($agreementId: String!, $timeUnit: UsageTimeUnit!,
                  $startDate: DateTime!, $endDate: DateTime!) {
  viewer { kraken { service(type: ELECTRICITY, agreementId: $agreementId) {
    ... on ElectricityService {
      usage(timeUnit: $timeUnit, startDate: $startDate, endDate: $endDate,
            orderBy: START_DATE_ASC) {
        lastReadingDate
        dataPoints {
          startDate endDate totalConsumedEnergy totalFeedInEnergy
          totalCost usageCost supplyCost totalEarnings
        }
      }
    }
  } } }
}
"""


class OriginApiError(OriginError):
    """Origin's API answered with an error."""


@dataclass(frozen=True, slots=True)
class Agreement:
    """One electricity contract. Origin issues a new one at each renewal."""

    agreement_id: str
    active: bool
    valid_from: datetime
    valid_to: datetime | None


@dataclass(frozen=True, slots=True)
class UsagePoint:
    """Usage for one period. Energy in kWh, money in AUD."""

    start: datetime
    end: datetime
    consumed_kwh: float | None
    feed_in_kwh: float | None
    cost: float | None
    usage_cost: float | None
    supply_cost: float | None
    earnings: float | None


@dataclass(frozen=True, slots=True)
class Usage:
    """Usage periods and the time of the latest meter reading."""

    points: list[UsagePoint]
    last_reading: datetime | None


def _datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def _scaled(value: float | int | None, divisor: int) -> float | None:
    return value / divisor if value is not None else None


def _parse_point(raw: dict[str, Any]) -> UsagePoint:
    # Origin reports energy in Wh and money in cents.
    return UsagePoint(
        start=datetime.fromisoformat(raw["startDate"]),
        end=datetime.fromisoformat(raw["endDate"]),
        consumed_kwh=_scaled(raw.get("totalConsumedEnergy"), 1000),
        feed_in_kwh=_scaled(raw.get("totalFeedInEnergy"), 1000),
        cost=_scaled(raw.get("totalCost"), 100),
        usage_cost=_scaled(raw.get("usageCost"), 100),
        supply_cost=_scaled(raw.get("supplyCost"), 100),
        earnings=_scaled(raw.get("totalEarnings"), 100),
    )


class OriginApiClient:
    """Reads electricity contracts and usage from Origin."""

    def __init__(self, session: aiohttp.ClientSession, auth: OriginAuth) -> None:
        self._session = session
        self._auth = auth

    async def _graphql(
        self, operation: str, query: str, variables: dict[str, Any]
    ) -> dict[str, Any]:
        for attempt in (1, 2):
            token = await self._auth.async_get_access_token()
            try:
                async with self._session.post(
                    GRAPHQL_URL,
                    json={
                        "operationName": operation,
                        "query": query,
                        "variables": variables,
                    },
                    headers={
                        "Authorization": f"Bearer {token}",
                        "Origin": WEB_ORIGIN,
                        "Referer": f"{WEB_ORIGIN}/",
                        "x-od-trace-id": str(uuid.uuid4()),
                    },
                    timeout=REQUEST_TIMEOUT,
                ) as resp:
                    if resp.status == 401 and attempt == 1:
                        self._auth.invalidate()
                        continue
                    if resp.status == 401:
                        raise OriginAuthError("Origin rejected the access token")
                    try:
                        body: dict[str, Any] = await resp.json(content_type=None)
                    except ValueError as err:
                        raise OriginConnectionError(
                            f"Origin answered HTTP {resp.status} without JSON"
                        ) from err
            except (aiohttp.ClientError, TimeoutError) as err:
                raise OriginConnectionError(f"Cannot reach Origin: {err}") from err
            if body.get("errors"):
                messages = "; ".join(
                    f"{e.get('message')} ({e.get('extensions', {}).get('code')})"
                    for e in body["errors"]
                )
                raise OriginApiError(f"{operation} failed: {messages}")
            if resp.status >= 400 or "data" not in body:
                raise OriginConnectionError(f"Origin answered HTTP {resp.status}")
            data: dict[str, Any] = body["data"]
            return data
        raise OriginAuthError("Origin rejected the access token")  # pragma: no cover

    async def async_get_agreements(self) -> list[Agreement]:
        """Return the account's electricity contracts."""
        data = await self._graphql("OriginAgreements", AGREEMENTS_QUERY, {})
        services = data["viewer"]["kraken"]["services"] or []
        return [
            Agreement(
                agreement_id=str(s["agreementId"]),
                active=bool(s.get("active")),
                valid_from=datetime.fromisoformat(s["validFrom"]),
                valid_to=_datetime(s.get("validTo")),
            )
            for s in services
            if s and s.get("agreementId")
        ]

    async def async_get_usage(
        self, agreement_id: str, time_unit: TimeUnit, start: datetime, end: datetime
    ) -> Usage:
        """Return usage between two aware datetimes."""
        data = await self._graphql(
            "OriginUsage",
            USAGE_QUERY,
            {
                "agreementId": agreement_id,
                "timeUnit": time_unit,
                "startDate": start.isoformat(timespec="seconds"),
                "endDate": end.isoformat(timespec="seconds"),
            },
        )
        service = data["viewer"]["kraken"]["service"]
        if service is None:
            raise OriginApiError(f"Agreement {agreement_id} was not found")
        usage = service["usage"]
        return Usage(
            points=[_parse_point(p) for p in usage.get("dataPoints") or []],
            last_reading=_datetime(usage.get("lastReadingDate")),
        )


def current_agreement(agreements: list[Agreement]) -> Agreement | None:
    """Pick the active contract, or the newest one if none is marked active."""
    active = [a for a in agreements if a.active]
    pool = active or agreements
    return max(pool, key=lambda a: a.valid_from) if pool else None
