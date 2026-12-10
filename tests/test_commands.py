"""Tests for device actions sent by the client (messages and function commands)."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from custom_components.one2track.client.client_types import (
    AuthenticationError,
    One2TrackConfig,
    SiteUnavailableError,
)
from custom_components.one2track.client.gps_client import GpsClient


class TestSendFunction:
    @pytest.fixture
    def client(self):
        config = One2TrackConfig(username="user", password="pass", id="test_id")
        session = AsyncMock()
        c = GpsClient(config, session)
        c._cookie = "existing_session"
        return c

    @pytest.mark.asyncio
    async def test_power_off_sends_correct_code(self, client):
        mock_csrf_response = MagicMock()
        mock_csrf_response.status = 200
        mock_csrf_response.text = AsyncMock(
            return_value='<meta name="csrf-token" content="csrf_tok" />'
        )
        mock_csrf_response.headers = MagicMock()
        mock_csrf_response.headers.getall = MagicMock(return_value=[])

        mock_func_response = MagicMock()
        mock_func_response.status = 200

        client.session.get = AsyncMock(return_value=mock_csrf_response)
        client.session.post = AsyncMock(return_value=mock_func_response)

        result = await client.power_off("device-uuid-123")

        assert result is True
        call_args = client.session.post.call_args
        assert "api/devices/device-uuid-123/functions" in call_args[0][0]
        post_data = call_args[1]["data"]
        assert post_data["function[code]"] == "0048"
        assert post_data["function[name]"] == "Shutdown"

    @pytest.mark.asyncio
    async def test_force_update_sends_correct_code(self, client):
        mock_csrf_response = MagicMock()
        mock_csrf_response.status = 200
        mock_csrf_response.text = AsyncMock(
            return_value='<meta name="csrf-token" content="csrf_tok" />'
        )
        mock_csrf_response.headers = MagicMock()
        mock_csrf_response.headers.getall = MagicMock(return_value=[])

        mock_func_response = MagicMock()
        mock_func_response.status = 200

        client.session.get = AsyncMock(return_value=mock_csrf_response)
        client.session.post = AsyncMock(return_value=mock_func_response)

        result = await client.force_update("device-uuid-456")

        assert result is True
        call_args = client.session.post.call_args
        assert "api/devices/device-uuid-456/functions" in call_args[0][0]
        post_data = call_args[1]["data"]
        assert post_data["function[code]"] == "0039"
        assert post_data["function[name]"] == "Actieve positioneringmodus"

    @pytest.mark.asyncio
    async def test_returns_false_on_non_200(self, client):
        mock_csrf_response = MagicMock()
        mock_csrf_response.status = 200
        mock_csrf_response.text = AsyncMock(return_value='<meta name="csrf-token" content="tok" />')
        mock_csrf_response.headers = MagicMock()
        mock_csrf_response.headers.getall = MagicMock(return_value=[])

        mock_func_response = MagicMock()
        mock_func_response.status = 422

        client.session.get = AsyncMock(return_value=mock_csrf_response)
        client.session.post = AsyncMock(return_value=mock_func_response)

        result = await client.power_off("device-uuid")
        assert result is False


def _csrf_response():
    resp = MagicMock()
    resp.status = 200
    resp.text = AsyncMock(return_value='<meta name="csrf-token" content="tok" />')
    resp.headers = MagicMock()
    resp.headers.getall = MagicMock(return_value=[])
    return resp


def _action_response(status, location=None):
    resp = MagicMock()
    resp.status = status
    resp.headers = {"Location": location} if location else {}
    return resp


class TestPostAction:
    @pytest.fixture
    def client(self):
        config = One2TrackConfig(username="user", password="pass", id="acc")
        c = GpsClient(config, AsyncMock())
        c._cookie = "existing_session"
        c.session.get = AsyncMock(return_value=_csrf_response())
        return c

    @pytest.mark.asyncio
    async def test_redirect_to_sign_in_logs_in_again_and_retries(self, client):
        expired = _action_response(302, "https://www.one2trackgps.com/auth/users/sign_in")
        ok = _action_response(200)
        client.session.post = AsyncMock(side_effect=[expired, ok])

        async def relogin():
            client._cookie = "fresh_session"

        with (
            patch.object(client, "_login", side_effect=relogin) as login,
            patch.object(client, "_get_user_id", AsyncMock(return_value="acc")),
        ):
            assert await client.send_message("uuid", "hi") is True

        login.assert_awaited_once()
        assert client.session.post.await_count == 2
        expired.release.assert_called_once()
        ok.release.assert_called_once()

    @pytest.mark.asyncio
    async def test_gives_up_after_second_rejection(self, client):
        client.session.post = AsyncMock(return_value=_action_response(401))

        async def relogin():
            client._cookie = "fresh_session"

        with (
            patch.object(client, "_login", side_effect=relogin),
            patch.object(client, "_get_user_id", AsyncMock(return_value="acc")),
        ):
            with pytest.raises(AuthenticationError):
                await client.power_off("uuid")
        assert client.session.post.await_count == 2

    @pytest.mark.asyncio
    async def test_other_redirect_counts_as_accepted(self, client):
        client.session.post = AsyncMock(
            return_value=_action_response(302, "https://www.one2trackgps.com/devices/uuid")
        )
        assert await client.send_message("uuid", "hi") is True

    @pytest.mark.asyncio
    async def test_server_error_is_site_unavailable(self, client):
        client.session.post = AsyncMock(return_value=_action_response(503))
        with pytest.raises(SiteUnavailableError):
            await client.force_update("uuid")

    @pytest.mark.asyncio
    async def test_send_message_posts_form(self, client):
        client.session.post = AsyncMock(return_value=_action_response(200))
        await client.send_message("uuid-9", "Come home")
        url, kwargs = client.session.post.call_args[0][0], client.session.post.call_args[1]
        assert url.endswith("/devices/uuid-9/messages")
        assert kwargs["data"]["device_message[message]"] == "Come home"
        assert kwargs["data"]["authenticity_token"] == "tok"
        assert kwargs["headers"]["x-csrf-token"] == "tok"
        assert kwargs["allow_redirects"] is False

    @pytest.mark.asyncio
    async def test_forbidden_after_fresh_login_is_refused_not_auth_error(self, client):
        client.session.post = AsyncMock(return_value=_action_response(403))

        async def relogin():
            client._cookie = "fresh_session"

        with (
            patch.object(client, "_login", side_effect=relogin),
            patch.object(client, "_get_user_id", AsyncMock(return_value="acc")),
        ):
            assert await client.power_off("uuid") is False


class TestUpdateRelogin:
    @pytest.mark.asyncio
    async def test_expired_session_logs_in_again_instead_of_failing(self):
        config = One2TrackConfig(username="user", password="pass", id="acc")
        client = GpsClient(config, AsyncMock())
        client._cookie = "expired"

        rejected = _action_response(401)
        devices = MagicMock()
        devices.status = 200
        devices.json = AsyncMock(return_value=[{"device": {"uuid": "u1"}}])
        client.session.get = AsyncMock(side_effect=[rejected, _csrf_response(), devices])

        async def relogin():
            client._cookie = "fresh_session"

        with (
            patch.object(client, "_login", side_effect=relogin) as login,
            patch.object(client, "_get_user_id", AsyncMock(return_value="acc")),
        ):
            assert await client.update() == [{"uuid": "u1"}]
        login.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_bad_credentials_still_raise(self):
        config = One2TrackConfig(username="user", password="wrong", id="acc")
        client = GpsClient(config, AsyncMock())
        client._cookie = "expired"
        client.session.get = AsyncMock(side_effect=[_action_response(401), _csrf_response()])

        with patch.object(client, "_login", AsyncMock(side_effect=AuthenticationError("Invalid"))):
            with pytest.raises(AuthenticationError):
                await client.update()
