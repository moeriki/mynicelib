# MyNice cloud REST API — overview & authentication

Source: `com.nice.sdk.web.api` (`NhkApiService`, `Constants`,
`NiceRequestInterceptor`, `NiceAuthorizationInterceptor`, `CredentialsRepository`,
`BuildConfig`). Retrofit + OkHttp + Gson.

## Base URL

```
https://integration.niceappdomain.com/myNiceCloud/
```

All paths below are relative to this base (e.g. the login endpoint is
`https://integration.niceappdomain.com/myNiceCloud/oauth/token`).

## OAuth2 — login (password grant)

The cloud uses OAuth2 password grant with a fixed public client credential.

- **Client credentials (HTTP Basic):**
  - `client_id = android-client-id`
  - `client_secret = android-client-id_21`
  - Basic header = `Authorization: Basic base64("android-client-id:android-client-id_21")`
    = `Authorization: Basic YW5kcm9pZC1jbGllbnQtaWQ6YW5kcm9pZC1jbGllbnQtaWRfMjE=`
- **Login request:**
  ```
  POST oauth/token?grant_type=password&username={email}&password={password}
  Authorization: Basic YW5kcm9pZC1jbGllbnQtaWQ6YW5kcm9pZC1jbGllbnQtaWRfMjE=
  Content-Type: application/json
  ```
  (username/password are **query params**, not a form body — see `logIn(@Query …)`.)
- **Login response (`LogInResponse`):** JSON with
  `access_token`, `refresh_token`, `token_type` (`bearer`), `expires_in` (seconds).
- **Refresh:**
  ```
  POST oauth/token?grant_type=refresh_token&refresh_token={refresh_token}
  Authorization: Basic {same basic}
  ```
  returns `RefreshTokenResponse` (same fields). On any `401`,
  `NiceAuthorizationInterceptor` auto-refreshes, then re-logs-in if refresh fails.

## Authenticated calls (Bearer)

Every `@Headers({"Authorization: Bearer"})` endpoint gets these headers injected by
`NiceRequestInterceptor`:

```
Authorization: Bearer {access_token}
Content-Type: application/json
Accept-Language: {lang}
Accept-Encoding: gzip, deflate
OS: Android
OSVersion: {android release}
DeviceModel: {manufacturer} {model} {product}
```

`register` and `oauth/token` use the **Basic** header instead of Bearer.

## Credential storage

Tokens + password are stored in a local Room DB (`CredentialsDao`, encrypted via
`Cryptography`) keyed by email. For our lib we just keep the email + password and
re-run the login flow, caching the access token in memory until `expires_in`.

## Minimal auth flow for a script/lib

1. `POST oauth/token?grant_type=password&username=EMAIL&password=PW` with the Basic
   header → grab `access_token`.
2. Use `Authorization: Bearer {access_token}` + `Content-Type: application/json` for
   all `api/v1/...` calls.
3. On `401`, refresh with the refresh token, or just log in again.

See `02-endpoints.md` for the endpoint catalogue and `03-user-approval.md` for the
specific calls that unblock a pending (`wait`) gate user.
