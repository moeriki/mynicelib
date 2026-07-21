# Approving a pending (`wait`) gate user — the unblock

**Problem.** When you PAIR a new user (e.g. `hass_nicegate`) to the IT4WIFI, the
module creates the user with permission **`wait`** and will reject that user's signed
commands until an admin approves it (flips `perm` → `user` or `admin`). The current
MyNice app (`com.niceforyou.welcome`) removed the approval UI; it only lets you
*invite* users. So a freshly-paired HA user is stuck at `wait`.

There are **two independent ways** to flip `wait` → `user`. Both require you to act
as an **admin** user of that module (your own `you@example.com` account, assuming
it's the module admin — the first paired user is admin).

> **Two separate permission systems** (don't conflate them): the `wait` state is an
> **NHK accessory** concept (`perm` = `admin/user/wait/disable`), flipped only by the
> `accessoryuser` endpoint or the local `USER_EDIT` command. The cloud *home*
> membership system (`userState`, `userRoleHome`, endpoints `home/role` and
> `user/userstate`) is unrelated and does **not** affect `wait`.

**Which to use now:** for the one-time unblock of `hass_nicegate`, **Path B (cloud) is
the practical choice** — you already have your admin cloud login. Path A (local) is
cleaner and cloud-independent but needs the *admin user's module pairing-password*,
which lives in the phone's app DB (`NhkCredentials`) and isn't trivially at hand.
Once `hass_nicegate` is approved, its own runtime open/close/status needs neither
path nor the cloud.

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
     "accessoryMacAddress": "{IT4WIFI MAC, no colons}",
     "permissions": "user",
     "username": "hass_nicegate"
   }
   ```
   `permissions` uses the **lowercase NHK perm strings** (`admin`/`user`/`wait`/
   `disable`/`delete`) — send `"user"` (or `"admin"`).

   > **Confirmed from call-site analysis.** This endpoint is the cloud *proxy* for
   > the local `USER_EDIT` (§Path A). The MyNice app itself only ever calls
   > `PUT accessoryuser` with `permissions:"delete"` (to *remove* an installer, in
   > `TelemanagementRepositoryImpl.removeUserFromAccessory`), and only ever calls
   > `POST accessoryuser` with `"ADMIN"` (to add an installer). No app UI sends
   > `"user"`. But since it's the same primitive as `USER_EDIT`, sending `"user"`
   > should flip a `wait` user to active. Casing: the app lowercases `perm` for the
   > local `userEdit` path, and `NHKConstants`/the on-device `perm` are lowercase, so
   > **use lowercase**. The SDK's uppercase `PermissionLevelEnum` (ADMIN/USER/DISABLE)
   > belongs to the unrelated `home/role` endpoint — don't use it here.
   > There is **no cloud GET** for accessory users, so you must already know the
   > `username` (you set it when pairing the HA user). To discover it, use a local
   > `PAIRINGS` call (Path A step 1).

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

## Runnable tool

`tools/approve_user.py` implements **Path B (cloud)** end-to-end (login →
`GET accessory` sanity check → `PUT accessoryuser permissions=user`). Stdlib only:

```
python3 tools/approve_user.py --email you@example.com --mac <IT4WIFI-MAC> \
        --username hass_nicegate            # prompts for password; --perm user (default)
```

## Recommendation for the lib

- **One-time unblock now:** run `tools/approve_user.py` (Path B).
- **In the lib:** implement Path A (local `PAIRINGS` + `USER_EDIT`) as an admin
  helper so HA can stay fully independent of Nice's cloud. Keep Path B as fallback.
- **Runtime (the 99% path):** the approved `hass_nicegate` user just does
  PAIR→CONNECT→(signed) `CHANGE`/`STATUS` over the local socket — no cloud, no
  approval. See `../protocol/`.
