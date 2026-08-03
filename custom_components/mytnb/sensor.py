"""Sensors for myTNB."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime
import re
from typing import Any

from homeassistant.components.sensor import SensorDeviceClass, SensorEntity, SensorEntityDescription, SensorStateClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import UnitOfEnergy
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import MyTNBCoordinator


@dataclass(frozen=True, kw_only=True)
class MyTNBSensorEntityDescription(SensorEntityDescription):
    """Description of a myTNB sensor."""

    value_fn: Callable[[dict[str, Any]], Any]


SENSORS: tuple[MyTNBSensorEntityDescription, ...] = (
    MyTNBSensorEntityDescription(
        key="current_usage_kwh",
        name="current usage",
        translation_key="current_usage_kwh",
        native_unit_of_measurement=UnitOfEnergy.KILO_WATT_HOUR,
        device_class=SensorDeviceClass.ENERGY,
        state_class=SensorStateClass.TOTAL,
        value_fn=lambda summary: summary["usage"].get("current_usage_kwh"),
    ),
    MyTNBSensorEntityDescription(
        key="current_cost",
        name="bill so far",
        translation_key="current_cost",
        native_unit_of_measurement="MYR",
        device_class=SensorDeviceClass.MONETARY,
        value_fn=lambda summary: summary["usage"].get("current_cost"),
    ),
    MyTNBSensorEntityDescription(
        key="projected_cost",
        name="projected bill",
        translation_key="projected_cost",
        native_unit_of_measurement="MYR",
        device_class=SensorDeviceClass.MONETARY,
        value_fn=lambda summary: summary["usage"].get("projected_cost"),
    ),
    MyTNBSensorEntityDescription(
        key="last_bill_amount",
        name="last bill amount",
        translation_key="last_bill_amount",
        native_unit_of_measurement="MYR",
        device_class=SensorDeviceClass.MONETARY,
        value_fn=lambda summary: summary["last_bill"].get("amount"),
    ),
    MyTNBSensorEntityDescription(
        key="last_bill_date",
        name="last bill date",
        translation_key="last_bill_date",
        device_class=SensorDeviceClass.DATE,
        value_fn=lambda summary: _date(summary["last_bill"].get("bill_date")),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up myTNB sensors from a config entry."""

    coordinator: MyTNBCoordinator = entry.runtime_data
    entities = [
        MyTNBSensor(coordinator, summary, description)
        for summary in coordinator.data or []
        for description in SENSORS
    ]
    async_add_entities(entities)


class MyTNBSensor(CoordinatorEntity[MyTNBCoordinator], SensorEntity):
    """A myTNB account sensor."""

    entity_description: MyTNBSensorEntityDescription

    def __init__(
        self,
        coordinator: MyTNBCoordinator,
        summary: dict[str, Any],
        description: MyTNBSensorEntityDescription,
    ) -> None:
        """Initialize a myTNB sensor."""

        super().__init__(coordinator)
        self.entity_description = description
        account = summary["account"]
        self._account_number = account["account_number"]
        account_name = account.get("nickname") or account.get("name") or self._account_number
        self._attr_unique_id = f"{self._account_number}_{description.key}"
        self._attr_has_entity_name = False
        self._attr_name = f"{account_name} {description.name}"
        self._attr_translation_placeholders = {"account_name": account_name}
        self._attr_device_info = {
            "identifiers": {(DOMAIN, self._account_number)},
            "manufacturer": "Tenaga Nasional Berhad",
            "name": f"myTNB {account_name}",
        }

    @property
    def native_value(self) -> Any:
        """Return the sensor state."""

        summary = self._summary
        return self.entity_description.value_fn(summary) if summary else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return non-sensitive summary attributes."""

        summary = self._summary
        if not summary:
            return {}
        usage = summary["usage"]
        last_bill = summary["last_bill"]
        return {
            "account_type": summary["account"].get("account_type"),
            "cycle_start_date": usage.get("cycle_start_date"),
            "cycle_end_date": usage.get("cycle_end_date"),
            "last_bill_number": last_bill.get("bill_number"),
            "last_bill_due_date": last_bill.get("due_date"),
        }

    @property
    def _summary(self) -> dict[str, Any] | None:
        for summary in self.coordinator.data or []:
            if summary["account"].get("account_number") == self._account_number:
                return summary
        return None


def _date(value: str | None) -> date | None:
    if not value:
        return None
    if match := re.fullmatch(r"/Date\((\d+)(?:[+-]\d+)?\)/", value.strip()):
        return datetime.fromtimestamp(int(match.group(1)) / 1000, tz=UTC).date()
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(value[:10], fmt).date()
        except ValueError:
            pass
    try:
        return date.fromisoformat(value[:10])
    except ValueError:
        return None
