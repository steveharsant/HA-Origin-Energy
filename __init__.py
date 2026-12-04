"""Origin Energy Home Assistant integration."""
from __future__ import annotations

import logging
from datetime import timedelta

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD, Platform
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import CONF_AGREEMENT_ID, DOMAIN, SCAN_INTERVAL_SECS
from .origin_auth import OriginAuthClient
from .origin_api import OriginApiClient

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.SENSOR]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Set up Origin Energy from a config entry."""
    auth   = OriginAuthClient(entry.data[CONF_EMAIL], entry.data[CONF_PASSWORD])
    client = OriginApiClient(auth, entry.data[CONF_AGREEMENT_ID])

    coordinator = OriginEnergyCoordinator(hass, client)
    await coordinator.async_config_entry_first_refresh()

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    """Unload a config entry."""
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok


class OriginEnergyCoordinator(DataUpdateCoordinator):
    """
    Fetches all Origin Energy data on a schedule and caches it.

    All sensors read from this coordinator's .data dict — a single
    API poll serves every sensor, avoiding redundant requests.
    """

    def __init__(self, hass: HomeAssistant, client: OriginApiClient) -> None:
        super().__init__(
            hass,
            _LOGGER,
            name=DOMAIN,
            update_interval=timedelta(seconds=SCAN_INTERVAL_SECS),
        )
        self._client = client

    async def _async_update_data(self) -> dict:
        """Fetch all data from Origin Energy API."""
        try:
            current, daily, monthly = await self.hass.async_add_executor_job(
                self._fetch_all
            )
            return {
                "current_billing_period": current,
                "daily_usage":            daily,
                "monthly_usage":          monthly,
            }
        except Exception as err:
            raise UpdateFailed(f"Error fetching Origin Energy data: {err}") from err

    def _fetch_all(self):
        """Blocking fetch — runs in executor thread."""
        current = self._client.get_current_billing_period()
        daily   = self._client.get_daily_usage(days_back=7)
        monthly = self._client.get_monthly_usage(months_back=12)
        return current, daily, monthly
