import asyncio
import logging
import re
from collections.abc import Callable
from http.cookies import SimpleCookie

from aiohttp import ClientSession

from .client_types import (
    AuthenticationError,
    One2TrackConfig,
    SiteUnavailableError,
    TrackerDevice,
)

_LOGGER = logging.getLogger(__name__)

BASE_URL = "https://www.one2trackgps.com"
LOGIN_URL = f"{BASE_URL}/auth/users/sign_in"
DEVICE_URL = f"{BASE_URL}/users/{{account_id}}/devices"
SESSION_COOKIE = "_iadmin"


class GpsClient:
    def __init__(self, config: One2TrackConfig, session: ClientSession) -> None:
        self.config = config
        self.account_id: str = config.id or ""
        self.session = session
        self._cookie: str = ""
        self._csrf: str = ""
        self._auth_lock = asyncio.Lock()

    async def install(self) -> str:
        await self._get_csrf()
        await self._login()
        return await self._get_user_id()

    async def update(self) -> list[TrackerDevice]:
        await self._ensure_authenticated()
        try:
            return await self._get_device_data()
        except AuthenticationError:
            # Usually the portal session simply expired: log in again once with
            # the stored credentials. Only a failing login means bad credentials.
            _LOGGER.debug("Session rejected while polling, logging in again")
            await self._ensure_authenticated()
            return await self._get_device_data()

    async def power_off(self, device_uuid: str) -> bool:
        """Shut down the device remotely."""
        return await self._send_function(device_uuid, "0048", "Shutdown")

    async def force_update(self, device_uuid: str) -> bool:
        """Activate positioning mode on the device for ~2 minutes."""
        return await self._send_function(device_uuid, "0039", "Actieve positioneringmodus")

    async def send_message(self, device_uuid: str, message: str) -> bool:
        """Send a text message to a One2Track device."""
        url = f"{BASE_URL}/devices/{device_uuid}/messages"
        headers = {
            "content-type": "application/x-www-form-urlencoded;charset=UTF-8",
            "accept": "text/vnd.turbo-stream.html, text/html, application/xhtml+xml",
        }
        return await self._post_action(
            url,
            lambda csrf: {
                "utf8": "✓",
                "authenticity_token": csrf,
                "device_message[message]": message,
            },
            headers,
        )

    # ------------------------------------------------------------------
    # Internal auth flow
    # ------------------------------------------------------------------

    async def _ensure_authenticated(self) -> None:
        async with self._auth_lock:
            if not self._cookie:
                _LOGGER.debug("No session cookie, performing login")
                await self._get_csrf()
                await self._login()
                await self._get_user_id()

    def _clear_session(self) -> None:
        self._cookie = ""
        self._csrf = ""

    async def _get_csrf(self) -> None:
        response = await self._request(LOGIN_URL)
        if response.status != 200:
            response.release()
            # No credentials were sent yet, so a non-200 here can never confirm
            # bad credentials — treat it as a transient/site issue.
            raise SiteUnavailableError(f"Login page unavailable (status {response.status})")

        html = await response.text()
        self._csrf = self._parse_csrf(html)
        cookie = self._extract_cookie(response)
        if cookie:
            self._cookie = cookie

    async def _login(self) -> None:
        login_data = {
            "authenticity_token": self._csrf,
            "user[login]": self.config.username,
            "user[password]": self.config.password,
            "gdpr": "1",
            "user[remember_me]": "1",
        }
        response = await self._request(LOGIN_URL, data=login_data, allow_redirects=False)
        response.release()

        if response.status == 302:
            new_cookie = self._extract_cookie(response)
            if new_cookie:
                self._cookie = new_cookie
                return
            # Redirected but no session cookie came back — odd server behavior,
            # not proof of bad credentials.
            raise SiteUnavailableError("Login redirected without session cookie")

        if response.status >= 500 or response.status == 429:
            raise SiteUnavailableError(f"Login endpoint unavailable (status {response.status})")

        if response.status == 200:
            # The site re-rendered the sign-in form, which is exactly what
            # happens on a wrong username/password.
            raise AuthenticationError("Invalid username or password")

        raise SiteUnavailableError(f"Unexpected login response (status {response.status})")

    async def _get_user_id(self) -> str:
        response = await self._request(f"{BASE_URL}/", allow_redirects=False)
        response.release()
        if response.status >= 500 or response.status == 429:
            raise SiteUnavailableError(f"Account page unavailable (status {response.status})")
        if response.status != 302 or "Location" not in response.headers:
            raise AuthenticationError("Could not determine account ID")

        location = response.headers["Location"]
        self.account_id = location.split("/")[4]
        return self.account_id

    async def _fresh_csrf_token(self) -> str:
        """Fetch a fresh CSRF token (needed before each action request)."""
        response = await self._request(LOGIN_URL)
        if response.status != 200:
            response.release()
            raise SiteUnavailableError(f"Could not get CSRF token (status {response.status})")

        html = await response.text()
        new_cookie = self._extract_cookie(response)
        if new_cookie:
            self._cookie = new_cookie
        return self._parse_csrf(html)

    async def _send_function(self, device_uuid: str, code: str, name: str) -> bool:
        """Send a function command to a device."""
        url = f"{BASE_URL}/api/devices/{device_uuid}/functions"
        headers = {
            "x-requested-with": "XMLHttpRequest",
            "content-type": "application/x-www-form-urlencoded; charset=UTF-8",
        }
        return await self._post_action(
            url,
            lambda _csrf: {
                "utf8": "✓",
                "function[code]": code,
                "function[name]": name,
            },
            headers,
        )

    async def _post_action(
        self,
        url: str,
        build_data: Callable[[str], dict[str, str]],
        headers: dict[str, str],
    ) -> bool:
        """POST a device action, logging in again once if the session has expired.

        Returns True when the portal accepted the action. Redirects are not
        followed: a redirect to the sign-in page means the session expired,
        any other redirect is the portal's normal response to a successful form post.
        """
        for attempt in range(2):
            await self._ensure_authenticated()
            csrf = await self._fresh_csrf_token()
            response = await self._request(
                url,
                data=build_data(csrf),
                allow_redirects=False,
                extra_headers={**headers, "x-csrf-token": csrf},
            )
            response.release()
            status = response.status

            if self._is_session_expired(response):
                if attempt == 0:
                    _LOGGER.debug("Session expired during action (status %s)", status)
                    self._clear_session()
                    continue
                if status == 403:
                    # Logged in again and still forbidden: the action itself is refused.
                    _LOGGER.debug("Action forbidden by One2Track after a fresh login")
                    return False
                self._clear_session()
                raise AuthenticationError("Session rejected after logging in again")

            if 200 <= status < 400:
                return True

            if status >= 500 or status == 429:
                raise SiteUnavailableError(f"Action failed (status {status})")

            _LOGGER.debug("Action rejected by One2Track (status %s)", status)
            return False

        return False  # pragma: no cover - loop always returns or raises

    @staticmethod
    def _is_session_expired(response) -> bool:
        if response.status in (401, 403):
            return True
        if 300 <= response.status < 400:
            return "sign_in" in response.headers.get("Location", "")
        return False

    async def _get_device_data(self) -> list[TrackerDevice]:
        url = DEVICE_URL.format(account_id=self.account_id)
        response = await self._request(url, use_json=True)

        if response.status in (401, 403):
            # Session/credentials confirmed rejected — force a fresh login next time.
            _LOGGER.debug("Session rejected (status %s), clearing cached session", response.status)
            response.release()
            self._clear_session()
            raise AuthenticationError(f"API returned status {response.status}")

        if response.status != 200:
            # Transient failure (5xx, rate limiting, unexpected status) — keep the
            # session, the server is just having issues. Logging policy for
            # repeated failures lives in the coordinator, not here.
            _LOGGER.debug("Cannot get devices, status %s", response.status)
            response.release()
            raise SiteUnavailableError(f"API returned status {response.status}")

        data = await response.json(content_type=None)
        _LOGGER.debug("Got %s devices", len(data))
        return [item["device"] for item in data]

    # ------------------------------------------------------------------
    # HTTP helper — sends cookies via raw header to avoid session jar issues
    # ------------------------------------------------------------------

    async def _request(
        self,
        url: str,
        *,
        data: dict | None = None,
        allow_redirects: bool = True,
        use_json: bool = False,
        extra_headers: dict | None = None,
    ):
        headers: dict[str, str] = {}

        if data is not None:
            headers["content-type"] = "application/x-www-form-urlencoded"
        if use_json:
            headers["content-type"] = "application/json"
            headers["Accept"] = "application/json"
        if extra_headers:
            headers.update(extra_headers)

        # Build cookie header manually so the session's cookie jar
        # never interferes with our authentication state.
        cookie_parts = ["accepted_cookies=true"]
        if self._cookie:
            cookie_parts.append(f"{SESSION_COOKIE}={self._cookie}")
        headers["Cookie"] = "; ".join(cookie_parts)

        _LOGGER.debug("[http] %s", url)

        if data is not None:
            return await self.session.post(
                url, data=data, headers=headers, allow_redirects=allow_redirects
            )
        return await self.session.get(url, headers=headers, allow_redirects=allow_redirects)

    # ------------------------------------------------------------------
    # Parsing helpers
    # ------------------------------------------------------------------

    @staticmethod
    def _extract_cookie(response) -> str:
        """Extract the session cookie from a response's Set-Cookie headers."""
        for header_value in response.headers.getall("Set-Cookie", []):
            sc = SimpleCookie()
            sc.load(header_value)
            if SESSION_COOKIE in sc and sc[SESSION_COOKIE].value:
                return sc[SESSION_COOKIE].value
        return ""

    @staticmethod
    def _parse_csrf(html: str) -> str:
        """Extract the CSRF token from a login page's HTML."""
        m = re.search(r'name="csrf-token"\s+content="([^"]+)"', html)
        if not m:
            # Page structure doesn't match what we expect (maintenance page,
            # botwall, A/B test) — not proof of bad credentials.
            raise SiteUnavailableError("CSRF token not found on page")
        return m.group(1)
