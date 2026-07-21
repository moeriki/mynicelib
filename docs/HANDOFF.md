# Handoff — mynicelib (Nice IT4WIFI / NHK for Home Assistant)

Written 2026-07-21. **Chunk 1 (capture & validate) is DONE** — see
`docs/capture-findings.md`. **Chunk 2 (the Python library) is mostly built and partly
validated live** — see the "Session 2026-07-21 (later)" status below before anything
else. This doc orients a fresh agent; it does **not** repeat what's already in the
committed docs — read those first.

> Read `docs/capture-findings.md` first — it has the verified `<Sign>` vector, the
> serialization corrections (the docs guessed wrong on several points), the confirmed
> relay transport, and the extracted credentials. The account password and the NHK
> `pairingPassword` are in the gitignored `.env.local` (`NHK_*` keys) — never commit them.

---

## Session 2026-07-21 (latest) — lib CHANGE fixed & VALIDATED LIVE ✅; closing quirk RESOLVED (chunk 4)

> **Chunk 4 is now DONE — see `docs/capture-findings.md` §8.** The stuck-`closing` quirk was
> re-captured against the official app on the emulator and is **device/firmware-side, not a
> lib bug**: the app's "Step-by-Step" is byte-identical to the lib's `step()` (`001`), one
> CHANGE per press with no follow-up (disproving hypotheses #1 and #2 below). The gate
> **auto-closes after ~10–15 s** — a background, command-independent state change and the
> prime suspect for the intermittent stuck `closing`. Full app command map + guidance in §8.
> Everything below in this section is the original pre-validation write-up, kept for history.

The chunk-3 findings are now **in the code and validated against the real gate**
(commit `Fix CHANGE to captured <T4Action> wire format`). `messages.build_change_request`
emits `<T4Action>` (base64 code) with `<Sign>` last; a `T4Action` enum carries the full
command table; `client` exposes `step()` (the byte-verified `001`), `open/close/stop`
(003/004/002 "as remote"), and a generic `change(action)`; the CLI gained `step`. The
golden CHANGE vector from findings §7 reproduces byte-exactly in the tests (28 pass).

**Live validation (via the relay, from the host — no emulator):**
- ✅ `step` **physically moves the gate**: `closed → opening → open`, and back
  `open → closing → closed`. The chunk-2 "CHANGE doesn't move the gate" bug is DEAD.
- ✅ Push events work: the device streamed `opening` / `open` / `closing` to the
  status listener.
- ✅ STATUS unchanged by the Sign-last edit (still reads real state).

**One open quirk (NOT a lib bug — for the next analysis session):** after driving the
gate with bare **step-by-step (`001`)**, the device gets stuck reporting
`DoorStatus=closing` (with `Obstruct=0`) even though the gate is **physically closed**.
Crucially, the **official MyNice iOS app shows the identical `closing`** state — so our
lib is faithful; this is device-side. The first open/close cycle settled to `closed`
cleanly in ~15s; a later cycle did not. Hypotheses to settle with a fresh emulator
capture:
1. The app's **gate *detail* view** may send explicit **open/close (`003`/`004`)**, not
   the tile's `001` — and explicit codes may produce clean end states. Chunk 3 only
   captured the *tile*.
2. The app may send a **follow-up in the series** after `CHANGE` (a `SUBSCRIBE`, a
   repeated `STATUS`, or a finalizing command) that we omit.
3. Pure firmware quirk the app inherits too → nothing to fix.

**Next (analysis session):** re-capture on the emulator — the **detail view** open AND
close (not just the tile), plus everything the app sends *after* the CHANGE and while
idle, and check whether the app can itself return the gate to a clean `closed`. Same
frida rig as chunk 1/3 (`formatMessage` hook). Then a follow-up session to apply any
lib change.

---

## Session 2026-07-21 — CHANGE command byte-captured ✅ (chunk 3)

**The chunk 2 CHANGE bug is SOLVED.** Byte-captured a live gate move from the app (same
frida rig as chunk 1) — full write-up in `docs/capture-findings.md` §7 and the rewritten
`docs/protocol/03`. Root cause: our request was wrong in three ways.

- The move element is **`<T4Action>` (base64 command code), NOT `<DoorAction>`**. The app
  tile sends `MDAx` = base64(`"001"`) = **step-by-step**. For this SLIDING gate, open vs
  close is the device's own state machine — both taps send identical `001`.
- **`<Sign>` goes LAST** (after `</Devices>`), and its signature covers the `<Devices>`
  body. Verified byte-exactly (golden vector in findings §7). This settles the old
  hypothesis #3.
- **No PIN** in the body (hypothesis #2 was wrong). And the `NHK_BIDI` cloud label does
  **not** mean the Core `RUN_COMMAND`/`<Position>` path (hypothesis #1 wrong) — it's the
  IT4WIFI `<T4Action>` path.
- **Full T4Action code table extracted** (`AutomationAction.Type`): step=001, stop=002,
  open=003, close=004, partial 1/2/3=005/006/007, open-and-block=00d, close-and-block=00e,
  block=00f, release=010, release-and-open=019, release-and-close=01a, … (table in
  `protocol/03`). **Every command is the same CHANGE envelope, only the base64 `T4Action`
  text differs** — so "open and block", "release", etc. are trivial once the envelope is
  right. Which codes a gate accepts is gated by a hardware bitmask
  (`SupportedAutomationActionsKt`).

**Next (new session):** fix `messages.build_change_request()` to emit `<T4Action>` with
`<Sign>` last, add a golden CHANGE unit test from findings §7, expose a command enum
(step/open/close/stop/partial/block/release/…) on the client for app parity, then
re-validate live: `python -m mynicelib open` should move the gate. Everything below this
section predates the capture (kept for history) — the "CHANGE is BROKEN" framing there is
now resolved.

## Session 2026-07-21 (later) — lib built, STATUS validated LIVE, CHANGE is BROKEN

**Read this before touching chunk 2.** The library code now exists and is committed
(`mynicelib/{crypto,transport,messages,client,cloud,__main__}.py`, `pyproject.toml`,
`tests/`). It has **zero runtime deps** — runs on system `python3`. Tests need `pytest`
(system Python is externally-managed / PEP 668, so use a venv:
`python3 -m venv .venv && .venv/bin/pip install pytest zeroconf`).

### What is DONE and validated
- ✅ **24 unit tests pass**, including the golden `<Sign>` STATUS vector from
  findings §5. `.venv/bin/python -m pytest -q`.
- ✅ **CONNECT + session derivation works LIVE** against the real gate via the relay
  (`integration.niceappdomain.com:7890`), from the host — no emulator. Session id=1.
  This resolves findings §6's "host-side relay round-trip" open item: the
  `pairingPassword` **is reusable off-device** and the relay **routes by `target`**.
- ✅ **Signed `STATUS` round-trip works LIVE.** Device returns a real
  `<DoorStatus>closed</DoorStatus>` plus GPS `50.88996594, 4.69773061`, timestamp,
  `Obstruct=0`. Signature accepted. `.venv/bin/python -m mynicelib status` → `closed`.

### What is BROKEN — the one remaining bug
**`open`/`close`/`stop` (CHANGE) do NOT move the gate.** The device *accepts* the
request — it replies with an empty `<Response type="CHANGE"></Response>`, no `<Error>`
(which `protocol/03` calls the success shape) — but nothing happens: `DoorStatus` stays
`closed` and `Interface/Events/LastEvent` is unchanged before and after, with no
`opening`/`closing` observed over 30s. So our `<DoorAction>` request in
`messages.build_change_request()` is wrong or incomplete. This was always the
un-byte-captured part (findings §6, second bullet).

The exact bytes we currently send (for the capture to diff against):
```
<Request gw="" id="769" protocolType="NHK" protocolVersion="1.0" source="ios_app_XXXXXXX" target="AA:BB:CC:DD:EE:FF" type="CHANGE">\r\n   <Sign>…</Sign>\r\n   <Devices>\r\n      <Device id="1">\r\n         <Services>\r\n            <DoorAction>open</DoorAction>\r\n         </Services>\r\n      </Device>\r\n   </Devices>\r\n</Request>
```

### Leading hypotheses for the CHANGE bug (unconfirmed — the capture will settle it)
1. **Wrong command family.** The automation metadata (findings §2) is
   `model=SLIGHTR10`, `GATE.SLIDING`, **`protocol=NHK_BIDI`**, `deviceId=1`. `NHK_BIDI`
   may mean the app moves it via the **Core/BiDi `RUN_COMMAND` + `<Position>`** path
   (`com.niceforyou.nhk_core`), not the IT4WIFI `<DoorAction>` path. Counter-evidence:
   the STATUS response speaks the IT4WIFI `<DoorStatus>` dialect, so it's mixed — the
   capture is the only way to be sure.
2. **Missing PIN.** The automation reports **`pinCode=0000`**; our CHANGE sends no pin.
   The command may require it (as an attribute or element somewhere in the body).
3. **Signature scope for body-bearing requests.** We emit `<Sign>` *first* and sign only
   the prefix up to `<Sign>` (golden-verified for body-less STATUS). For CHANGE it's
   unverified whether `<Sign>` should come *after* `<Devices>` and/or cover the body.

### The plan (user is doing step 1)
1. **[user] Byte-capture a real open + close** on the rootable emulator
   (`Pixel_3a_API_33_arm64-v8a`, frida hook on `NHKParseMessage.formatMessage` — same
   rig as chunk 1) to get the exact CHANGE request bytes for THIS automation.
2. Fix `messages.build_change_request()` to match, add a golden CHANGE unit test.
3. Re-validate live: `.venv/bin/python -m mynicelib open` should move the gate and a
   following `status` should read `opening`/`open`. Then `close`.
4. Then: events/`listen`, cloud `approve_user`, HA wrapper.

A decompiled-source dig for the exact `change()`/`DoorAction` serialization was started
and then **halted in favor of the byte capture** (ground truth beats jadx guessing);
`work/jadx-out` is still there if wanted (`BaseWiFiProtocol.change()`,
`AutomationRepositoryImpl.changeCommand()`, `com.niceforyou.nhk_core.CoreProtocol`).

---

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

## Chunk 1 — Capture & validate the auth/protocol flow ✅ DONE

Full write-up in **`docs/capture-findings.md`**. Summary of what it settled:

- ✅ **Cloud OAuth** validated (`HTTP 200`; doc fixes: `token_type=Bearer`, extra
  `scope`). ✅ **Bearer REST** works; the account is **ADMIN** of the gate.
- ✅ **Transport = cloud relay** `integration.niceappdomain.com:7890` (confirmed by the
  device's live TCP connection). The NAT'd emulator never touches the LAN.
- ✅ **`<Sign>` byte layout VERIFIED** — reproduced byte-exactly against 5 real captured
  messages. Corrected the docs: no `<?xml?>` prolog, **alphabetical** attribute order,
  `gw=""` always present, `target` keeps colons, CRLF + 3-space indent.
- ✅ **`pairingPassword` extracted** → `.env.local` (`NHK_*`). Plus the setup code and
  device metadata (MAC `AA:BB:CC:DD:EE:FF`, deviceId `1`, automation `SLIGHTR10`).

**Deliberately left for a go-ahead (see findings §2, §6):** the `PUT accessoryuser`
`wait→user` unblock was **not fired** (mutates access control; no pending `hass_nicegate`
user exists right now), and no live `CHANGE`/round-trip was run (moves the physical
gate). A ready read-only relay validator sits at `tmp/relay_status.py` if wanted.

**How it was captured (for repro):** rootable AVD `Pixel_3a_API_33_arm64-v8a`
(google_apis, `adb root`) + frida-server 17.16.3, hooking
`NHKParseMessage.formatMessage` and `NHKProtocolImpl.connect`. Cloud REST validated
with plain `curl` from the host.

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

**The one hard risk — now DE-RISKED by chunk 1.** The `<Sign>` signature
(`SHA256(SHA256(prefix) ‖ sessionPassword)`, base64 NO_WRAP over the bytes up to the
`<Sign>` tag) is fully validated in `docs/capture-findings.md` §5, with a golden vector
you can unit-test against. Emit the XML deterministically yourself — **do not use a
generic serializer** — matching the captured layout exactly:
- **No `<?xml?>` prolog.** Start at `<Request`.
- Attributes **alphabetical**: `gw id protocolType protocolVersion source target type`.
- `gw=""` always present; `target` keeps colons; 3-space indent; **CRLF** line endings;
  `<Sign>` on its own indented line.
The golden `STATUS` vector (prefix bytes → signature, with the exact sessionPassword) is
in the findings doc — reproduce it in a test before building anything else.

**Ordering:** crypto → transport → a single signed `STATUS` round-trip validated
against capture → then `CHANGE` open/close → events → cloud/approve → HA wrapper.

**Needs from chunk 1 — all available now:** the verified `<Sign>` example and the
`pairingPassword` are in `docs/capture-findings.md` + `.env.local`. Reuse the already-
approved credential (`NHK_USERNAME=user_00000`, `NHK_PAIRING_PASSWORD`,
`NHK_SOURCE=ios_app_XXXXXXX`, `NHK_TARGET_MAC`, relay `:7890`) — no re-pairing needed.
Self-pair via `PAIR` with `NHK_SETUP_CODE` remains an option but creates a `wait` user
needing approval, so it's the fallback. Note the CONNECT `<Authentication>` child and
the `CHANGE`/`<DoorAction>` body were not byte-captured — validate their exact
serialization against the live device the first time the lib connects/moves the gate.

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
