"""Tests for the Origin Energy config flow."""

from __future__ import annotations

from unittest.mock import patch

from homeassistant.config_entries import SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.origin_energy.auth import TOKEN_URL
from custom_components.origin_energy.const import (
    CONF_REDIRECT_URL,
    CONF_REFRESH_TOKEN,
    DOMAIN,
    GRAPHQL_URL,
)

from .conftest import ACCOUNT_ID, EMAIL, agreements_response, id_token, token_response


def redirect(result: dict) -> str:
    """Build the address Origin would send the browser to for this form."""
    url = result["description_placeholders"]["url"]
    state = url.split("state=")[1].split("&")[0]
    return f"https://www.originenergy.com.au/my/?code=abc&state={state}"


@pytest.fixture(autouse=True)
def no_setup():
    with patch("custom_components.origin_energy.async_setup_entry", return_value=True):
        yield


async def test_user_flow_creates_entry(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(TOKEN_URL, json=token_response())
    aioclient_mock.post(GRAPHQL_URL, json=agreements_response())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["description_placeholders"]["url"].startswith(
        "https://id.originenergy.com.au/authorize?"
    )

    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REDIRECT_URL: redirect(result)}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == EMAIL
    assert result["data"] == {CONF_REFRESH_TOKEN: "refresh-1"}
    assert result["result"].unique_id == ACCOUNT_ID


async def test_wrong_state_shows_error_and_new_link(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    first_url = result["description_placeholders"]["url"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"],
        {CONF_REDIRECT_URL: "https://www.originenergy.com.au/my/?code=abc&state=old"},
    )
    assert result["errors"] == {CONF_REDIRECT_URL: "state_mismatch"}
    assert result["description_placeholders"]["url"] != first_url
    assert aioclient_mock.call_count == 0


@pytest.mark.parametrize(
    ("status", "error"), [(403, "invalid_code"), (503, "cannot_connect")]
)
async def test_token_errors_then_recovers(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker, status: int, error: str
) -> None:
    aioclient_mock.post(TOKEN_URL, status=status, json={"error": "invalid_grant"})
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REDIRECT_URL: redirect(result)}
    )
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {"base": error}

    aioclient_mock.clear_requests()
    aioclient_mock.post(TOKEN_URL, json=token_response())
    aioclient_mock.post(GRAPHQL_URL, json=agreements_response())
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REDIRECT_URL: redirect(result)}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_no_electricity_contract(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(TOKEN_URL, json=token_response())
    aioclient_mock.post(
        GRAPHQL_URL, json={"data": {"viewer": {"kraken": {"services": []}}}}
    )
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REDIRECT_URL: redirect(result)}
    )
    assert result["errors"] == {"base": "no_electricity"}


async def test_already_configured(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    config_entry.add_to_hass(hass)
    aioclient_mock.post(TOKEN_URL, json=token_response())
    aioclient_mock.post(GRAPHQL_URL, json=agreements_response())
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_USER}
    )
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REDIRECT_URL: redirect(result)}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_reauth_updates_token(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    config_entry.add_to_hass(hass)
    aioclient_mock.post(TOKEN_URL, json=token_response(refresh_token="refresh-new"))
    aioclient_mock.post(GRAPHQL_URL, json=agreements_response())
    result = await config_entry.start_reauth_flow(hass)
    assert result["step_id"] == "reauth_confirm"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REDIRECT_URL: redirect(result)}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "reauth_successful"
    assert config_entry.data[CONF_REFRESH_TOKEN] == "refresh-new"


async def test_reauth_rejects_other_account(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    config_entry: MockConfigEntry,
) -> None:
    config_entry.add_to_hass(hass)
    other = token_response()
    other["id_token"] = id_token({"sub": "auth0|someone-else"})
    aioclient_mock.post(TOKEN_URL, json=other)
    aioclient_mock.post(GRAPHQL_URL, json=agreements_response())
    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_REDIRECT_URL: redirect(result)}
    )
    assert result["reason"] == "wrong_account"
    assert config_entry.data[CONF_REFRESH_TOKEN] == "refresh-1"
