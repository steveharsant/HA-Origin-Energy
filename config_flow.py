"""Config flow for Origin Energy integration."""
from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD
from homeassistant.core import HomeAssistant

from .const import CONF_AGREEMENT_ID, DOMAIN
from .origin_auth import OriginAuthClient
from .origin_api import OriginApiClient

STEP_USER_DATA_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_EMAIL): str,
        vol.Required(CONF_PASSWORD): str,
        vol.Required(CONF_AGREEMENT_ID): str,
    }
)


async def _validate_credentials(hass: HomeAssistant, data: dict) -> None:
    """Validate credentials by attempting a real API call."""
    auth   = OriginAuthClient(data[CONF_EMAIL], data[CONF_PASSWORD])
    client = OriginApiClient(auth, data[CONF_AGREEMENT_ID])

    # Run blocking I/O in executor to avoid blocking the event loop
    await hass.async_add_executor_job(client.get_current_billing_period)


class OriginEnergyConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Handle the Origin Energy config flow."""

    VERSION = 1

    async def async_step_user(self, user_input: dict | None = None):
        errors = {}

        if user_input is not None:
            try:
                await _validate_credentials(self.hass, user_input)
            except Exception as e:
                err = str(e).lower()
                if "401" in err or "unauthorized" in err or "invalid" in err:
                    errors["base"] = "invalid_auth"
                elif "agreement" in err or "not found" in err:
                    errors["base"] = "invalid_agreement"
                else:
                    errors["base"] = "cannot_connect"
            else:
                # Prevent duplicate entries for the same agreement
                await self.async_set_unique_id(user_input[CONF_AGREEMENT_ID])
                self._abort_if_unique_id_configured()

                return self.async_create_entry(
                    title=f"Origin Energy ({user_input[CONF_AGREEMENT_ID]})",
                    data=user_input,
                )

        return self.async_show_form(
            step_id="user",
            data_schema=STEP_USER_DATA_SCHEMA,
            errors=errors,
        )
