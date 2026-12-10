# Reverse engineering: the apps, the decompilation, captures

Read this before regenerating the decompiled apps or making new captures. The findings themselves
are in `capture-findings.md`, the spec in `protocol/` and `cloud/`.

## The gate

Nice IT4WIFI WiFi module, automation `SLIGHTR10` (`GATE.SLIDING`, deviceId `1`). Live control is the
NHK protocol: XML framed by STX/ETX over trust-all TLS, each message signed with a per-session key.
It runs over the cloud relay `integration.niceappdomain.com:7890` by default (local mDNS on
`:8080`/`:443` is a LAN-only optimisation). The cloud REST API does not move the gate; it is used
only for OAuth and user approval.

## The two APKs (the naming is crossed)

| Display name | Package | Version | Role |
|---|---|---|---|
| MyNice (current) | `com.niceforyou.welcome` | 1.3.1, native Kotlin | authoritative: operates the gate; all analysis is from this app |
| MyNice Welcome (old) | `com.nice.nhk` | 2.2.0 (2020), Cordova | reference only: mined for the removed local `USER_EDIT` approval flow |

The new app's package contains `welcome`; ignore that. 2.2.0 > 1.3.1 is irrelevant: separate lineages.

Key source packages in the decompiled output: `com.niceforyou.nhk` (base NHK SDK:
pairing/session/signing/socket), `com.niceforyou.nhk_wifi_accessory` (IT4WIFI `CHANGE`/`T4Action`;
command codes in `AutomationAction.Type`), `com.nice.sdk.web.api` (cloud REST), and old-app
`com.nice.hki` (full local NHK incl. `PAIRINGS`/`USER_EDIT`).

## Regenerating the decompilation

`work/` is gitignored. It needs `jadx` and Java 11; set `JAVA_HOME` explicitly, a stale default
makes jadx fail.

```bash
JAVA_HOME=$(/usr/libexec/java_home -v 11)
mkdir -p work/xapk && unzip -o MyNice_1.3.1-production-release_APKPure.xapk -d work/xapk
jadx -d work/jadx-out --no-res work/xapk/com.niceforyou.welcome.apk   # new app (authoritative)
jadx -d work/jadx-old --no-res MyNice+Welcome_2.2.0_APKPure.apk       # old app (com.nice.nhk)
```

## Captures

Captures used a rootable Android emulator (a `google_apis` image, `adb root`) with frida-server
17.16.3 hooking `NHKParseMessage.formatMessage` and `NHKProtocolImpl.connect`. A Play Store image is
not rootable as-is. Cloud REST is validated with plain `curl`; no app needed.

## Open work

Wire up the cloud `approve_user` end-to-end against a real pending user, and test the integration
inside a live Home Assistant.
