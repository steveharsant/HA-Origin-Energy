"""
Origin Energy - GraphQL API client
Fetches electricity usage data using the authenticated OriginAuthClient.
"""

from __future__ import annotations

import uuid
import requests
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Any

from origin_auth import OriginAuthClient


GRAPHQL_URL = "https://api.rx.originenergy.com.au/v1/gateway/graphql"

USAGE_QUERY = """
query AccountUsageQuery($agreementId: String!, $type: ServiceType!, $timeUnit: UsageTimeUnit!, $startDate: DateTime!, $endDate: DateTime!, $electricityRateFilter: ElectricityRateFilter) {
  viewer {
    kraken {
      service(type: $type, agreementId: $agreementId) {
        ... on ElectricityService {
          product {
            rates(filter: $electricityRateFilter) {
              ... on ElectricityRate {
                stepStart
                stepEnd
                __typename
              }
              __typename
            }
            __typename
          }
          usage(
            timeUnit: $timeUnit
            startDate: $startDate
            endDate: $endDate
            orderBy: START_DATE_ASC
          ) {
            hasMissingCosts
            type
            timeUnit
            hasFeedIn
            hasNext
            hasPrevious
            lastReadingDate
            unitsOfMeasure {
              totalCost
              usageCost
              supplyCost
              totalConsumedEnergy
              totalEarnings
              totalFeedInEnergy
              __typename
            }
            dataPoints {
              type
              startDate
              endDate
              totalConsumedEnergy
              totalCost
              usageCost
              supplyCost
              totalEarnings
              totalFeedInEnergy
              __typename
            }
            __typename
          }
          __typename
        }
        ... on GasService {
          usage(
            timeUnit: $timeUnit
            startDate: $startDate
            endDate: $endDate
            orderBy: START_DATE_ASC
          ) {
            hasMissingCosts
            type
            timeUnit
            hasFeedIn
            hasNext
            hasPrevious
            unitsOfMeasure {
              totalCost
              usageCost
              supplyCost
              totalConsumedEnergy
              __typename
            }
            dataPoints {
              type
              startDate
              endDate
              totalConsumedEnergy
              totalCost
              usageCost
              supplyCost
              __typename
            }
            __typename
          }
          __typename
        }
        ... on EmbeddedHotWaterService {
          usage(
            timeUnit: $timeUnit
            startDate: $startDate
            endDate: $endDate
            orderBy: START_DATE_ASC
          ) {
            hasMissingCosts
            type
            timeUnit
            hasFeedIn
            hasNext
            hasPrevious
            unitsOfMeasure {
              totalCost
              usageCost
              supplyCost
              totalConsumedEnergy
              __typename
            }
            dataPoints {
              type
              startDate
              endDate
              totalConsumedEnergy
              totalCost
              usageCost
              supplyCost
              __typename
            }
            __typename
          }
          __typename
        }
        ... on EmbeddedElectricityService {
          usage(
            timeUnit: $timeUnit
            startDate: $startDate
            endDate: $endDate
            orderBy: START_DATE_ASC
          ) {
            hasMissingCosts
            type
            timeUnit
            hasFeedIn
            hasNext
            hasPrevious
            lastReadingDate
            unitsOfMeasure {
              totalCost
              usageCost
              supplyCost
              totalConsumedEnergy
              totalEarnings
              totalFeedInEnergy
              __typename
            }
            dataPoints {
              type
              startDate
              endDate
              totalConsumedEnergy
              totalCost
              usageCost
              supplyCost
              totalEarnings
              totalFeedInEnergy
              __typename
            }
            __typename
          }
          __typename
        }
        __typename
      }
      __typename
    }
    __typename
  }
}
"""



# ---------------------------------------------------------------------------
# Data classes
# ---------------------------------------------------------------------------

@dataclass
class UsageDataPoint:
    start_date:            str
    end_date:              str
    total_consumed_energy: float | None
    total_cost:            float | None
    usage_cost:            float | None
    supply_cost:           float | None
    total_earnings:        float | None
    total_feed_in_energy:  float | None


@dataclass
class UsageSummary:
    total_cost:            float | None
    usage_cost:            float | None
    supply_cost:           float | None
    total_consumed_energy: float | None
    total_earnings:        float | None
    total_feed_in_energy:  float | None
    has_feed_in:           bool
    has_missing_costs:     bool
    last_reading_date:     str | None
    data_points:           list[UsageDataPoint]


