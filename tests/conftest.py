"""Shared fixtures for Origin Energy tests."""

from __future__ import annotations

import base64
from collections.abc import Generator
import json
from typing import Any
from unittest.mock import patch

from homeassistant.components.recorder import Recorder
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import (
    AiohttpClientMocker,
    AiohttpClientMockResponse,
)

from custom_components.origin_energy.auth import TOKEN_URL
from custom_components.origin_energy.const import (
    CONF_REFRESH_TOKEN,
    DOMAIN,
    GRAPHQL_URL,
)

ACCOUNT_ID = "auth0|account-1"
EMAIL = "person@example.com"
AGREEMENT_ID = "10000001"


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(
    recorder_mock: Recorder, enable_custom_integrations: None
) -> None:
    """Start the recorder (a dependency) and allow loading custom_components.

    The recorder must be requested before the hass fixture.
    """


def id_token(claims: dict[str, Any]) -> str:
    payload = base64.urlsafe_b64encode(json.dumps(claims).encode()).rstrip(b"=")
    return f"e30.{payload.decode()}.sig"


def token_response(refresh_token: str | None = "refresh-1") -> dict[str, Any]:
    body: dict[str, Any] = {
        "access_token": "access-1",
        "expires_in": 3600,
        "token_type": "Bearer",
        "id_token": id_token({"sub": ACCOUNT_ID, "email": EMAIL}),
    }
    if refresh_token:
        body["refresh_token"] = refresh_token
    return body


def agreements_response() -> dict[str, Any]:
    return {
        "data": {
            "viewer": {
                "kraken": {
                    "services": [
                        {
                            "agreementId": AGREEMENT_ID,
                            "active": True,
                            "validFrom": "2026-03-11T14:00:00.000Z",
                            "validTo": "2027-03-11T14:00:00.000Z",
                        },
                        {
                            "agreementId": "10000000",
                            "active": False,
                            "validFrom": "2025-12-11T14:00:00.000Z",
                            "validTo": "2026-03-11T14:00:00.000Z",
                        },
                    ]
                }
            }
        }
    }


def usage_response(
    points: list[dict[str, Any]], last_reading: str | None
) -> dict[str, Any]:
    return {
        "data": {
            "viewer": {
                "kraken": {
                    "service": {
                        "usage": {"lastReadingDate": last_reading, "dataPoints": points}
                    }
                }
            }
        }
    }


def point(
    start: str,
    end: str,
    consumed_wh: float | None = 1000,
    cost_c: float | None = 100,
    feed_in_wh: float | None = 500,
    earnings_c: float | None = 10,
) -> dict[str, Any]:
    return {
        "startDate": start,
        "endDate": end,
        "totalConsumedEnergy": consumed_wh,
        "totalFeedInEnergy": feed_in_wh,
        "totalCost": cost_c,
        "usageCost": None if cost_c is None else cost_c - 20,
        "supplyCost": None if cost_c is None else 20,
        "totalEarnings": earnings_c,
    }


@pytest.fixture
def config_entry() -> MockConfigEntry:
    return MockConfigEntry(
        domain=DOMAIN,
        version=2,
        title=EMAIL,
        unique_id=ACCOUNT_ID,
        data={CONF_REFRESH_TOKEN: "refresh-1"},
    )


@pytest.fixture
def no_statistics() -> Generator[None]:
    """Skip the background statistics job in tests that do not cover it."""
    with patch(
        "custom_components.origin_energy.coordinator.async_update_statistics",
        return_value=None,
    ):
        yield


def mock_origin(
    aioclient_mock: AiohttpClientMocker, graphql: list[dict[str, Any]]
) -> None:
    """Answer the token endpoint, then each GraphQL call in order."""
    aioclient_mock.post(TOKEN_URL, json=token_response())
    responses = iter(graphql)

    async def _graphql(method, url, data):  # noqa: ANN001
        return AiohttpClientMockResponse(method, url, json=next(responses))

    aioclient_mock.post(GRAPHQL_URL, side_effect=_graphql)
