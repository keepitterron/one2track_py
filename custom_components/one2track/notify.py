from homeassistant.components.notify import NotifyEntity, NotifyEntityFeature
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .actions import async_send_message
from .client import TrackerDevice
from .coordinator import One2TrackConfigEntry, One2TrackData
from .entity import One2TrackEntity, async_add_device_entities


async def async_setup_entry(
    hass: HomeAssistant,
    entry: One2TrackConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    data = entry.runtime_data
    async_add_device_entities(
        entry,
        data.coordinator,
        async_add_entities,
        lambda device: [One2TrackNotifyEntity(data, device)],
    )


class One2TrackNotifyEntity(One2TrackEntity, NotifyEntity):
    """Sends a text message to the watch through notify.send_message."""

    _attr_translation_key = "message"
    _attr_supported_features = NotifyEntityFeature.TITLE

    def __init__(self, data: One2TrackData, device: TrackerDevice) -> None:
        super().__init__(data.coordinator, device)
        self._data = data
        self._attr_unique_id = f"{device['uuid']}_message"

    async def async_send_message(self, message: str, title: str | None = None) -> None:
        text = f"{title}: {message}" if title else message
        await async_send_message(self._data, self._uuid, text)
