"""Tests for setup, sensors and login expiry."""

from __future__ import annotations

from freezegun.api import FrozenDateTimeFactory
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.origin_energy.auth import TOKEN_URL

from .conftest import agreements_response, mock_origin, point, usage_response

LAST_READING = "2026-12-06T14:00:00.000Z"  # 7 Dec 01:00 in Sydney


def origin_answers() -> list[dict]:
    return [
        agreements_response(),
        usage_response(
            [point("2026-10-05T00:00:00.000+11:00", "2026-11-04T23:59:59.999+11:00")],
            LAST_READING,
        ),
        usage_response(
            [
                point(
                    "2026-12-05T00:00:00.000+11:00",
                    "2026-12-05T23:59:59.999+11:00",
                    cost_c=300,
                    earnings_c=100,
                ),
                point(
                    "2026-12-06T00:00:00.000+11:00",
                    "2026-12-06T23:59:59.999+11:00",
                    cost_c=400,
                    earnings_c=100,
                ),
                point(
                    "2026-12-07T00:00:00.000+11:00",
                    "2026-12-07T23:59:59.999+11:00",
                    cost_c=50,
                    earnings_c=0,
                ),
            ],
            LAST_READING,
        ),
    ]


@pytest.fixture
async def setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    freezer: FrozenDateTimeFactory,
    no_statistics: None,
) -> MockConfigEntry:
    await hass.config.async_set_time_zone("Australia/Sydney")
    freezer.move_to("2026-12-07T10:00:00+11:00")
    mock_origin(aioclient_mock, origin_answers())
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    return config_entry


async def test_sensors(hass: HomeAssistant, setup: MockConfigEntry) -> None:
    assert setup.state is ConfigEntryState.LOADED

    def state(key: str) -> str:
        return hass.states.get(f"sensor.origin_energy_{key}").state

    assert float(state("current_bill_cost")) == pytest.approx(7.5)
    assert float(state("current_bill_feed_in_earnings")) == pytest.approx(2.0)
    assert float(state("current_bill_net")) == pytest.approx(5.5)
    assert float(state("net_cost_per_day")) == pytest.approx(2.5)
    assert float(state("predicted_bill")) == pytest.approx(77.5)
    assert float(state("current_bill_grid_consumption")) == pytest.approx(3.0)
    assert state("billing_period_start") == "2026-12-05"
    assert state("billing_period_end") == "2027-01-04"
    assert state("billing_period_days_elapsed") == "2"
    assert state("billing_period_days_remaining") == "29"
    assert state("last_meter_reading") == "2026-12-06T14:00:00+00:00"
    attrs = hass.states.get("sensor.origin_energy_current_bill_cost").attributes
    assert attrs["last_reset"] == "2026-12-05T00:00:00+11:00"
    assert attrs["agreement_id"] == "10000001"


async def test_expired_login_starts_reauth(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    no_statistics: None,
) -> None:
    aioclient_mock.post(TOKEN_URL, status=403, json={"error": "invalid_grant"})
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert config_entry.state is ConfigEntryState.SETUP_ERROR
    flows = hass.config_entries.flow.async_progress()
    assert [f["context"]["source"] for f in flows] == ["reauth"]


async def test_api_error_retries_setup(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
    no_statistics: None,
) -> None:
    mock_origin(
        aioclient_mock,
        [
            {
                "errors": [
                    {
                        "message": "There was an unexpected error",
                        "extensions": {"code": "EXTERNAL_API_ERROR"},
                    }
                ]
            }
        ],
    )
    config_entry.add_to_hass(hass)
    await hass.config_entries.async_setup(config_entry.entry_id)
    assert config_entry.state is ConfigEntryState.SETUP_RETRY


async def test_old_password_entry_is_not_loaded(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(
        domain="origin_energy",
        version=1,
        data={"email": "a@b.c", "password": "x", "agreement_id": "1"},
    )
    entry.add_to_hass(hass)
    await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.MIGRATION_ERROR
