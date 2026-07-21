# Handoff — mynicelib (Nice IT4WIFI / NHK for Home Assistant)

Written 2026-07-21. Two chunks of work remain, to be picked up **serially in fresh
contexts**: (1) capture & validate the auth/protocol flow from the emulator, then
(2) build the Python library. This doc orients a fresh agent; it does **not** repeat
what's already in the committed docs — read those first.

## Where things are

- Repo: `/Users/moeriki/Projects/moeriki/mynicelib` (git, branch `main`).
- **Read first:** `docs/README.md`, then `docs/protocol/01–04`, `docs/cloud/01–03`.
  Raw extracts in `docs/decompiled-notes/`. Approval tool: `tools/approve_user.py`.
- Commits so far: `git log --oneline` (protocol+cloud docs, approval tool, naming fix).
- The reverse-engineering is **done and committed**. What's left is empirical
  validation + writing code. Nothing below is blocked on more decompilation.

### Decompilation artifacts (gitignored — regenerate if needed)
- `work/jadx-out/` = **new MyNice** `com.niceforyou.welcome` 1.3.1 (authoritative — the
  app the user tested and operates the gate with; native Kotlin).
- `work/jadx-old/` = old "MyNice Welcome" `com.nice.nhk` 2.2.0 (Cordova; reference).
- Regenerate: `JAVA_HOME=$(/usr/libexec/java_home -v 11) jadx -d work/jadx-out --no-res work/xapk/com.niceforyou.welcome.apk` (the default `JAVA_HOME` on this machine is stale — set it explicitly or jadx fails).

### Environment gotchas
- Shell is **fish**: bash `while/read`/heredoc loops fail. Use `python3` or `bash -c '…'`.
- `jadx`, `apktool`, `java 11` (Azul Zulu) installed. `python3` at `/opt/homebrew/bin`.
- Emulator AVD present: `MyNice_Play_API35` (Google **Play** image → not rootable as-is;
  see chunk 1). Also `Pixel_3a_API_33`.
- User confirms: MyNice logged in and **opened the gate from this emulator**. Since a
  standard emulator is NAT'd off the LAN, the gate command almost certainly went via
  the **cloud relay** `integration.niceappdomain.com:7890`, not local mDNS. Confirm
  this in chunk 1 — it shapes the lib's default transport.

---

## Chunk 1 — Capture & validate the auth/protocol flow

**Goal:** turn the reconstructed protocol (in `docs/`) from "reverse-engineered" to
"verified against real bytes", and extract the credentials the lib will need.

Concretely, confirm/obtain:
1. **Cloud OAuth**: real `POST oauth/token?grant_type=password` request + response
   shape, and that the Basic client cred in `docs/cloud/01-overview-and-auth.md` is
   accepted. Then the exact `PUT api/v1/accessoryuser` behaviour when sending
   `permissions:"user"` (does the backend honour it? — the open question in
   `docs/cloud/03-user-approval.md`).
2. **NHK socket**: whether the emulator used the cloud relay (`…:7890`) or local
   (`:443/:8080`), and a real captured `CHANGE`/`STATUS` exchange to validate the
   **`<Sign>` byte layout** (the single biggest risk for the lib — see chunk 2).
3. **The stored `pairingPassword`** for the user's device (needed by the lib to
   CONNECT without re-pairing).

**Suggested approach (two layers, because two transports):**
- *Cloud REST (HTTP/TLS, standard):* run **mitmproxy** with its CA installed on the
  emulator; set the AVD proxy. Captures `oauth/token` + all `api/v1/*`. Easy.
- *NHK socket (raw TLS with trust-all certs, not HTTP):* mitmproxy won't parse it, but
  the client does **no cert validation / no pinning** (`NHKConnection.envelopSSLConnection`
  trusts all), so a transparent TCP+TLS MITM with your own cert works. Simpler still:
  **Frida-hook the plaintext** — hook `com.niceforyou.nhk.util.NHKParseMessage.formatMessage`
  (args = pre-STX/ETX XML + sessionPassword) and `NHKConnection.write` to dump exact
  outgoing bytes, and `com.niceforyou.nhk.util.Algorithms` to dump `pairingPassword`/
  `sessionPassword`. Also hook/read the Room DB `NhkExtraDatabase` / `NhkCredentialsDao`
  (credential is stored, likely encrypted via `com.nice.sdk…Cryptography`).
