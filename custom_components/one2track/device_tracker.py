from homeassistant.components.device_tracker import SourceType, TrackerEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .coordinator import One2TrackConfigEntry
from .entity import One2TrackEntity, async_add_device_entities
from .parsing import to_float

DEFAULT_ACCURACY_M = 10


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
        lambda device: [One2TrackDeviceTracker(coordinator, device)],
    )


class One2TrackDeviceTracker(One2TrackEntity, TrackerEntity):
    _attr_name = None
    _attr_icon = "mdi:watch-variant"
    _attr_source_type = SourceType.GPS

    def __init__(self, coordinator, device) -> None:
        super().__init__(coordinator, device)
        self._attr_unique_id = device["uuid"]

    @property
    def location_accuracy(self) -> float:
        meta = (self.device.get("last_location") or {}).get("meta_data") or {}
        accuracy = to_float(meta.get("accuracy_meters"))
        return accuracy if accuracy is not None else DEFAULT_ACCURACY_M

    @property
    def latitude(self) -> float | None:
        return to_float((self.device.get("last_location") or {}).get("latitude"))

    @property
    def longitude(self) -> float | None:
        return to_float((self.device.get("last_location") or {}).get("longitude"))

    @property
    def extra_state_attributes(self):
        device = self.device
        location = device.get("last_location") or {}
        simcard = device.get("simcard") or {}
        return {
            "serial_number": device.get("serial_number"),
            "uuid": device.get("uuid"),
            "name": device.get("name"),
            "status": device.get("status"),
            "phone_number": device.get("phone_number"),
            "tariff_type": simcard.get("tariff_type"),
            "balance_cents": simcard.get("balance_cents"),
            "last_communication": location.get("last_communication"),
            "last_location_update": location.get("last_location_update"),
            "altitude": location.get("altitude"),
            "location_type": location.get("location_type"),
            "address": location.get("address"),
            "signal_strength": location.get("signal_strength"),
            "satellite_count": location.get("satellite_count"),
            "host": location.get("host"),
            "port": location.get("port"),
        }