@dataclass
class CurrentBillingPeriod:
    start_date:            str
    end_date:              str
    days_elapsed:          int
    days_remaining:        int
    total_consumed_energy: float | None
    total_cost:            float | None
    usage_cost:            float | None
    supply_cost:           float | None
    total_feed_in_energy:  float | None
    total_earnings:        float | None
    last_reading_date:     str | None

    @property
    def estimated_net_bill(self) -> float | None:
        """Total cost minus feed-in earnings. Treats missing earnings as zero."""
        if self.total_cost is None:
            return None
        return round(self.total_cost - (self.total_earnings or 0), 2)

    @property
    def cost_per_day(self) -> float | None:
        """Average daily net cost based on days elapsed so far."""
        if self.estimated_net_bill is None or self.days_elapsed == 0:
            return None
        return round(self.estimated_net_bill / self.days_elapsed, 2)

    @property
    def predicted_bill(self) -> float | None:
        """Projected total bill for the full cycle based on cost_per_day."""
        if self.cost_per_day is None:
            return None
        total_days = self.days_elapsed + self.days_remaining
        return round(self.cost_per_day * total_days, 2)


@dataclass
class DailyUsageSummary:
    date:                  str
    total_consumed_energy: float | None
    total_cost:            float | None
    usage_cost:            float | None
    supply_cost:           float | None
    total_feed_in_energy:  float | None
    total_earnings:        float | None

    @property
    def estimated_net_bill(self) -> float | None:
        """Total cost minus feed-in earnings. Treats missing earnings as zero."""
        if self.total_cost is None:
            return None
        return round(self.total_cost - (self.total_earnings or 0), 2)


@dataclass
class HourlyUsageSummary:
    datetime:              str
    total_consumed_energy: float | None
    total_cost:            float | None
    usage_cost:            float | None
    supply_cost:           float | None
    total_feed_in_energy:  float | None
    total_earnings:        float | None

    @property
    def estimated_net_bill(self) -> float | None:
        """Total cost minus feed-in earnings. Treats missing earnings as zero."""
        if self.total_cost is None:
            return None
        return round(self.total_cost - (self.total_earnings or 0), 2)


@dataclass
class MonthlyUsageSummary:
    month:                 str   # YYYY-MM
    total_consumed_energy: float | None
    total_cost:            float | None
    usage_cost:            float | None
    supply_cost:           float | None
    total_feed_in_energy:  float | None
    total_earnings:        float | None

    @property
    def estimated_net_bill(self) -> float | None:
        """Total cost minus feed-in earnings. Treats missing earnings as zero."""
        if self.total_cost is None:
            return None
        return round(self.total_cost - (self.total_earnings or 0), 2)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _wh_to_kwh(value: float | None) -> float | None:
    return round(value / 1000, 3) if value is not None else None

def _cents_to_dollars(value: float | None) -> float | None:
    return round(value / 100, 2) if value is not None else None

def _parse_data_point(raw: dict[str, Any]) -> UsageDataPoint:
    return UsageDataPoint(
        start_date=raw["startDate"],
        end_date=raw["endDate"],
        total_consumed_energy=_wh_to_kwh(raw.get("totalConsumedEnergy")),
        total_cost=_cents_to_dollars(raw.get("totalCost")),
        usage_cost=_cents_to_dollars(raw.get("usageCost")),
        supply_cost=_cents_to_dollars(raw.get("supplyCost")),
        total_earnings=_cents_to_dollars(raw.get("totalEarnings")),
        total_feed_in_energy=_wh_to_kwh(raw.get("totalFeedInEnergy")),
    )


def _sum_field(data_points: list[UsageDataPoint], field: str) -> float | None:
    """Sum a field across all data points, returning None if all values are None."""
    values = [getattr(dp, field) for dp in data_points if getattr(dp, field) is not None]
    return round(sum(values), 2) if values else None

def _parse_usage(raw: dict[str, Any]) -> UsageSummary:
    # unitsOfMeasure contains unit type labels (e.g. "CENT", "WATT_HOUR"), not values
    # so we derive totals by summing across data points instead
    data_points = [_parse_data_point(dp) for dp in raw.get("dataPoints", [])]
    return UsageSummary(
        total_cost=_sum_field(data_points, "total_cost"),
        usage_cost=_sum_field(data_points, "usage_cost"),
        supply_cost=_sum_field(data_points, "supply_cost"),
        total_consumed_energy=_sum_field(data_points, "total_consumed_energy"),
        total_earnings=_sum_field(data_points, "total_earnings"),
        total_feed_in_energy=_sum_field(data_points, "total_feed_in_energy"),
        has_feed_in=raw.get("hasFeedIn", False),
        has_missing_costs=raw.get("hasMissingCosts", False),
        last_reading_date=raw.get("lastReadingDate"),
        data_points=data_points,
    )


