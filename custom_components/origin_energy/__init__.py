"""The Origin Energy integration."""

from __future__ import annotations

import logging

from homeassistant.const import Platform
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import OriginApiClient
from .auth import OriginAuth
from .const import CONF_REFRESH_TOKEN
from .coordinator import OriginConfigEntry, OriginCoordinator

_LOGGER = logging.getLogger(__name__)

PLATFORMS: list[Platform] = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: OriginConfigEntry) -> bool:
    """Set up Origin Energy from a config entry."""
    session = async_get_clientsession(hass)

    @callback
    def _store_refresh_token(refresh_token: str) -> None:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_REFRESH_TOKEN: refresh_token}
        )

    auth = OriginAuth(session, entry.data[CONF_REFRESH_TOKEN], _store_refresh_token)
    coordinator = OriginCoordinator(hass, entry, OriginApiClient(session, auth))
    await coordinator.async_config_entry_first_refresh()
    entry.runtime_data = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: OriginConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def async_migrate_entry(hass: HomeAssistant, entry: OriginConfigEntry) -> bool:
    """Version 1 entries stored the password, which no longer works with 2FA."""
    if entry.version == 1:
        _LOGGER.error(
            "This Origin Energy entry uses the old password login, which Origin's "
            "2FA blocks. Delete it and add the integration again"
        )
        return False
    return True
