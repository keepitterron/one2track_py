from aiohttp import ClientSession, ClientTimeout, DummyCookieJar

from .client_types import AuthenticationError as AuthenticationError
from .client_types import One2TrackConfig as One2TrackConfig
from .client_types import One2TrackError as One2TrackError
from .client_types import SiteUnavailableError as SiteUnavailableError
from .client_types import TrackerDevice as TrackerDevice
from .gps_client import GpsClient as GpsClient

REQUEST_TIMEOUT = ClientTimeout(total=30)


def get_client(config: One2TrackConfig, session: ClientSession | None = None) -> GpsClient:
    if session is None:
        session = ClientSession(cookie_jar=DummyCookieJar(), timeout=REQUEST_TIMEOUT)
    return GpsClient(config, session)