# ---------------------------------------------------------------------------
# API client
# ---------------------------------------------------------------------------

class OriginApiClient:
    """
    Wraps the Origin Energy GraphQL API.

    Delegates all auth concerns to OriginAuthClient — this class only
    needs to know about queries and data shapes.

    Usage:
        auth   = OriginAuthClient("you@example.com", "password")
        client = OriginApiClient(auth, agreement_id="19861832")
        usage  = client.get_electricity_usage()
    """

    def __init__(self, auth: OriginAuthClient, agreement_id: str) -> None:
        self._auth         = auth
        self._agreement_id = agreement_id

    def _graphql(self, query: str, variables: dict[str, Any], operation_name: str = "AccountUsageQuery") -> dict[str, Any]:
        """Execute a GraphQL query and return the data payload."""
        response = requests.post(
            GRAPHQL_URL,
            json={"operationName": operation_name, "query": query, "variables": variables},
            headers={
                **self._auth.auth_headers(),
                "Content-Type":    "application/json",
                "Accept":          "*/*",
                "Origin":          "https://www.originenergy.com.au",
                "Referer":         "https://www.originenergy.com.au/",
                "x-od-trace-id":   str(uuid.uuid4()),
            },
        )
        if not response.ok:
            raise RuntimeError(
                f"HTTP {response.status_code} from GraphQL endpoint: {response.text[:500]}"
            )
        body = response.json()
        if "errors" in body:
            raise RuntimeError(f"GraphQL errors: {body['errors']}")
        return body["data"]

    def get_electricity_usage(
        self,
        time_unit: str = "BILLING",
        days_back: int = 365,
    ) -> UsageSummary:
        """
        Fetch electricity usage data.

        Args:
            time_unit: Aggregation period — BILLING or HOURLY.
            days_back: How many days of history to request.
        """
        now   = datetime.now(timezone.utc)
        start = now - timedelta(days=days_back)

        # Ensure start is always before end (minimum 1 day window)
        if start.date() >= now.date():
            start = now - timedelta(days=1)

        variables = {
            "agreementId": self._agreement_id,
            "type":        "ELECTRICITY",
            "timeUnit":    time_unit,
            "startDate":   start.strftime("%Y-%m-%dT00:00:00+10:00"),
            "endDate":     now.strftime("%Y-%m-%dT23:59:59+10:00"),
        }
        variables["electricityRateFilter"] = {"active_equal": True}

        data  = self._graphql(USAGE_QUERY, variables)
        usage = data["viewer"]["kraken"]["service"]["usage"]
        return _parse_usage(usage)


    def get_daily_usage(self, days_back: int = 7) -> list[DailyUsageSummary]:
        """
        Fetch per-day usage by querying HOURLY data and summing into daily buckets.

        The API has no native DAY granularity — HOURLY is the finest available,
        so we aggregate hourly data points into daily summaries client-side.

        Args:
            days_back: How many days of history to return (default: 7).
        """
        hourly = self.get_electricity_usage(time_unit="HOURLY", days_back=days_back)

        # Group hourly data points by date (YYYY-MM-DD) and sum each field
        buckets: dict[str, list[UsageDataPoint]] = {}
        for dp in hourly.data_points:
            date_key = dp.start_date[:10]
            buckets.setdefault(date_key, []).append(dp)

        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return [
            DailyUsageSummary(
                date=date_key,
                total_consumed_energy=_sum_field(points, "total_consumed_energy"),
                total_cost=_sum_field(points, "total_cost"),
                usage_cost=_sum_field(points, "usage_cost"),
                supply_cost=_sum_field(points, "supply_cost"),
                total_feed_in_energy=_sum_field(points, "total_feed_in_energy"),
                total_earnings=_sum_field(points, "total_earnings"),
            )
            for date_key, points in sorted(buckets.items())
            if date_key < today
        ]

    def get_hourly_usage(self, days_back: int = 1) -> list[HourlyUsageSummary]:
        """
        Fetch per-hour usage for the given number of days.

        Args:
            days_back: How many days of hourly data to return (default: 1 = today).
        """
        raw = self.get_electricity_usage(time_unit="HOURLY", days_back=days_back)
        today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
        return [
            HourlyUsageSummary(
                datetime=dp.start_date,
                total_consumed_energy=dp.total_consumed_energy,
                total_cost=dp.total_cost,
                usage_cost=dp.usage_cost,
                supply_cost=dp.supply_cost,
                total_feed_in_energy=dp.total_feed_in_energy,
                total_earnings=dp.total_earnings,
            )
            for dp in raw.data_points
            if dp.start_date[:10] < today
        ]

    def get_monthly_usage(self, months_back: int = 12) -> list[MonthlyUsageSummary]:
        """
        Fetch per-month usage by grouping BILLING data points into monthly buckets.

        Args:
            months_back: How many months of history to return (default: 12).
        """
        days_back = months_back * 31
        raw = self.get_electricity_usage(time_unit="BILLING", days_back=days_back)

        # Group billing data points by month (YYYY-MM) and sum each field
        buckets: dict[str, list[UsageDataPoint]] = {}
        for dp in raw.data_points:
            month_key = dp.start_date[:7]
            buckets.setdefault(month_key, []).append(dp)

        return [
            MonthlyUsageSummary(
                month=month_key,
                total_consumed_energy=_sum_field(points, "total_consumed_energy"),
                total_cost=_sum_field(points, "total_cost"),
                usage_cost=_sum_field(points, "usage_cost"),
                supply_cost=_sum_field(points, "supply_cost"),
                total_feed_in_energy=_sum_field(points, "total_feed_in_energy"),
                total_earnings=_sum_field(points, "total_earnings"),
            )
            for month_key, points in sorted(buckets.items())
        ]

    def get_current_billing_period(self) -> CurrentBillingPeriod:
        """
        Fetch the current in-progress billing period.

        Requests two billing periods (current + previous as buffer) and
        returns the most recent data point, enriched with days elapsed
        and days remaining in the billing cycle.
        """
        usage = self.get_electricity_usage(time_unit="BILLING", days_back=90)

        if not usage.data_points:
            raise RuntimeError("No billing period data returned from API")

        # The last data point is always the most recent completed or in-progress period
        last = usage.data_points[-1]

        last_end = datetime.fromisoformat(last.end_date)
        now      = datetime.now(last_end.tzinfo)

        # If the last billing period has already ended, the new cycle has started —
        # fetch daily data from the new cycle start date to get running totals
        if last_end.date() < now.date():
            # Use the second-to-last period to calculate cycle length, as the
            # most recent period may be short (partial). Fall back to 30 days.
            if len(usage.data_points) >= 2:
                second_last = usage.data_points[-2]
                prev_start  = datetime.fromisoformat(second_last.start_date)
                prev_end    = datetime.fromisoformat(second_last.end_date)
                cycle_days  = (prev_end - prev_start).days + 1
            else:
                cycle_days = 30
            start = last_end + timedelta(days=1)
            end   = start + timedelta(days=cycle_days - 1)

            # Query hourly data from cycle start to today and sum for running totals
            # HOURLY is the finest granularity this API supports for sub-billing queries
            days_since_start = max(2, (now.date() - start.date()).days + 1)
            hourly = self.get_electricity_usage(
                time_unit="HOURLY",
                days_back=days_since_start,
            )

            return CurrentBillingPeriod(
                start_date=start.isoformat(),
                end_date=end.isoformat(),
                days_elapsed=max(0, (now.date() - start.date()).days),
                days_remaining=max(0, (end.date() - now.date()).days - 1),
                total_consumed_energy=_sum_field(hourly.data_points, "total_consumed_energy"),
                total_cost=_sum_field(hourly.data_points, "total_cost"),
                usage_cost=_sum_field(hourly.data_points, "usage_cost"),
                supply_cost=_sum_field(hourly.data_points, "supply_cost"),
                total_feed_in_energy=_sum_field(hourly.data_points, "total_feed_in_energy"),
                total_earnings=_sum_field(hourly.data_points, "total_earnings"),
                last_reading_date=hourly.last_reading_date,
            )

        # Last period is still in progress
        start         = datetime.fromisoformat(last.start_date)
        end           = last_end
        period_length = (end - start).days + 1
        days_elapsed  = max(0, (now - start).days)
        days_remaining = max(0, period_length - days_elapsed)

        return CurrentBillingPeriod(
            start_date=last.start_date,
            end_date=last.end_date,
            days_elapsed=days_elapsed,
            days_remaining=days_remaining,
            total_consumed_energy=last.total_consumed_energy,
            total_cost=last.total_cost,
            usage_cost=last.usage_cost,
            supply_cost=last.supply_cost,
            total_feed_in_energy=last.total_feed_in_energy,
            total_earnings=last.total_earnings,
            last_reading_date=usage.last_reading_date,
        )

