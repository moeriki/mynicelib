# Cloud/accessory user-approval — exact call sites (subagent trace)

Verbatim findings from tracing `com.niceforyou.welcome` 1.3.1 and old `com.nice.nhk`
2.2.0. Distilled version: `../cloud/03-user-approval.md`.

## Two permission systems

| System | Identity model | Values | Endpoints |
|---|---|---|---|
| Cloud HOME membership | `com.nice.sdk.web.api.element.User` → `userState`, `userRoleHome` | userState `AVAILABLE/BANNED/GDPR/NEW_USER`; role via `PermissionLevelEnum` | `changeUserPermission` (PUT `api/v1/home/role`), `changeUserState` (PUT `api/v1/user/userstate`) |
| NHK accessory (gate module) | `com.niceforyou.nhk.communication.element.User` → `perm` attr | lowercase `admin/user/wait/disable/delete` | `createUserInsideAccessory` (POST `api/v1/accessoryuser`), `updateUserInsideAccessory` (PUT `api/v1/accessoryuser`); OR local NHK `USER_EDIT` |

`perm="wait"` is flipped only via `accessoryuser` or local `USER_EDIT`.
`changeUserPermission`/`changeUserState` are cloud-home only and irrelevant to `wait`.

## New app (`com.niceforyou.welcome`) — every accessoryuser/permission call site

- `createUserInsideAccessory` — `TelemanagementRepositoryImpl.java:219` (in
  `addInstaller`): `permissions = Role.RoleType.ADMINISTRATOR.getValue()` = **`"ADMIN"`**
  (uppercase), `username = "installer_"+companyId`,
  `controllerID = "inst_"+hex(companyId)+"_"+mac`. Creates an installer admin only.
- `updateUserInsideAccessory` — `TelemanagementRepositoryImpl.java:262` (in
  `removeUserFromAccessory`): `permissions = PermissionLevelEnum.DELETE.getValue().toLowerCase()`
  = **`"delete"`**. The *only* PUT accessoryuser caller; only ever removes.
- `changeUserPermission` — `HomeRepositoryImpl.java:805` (cloud home sharing, PUT
  `api/v1/home/role`). Not accessory-level.
- `changeUserState` — declared `NhkApiService.java:312` but **no call site**. Dead.

Self-onboarding: several configuring ViewModels call NHK `userEdit` on the app's own
user with `perm` set to lowercase `"admin"` (e.g. `CoreConfiguringViewModel`,
`AutomationWiFiConfiguringViewModel`, `BidiwifiConfiguringViewModel`), and
`AccessoryRepository.java:1397/1507` calls `userEdit` on the PAIRINGS user whose
username == its own. **No code promotes a *different* `wait` user** — the moderation
UI was removed.

## Finding a pending user

Accessory users with `perm` come only from the local NHK **PAIRINGS** response
(`NHKPairingsResponse.getUsers()` → `User{id, controllerID, username, perm, desc}`),
consumed at `AccessoryRepository.java:1383/1493`. No cloud GET for accessory users
exists. Cloud only exposes confirmed *home* users via `getUserMacroData()`.

## Old app (`com.nice.hki`) — the removed approve action

No cloud accessoryuser API at all. Approval was purely local NHK `USER_EDIT`:

`CommandHandler.sendUserEditCommand(mac, id, username, perm, notify, desc, cb)` →
`<Request type="USER_EDIT"><User id=".." username=".." perm=".." notify=".." desc=".."/></Request>`.

Cordova bridge (`Plugin.java`):
- `:263` `sendUserEditCommand(mac, id, username, "user", …)` → **APPROVE** (`perm="user"`)
- `:259` `… "disable" …` → disable
- `:267` `… "delete" …` → remove

## Casing caveat

Create path sends uppercase `"ADMIN"`; remove path lowercases to `"delete"`; NHK
`perm` and `NHKConstants` are lowercase (`admin/user/wait/disable`), and `userEdit`
uses `toLowercase("ADMIN")`. → **Use lowercase `"user"`/`"admin"`** for approval.
