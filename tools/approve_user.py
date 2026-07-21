#!/usr/bin/env python3
"""Approve a pending (perm="wait") Nice IT4WIFI accessory user via the MyNice cloud.

Background: pairing a new user (e.g. a Home Assistant user) to a Nice IT4WIFI gate
module leaves it at permission "wait"; the module rejects its commands until an admin
flips it to "user"/"admin". The current MyNice app removed the approval UI. This
script calls the same cloud endpoint the app uses under the hood
(PUT api/v1/accessoryuser) to flip the permission.

You must authenticate as an ADMIN user of the module (your normal MyNice account).

Stdlib only. See docs/cloud/03-user-approval.md for the full reverse-engineering.

Usage:
    python3 approve_user.py --email you@example.com --mac AABBCCDDEEFF \
            --username hass_nicegate [--perm user] [--password ...] [--dry-run]
"""
from __future__ import annotations

import argparse
import getpass
import json
import sys
import urllib.parse
import urllib.request
import urllib.error

BASE_URL = "https://integration.niceappdomain.com/myNiceCloud/"
# Public OAuth client baked into the Android app (com.nice.sdk BuildConfig).
CLIENT_ID = "android-client-id"
CLIENT_SECRET = "android-client-id_21"

import base64

BASIC = "Basic " + base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()

COMMON_HEADERS = {
    "OS": "Android",
    "OSVersion": "14",
    "DeviceModel": "mynicelib script",
    "Accept-Language": "en",
    "Accept-Encoding": "identity",  # keep it simple, no gzip
}


def _request(method: str, path: str, headers: dict, body: bytes | None = None):
    url = BASE_URL + path
    req = urllib.request.Request(url, data=body, method=method)
    for k, v in headers.items():
        req.add_header(k, v)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return resp.status, raw
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        return e.code, raw


def login(email: str, password: str) -> str:
    """OAuth2 password grant → access token. username/password are query params."""
    qs = urllib.parse.urlencode(
        {"grant_type": "password", "username": email, "password": password}
    )
    headers = {"Authorization": BASIC, "Content-Type": "application/json", **COMMON_HEADERS}
    status, raw = _request("POST", f"oauth/token?{qs}", headers)
    if status != 200:
        sys.exit(f"[login] HTTP {status}: {raw}")
    tok = json.loads(raw)
    at = tok.get("access_token")
    if not at:
        sys.exit(f"[login] no access_token in response: {raw}")
    print(f"[login] ok (token_type={tok.get('token_type')}, expires_in={tok.get('expires_in')}s)")
    return at


def bearer_headers(token: str) -> dict:
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json", **COMMON_HEADERS}


def get_accessory(token: str, mac: str):
    qs = urllib.parse.urlencode({"accessoryMacAddress": mac})
    status, raw = _request("GET", f"api/v1/accessory?{qs}", bearer_headers(token))
    print(f"[accessory] HTTP {status}: {raw[:600]}")
    return status, raw


def approve(token: str, mac: str, username: str, perm: str):
    body = json.dumps(
        {"accessoryMacAddress": mac, "permissions": perm, "username": username}
    ).encode()
    status, raw = _request("PUT", "api/v1/accessoryuser", bearer_headers(token), body)
    print(f"[approve] PUT api/v1/accessoryuser {body.decode()}")
    print(f"[approve] HTTP {status}: {raw[:600]}")
    return status, raw


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--email", required=True, help="MyNice admin account email")
    ap.add_argument("--password", help="password (omit to be prompted)")
    ap.add_argument("--mac", required=True, help="IT4WIFI MAC address (no colons, as stored on cloud)")
    ap.add_argument("--username", required=True, help="the pending accessory user's NHK username (e.g. hass_nicegate)")
    ap.add_argument("--perm", default="user", choices=["user", "admin", "disable", "delete"],
                    help="target permission (default: user)")
    ap.add_argument("--dry-run", action="store_true", help="login + show accessory, but do not change the user")
    args = ap.parse_args()

    password = args.password or getpass.getpass(f"Password for {args.email}: ")
    mac = args.mac.replace(":", "").replace("-", "").upper()

    token = login(args.email, password)
    get_accessory(token, mac)

    if args.dry_run:
        print("[dry-run] stopping before the PUT. Re-run without --dry-run to approve.")
        return 0

    status, _ = approve(token, mac, args.username, args.perm)
    if status in (200, 204):
        print(f"\n✅ Sent permissions='{args.perm}' for user '{args.username}'. "
              f"Reconnect the HA user and check it can now open/close.")
        return 0
    print("\n⚠️  The cloud rejected the change. Notes:\n"
          "  - Confirm your account is ADMIN on this module and the MAC is correct.\n"
          "  - The app itself only ever calls this endpoint with permissions='delete';\n"
          "    the backend may validate. If it refuses 'user', fall back to the LOCAL\n"
          "    NHK USER_EDIT path (docs/cloud/03-user-approval.md, Path A).")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
