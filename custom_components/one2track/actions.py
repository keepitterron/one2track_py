"""Device actions shared by the services, buttons and notify entities."""

import logging

from aiohttp import ClientError
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .client import AuthenticationError, One2TrackError
from .coordinator import One2TrackData

LOGGER = logging.getLogger(__name__)


async def async_send_message(data: One2TrackData, device_uuid: str, message: str) -> None:
    message = message.strip()
    if not message:
        raise ServiceValidationError("The message cannot be empty")
    LOGGER.debug("Sending message to %s", device_uuid)
    await _run(data.client.send_message(device_uuid, message), "send the message")


async def async_locate(data: One2TrackData, device_uuid: str) -> None:
    LOGGER.debug("Requesting a fresh position from %s", device_uuid)
    await _run(data.client.force_update(device_uuid), "request a fresh position")
    data.coordinator.async_schedule_locate_refreshes()


async def async_power_off(data: One2TrackData, device_uuid: str) -> None:
    LOGGER.info("Powering off One2Track device %s", device_uuid)
    await _run(data.client.power_off(device_uuid), "power off the device")


async def _run(request, action: str) -> None:
    try:
        accepted = await request
    except AuthenticationError as err:
        raise HomeAssistantError(f"Could not {action}: One2Track rejected the login") from err
    except (One2TrackError, ClientError, TimeoutError) as err:
        raise HomeAssistantError(f"Could not {action}: One2Track is unreachable") from err
    if not accepted:
        raise HomeAssistantError(f"Could not {action}: One2Track refused the request")
