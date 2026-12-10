"""End-to-end tests of the integration inside a real Home Assistant instance."""

import copy
from datetime import timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
import voluptuous as vol
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import area_registry as ar
from homeassistant.helpers import device_registry as dr
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.one2track.client import AuthenticationError
from custom_components.one2track.common import (
    CONF_ID,
    CONF_PASSWORD,
    CONF_USER_NAME,
    DOMAIN,
    LOCATE_REFRESH_DELAYS,
)

UUID = "uuid-1"

DEVICE = {
    "id": 1,
    "serial_number": "SN123",
    "name": "Kid Watch",
    "phone_number": "+31600000000",
    "status": "GPS",
    "uuid": UUID,
    "last_location": {
        "id": 10,
        "last_communication": "2026-12-10T10:00:00.000+01:00",
        "last_location_update": "2026-12-10T09:58:00.000+01:00",
        "address": "Damrak 1, Amsterdam",
        "latitude": "52.3780",
        "longitude": "4.9000",
        "altitude": "3.5",
        "location_type": "GPS",
        "signal_strength": 80,
        "satellite_count": 7,
        "speed": "4.2",
        "battery_percentage": 64,
        "meta_data": {"tumble": "0", "steps": "1234", "accuracy_meters": 12.0},
        "host": "h",
        "port": 1,
    },
    "simcard": {"balance_cents": 1250, "tariff_type": "prepaid"},
}


@pytest.fixture
def client():
    api = MagicMock()
    api.install = AsyncMock(return_value="acc")
    api.update = AsyncMock(return_value=[copy.deepcopy(DEVICE)])
    api.send_message = AsyncMock(return_value=True)
    api.force_update = AsyncMock(return_value=True)
    api.power_off = AsyncMock(return_value=True)
    api.session = MagicMock()
    api.session.close = AsyncMock()
    with patch("custom_components.one2track.get_client", return_value=api):
        yield api


@pytest.fixture
def entry(hass: HomeAssistant) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        unique_id="acc",
        data={CONF_USER_NAME: "user", CONF_PASSWORD: "pass", CONF_ID: "acc"},
    )
    entry.add_to_hass(hass)
    return entry


async def _setup(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()


def _device_id(hass: HomeAssistant) -> str:
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, UUID)})
    assert device is not None
    return device.id


