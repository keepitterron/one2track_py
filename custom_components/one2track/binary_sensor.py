from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import One2TrackConfigEntry
from .entity import One2TrackEntity, async_add_device_entities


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
        lambda device: [One2TrackTumbleSensor(coordinator, device)],
    )


class One2TrackTumbleSensor(One2TrackEntity, BinarySensorEntity):
    """Binary sensor for tumble/fall detection."""

    _attr_translation_key = "tumble"
    _attr_device_class = BinarySensorDeviceClass.SAFETY

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = f"{device['uuid']}_tumble"

    @property
    def is_on(self) -> bool | None:
        meta = (self.device.get("last_location") or {}).get("meta_data")
        if meta:
            return str(meta.get("tumble")) == "1"
        return None
