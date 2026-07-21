"""MyNice cloud REST client (optional): OAuth login + admin user approval.

Reuses the public OAuth client baked into the Android app and the endpoints verified
in ``docs/cloud/`` and ``docs/capture-findings.md``. Stdlib only. The standalone
``tools/approve_user.py`` remains for CLI use; this module exposes the same behaviour
programmatically (e.g. from a Home Assistant integration).
"""

from __future__ import annotations

import base64
import json
import logging
import urllib.error
import urllib.parse
import urllib.request

_LOG = logging.getLogger(__name__)

BASE_URL = "https://integration.niceappdomain.com/myNiceCloud/"
# Public OAuth client baked into the Android app (com.nice.sdk BuildConfig).
CLIENT_ID = "android-client-id"
CLIENT_SECRET = "android-client-id_21"
_BASIC = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()

_COMMON_HEADERS = {
    "OS": "Android",
    "OSVersion": "14",
    "DeviceModel": "mynicelib",
    "Accept-Language": "en",
    "Accept-Encoding": "identity",
}


class CloudError(Exception):
    """A cloud REST call returned an unexpected status."""

    def __init__(self, status: int, body: str):
        super().__init__(f"HTTP {status}: {body[:300]}")
        self.status = status
        self.body = body


def _request(method: str, path: str, headers: dict, body: bytes | None = None,
             timeout: float = 30.0) -> tuple[int, str]:
    req = urllib.request.Request(BASE_URL + path, data=body, method=method)
    for key, value in headers.items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")


class CloudClient:
    """Authenticated MyNice cloud session."""

    def __init__(self, access_token: str, refresh_token: str | None = None):
        self.access_token = access_token
        self.refresh_token = refresh_token

    # -- auth -------------------------------------------------------------------

    @classmethod
    def login(cls, email: str, password: str, *, timeout: float = 30.0) -> "CloudClient":
        """OAuth2 password grant → an authenticated client.

        ``token_type`` comes back as ``Bearer`` with an extra ``scope`` field
        (verified in ``docs/capture-findings.md`` §1).
        """
        qs = urllib.parse.urlencode(
            {"grant_type": "password", "username": email, "password": password}
        )
        headers = {"Authorization": _BASIC, "Content-Type": "application/json", **_COMMON_HEADERS}
        status, raw = _request("POST", f"oauth/token?{qs}", headers, timeout=timeout)
        if status != 200:
            raise CloudError(status, raw)
        tok = json.loads(raw)
        if not tok.get("access_token"):
            raise CloudError(status, raw)
        return cls(tok["access_token"], tok.get("refresh_token"))

    def _bearer_headers(self) -> dict:
        return {
            "Authorization": f"Bearer {self.access_token}",
            "Content-Type": "application/json",
            **_COMMON_HEADERS,
        }

    # -- endpoints --------------------------------------------------------------

    @staticmethod
    def _normalize_mac(mac: str) -> str:
        """Cloud stores the MAC without separators, uppercase."""
        return mac.replace(":", "").replace("-", "").upper()

    def get_accessory(self, mac: str) -> dict:
        """``GET api/v1/accessory`` — the accessory graph for a MAC."""
        qs = urllib.parse.urlencode({"accessoryMacAddress": self._normalize_mac(mac)})
        status, raw = _request("GET", f"api/v1/accessory?{qs}", self._bearer_headers())
        if status != 200:
            raise CloudError(status, raw)
        return json.loads(raw)

    def approve_user(self, mac: str, username: str, perm: str = "user") -> dict:
        """Flip a pending ``wait`` accessory user to ``user``/``admin``.

        ``PUT api/v1/accessoryuser`` — the same call the app makes under the hood
        (``docs/cloud/03-user-approval.md``). Requires ADMIN on the accessory.
        This mutates the gate's access-control list; call it deliberately.
        """
        body = json.dumps(
            {
                "accessoryMacAddress": self._normalize_mac(mac),
                "permissions": perm,
                "username": username,
            }
        ).encode()
        status, raw = _request("PUT", "api/v1/accessoryuser", self._bearer_headers(), body)
        if status not in (200, 204):
            raise CloudError(status, raw)
        return json.loads(raw) if raw.strip() else {}


__all__ = ["CloudClient", "CloudError", "BASE_URL"]
