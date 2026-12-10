from collections.abc import Callable, Iterable

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import callback
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .client import TrackerDevice
from .common import DOMAIN
from .coordinator import GpsCoordinator


class One2TrackEntity(CoordinatorEntity[GpsCoordinator]):
    """Base entity bound to one One2Track device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: GpsCoordinator, device: TrackerDevice) -> None:
        super().__init__(coordinator)
        self._uuid = device["uuid"]
        self._last_device = device
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, device["uuid"])},
            serial_number=device.get("serial_number"),
            name=device.get("name"),
            manufacturer="One2Track",
        )

    @property
    def device(self) -> TrackerDevice:
        """Latest data for this device (last known data if it disappeared)."""
        current = (self.coordinator.data or {}).get(self._uuid)
        if current is not None:
            self._last_device = current
        return self._last_device

    @property
    def available(self) -> bool:
        return super().available and self._uuid in (self.coordinator.data or {})


@callback
def async_add_device_entities(
    entry: ConfigEntry,
    coordinator: GpsCoordinator,
    async_add_entities: AddEntitiesCallback,
    entities_for: Callable[[TrackerDevice], Iterable[Entity]],
) -> None:
    """Add entities for every device now, and for devices that appear later."""
    known: set[str] = set()

    @callback
    def _add_new_devices() -> None:
        new = [d for uuid, d in (coordinator.data or {}).items() if uuid not in known]
        if not new:
            return
        known.update(device["uuid"] for device in new)
        async_add_entities(entity for device in new for entity in entities_for(device))

    _add_new_devices()
    entry.async_on_unload(coordinator.async_add_listener(_add_new_devices))
