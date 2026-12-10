from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfLength, UnitOfSpeed
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .client import TrackerDevice
from .coordinator import GpsCoordinator, One2TrackConfigEntry
from .entity import One2TrackEntity, async_add_device_entities
from .parsing import to_datetime, to_float, to_int


@dataclass(frozen=True, kw_only=True)
class One2TrackSensorDescription(SensorEntityDescription):
    """Describes a One2Track sensor."""

    value_fn: Callable[[TrackerDevice], Any]


def _location(device: TrackerDevice) -> dict:
    return device.get("last_location") or {}


def _meta(device: TrackerDevice) -> dict:
    return _location(device).get("meta_data") or {}


def _get_balance(device: TrackerDevice) -> float | None:
    cents = to_float((device.get("simcard") or {}).get("balance_cents"))
    return round(cents / 100, 2) if cents is not None else None


def _get_status(device: TrackerDevice) -> str | None:
    val = device.get("status")
    return str(val).lower() if val else None


SENSOR_DESCRIPTIONS: list[One2TrackSensorDescription] = [
    One2TrackSensorDescription(
        key="battery",
        translation_key="battery",
        native_unit_of_measurement=PERCENTAGE,
        device_class=SensorDeviceClass.BATTERY,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: to_int(_location(d).get("battery_percentage")),
    ),
    One2TrackSensorDescription(
        key="sim_balance",
        translation_key="sim_balance",
        native_unit_of_measurement="EUR",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        icon="mdi:sim",
        value_fn=_get_balance,
    ),
    One2TrackSensorDescription(
        key="last_location_update",
        translation_key="last_location_update",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: to_datetime(_location(d).get("last_location_update")),
    ),
    One2TrackSensorDescription(
        key="last_communication",
        translation_key="last_communication",
        device_class=SensorDeviceClass.TIMESTAMP,
        value_fn=lambda d: to_datetime(_location(d).get("last_communication")),
    ),
    One2TrackSensorDescription(
        key="signal_strength",
        translation_key="signal_strength",
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:signal",
        value_fn=lambda d: to_int(_location(d).get("signal_strength")),
    ),
    One2TrackSensorDescription(
        key="satellite_count",
        translation_key="satellite_count",
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:satellite-variant",
        value_fn=lambda d: to_int(_location(d).get("satellite_count")),
    ),
    One2TrackSensorDescription(
        key="speed",
        translation_key="speed",
        native_unit_of_measurement=UnitOfSpeed.KILOMETERS_PER_HOUR,
        device_class=SensorDeviceClass.SPEED,
        state_class=SensorStateClass.MEASUREMENT,
        value_fn=lambda d: to_float(_location(d).get("speed")),
    ),
    One2TrackSensorDescription(
        key="altitude",
        translation_key="altitude",
        native_unit_of_measurement=UnitOfLength.METERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:altimeter",
        value_fn=lambda d: to_float(_location(d).get("altitude")),
    ),
    One2TrackSensorDescription(
        key="steps",
        translation_key="steps",
        native_unit_of_measurement="steps",
        state_class=SensorStateClass.TOTAL_INCREASING,
        icon="mdi:shoe-print",
        value_fn=lambda d: to_int(_meta(d).get("steps")),
    ),
    One2TrackSensorDescription(
        key="accuracy",
        translation_key="accuracy",
        native_unit_of_measurement=UnitOfLength.METERS,
        device_class=SensorDeviceClass.DISTANCE,
        state_class=SensorStateClass.MEASUREMENT,
        icon="mdi:crosshairs-gps",
        value_fn=lambda d: to_float(_meta(d).get("accuracy_meters")),
    ),
    One2TrackSensorDescription(
        key="address",
        translation_key="address",
        icon="mdi:map-marker",
        value_fn=lambda d: _location(d).get("address") or None,
    ),
    One2TrackSensorDescription(
        key="status",
        translation_key="status",
        icon="mdi:access-point-network",
        value_fn=_get_status,
    ),
]


async def async_setup_entry(
    hass: HomeAssistant,
    entry: One2TrackConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data.coordinator
    async_add_device_entities(
        entry,
        coordinator,
        async_add_entities,
        lambda device: [
            One2TrackSensorEntity(coordinator, device, description)
            for description in SENSOR_DESCRIPTIONS
        ],
    )


class One2TrackSensorEntity(One2TrackEntity, SensorEntity):
    """A sensor entity for One2Track device data."""

    entity_description: One2TrackSensorDescription

    def __init__(
        self,
        coordinator: GpsCoordinator,
        device: TrackerDevice,
        description: One2TrackSensorDescription,
    ) -> None:
        super().__init__(coordinator, device)
        self.entity_description = description
        self._attr_unique_id = f"{device['uuid']}_{description.key}"

    @property
    def native_value(self) -> Any:
        return self.entity_description.value_fn(self.device)
