"""Origin Energy login: a browser login with PKCE, then refresh tokens."""

from __future__ import annotations

import asyncio
import base64
from collections.abc import Callable
from dataclasses import dataclass
import hashlib
import json
import logging
import secrets
import time
from typing import Any
from urllib.parse import parse_qs, urlencode, urlsplit

import aiohttp

from .const import AUDIENCE, AUTH_HOST, CLIENT_ID, REDIRECT_URI, SCOPE

_LOGGER = logging.getLogger(__name__)

TOKEN_URL = f"{AUTH_HOST}/oauth/token"
# Refresh this many seconds before the access token expires.
EXPIRY_MARGIN = 120
REQUEST_TIMEOUT = aiohttp.ClientTimeout(total=30)


class OriginError(Exception):
    """Origin Energy request failed."""


class OriginAuthError(OriginError):
    """Origin refused the login; a new browser login is needed."""


class OriginConnectionError(OriginError):
    """Origin could not be reached or answered with a server error."""


class InvalidRedirectError(ValueError):
    """The pasted address is not a usable login result."""

    def __init__(self, reason: str, detail: str | None = None) -> None:
        super().__init__(detail or reason)
        self.reason = reason


@dataclass(frozen=True, slots=True)
class LoginRequest:
    """One browser login attempt."""

    url: str
    state: str
    verifier: str


@dataclass(frozen=True, slots=True)
class TokenSet:
    """Tokens returned by Origin's token endpoint."""

    access_token: str
    expires_at: float
    refresh_token: str | None
    claims: dict[str, Any]


def create_login_request() -> LoginRequest:
    """Build the address the person opens to log in to Origin."""
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest())
        .rstrip(b"=")
        .decode()
    )
    state = secrets.token_urlsafe(16)
    query = {
        "client_id": CLIENT_ID,
        "audience": AUDIENCE,
        "scope": SCOPE,
        "response_type": "code",
        "response_mode": "query",
        "redirect_uri": REDIRECT_URI,
        "state": state,
        "nonce": secrets.token_urlsafe(16),
        "code_challenge": challenge,
        "code_challenge_method": "S256",
    }
    return LoginRequest(
        url=f"{AUTH_HOST}/authorize?{urlencode(query)}",
        state=state,
        verifier=verifier,
    )


def code_from_redirect(address: str, expected_state: str) -> str:
    """Return the authorisation code from the address Origin sent the browser to."""
    params = parse_qs(urlsplit(address.strip()).query)
    if "error" in params:
        detail = params.get("error_description", params["error"])[0]
        raise InvalidRedirectError("login_error", detail)
    code = params.get("code", [""])[0]
    if not code:
        raise InvalidRedirectError("no_code")
    if params.get("state", [""])[0] != expected_state:
        raise InvalidRedirectError("state_mismatch")
    return code


def _decode_claims(id_token: str | None) -> dict[str, Any]:
    """Read the ID token claims. The token comes straight from Origin over TLS."""
    if not id_token:
        return {}
    try:
        payload = id_token.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (IndexError, ValueError) as err:
        _LOGGER.warning("Origin returned an ID token that could not be read: %s", err)
        return {}
    return claims if isinstance(claims, dict) else {}


async def _token_request(
    session: aiohttp.ClientSession, body: dict[str, str]
) -> TokenSet:
    try:
        async with session.post(
            TOKEN_URL, json={"client_id": CLIENT_ID, **body}, timeout=REQUEST_TIMEOUT
        ) as resp:
            try:
                data: dict[str, Any] = await resp.json(content_type=None)
            except ValueError:
                data = {}
            if resp.status in (400, 401, 403):
                raise OriginAuthError(
                    f"{data.get('error', resp.status)}: "
                    f"{data.get('error_description', 'login refused')}"
                )
            if resp.status >= 400 or "access_token" not in data:
                raise OriginConnectionError(
                    f"Origin token endpoint answered HTTP {resp.status}"
                )
    except (aiohttp.ClientError, TimeoutError) as err:
        raise OriginConnectionError(f"Cannot reach Origin: {err}") from err
    return TokenSet(
        access_token=data["access_token"],
        expires_at=time.time() + int(data.get("expires_in", 3600)),
        refresh_token=data.get("refresh_token"),
        claims=_decode_claims(data.get("id_token")),
    )


async def exchange_code(
    session: aiohttp.ClientSession, code: str, verifier: str
) -> TokenSet:
    """Exchange the browser login code for tokens."""
    tokens = await _token_request(
        session,
        {
            "grant_type": "authorization_code",
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": REDIRECT_URI,
        },
    )
    if not tokens.refresh_token:
        raise OriginAuthError("Origin did not issue a refresh token")
    return tokens


class OriginAuth:
    """Keeps a valid access token, refreshing it with the stored refresh token."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        refresh_token: str,
        on_refresh_token: Callable[[str], None] | None = None,
        tokens: TokenSet | None = None,
    ) -> None:
        self._session = session
        self._refresh_token = refresh_token
        self._on_refresh_token = on_refresh_token
        self._tokens = tokens
        self._lock = asyncio.Lock()

    async def async_get_access_token(self) -> str:
        """Return an access token that is valid for at least a few minutes."""
        async with self._lock:
            if (
                self._tokens is None
                or self._tokens.expires_at - EXPIRY_MARGIN <= time.time()
            ):
                self._tokens = await _token_request(
                    self._session,
                    {
                        "grant_type": "refresh_token",
                        "refresh_token": self._refresh_token,
                    },
                )
                new_refresh = self._tokens.refresh_token
                if new_refresh and new_refresh != self._refresh_token:
                    self._refresh_token = new_refresh
                    if self._on_refresh_token:
                        self._on_refresh_token(new_refresh)
            return self._tokens.access_token

    def invalidate(self) -> None:
        """Force a refresh on the next request."""
        self._tokens = None
