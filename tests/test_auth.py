"""Tests for the Origin login helpers."""

from __future__ import annotations

from urllib.parse import parse_qs, urlsplit

from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import pytest
from pytest_homeassistant_custom_component.test_util.aiohttp import AiohttpClientMocker

from custom_components.origin_energy.auth import (
    TOKEN_URL,
    InvalidRedirectError,
    OriginAuth,
    OriginAuthError,
    OriginConnectionError,
    code_from_redirect,
    create_login_request,
    exchange_code,
)
from custom_components.origin_energy.const import CLIENT_ID, REDIRECT_URI

from .conftest import ACCOUNT_ID, EMAIL, token_response


def test_login_request_uses_pkce_and_offline_access() -> None:
    login = create_login_request()
    query = parse_qs(urlsplit(login.url).query)
    assert query["client_id"] == [CLIENT_ID]
    assert query["redirect_uri"] == [REDIRECT_URI]
    assert query["code_challenge_method"] == ["S256"]
    assert query["state"] == [login.state]
    assert "offline_access" in query["scope"][0].split()
    assert create_login_request().state != login.state


@pytest.mark.parametrize(
    "address",
    [
        "https://www.originenergy.com.au/my/?code=abc&state=s1",
        "  https://www.originenergy.com.au/auth/callback?state=s1&code=abc\n",
    ],
)
def test_code_from_redirect(address: str) -> None:
    assert code_from_redirect(address, "s1") == "abc"


@pytest.mark.parametrize(
    ("address", "reason"),
    [
        ("https://www.originenergy.com.au/my/", "no_code"),
        ("abc", "no_code"),
        ("https://www.originenergy.com.au/my/?code=abc&state=old", "state_mismatch"),
        (
            "https://www.originenergy.com.au/my/?error=access_denied&error_description=nope",
            "login_error",
        ),
    ],
)
def test_code_from_redirect_rejects(address: str, reason: str) -> None:
    with pytest.raises(InvalidRedirectError) as err:
        code_from_redirect(address, "s1")
    assert err.value.reason == reason


async def test_exchange_code(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(TOKEN_URL, json=token_response())
    tokens = await exchange_code(async_get_clientsession(hass), "abc", "verifier")
    assert tokens.refresh_token == "refresh-1"
    assert tokens.claims == {"sub": ACCOUNT_ID, "email": EMAIL}
    sent = aioclient_mock.mock_calls[0][2]
    assert sent["grant_type"] == "authorization_code"
    assert sent["code_verifier"] == "verifier"


async def test_exchange_code_needs_refresh_token(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(TOKEN_URL, json=token_response(refresh_token=None))
    with pytest.raises(OriginAuthError):
        await exchange_code(async_get_clientsession(hass), "abc", "verifier")


@pytest.mark.parametrize(
    ("status", "error"),
    [(403, OriginAuthError), (400, OriginAuthError), (500, OriginConnectionError)],
)
async def test_refresh_errors(
    hass: HomeAssistant,
    aioclient_mock: AiohttpClientMocker,
    status: int,
    error: type[Exception],
) -> None:
    aioclient_mock.post(
        TOKEN_URL,
        status=status,
        json={
            "error": "invalid_grant",
            "error_description": "Unknown or invalid refresh token.",
        },
    )
    auth = OriginAuth(async_get_clientsession(hass), "refresh-1")
    with pytest.raises(error):
        await auth.async_get_access_token()


async def test_refresh_reuses_token_and_reports_rotation(
    hass: HomeAssistant, aioclient_mock: AiohttpClientMocker
) -> None:
    aioclient_mock.post(TOKEN_URL, json=token_response(refresh_token="refresh-2"))
    stored: list[str] = []
    auth = OriginAuth(async_get_clientsession(hass), "refresh-1", stored.append)

    assert await auth.async_get_access_token() == "access-1"
    assert await auth.async_get_access_token() == "access-1"
    assert aioclient_mock.call_count == 1
    assert aioclient_mock.mock_calls[0][2]["refresh_token"] == "refresh-1"
    assert stored == ["refresh-2"]

    auth.invalidate()
    await auth.async_get_access_token()
    assert aioclient_mock.mock_calls[1][2]["refresh_token"] == "refresh-2"
