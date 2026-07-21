# Approving a pending (`wait`) gate user — the unblock

**Problem.** When you PAIR a new user (e.g. `hass_nicegate`) to the IT4WIFI, the
module creates the user with permission **`wait`** and will reject that user's signed
commands until an admin approves it (flips `perm` → `user` or `admin`). The current
MyNice app (`com.niceforyou.welcome`) removed the approval UI; it only lets you
*invite* users. So a freshly-paired HA user is stuck at `wait`.

There are **two independent ways** to flip `wait` → `user`. Both require you to act
as an **admin** user of that module (your own `you@example.com` account, assuming
it's the module admin — the first paired user is admin).

---

## Path A (recommended): local NHK `USER_EDIT` over the socket

This is exactly what the **old** app (`com.nice.nhk` v2.2.0, `com.nice.hki` plugin)
did — entirely on the LAN, no cloud. Source: `CommandHandler.sendPairingsCommand`
and `CommandHandler.sendUserEditCommand` in the old APK.

Connect to the module as your admin user (full PAIR→CONNECT→session; see
`../protocol/02-crypto-and-auth.md`), then:

1. **List users** — send a `PAIRINGS` request (signed, empty body):
   ```xml
   <Request … type="PAIRINGS"><Sign>…</Sign></Request>
   ```
   Response splits users into `<ActiveUsers>` and `<WaitingUsers>`; each `<User>` has
   attributes `id`, `controllerID`, `username`, `perm`, `desc`, `notify`. Find
   `hass_nicegate` in the waiting list and note its **`id`**.

2. **Approve** — send a `USER_EDIT` request (signed) whose body is:
   ```xml
   <User id="{id}" username="hass_nicegate" perm="user" notify="false" desc="Home Assistant" />
   ```
   i.e. set **`perm="user"`** (or `"admin"`). Fields other than `id` are optional; a
   minimal approve is `<User id="{id}" perm="user" />`. `perm` values:
   `admin | user | wait | disable`.

The old builder is literally:
`String.format("<User id=\"%s\" %s %s %s %s />", id, usernameAttr, permAttr, notifyAttr, descAttr)`
wrapped in a `type="USER_EDIT"` NHK request.

After this, re-run `PAIRINGS` (or `CHECK` as `hass_nicegate`) to confirm `perm` is
now `user`, and the module will accept the HA user's `CHANGE` commands.

> This path is self-contained and belongs in the lib as an admin-only helper. It's
> the cleanest unblock. If the module firmware refuses a local `USER_EDIT` for a
> `wait` user (some newer firmware may defer to cloud), fall back to Path B.

---

## Path B: cloud `PUT api/v1/accessoryuser`

The new app moved user management to the cloud. Source:
`NhkApiService.updateUserInsideAccessory` →
`PUT api/v1/accessoryuser` with body
`UpdateUserInsideAccessoryRequest{accessoryMacAddress, permissions, username}`.

1. Authenticate (see `01-overview-and-auth.md`): `POST oauth/token?grant_type=password`
   with Basic client creds → `access_token`.
2. Approve:
   ```
   PUT https://integration.niceappdomain.com/myNiceCloud/api/v1/accessoryuser
   Authorization: Bearer {access_token}
   Content-Type: application/json

   {
     "accessoryMacAddress": "{IT4WIFI MAC, uppercase no separators}",
     "permissions": "user",
     "username": "hass_nicegate"
   }
   ```
   `permissions` uses the NHK perm strings (`admin`/`user`/`wait`/`disable`).
   > ⚠️ The exact literal value the app sends here is being confirmed from the app's
   > call sites (the SDK also defines an uppercase `PermissionLevelEnum`
   > ADMIN/USER/DISABLE used by the *home/role* endpoint — do not confuse the two).
   > Try lowercase `"user"` first (matches the on-device `perm`).

Helpful companions:
- `GET api/v1/accessory?accessoryMacAddress={mac}` — confirm the accessory & your role.
- `GET api/v1/user/{username}/` or `POST api/v1/user/getuser` — resolve the user.
- To *create* the device user directly: `POST api/v1/accessoryuser`
  `{accessoryMacAddress, controllerID, notify, permissions, username}`.

---

## IFTTT / cloud controller note

`CommandHandler.sendPairIFTTTCommand` (old app) pairs a user with
`controllerID="CLOUD"`. So the IFTTT/cloud integration is just a normal paired NHK
user whose `controllerID` is `CLOUD`; it goes through the same
`wait`→approve lifecycle. Nothing special permission-wise.

---

## Recommendation for the lib

Implement Path A (local `PAIRINGS` + `USER_EDIT`) as the primary admin helper —
it keeps HA fully independent of Nice's cloud. Keep Path B documented as a fallback.
The normal runtime path (open/close/status for the approved `hass_nicegate` user)
never needs the cloud at all.
