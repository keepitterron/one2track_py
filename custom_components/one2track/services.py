from collections.abc import Awaitable, Callable

import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant, ServiceCall, callback
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.target import TargetSelection, async_extract_referenced_entity_ids

from .actions import async_locate, async_power_off, async_send_message
from .common import DOMAIN
from .coordinator import One2TrackData

SERVICE_SEND_MESSAGE = "send_message"
SERVICE_FORCE_UPDATE = "force_update"
SERVICE_POWER_OFF = "power_off"
ATTR_MESSAGE = "message"

TARGET_SCHEMA = cv.make_entity_service_schema({})
SEND_MESSAGE_SCHEMA = cv.make_entity_service_schema(
    {vol.Required(ATTR_MESSAGE): vol.All(cv.string, str.strip, vol.Length(min=1))}
)

type DeviceAction = Callable[[One2TrackData, str], Awaitable[None]]


def _resolve_targets(hass: HomeAssistant, call: ServiceCall) -> dict[str, One2TrackData]:
    """Map the call's target (entities, devices, areas, floors, labels) to watch UUIDs.

    Anything explicitly targeted must be One2Track; areas, floors and labels may
    contain other things, which are ignored.
    """
    ent_reg = er.async_get(hass)
    dev_reg = dr.async_get(hass)
    selection = TargetSelection(call.data)
    selected = async_extract_referenced_entity_ids(hass, selection)

    device_ids = set(selected.referenced_devices)
    for entity_id in selected.referenced | selected.indirectly_referenced:
        entity = ent_reg.async_get(entity_id)
        if entity is None or entity.platform != DOMAIN or entity.device_id is None:
            if entity_id in selection.entity_ids:
                raise ServiceValidationError(f"{entity_id} is not a One2Track entity")
            continue
        device_ids.add(entity.device_id)

    targets: dict[str, One2TrackData] = {}
    for device_id in device_ids:
        device = dev_reg.async_get(device_id)
        uuid = next(
            (ident for domain, ident in (device.identifiers if device else ()) if domain == DOMAIN),
            None,
        )
        if device is None or uuid is None:
            if device_id in selection.device_ids:
                raise ServiceValidationError(f"Device {device_id} is not a One2Track device")
            continue
        targets[uuid] = _runtime_data_for(hass, device, uuid)

    if not targets:
        raise ServiceValidationError("No One2Track watch found in the selected target")
    return targets


def _runtime_data_for(hass: HomeAssistant, device: dr.DeviceEntry, uuid: str) -> One2TrackData:
    for entry_id in device.config_entries:
        entry = hass.config_entries.async_get_entry(entry_id)
        if (
            entry is not None
            and entry.domain == DOMAIN
            and entry.state is ConfigEntryState.LOADED
            and uuid in (entry.runtime_data.coordinator.data or {})
        ):
            return entry.runtime_data
    raise ServiceValidationError(f"One2Track device {device.name or uuid} is not available")


async def _run_for_targets(hass: HomeAssistant, call: ServiceCall, action: DeviceAction) -> None:
    """Run the action on every targeted watch, even if one of them fails."""
    targets = _resolve_targets(hass, call)
    failures: list[tuple[str, HomeAssistantError]] = []
    for uuid, data in targets.items():
        try:
            await action(data, uuid)
        except HomeAssistantError as err:
            name = (data.coordinator.data or {}).get(uuid, {}).get("name") or uuid
            failures.append((name, err))

    if not failures:
        return
    if len(targets) == 1:
        raise failures[0][1]
    raise HomeAssistantError("; ".join(f"{name}: {err}" for name, err in failures))


@callback
def async_setup_services(hass: HomeAssistant) -> None:
    """Register the One2Track services (once, when the integration loads)."""

    async def handle_send_message(call: ServiceCall) -> None:
        message = call.data[ATTR_MESSAGE]
        await _run_for_targets(
            hass, call, lambda data, uuid: async_send_message(data, uuid, message)
        )

    async def handle_force_update(call: ServiceCall) -> None:
        await _run_for_targets(hass, call, async_locate)

    async def handle_power_off(call: ServiceCall) -> None:
        await _run_for_targets(hass, call, async_power_off)

    hass.services.async_register(
        DOMAIN, SERVICE_SEND_MESSAGE, handle_send_message, schema=SEND_MESSAGE_SCHEMA
    )
    hass.services.async_register(
        DOMAIN, SERVICE_FORCE_UPDATE, handle_force_update, schema=TARGET_SCHEMA
    )
    hass.services.async_register(DOMAIN, SERVICE_POWER_OFF, handle_power_off, schema=TARGET_SCHEMA)
