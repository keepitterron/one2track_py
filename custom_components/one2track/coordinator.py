import asyncio
import logging
from dataclasses import dataclass
from datetime import timedelta

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HassJob, HomeAssistant, callback
from homeassistant.exceptions import ConfigEntryAuthFailed
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.update_coordinator import (
    DataUpdateCoordinator,
    UpdateFailed,
)
from homeassistant.util import dt as dt_util

from .client import AuthenticationError, GpsClient, SiteUnavailableError, TrackerDevice
from .common import (
    BACKOFF_MULTIPLIER,
    DEFAULT_UPDATE_RATE_MIN,
    LOCATE_REFRESH_DELAYS,
    MAX_UPDATE_RATE_MIN,
)

LOGGER = logging.getLogger(__name__)


@dataclass
class One2TrackData:
    """Runtime data stored on the config entry."""

    client: GpsClient
    coordinator: "GpsCoordinator"


type One2TrackConfigEntry = ConfigEntry[One2TrackData]


class GpsCoordinator(DataUpdateCoordinator[dict[str, TrackerDevice]]):
    """Polls the One2Track portal; data is keyed by device UUID."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry, gps_api: GpsClient):
        super().__init__(
            hass,
            LOGGER,
            config_entry=entry,
            name="One2Track",
            update_interval=timedelta(minutes=DEFAULT_UPDATE_RATE_MIN),
            always_update=False,
        )
        self.gps_api = gps_api
        self.last_update = None
        self._consecutive_failures = 0
        self._pending_refreshes: list[CALLBACK_TYPE] = []
        self._refresh_job = HassJob(self._async_delayed_refresh, cancel_on_shutdown=True)

    async def _async_update_data(self) -> dict[str, TrackerDevice]:
        """Fetch data from API endpoint."""
        try:
            async with asyncio.timeout(30):
                devices = await self.gps_api.update()

            LOGGER.debug("Update from the coordinator %s", devices)
            self.last_update = dt_util.utcnow()
            if self._consecutive_failures:
                LOGGER.info(
                    "One2Track API recovered after %s failed attempt(s)",
                    self._consecutive_failures,
                )
            self._consecutive_failures = 0
            self.update_interval = timedelta(minutes=DEFAULT_UPDATE_RATE_MIN)
            return {device["uuid"]: device for device in devices}

        except AuthenticationError as err:
            # Confirmed bad/expired credentials — trigger HA's native reauth flow.
            LOGGER.error("One2Track authentication failed, reauthentication required: %s", err)
            raise ConfigEntryAuthFailed(f"Authentication failed: {err}") from err

        except (ClientError, SiteUnavailableError, TimeoutError) as err:
            self._consecutive_failures += 1
            if self._consecutive_failures == 1:
                LOGGER.error("Error updating from One2Track API: %s", err)
            else:
                LOGGER.debug(
                    "Error updating from One2Track API (failure #%s): %s",
                    self._consecutive_failures,
                    err,
                )

            backoff_minutes = min(
                DEFAULT_UPDATE_RATE_MIN * (BACKOFF_MULTIPLIER ** (self._consecutive_failures - 1)),
                MAX_UPDATE_RATE_MIN,
            )
            self.update_interval = timedelta(minutes=backoff_minutes)

            raise UpdateFailed(f"Error communicating with API: {err}") from err

    @callback
    def async_schedule_locate_refreshes(self) -> None:
        """Poll again once the watch has had time to upload a fresh position."""
        self._cancel_pending_refreshes()
        self._pending_refreshes = [
            async_call_later(self.hass, delay, self._refresh_job) for delay in LOCATE_REFRESH_DELAYS
        ]

    async def _async_delayed_refresh(self, _now) -> None:
        await self.async_request_refresh()

    @callback
    def _cancel_pending_refreshes(self) -> None:
        for cancel in self._pending_refreshes:
            cancel()
        self._pending_refreshes = []

    async def async_shutdown(self) -> None:
        self._cancel_pending_refreshes()
        await super().async_shutdown()
