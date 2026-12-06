"""Constants for the Origin Energy integration."""

from __future__ import annotations

from datetime import timedelta
from typing import Final

DOMAIN: Final = "origin_energy"

# Origin's own website login settings. The website client cannot finish
# Origin's SMS/email 2FA through the API, so the person logs in once in their
# browser and Home Assistant keeps the session alive with the refresh token.
AUTH_HOST: Final = "https://id.originenergy.com.au"
CLIENT_ID: Final = "yOHRT97N3yH85jzTDlqN2A7Cf2D0cmQe"
AUDIENCE: Final = "https://digitalapi"
SCOPE: Final = "openid profile email read:api all offline_access"
REDIRECT_URI: Final = "https://www.originenergy.com.au/auth/callback"

GRAPHQL_URL: Final = "https://api.rx.originenergy.com.au/v1/gateway/graphql"
WEB_ORIGIN: Final = "https://www.originenergy.com.au"

CONF_REFRESH_TOKEN: Final = "refresh_token"
CONF_REDIRECT_URL: Final = "redirect_url"

UPDATE_INTERVAL: Final = timedelta(hours=1)

# Origin rejects HOURLY queries much longer than a week.
HOURLY_CHUNK: Final = timedelta(days=7)
# Origin fills in late meter reads, so recent hours are fetched again.
STATISTICS_OVERLAP: Final = timedelta(days=3)
