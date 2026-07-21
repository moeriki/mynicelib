# MyNice / Nice IT4WIFI reverse-engineering — docs

Goal: document how the MyNice Android app drives a Nice gate so we can build a
Python library (`mynicelib`) for Home Assistant — and, immediately, **unblock a
paired Home Assistant user that's stuck at permission `wait`**.

## Which APK is which (naming is crossed — read this)

The marketing names and package names don't line up, so pin it down:

| Display name | Package | Version | Stack | Role here |
|---|---|---|---|---|
| **MyNice** (current) | `com.niceforyou.welcome` | 1.3.1 | native Kotlin | **authoritative** — tested working, operates the gate; all protocol + cloud analysis below is from this app |
| MyNice Welcome (old) | `com.nice.nhk` | 2.2.0 (2020) | Cordova | reference only — mined for the removed local `USER_EDIT` approval flow |

Yes, the *new* app's package literally contains `welcome`; ignore that. Version 2.2.0
being numerically higher than 1.3.1 is also irrelevant — they're separate lineages.

## TL;DR of what we found

- The app is `com.niceforyou.welcome` (MyNice 1.3.1). The gate is a **Nice IT4WIFI**
  WiFi module (or a BiDiWiFi/Core module) bridging the Nice BusT4/Opera radio bus.
- **Live gate control is a local (or cloud-relayed) TLS socket protocol called
  "NHK"** — XML framed by STX/ETX, per-message signed with a session key. The cloud
  REST API does *not* move the gate. See `protocol/`.
- Gate command (IT4WIFI, **byte-captured**): a `CHANGE` request with a
  `<T4Action>` element whose text is the **base64** of a command code (`001`=step,
  `003`=open, `004`=close, `002`=stop, … full table in `protocol/03`); the app tile
  sends step-by-step (`001`). `<Sign>` is the **last** child. State is read with
  `<DoorStatus>` (`open/opening/closing/closed/stopped`). (An earlier `<DoorAction>`
  guess was wrong — that element belongs to a different WiFi module family.)
- **The blocker (`perm=wait`) is solvable two ways** — a local NHK `USER_EDIT`
  (what the old app did, no cloud) or the cloud `PUT api/v1/accessoryuser`. See
  `cloud/03-user-approval.md`. **Start with the local path.**

## Read in this order

1. `protocol/01-transport.md` — TLS socket, ports, STX/ETX framing, local vs cloud relay.
2. `protocol/02-crypto-and-auth.md` — PAIR/CONNECT crypto, session key, per-message `<Sign>`.
3. `protocol/03-messages-and-commands.md` — XML envelope, gate command, status, events.
4. `protocol/04-discovery.md` — mDNS/Bonjour discovery.
5. `cloud/01-overview-and-auth.md` — cloud base URL + OAuth2 login.
6. `cloud/02-endpoints.md` — REST endpoint catalogue.
7. `cloud/03-user-approval.md` — **how to approve the `wait` HA user** (the unblock).

## Reproduce the decompilation

Artifacts are gitignored (large). Regenerate:

```
# from repo root
JAVA_HOME=$(/usr/libexec/java_home -v 11)
mkdir -p work/xapk && unzip -o MyNice_1.3.1-production-release_APKPure.xapk -d work/xapk
jadx -d work/jadx-out --no-res work/xapk/com.niceforyou.welcome.apk        # new app
jadx -d work/jadx-old --no-res MyNice+Welcome_2.2.0_APKPure.apk            # old app (com.nice.nhk)
```

Key source packages:
- `com.niceforyou.nhk` — base NHK SDK (pairing, session, signing, socket).
- `com.niceforyou.nhk_wifi_accessory` — IT4WIFI gate (`CHANGE`/`T4Action`; command
  codes in `AutomationAction.Type`, support bitmask in `SupportedAutomationActionsKt`).
- `com.niceforyou.nhk_core` — BiDiWiFi/Core (`RUN_COMMAND`/`Position`).
- `com.nice.sdk.web.api` — cloud REST SDK (Retrofit).
- Old app: `com.nice.hki` — full local NHK incl. `PAIRINGS`/`USER_EDIT` user mgmt.

## Constants cheat-sheet

- Commands: `open`, `close`, `stop`. Status: `open/opening/closing/closed/stopped`.
- Perms: `admin`, `user`, `wait`, `disable` (new user starts at `wait`).
- Local socket: device IP : SRV port (try 443, then 8080), TLS trust-all.
- Cloud relay: `integration.niceappdomain.com:7890` (same NHK protocol).
- Cloud REST: `https://integration.niceappdomain.com/myNiceCloud/`, OAuth2 password
  grant, Basic client `android-client-id:android-client-id_21`.

## Directory map

- `protocol/`, `cloud/` — the reverse-engineered protocol (the important part).
- `decompiled-notes/` — raw extracts (full endpoint list, subagent reports).
- `../work/` — unpacked APKs + jadx output (gitignored).
