"""Origin Energy billing cycle sensors."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfEnergy, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity
from homeassistant.util import dt as dt_util

from .const import DOMAIN
from .coordinator import OriginConfigEntry, OriginCoordinator, OriginData

CURRENCY = "AUD"

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class OriginSensorDescription(SensorEntityDescription):
    """Describes one Origin sensor."""

    value_fn: Callable[[OriginData], float | int | datetime | date | None]
    # Totals that restart with each billing cycle.
    resets_each_cycle: bool = False


def _money(
    key: str,
    value_fn: Callable[[OriginData], float | None],
    state_class: SensorStateClass | None = None,
    resets_each_cycle: bool = False,
) -> OriginSensorDescription:
    return OriginSensorDescription(
        key=key,
        translation_key=key,
        native_unit_of_measurement=CURRENCY,
        device_class=SensorDeviceClass.MONETARY,
        suggested_display_precision=2,
        value_fn=value_fn,
        state_class=state_class,
        resets_each_cycle=resets_each_cycle,
    )


SENSORS: tuple[OriginSensorDescription, ...] = (
    _money(
        "current_bill_cost",
        lambda d: d.cycle.cost,
        state_class=SensorStateClass.TOTAL,
        resets_each_cycle=True,
    ),
    _money(
        "current_bill_usage_cost",
        lambda d: d.cycle.usage_cost,
        state_class=SensorStateClass.TOTAL,
        resets_each_cycle=True,
    ),
    _money(
        "current_bill_supply_cost",
        lambda d: d.cycle.supply_cost,
        state_class=SensorStateClass.TOTAL,
        resets_each_cycle=True,
    ),
    _money(
        "current_bill_earnings",
        lambda d: d.cycle.earnings,
        state_class=SensorStateClass.TOTAL,
        resets_each_cycle=True,
    ),
    _money(
        "current_bill_net",
        lambda d: d.cycle.net,
        state_class=SensorStateClass.TOTAL,
        resets_each_cycle=True,
    ),
    _money("current_bill_cost_per_day", lambda d: d.cycle.net_per_day),
    _money("predicted_bill", lambda d: d.cycle.predicted_net),
    OriginSensorDescription(
        key="current_bill_consumed_energy",
        translation_key="current_bill_consumed_energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        resets_each_cycle=True,
        value_fn=lambda d: d.cycle.consumed_kwh,
    ),
    OriginSensorDescription(
        key="current_bill_feed_in_energy",
        translation_key="current_bill_feed_in_energy",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=2,
        resets_each_cycle=True,
        value_fn=lambda d: d.cycle.feed_in_kwh,
    ),
    OriginSensorDescription(
        key="billing_period_start",
        translation_key="billing_period_start",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d: d.cycle.start,
    ),
    OriginSensorDescription(
        key="billing_period_end",
        translation_key="billing_period_end",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda d: d.cycle.end,
    ),
    OriginSensorDescription(
        key="billing_period_days_elapsed",
        translation_key="billing_period_days_elapsed",
        native_unit_of_measurement=UnitOfTime.DAYS,
        value_fn=lambda d: d.cycle.days_elapsed,
    ),
    OriginSensorDescription(
        key="billing_period_days_remaining",
        translation_key="billing_period_days_remaining",
        native_unit_of_measurement=UnitOfTime.DAYS,
        value_fn=lambda d: d.cycle.days_remaining,
    ),
    OriginSensorDescription(
        key="last_meter_reading",
        translation_key="last_meter_reading",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: d.last_reading,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: OriginConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up Origin Energy sensors."""
    coordinator = entry.runtime_data
    async_add_entities(
        OriginSensor(coordinator, description) for description in SENSORS
    )


class OriginSensor(CoordinatorEntity[OriginCoordinator], SensorEntity):
    """One value from the Origin billing cycle."""

    _attr_has_entity_name = True
    entity_description: OriginSensorDescription

    def __init__(
        self, coordinator: OriginCoordinator, description: OriginSensorDescription
    ) -> None:
        super().__init__(coordinator)
        self.entity_description = description
        entry = coordinator.config_entry
        self._attr_unique_id = f"{entry.unique_id}_{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(entry.unique_id))},
            name="Origin Energy",
            manufacturer="Origin Energy",
            model="Electricity account",
            entry_type=DeviceEntryType.SERVICE,
        )

    @property
    def native_value(self) -> float | int | datetime | date | None:
        return self.entity_description.value_fn(self.coordinator.data)

    @property
    def last_reset(self) -> datetime | None:
        if not self.entity_description.resets_each_cycle:
            return None
        return dt_util.start_of_local_day(self.coordinator.data.cycle.start)

    @property
    def extra_state_attributes(self) -> dict[str, str] | None:
        if self.entity_description.key != "current_bill_cost":
            return None
        return {"agreement_id": self.coordinator.data.agreement.agreement_id}
