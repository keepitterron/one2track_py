from aiohttp import ClientError
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.typing import ConfigType

from .client import AuthenticationError, One2TrackConfig, SiteUnavailableError, get_client
from .common import CONF_ID, CONF_PASSWORD, CONF_USER_NAME, DOMAIN, LOGGER
from .coordinator import GpsCoordinator, One2TrackConfigEntry, One2TrackData
from .services import async_setup_services

PLATFORMS = [
    Platform.DEVICE_TRACKER,
    Platform.SENSOR,
    Platform.BINARY_SENSOR,
    Platform.BUTTON,
    Platform.NOTIFY,
]

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    async_setup_services(hass)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: One2TrackConfigEntry) -> bool:
    """Set up One2Track Data from a config entry."""
    config = One2TrackConfig(
        username=entry.data[CONF_USER_NAME],
        password=entry.data[CONF_PASSWORD],
        id=entry.data[CONF_ID],
    )
    api = get_client(config)
    # Also runs when setup fails, so the HTTP session is never leaked.
    entry.async_on_unload(api.session.close)

    try:
        account_id = await api.install()
    except AuthenticationError as ex:
        LOGGER.error("One2Track authentication failed during setup, reauthentication required")
        raise ConfigEntryAuthFailed from ex
    except (ClientError, SiteUnavailableError, TimeoutError) as ex:
        LOGGER.error("Could not retrieve details from One2Track API")
        raise ConfigEntryNotReady from ex

    if account_id != entry.data[CONF_ID]:
        LOGGER.error(
            "Unexpected initial account id: %s. Expected: %s",
            account_id,
            entry.data[CONF_ID],
        )
        raise ConfigEntryNotReady

    coordinator = GpsCoordinator(hass, entry, api)
    await coordinator.async_config_entry_first_refresh()

    entry.runtime_data = One2TrackData(client=api, coordinator=coordinator)
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: One2TrackConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
