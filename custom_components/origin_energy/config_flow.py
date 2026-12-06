"""Config flow for Origin Energy: one browser login, then refresh tokens."""

from __future__ import annotations

from collections.abc import Mapping
import logging
from typing import Any

from homeassistant.config_entries import SOURCE_REAUTH, ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_get_clientsession
import probatio

from .api import OriginApiClient, current_agreement
from .auth import (
    InvalidRedirectError,
    LoginRequest,
    OriginAuth,
    OriginAuthError,
    OriginError,
    code_from_redirect,
    create_login_request,
    exchange_code,
)
from .const import CONF_REDIRECT_URL, CONF_REFRESH_TOKEN, DOMAIN

_LOGGER = logging.getLogger(__name__)

LOGIN_SCHEMA = probatio.Schema({probatio.Required(CONF_REDIRECT_URL): str})


class OriginEnergyConfigFlow(ConfigFlow, domain=DOMAIN):
    """Log in to Origin in the browser and paste back the address it ends on."""

    VERSION = 2

    def __init__(self) -> None:
        self._login: LoginRequest | None = None

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_step_login("user", user_input)

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_step_login("reauth_confirm", user_input)

    async def _async_step_login(
        self, step_id: str, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        placeholders: dict[str, str] = {}
        if self._login is None:
            self._login = create_login_request()

        if user_input is not None:
            try:
                code = code_from_redirect(
                    user_input[CONF_REDIRECT_URL], self._login.state
                )
                session = async_get_clientsession(self.hass)
                tokens = await exchange_code(session, code, self._login.verifier)
                assert tokens.refresh_token is not None
                client = OriginApiClient(
                    session, OriginAuth(session, tokens.refresh_token, tokens=tokens)
                )
                agreement = current_agreement(await client.async_get_agreements())
            except InvalidRedirectError as err:
                _LOGGER.info("Origin login address not accepted: %s", err)
                errors[CONF_REDIRECT_URL] = err.reason
                placeholders["detail"] = str(err)
            except OriginAuthError as err:
                _LOGGER.warning("Origin refused the login code: %s", err)
                errors["base"] = "invalid_code"
            except OriginError as err:
                _LOGGER.warning("Cannot connect to Origin: %s", err)
                errors["base"] = "cannot_connect"
            else:
                if agreement is None:
                    errors["base"] = "no_electricity"
                else:
                    return await self._async_finish(tokens.claims, tokens.refresh_token)
            # A login code works once, so every retry needs a new login.
            self._login = create_login_request()

        placeholders["url"] = self._login.url
        placeholders.setdefault("detail", "")
        return self.async_show_form(
            step_id=step_id,
            data_schema=LOGIN_SCHEMA,
            errors=errors,
            description_placeholders=placeholders,
        )

    async def _async_finish(
        self, claims: Mapping[str, Any], refresh_token: str
    ) -> ConfigFlowResult:
        account_id = claims.get("sub")
        if not account_id:
            return self.async_abort(reason="no_account_id")
        await self.async_set_unique_id(str(account_id))
        data = {CONF_REFRESH_TOKEN: refresh_token}
        if self.source == SOURCE_REAUTH:
            self._abort_if_unique_id_mismatch(reason="wrong_account")
            return self.async_update_reload_and_abort(
                self._get_reauth_entry(), data_updates=data
            )
        self._abort_if_unique_id_configured()
        return self.async_create_entry(
            title=str(claims.get("email") or "Origin Energy"), data=data
        )
