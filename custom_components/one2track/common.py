import logging

DOMAIN = "one2track"
DEFAULT_UPDATE_RATE_MIN = 2
MAX_UPDATE_RATE_MIN = 30
BACKOFF_MULTIPLIER = 2

# Config keys
CONF_USER_NAME = "Username"
CONF_PASSWORD = "Password"
CONF_ID = "AccountID"

LOGGER = logging.getLogger(__package__)

# After "locate now", the watch needs time to get a fix and upload it,
# so the portal is polled again after each of these delays (seconds).
LOCATE_REFRESH_DELAYS = (30, 90)