async def test_entities_created(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    assert entry.state is ConfigEntryState.LOADED

    tracker = hass.states.get("device_tracker.kid_watch")
    assert tracker.attributes["latitude"] == pytest.approx(52.378)
    assert tracker.attributes["gps_accuracy"] == 12

    assert hass.states.get("sensor.kid_watch_battery").state == "64"
    assert hass.states.get("sensor.kid_watch_sim_balance").state == "12.5"
    assert hass.states.get("sensor.kid_watch_status").state == "gps"
    assert hass.states.get("sensor.kid_watch_steps").state == "1234"
    assert (
        hass.states.get("sensor.kid_watch_last_location_update").state
        == "2026-12-10T08:58:00+00:00"
    )
    assert hass.states.get("binary_sensor.kid_watch_fall_detected").state == "off"
    assert hass.states.get("button.kid_watch_locate_now") is not None
    assert hass.states.get("button.kid_watch_power_off") is not None
    assert hass.states.get("notify.kid_watch_message") is not None


async def test_unexpected_values_do_not_break_entities(hass: HomeAssistant, client, entry) -> None:
    device = copy.deepcopy(DEVICE)
    device["status"] = "SLEEPING"
    device["last_location"].update(
        {"speed": "", "altitude": None, "last_location_update": "garbage", "meta_data": None}
    )
    client.update.return_value = [device]
    await _setup(hass, entry)

    assert hass.states.get("sensor.kid_watch_status").state == "sleeping"
    assert hass.states.get("sensor.kid_watch_speed").state == "unknown"
    assert hass.states.get("sensor.kid_watch_last_location_update").state == "unknown"
    assert hass.states.get("device_tracker.kid_watch").attributes["gps_accuracy"] == 10


async def test_locate_button_polls_again_after_delays(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    calls_before = client.update.call_count

    await hass.services.async_call(
        "button", "press", {"entity_id": "button.kid_watch_locate_now"}, blocking=True
    )
    client.force_update.assert_awaited_once_with(UUID)
    assert client.update.call_count == calls_before

    now = dt_util.utcnow()
    for delay in LOCATE_REFRESH_DELAYS:
        # Fire past the request-refresh debouncer as well.
        async_fire_time_changed(hass, now + timedelta(seconds=delay + 15))
        await hass.async_block_till_done()
    assert client.update.call_count == calls_before + len(LOCATE_REFRESH_DELAYS)


async def test_power_off_button(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    await hass.services.async_call(
        "button", "press", {"entity_id": "button.kid_watch_power_off"}, blocking=True
    )
    client.power_off.assert_awaited_once_with(UUID)


async def test_notify_entity_sends_message(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    await hass.services.async_call(
        "notify",
        "send_message",
        {"entity_id": "notify.kid_watch_message", "message": "Dinner!"},
        blocking=True,
    )
    client.send_message.assert_awaited_once_with(UUID, "Dinner!")


async def test_send_message_service_targets_device(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    await hass.services.async_call(
        DOMAIN,
        "send_message",
        {"device_id": _device_id(hass), "message": "Come home"},
        blocking=True,
    )
    client.send_message.assert_awaited_once_with(UUID, "Come home")


async def test_service_accepts_any_entity_of_the_device(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    await hass.services.async_call(
        DOMAIN,
        "force_update",
        {"entity_id": ["sensor.kid_watch_battery", "device_tracker.kid_watch"]},
        blocking=True,
    )
    # Two entities of the same watch: the watch is only asked once.
    client.force_update.assert_awaited_once_with(UUID)


async def test_service_rejects_foreign_entity(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            DOMAIN, "power_off", {"entity_id": "light.kitchen"}, blocking=True
        )
    client.power_off.assert_not_awaited()


async def test_send_message_rejects_blank_message(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    with pytest.raises(vol.Invalid):
        await hass.services.async_call(
            DOMAIN,
            "send_message",
            {"entity_id": "device_tracker.kid_watch", "message": "   "},
            blocking=True,
        )
    client.send_message.assert_not_awaited()


async def test_refused_action_raises(hass: HomeAssistant, client, entry) -> None:
    client.send_message.return_value = False
    await _setup(hass, entry)
    with pytest.raises(HomeAssistantError, match="refused"):
        await hass.services.async_call(
            DOMAIN,
            "send_message",
            {"entity_id": "device_tracker.kid_watch", "message": "Hi"},
            blocking=True,
        )


async def test_device_missing_from_portal_becomes_unavailable(
    hass: HomeAssistant, client, entry
) -> None:
    await _setup(hass, entry)
    client.update.return_value = []
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()
    assert hass.states.get("sensor.kid_watch_battery").state == STATE_UNAVAILABLE


async def test_unload_closes_session(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    client.session.close.assert_awaited()


async def test_auth_failure_starts_reauth_and_closes_session(
    hass: HomeAssistant, client, entry
) -> None:
    client.install.side_effect = AuthenticationError("bad")
    assert not await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_ERROR
    assert list(entry.async_get_active_flows(hass, {"reauth"}))
    client.session.close.assert_awaited()


SECOND = {**copy.deepcopy(DEVICE), "uuid": "uuid-2", "name": "Second Watch", "serial_number": "SN2"}


async def test_service_targets_area(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    area = ar.async_get(hass).async_create("Hallway")
    dr.async_get(hass).async_update_device(_device_id(hass), area_id=area.id)

    await hass.services.async_call(DOMAIN, "force_update", {"area_id": area.id}, blocking=True)
    client.force_update.assert_awaited_once_with(UUID)


async def test_service_area_without_watch_raises(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    area = ar.async_get(hass).async_create("Garage")
    with pytest.raises(ServiceValidationError, match="No One2Track watch"):
        await hass.services.async_call(DOMAIN, "force_update", {"area_id": area.id}, blocking=True)


async def test_service_tries_every_watch_and_reports_failures(
    hass: HomeAssistant, client, entry
) -> None:
    client.update.return_value = [copy.deepcopy(DEVICE), copy.deepcopy(SECOND)]
    client.send_message.side_effect = lambda uuid, _msg: uuid != UUID
    await _setup(hass, entry)

    with pytest.raises(HomeAssistantError, match="Kid Watch") as err:
        await hass.services.async_call(
            DOMAIN,
            "send_message",
            {
                "entity_id": ["device_tracker.kid_watch", "device_tracker.second_watch"],
                "message": "Hi",
            },
            blocking=True,
        )
    assert "Second Watch" not in str(err.value)
    assert client.send_message.await_count == 2


async def test_notify_title_is_included(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    await hass.services.async_call(
        "notify",
        "send_message",
        {"entity_id": "notify.kid_watch_message", "title": "Dinner", "message": "Come home"},
        blocking=True,
    )
    client.send_message.assert_awaited_once_with(UUID, "Dinner: Come home")


async def test_watch_added_later_gets_entities(hass: HomeAssistant, client, entry) -> None:
    await _setup(hass, entry)
    assert hass.states.get("device_tracker.second_watch") is None

    client.update.return_value = [copy.deepcopy(DEVICE), copy.deepcopy(SECOND)]
    await entry.runtime_data.coordinator.async_refresh()
    await hass.async_block_till_done()

    assert hass.states.get("device_tracker.second_watch") is not None
    assert hass.states.get("sensor.second_watch_battery").state == "64"
    assert hass.states.get("button.second_watch_locate_now") is not None
    # Existing entities are not added twice.
    assert len(hass.states.async_entity_ids("device_tracker")) == 2
