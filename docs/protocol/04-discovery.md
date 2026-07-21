# Device discovery (mDNS / Bonjour)

Source: `com.niceforyou.nhk.extra.discovery.NiceServiceDiscoveryManager`
(uses `javax.jmdns`), `NhkBonjourRepository`.

The app browses for **four** mDNS service types on the local network:

```
_mfi-config._tcp.local.
_wnc-config._tcp.local.
_nap._tcp.local.
_hap._tcp.local.
```

There is **no dedicated `_it4wifi` / `_nhk` service type** — the IT4WIFI is a
HomeKit-style ("mfi"/HAP) accessory. The model is resolved from the TXT records,
not the service type.

## TXT record keys

| Key (fallback) | Meaning |
|----------------|---------|
| `deviceid` (`id`) | MAC address → used as `target` in NHK messages |
| `protovers` | protocol version |
| `model` (`md`) | `"Manufacturer - MODEL - hwVersion"`, split on `" - "`; middle token compared to model ids like `IT4WIFI`, `CORE`, `BIDI_WIFI` |
| `sf` | status flag (int) |

## Port

The socket port comes from the **mDNS SRV record** (`serviceInfo.getPort()`), not a
fixed constant. Observed defaults:
- SRV-advertised port is authoritative.
- Fallback when a service can't be resolved: **443** (`NhkBonjourRepository`).
- `NHKSocketConfig.Builder` default is `8080` but is overridden by the discovered
  port; `CoreConfig` uses the port from the discovered service model.
- Remote/cloud proxy path bypasses discovery: `integration.niceappdomain.com:7890`.

## Practical discovery for our Python lib

Use `zeroconf` to browse `_hap._tcp.local.` and `_mfi-config._tcp.local.`, read the
TXT `deviceid`/`md` to find the IT4WIFI, and take the host/port from the resolved
A/SRV record. Or skip discovery entirely: hard-code the device IP (DHCP reservation
recommended) and the SRV port (try 443, then 8080). The `target` MAC still comes
from the TXT `deviceid` or from a prior cloud `getAccessoryByMacAddress`.
