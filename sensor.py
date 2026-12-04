"""Origin Energy sensors."""
from __future__ import annotations

from dataclasses import dataclass
from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from . import OriginEnergyCoordinator
from .const import DOMAIN


# ---------------------------------------------------------------------------
# Sensor descriptors
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class OriginSensorDescription(SensorEntityDescription):
    """Extends SensorEntityDescription with a data extractor."""
    value_fn: callable = None


BILLING_PERIOD_SENSORS: tuple[OriginSensorDescription, ...] = (
    OriginSensorDescription(
        key="current_bill_cost",
        name="Current Bill Cost",
        native_unit_of_measurement="AUD",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda d: d["current_billing_period"].total_cost,
    ),
    OriginSensorDescription(
        key="current_bill_usage_cost",
        name="Current Bill Usage Cost",
        native_unit_of_measurement="AUD",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda d: d["current_billing_period"].usage_cost,
    ),
    OriginSensorDescription(
        key="current_bill_supply_cost",
        name="Current Bill Supply Cost",
        native_unit_of_measurement="AUD",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda d: d["current_billing_period"].supply_cost,
    ),
    OriginSensorDescription(
        key="current_bill_net",
        name="Current Bill Net",
        native_unit_of_measurement="AUD",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda d: d["current_billing_period"].estimated_net_bill,
    ),
    OriginSensorDescription(
        key="current_bill_cost_per_day",
        name="Current Bill Cost Per Day",
        native_unit_of_measurement="AUD",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda d: d["current_billing_period"].cost_per_day,
    ),
    OriginSensorDescription(
        key="current_bill_predicted",
        name="Predicted Bill",
        native_unit_of_measurement="AUD",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.MEASUREMENT,
        suggested_display_precision=2,
        value_fn=lambda d: d["current_billing_period"].predicted_bill,
    ),
    OriginSensorDescription(
        key="current_bill_consumed_kwh",
        name="Current Bill Consumed Energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=3,
        value_fn=lambda d: d["current_billing_period"].total_consumed_energy,
    ),
    OriginSensorDescription(
        key="current_bill_feed_in_kwh",
        name="Current Bill Feed-in Energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=3,
        value_fn=lambda d: d["current_billing_period"].total_feed_in_energy,
    ),
    OriginSensorDescription(
        key="current_bill_earnings",
        name="Current Bill Feed-in Earnings",
        native_unit_of_measurement="AUD",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        value_fn=lambda d: d["current_billing_period"].total_earnings,
    ),
    OriginSensorDescription(
        key="current_bill_days_elapsed",
        name="Billing Period Days Elapsed",
        native_unit_of_measurement="d",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d["current_billing_period"].days_elapsed,
    ),
    OriginSensorDescription(
        key="current_bill_days_remaining",
        name="Billing Period Days Remaining",
        native_unit_of_measurement="d",
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: d["current_billing_period"].days_remaining,
    ),
    OriginSensorDescription(
        key="last_reading_date",
        name="Last Meter Reading Date",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d["current_billing_period"].last_reading_date,
    ),
)


# ---------------------------------------------------------------------------
# Setup
# ---------------------------------------------------------------------------

async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Origin Energy sensors from config entry."""
    coordinator: OriginEnergyCoordinator = hass.data[DOMAIN][entry.entry_id]

    async_add_entities(
        OriginEnergySensor(coordinator, description)
        for description in BILLING_PERIOD_SENSORS
    )


# ---------------------------------------------------------------------------
# Sensor entity
# ---------------------------------------------------------------------------

class OriginEnergySensor(CoordinatorEntity, SensorEntity):
    """A single Origin Energy sensor backed by the coordinator."""

    entity_description: OriginSensorDescription

    def __init__(
        self,
        coordinator: OriginEnergyCoordinator,
        description: OriginSensorDescription,
    ) -> None:
        super().__init__(coordinator)
        self.entity_description  = description
        self._attr_unique_id     = f"origin_energy_{description.key}"
        self._attr_name          = description.name
        self._attr_device_info   = {
            "identifiers":  {(DOMAIN, coordinator.config_entry.entry_id)},
            "name":         "Origin Energy",
            "manufacturer": "Origin Energy",
            "model":        "Electricity Account",
        }

    @property
    def native_value(self):
        """Return the sensor value extracted from coordinator data."""
        if self.coordinator.data is None:
            return None
        try:
            return self.entity_description.value_fn(self.coordinator.data)
        except Exception:
            return None
