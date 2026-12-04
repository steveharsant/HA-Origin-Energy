"""
Origin Energy - Auth0 authentication
Obtains and caches a bearer token using the Auth0 password-realm grant.
Token is automatically refreshed when expired.
"""

import time
import requests
from dataclasses import dataclass, field


AUTH0_TOKEN_URL = "https://originenergy.au.auth0.com/oauth/token"
CLIENT_ID      = "yOHRT97N3yH85jzTDlqN2A7Cf2D0cmQe"
REALM          = "MyAccountUsers"
AUDIENCE       = "https://digitalapi"
SCOPE          = "openid email read:api all"

# Refresh the token this many seconds before it actually expires
# to avoid using a token that expires mid-request
EXPIRY_BUFFER_SECONDS = 60


@dataclass
class OriginToken:
    access_token: str
    token_type:   str
    expires_in:   int
    _obtained_at: float = field(default_factory=time.monotonic, repr=False)

    @property
    def is_expired(self) -> bool:
        elapsed = time.monotonic() - self._obtained_at
        return elapsed >= (self.expires_in - EXPIRY_BUFFER_SECONDS)


class OriginAuthClient:
    """
    Manages authentication against the Origin Energy Auth0 tenant.

    Caches the token in memory and re-authenticates automatically
    when the token is expired or nearing expiry.

    Usage:
        client = OriginAuthClient("you@example.com", "yourpassword")
        token = client.get_token()  # returns cached token or fetches a new one
        headers = client.auth_headers()  # ready-to-use Authorization header dict
    """

    def __init__(self, username: str, password: str) -> None:
        self._username   = username
        self._password   = password
        self._token: OriginToken | None = None

    def _fetch_token(self) -> OriginToken:
        """Request a fresh token from Auth0."""
        response = requests.post(
            AUTH0_TOKEN_URL,
            data={
                "grant_type": "http://auth0.com/oauth/grant-type/password-realm",
                "client_id":  CLIENT_ID,
                "realm":      REALM,
                "audience":   AUDIENCE,
                "scope":      SCOPE,
                "username":   self._username,
                "password":   self._password,
            },
        )
        response.raise_for_status()
        data = response.json()
        return OriginToken(
            access_token=data["access_token"],
            token_type=data["token_type"],
            expires_in=data["expires_in"],
        )

    def get_token(self) -> OriginToken:
        """Return a valid cached token, fetching a new one if expired."""
        if self._token is None or self._token.is_expired:
            self._token = self._fetch_token()
        return self._token

    def auth_headers(self) -> dict[str, str]:
        """Return an Authorization header dict ready for use in requests."""
        token = self.get_token()
        return {"Authorization": f"{token.token_type} {token.access_token}"}


if __name__ == "__main__":
    import getpass

    username = input("Origin Energy email: ")
    password = getpass.getpass("Password: ")

    client = OriginAuthClient(username, password)
    token  = client.get_token()

    print(f"\nSuccess!")
    print(f"Token type:  {token.token_type}")
    print(f"Expires in:  {token.expires_in}s")
    print(f"Is expired:  {token.is_expired}")
    print(f"Access token (first 40 chars): {token.access_token[:40]}...")

    # Demonstrate that a second call uses the cache
    print("\nCalling get_token() again (should use cache)...")
    token2 = client.get_token()
    print(f"Same token: {token.access_token == token2.access_token}")
