## Why

An administrator who wants to see what a key holder sees has to ask for the key: `/key-dashboard` accepts only the raw credential, and the database keeps only its hash. Sharing credentials to read statistics is the wrong trade.

## What Changes

- Add an "Open key dashboard" action to the key details on the APIs page. It opens `/apis/:keyId/dashboard` with the key's Overview and Group keys tabs, for active, disabled, and expired keys.
- Add three read-only, administrator-only endpoints under `/api/api-keys/{key_id}/dashboard`: `overview`, `request-logs`, and `group`. They reuse the key dashboard's allowlisted responses.
- Leave the Bearer endpoints as they are: they still take the key only from the credential and ignore dashboard sessions.
- Leave out the Install tab: an installer needs the raw key, which cannot be recovered.
- Bound the height of the group member table, and label a key past its expiry as expired.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `api-key-dashboard`: administrator view of any key's dashboard.

## Impact

- Backend: `key_dashboard` router, service and schemas; a key lookup and a non-persisting usage read in `api_keys`; the `/v1/usage` response builder is shared.
- Frontend: a new administrator page, shared Overview section, APIs key details, three locales.
- No migration, setting, dependency, or credential change. Guests gain nothing.
