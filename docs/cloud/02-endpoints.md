# MyNice cloud REST API — endpoint catalogue

All relative to `https://integration.niceappdomain.com/myNiceCloud/`. Full raw list
of all 116 endpoints in `../decompiled-notes/cloud-endpoints-raw.txt`. Below are the
ones relevant to gate control, users and accessories.

`{macAddress}` = the IT4WIFI MAC (uppercase, no separators, as advertised in mDNS
`deviceid` / stored on cloud). Bodies are JSON unless noted.

## Auth
| Method | Path | Notes |
|--------|------|-------|
| POST | `oauth/token?grant_type=password&username=&password=` | Basic client auth → tokens |
| POST | `oauth/token?grant_type=refresh_token&refresh_token=` | Basic client auth → tokens |
| POST | `api/v1/user/register` | Basic auth; create cloud account |
| POST | `api/v1/password/forgetpassword` | body `ForgotPasswordRequest` |

## Users & permissions  (the approval-relevant ones)
| Method | Path | Body → | Purpose |
|--------|------|--------|---------|
| POST | `api/v1/accessoryuser` | `CreateUserInsideAccessoryRequest{accessoryMacAddress, controllerID, notify, permissions, username}` | create a user *on the accessory* (device-level) |
| PUT | `api/v1/accessoryuser` | `UpdateUserInsideAccessoryRequest{accessoryMacAddress, permissions, username}` | **change a device-user's permission** (wait→user/admin) |
| PUT | `api/v1/home/role` | `ChangeUserPermissionRequest{homeId, permissionLevel, userId, userRoleHome}` | change a user's role in a *home* |
| PUT | `api/v1/user/userstate` | `ChangeUserStateRequest{id, userState}` | change account state (AVAILABLE/BANNED/…) |
| GET | `api/v1/user/{username}/` | — | look up a user by username (encoded) |
| POST | `api/v1/user/getuser` | `UserByPostUsernameRequest` | look up user by username (POST variant) |
| GET | `api/v1/home/invite?homeId=` | — | list temporary/invited users for a home |
| POST | `api/v1/home/invite` | `SendRedeemCodeRequest` | invite a user to a home (redeem code) |
| PUT | `api/v1/home/invite/useredeemcode` | `RedeemCodeRequest` | redeem a home invitation code |

> The **device-level** permission (the NHK `perm` = `wait`/`user`/`admin`) is what
> gates whether the IT4WIFI accepts a paired user's signed commands. That is the
> `permissions` field on `.../accessoryuser`. The `home/role` and `user/userstate`
> endpoints are separate cloud-account concepts. See `03-user-approval.md`.

## Accessories / homes
| Method | Path | Purpose |
|--------|------|---------|
| GET | `api/v1/accessory?accessoryMacAddress=` | accessory record by MAC |
| POST | `api/v1/accessory` | register a new accessory |
| POST | `api/v1/home/accessory` | add accessory to a home |
| GET | `api/v1/home/accessory/{homeId}` | list accessories in a home |
| POST | `api/v1/accessory/refreshcredential` | refresh accessory cloud credential |
| POST | `api/v1/accessory/credentials` | update accessory cloud credentials |
| POST | `api/v1/home` | create home |
| PUT | `api/v1/home/{homeId}` | update home |

## Automations / outputs (gate as a cloud object)
| Method | Path | Purpose |
|--------|------|---------|
| GET | `api/v1/automation?accessoryMacAddress=` | automations on an accessory |
| GET | `api/v1/automation/{automationId}` | one automation |
| GET | `api/v1/output?accessoryMacAddress=` | device outputs (the movable endpoints) |
| PUT | `api/v1/automation/iftttenable/{automationId}` | enable IFTTT for an automation |
| PUT | `api/v1/automation/voiceassistantenable/{automationId}` | enable voice assistant |

> Note: the cloud API does **not** expose a "move the gate now" endpoint. Live
> open/close/stop goes over the **local/relayed NHK socket** (`../protocol/`). The
> cloud is for account, pairing metadata, users, automations config, backups, sync.
