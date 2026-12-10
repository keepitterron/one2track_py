from collections.abc import Awaitable, Callable
from dataclasses import dataclass

from homeassistant.components.button import ButtonEntity, ButtonEntityDescription
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .actions import async_locate, async_power_off
from .client import TrackerDevice
from .coordinator import GpsCoordinator, One2TrackConfigEntry, One2TrackData
from .entity import One2TrackEntity, async_add_device_entities


@dataclass(frozen=True, kw_only=True)
class One2TrackButtonDescription(ButtonEntityDescription):
    press_fn: Callable[[One2TrackData, str], Awaitable[None]]


BUTTON_DESCRIPTIONS: tuple[One2TrackButtonDescription, ...] = (
    One2TrackButtonDescription(
        key="locate",
        translation_key="locate",
        icon="mdi:crosshairs-gps",
        press_fn=async_locate,
    ),
    One2TrackButtonDescription(
        key="power_off",
        translation_key="power_off",
        icon="mdi:power",
        entity_category=EntityCategory.CONFIG,
        press_fn=async_power_off,
    ),
)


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
        lambda device: [
            One2TrackButton(data, device, description) for description in BUTTON_DESCRIPTIONS
        ],
    )


class One2TrackButton(One2TrackEntity, ButtonEntity):
    entity_description: One2TrackButtonDescription

    def __init__(
        self,
        data: One2TrackData,
        device: TrackerDevice,
        description: One2TrackButtonDescription,
    ) -> None:
        coordinator: GpsCoordinator = data.coordinator
        super().__init__(coordinator, device)
        self._data = data
        self.entity_description = description
        self._attr_unique_id = f"{device['uuid']}_{description.key}"

    async def async_press(self) -> None:
        await self.entity_description.press_fn(self._data, self._uuid)
