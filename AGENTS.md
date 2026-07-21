# AGENTS.md — mynicelib

A dependency-light Python client for **Nice IT4WIFI / NHK** gates, built to drive a
Nice sliding gate from Home Assistant. It was reverse-engineered from the MyNice Android
app; `docs/` is the protocol spec and `docs/capture-findings.md` is the byte-verified
ground truth.

## What's here

```
custom_components/mynice/  Home Assistant custom integration (HACS-shaped; vendors the lib —
                      re-sync with tools/vendor_lib.py after lib changes)
mynicelib/            the library (zero runtime deps; discovery extra needs zeroconf)
  crypto.py           pairing/session key derivation + the <Sign> algorithm
  transport.py        trust-all TLS socket, STX/ETX framing, request/response + event listener
  messages.py         hand-built NHK XML (build/parse) — CHANGE, STATUS, DoorStatus enum
  client.py           GateClient: connect / step / open / close / stop / status / listen
  cloud.py            OAuth login + approve_user() (the wait→user unblock)
  __main__.py         CLI: python3 -m mynicelib {status,step,open,close,stop,listen}
tests/                pytest — golden <Sign> vectors for STATUS and CHANGE
tools/approve_user.py standalone cloud approval helper (folded into cloud.py)
docs/                 reverse-engineered protocol + cloud spec (see map below)
work/                 unpacked APKs + jadx output (gitignored — regenerate, see below)
.env.local            secrets: NHK_* keys + account password (gitignored, never commit)
```

## The gate

Nice **IT4WIFI** WiFi module, MAC `AA:BB:CC:DD:EE:FF`, automation `SLIGHTR10`
(`GATE.SLIDING`, deviceId `1`). Live control is the **NHK** protocol — XML framed by
STX/ETX over trust-all TLS, each message signed with a per-session key. It runs over the
**cloud relay** `integration.niceappdomain.com:7890` by default (local mDNS on `:8080`/`:443`
is a LAN-only optimisation). The cloud REST API does *not* move the gate — it's used only
for OAuth and user approval.

> **The gate auto-closes ~10–15 s after opening** (device-side, command-independent).
> A single `open` will not keep it open, and a `closing` status that lingers past ~20 s is
> the known device quirk, not a lib bug. Prefer explicit `close`/`004` over bare `step`
> when a definite end-state matters. Full analysis in `docs/capture-findings.md` §8.

## The two APKs (naming is crossed — read this)

| Display name | Package | Version | Role |
|---|---|---|---|
| **MyNice** (current) | `com.niceforyou.welcome` | 1.3.1, native Kotlin | **authoritative** — operates the gate; all analysis is from this app |
| MyNice Welcome (old) | `com.nice.nhk` | 2.2.0 (2020), Cordova | reference only — mined for the removed local `USER_EDIT` approval flow |

The *new* app's package literally contains `welcome`; ignore that. 2.2.0 > 1.3.1 is
irrelevant — separate lineages.

Key source packages in the decompiled output: `com.niceforyou.nhk` (base NHK SDK —
pairing/session/signing/socket), `com.niceforyou.nhk_wifi_accessory` (IT4WIFI
`CHANGE`/`T4Action`; command codes in `AutomationAction.Type`), `com.nice.sdk.web.api`
(cloud REST), and old-app `com.nice.hki` (full local NHK incl. `PAIRINGS`/`USER_EDIT`).

## Docs map

- `docs/capture-findings.md` — **start here.** Byte-verified findings: the `<Sign>` golden
  vectors (STATUS §5, CHANGE §7), serialization corrections, the auto-close/closing quirk
  (§8), cloud/account facts (§2).
- `docs/protocol/01–04` — transport, crypto/auth, messages & commands, discovery.
- `docs/cloud/01–03` — cloud base URL + OAuth, endpoint catalogue, the `wait`-user unblock.
- `docs/decompiled-notes/` — raw extracts (full endpoint list, subagent reports).

## Status

Reverse-engineering is **done and validated**. The library is built and works live via the
relay: signed `STATUS` reads real state, and `step` physically moves the gate
(`closed → opening → open` and back), push events stream. 28 unit tests pass, including the
golden `<Sign>` vectors. The **Home Assistant integration** lives in
`custom_components/mynice/` (config flow, gate cover + step button, push updates,
auto-reconnect) with `hacs.json` at the root so the repo is HACS-installable once pushed
to a public GitHub repo (README has the my.home-assistant.io badge). **Left to do:** push
to GitHub (APKs/work/ are gitignored, but double-check before publishing), tag a release
for HACS, wire up the cloud `approve_user` end-to-end against a real pending user, and
test the integration inside a live Home Assistant.

## Running it

```bash
# tests (system python3 is PEP-668 externally-managed, so use the venv)
python3 -m venv .venv && .venv/bin/pip install pytest zeroconf
.venv/bin/python -m pytest -q

# live CLI — reads NHK_* from .env.local; step/open/close/stop MOVE the gate
.venv/bin/python -m mynicelib status          # read-only
.venv/bin/python -m mynicelib step            # byte-verified move (app tile = 001)
```

Reuse the already-approved credential in `.env.local` (`NHK_USERNAME=user_00000`,
`NHK_PAIRING_PASSWORD`, `NHK_SOURCE=ios_app_XXXXXXX`, `NHK_TARGET_MAC`, relay `:7890`) — no
re-pairing needed. The `pairingPassword` is long-lived and reusable off-device.

## Secrets

No secrets are committed. The OAuth *client* credential
(`android-client-id:android-client-id_21`) is a public value hard-coded in the app and is
documented in `docs/cloud/`. The account password and device `pairingPassword` live only in
the gitignored `.env.local` (`NHK_*`) — **never commit them.**

## Environment gotchas

- Shell is **fish**: bash `while/read`/heredoc loops fail. Use `python3` or `bash -c '…'`.
- `jadx`, `apktool`, Java 11 (Azul Zulu), and `python3` (`/opt/homebrew/bin`) are installed.
  The default `JAVA_HOME` is stale — set it explicitly for jadx or it fails.
- Emulator AVDs: `Pixel_3a_API_33_arm64-v8a` (google_apis → rootable, used for frida
  captures) and `MyNice_Play_API35` (Play image → not rootable as-is).

Regenerate the gitignored decompilation:

```bash
JAVA_HOME=$(/usr/libexec/java_home -v 11)
mkdir -p work/xapk && unzip -o MyNice_1.3.1-production-release_APKPure.xapk -d work/xapk
jadx -d work/jadx-out --no-res work/xapk/com.niceforyou.welcome.apk   # new app (authoritative)
jadx -d work/jadx-old --no-res MyNice+Welcome_2.2.0_APKPure.apk       # old app (com.nice.nhk)
```

Captures used a rootable AVD (`adb root`) + frida-server 17.16.3 hooking
`NHKParseMessage.formatMessage` and `NHKProtocolImpl.connect`. Cloud REST is validated with
plain `curl` — no app needed.