- *Rooting the Play image:* the `MyNice_Play_API35` AVD is a Play (production) image;
  either (a) recreate the AVD from a **Google APIs (non-Play) x86_64** system image
  (`adb root` works), or (b) run `frida-server`/`frida-gadget`. Non-Play image is the
  low-friction path.

**Deliverable:** a short `docs/capture-findings.md` recording: real request/response
samples (redacted), confirmed transport (relay vs local + port), a verified
`<Sign>` example (input bytes → signature) that the lib's implementation must
reproduce, and the extracted `pairingPassword` stored **out of git** (e.g. the
gitignored `.env.local`, not committed).

**Credentials:** the user's MyNice login is `<redacted — the userEmail in session>`;
password must be entered by the user (`tools/approve_user.py` prompts, or `--password`).
Do not hardcode or commit either.

---

## Chunk 2 — Build the Python library (`mynicelib`)

**Goal:** a small, dependency-light Python package usable from Home Assistant to
open/close/stop the gate and read status, plus an admin helper to approve `wait`
users. The `docs/` are the spec.

**Proposed module layout** (confirm the public API first — see suggested skills):
- `mynicelib/crypto.py` — port of `Algorithms` (`docs/protocol/02`): `hex/invert`,
  `sha256(*parts)`, pairing-password + session-key + `check` (CRC32) + message-id.
- `mynicelib/transport.py` — TLS socket (trust-all: `ssl` with `CERT_NONE`,
  `check_hostname=False`; may need to lower min TLS version), STX/ETX framing,
  read-until-`0x03`, sync request/response by `id`, background listener for `<Event>`.
- `mynicelib/messages.py` — build/parse the XML **ourselves** with a fixed layout
  (do **not** rely on a generic serializer): `<Request>` envelope, `<Sign>` inserted
  at a known position, `CHANGE`/`<DoorAction>`, `STATUS`/`<DoorStatus>`, `PAIRINGS`,
  `USER_EDIT`. Sign the exact bytes emitted.
- `mynicelib/client.py` — high-level: `pair(setup_code)`, `connect()`, `open/close/stop()`,
  `status()`, `listen()`; local + cloud-relay transport selection.
- `mynicelib/cloud.py` — optional: OAuth login + `approve_user()` (fold in
  `tools/approve_user.py`).
- Discovery via `zeroconf` (`docs/protocol/04`) — optional; hard-coding device IP is fine.

**The one hard risk:** the `<Sign>` signature is computed over the serialized message
bytes up to the `<Sign>` tag (`SHA256(SHA256(prefix) ‖ sessionPassword)`, base64
NO_WRAP). The original app uses SimpleXML's exact output (attribute order, 3-space
indent, `<?xml?>` header, CRLF). **Do not try to match SimpleXML** — instead emit the
XML deterministically yourself and hash the literal bytes you send, then validate
against a **real captured message from chunk 1**. Get one signed `STATUS` verified
before building the rest.

**Ordering:** crypto → transport → a single signed `STATUS` round-trip validated
against capture → then `CHANGE` open/close → events → cloud/approve → HA wrapper.

**Needs from chunk 1:** the verified `<Sign>` example and the `pairingPassword`.
The lib can also self-pair (`PAIR` with the setup code on the physical sticker —
photos in `~/Documents/Home/Network & Automation/MyNice/`), but that creates a
`wait` user needing approval, so reusing an approved credential is smoother.

---

## Suggested skills

- **Chunk 1:** `diagnosing-bugs` (systematic capture/verification loop). No capture-
  specific skill exists; drive `adb`/`mitmproxy`/`frida` directly.
- **Chunk 2:** `design-an-interface` or `codebase-design` to lock the public API
  before coding; `tdd` for crypto + message building (pure, unit-testable); `verify`
  to exercise a real open/close end-to-end before declaring done;
  `fullstack-dev-skills:python-pro` for idiomatic packaging.
- General: `research` if any protocol detail needs re-checking against the decompiled
  source under `work/jadx-out/`.

## Redaction note

No secrets are committed. The OAuth *client* credential
(`android-client-id:android-client-id_21`) is a public value hard-coded in the app,
documented in `docs/cloud/`. The user's account password and the device
`pairingPassword` must never be committed — keep them in the gitignored `.env.local`.
