# API Key Authentication

API key auth is **disabled by default**. In that mode, only local requests to the protected proxy routes can
proceed without a key; non-local requests are rejected until proxy authentication is configured. Enable it in
**Settings → API keys → API key authentication** on the dashboard when clients connect remotely or through Docker, VM, or container
networking that appears non-local to the service.

When enabled, clients must pass a valid API key as a Bearer token:

```
Authorization: Bearer sk-clb-...
```

## Protected routes

The protected proxy routes covered by this setting are:

- `/v1/*` (except `/v1/usage`, which always requires a valid key)
- `/backend-api/codex/*`
- `/backend-api/transcribe`

## Creating keys

Dashboard → API Keys → Create. The full key is shown **only once** at creation. Keys support optional expiration, model restrictions, and rate limits (tokens / cost per 5 hours / day / week / 7 days / month, or **lifetime**: a total budget that never resets on its own). In the key's edit dialog, **Reset usage** sets every limit's current usage back to 0 after a confirmation; periodic limits also start a new window.

Keys can also be scoped to specific accounts, so a key draws quota only from the accounts assigned to it:

![API keys with assigned accounts](screenshots/apis-assigned-accounts.jpg)

## Self-service key dashboard

Open `/key-dashboard` and enter an active API key to view that key's name and masked prefix, lifecycle and policy details, configured usage limits, lifetime request/token/cost totals, and latest request logs with the calling app and reasoning effort. This page does not require the administrator dashboard password. While the browser tab is visible, the open Overview or Group keys tab refreshes itself every 30 seconds; a later request-log page stays where it is until you change pages or click Refresh.

The Overview tab lists the key's assigned models in two panels, **Regular models** and **Image models**, with the exact names to use in a client.

Beside the usage limits, the small **Usage over time** panel plots this key's requests, tokens, or USD cost per hour for the last 24 hours or 7 days, with the total and the hourly peak. Point at the line to read one hour in your browser's time zone. It refreshes every 5 minutes and when you click Refresh, and excludes internal warmup traffic. It shows what was consumed, not past percentages of a limit.

The **Group keys** tab compares usage across keys in the same usage group over the last 30 days. Administrators assign a group in the **Usage group** field when creating or editing an API key. Use the same group name on each member; names are case-sensitive and surrounding spaces are trimmed. Leave the field blank to remove a key from sharing. Existing keys start without a group.

For example, assign Alice's and Bob's keys to `Team A`. Either key can then see both members' names, masked prefixes, request counts, total tokens, cached tokens, and costs, including usage before they joined. Group totals include the current key and inactive or expired members' historical usage. Members cannot see each other's credentials, request details, limits, or backing accounts. Removed or reassigned members disappear on the next refresh.

Below the group totals, the daily usage chart plots each member's UTC token or USD cost totals for the rolling 30-day window. Use the Tokens/Cost selector, hide or show individual keys, hover a line for exact values, or expand **View daily data** for an accessible table. The first and last UTC calendar days can be partial because the API window is rolling; days with no usage remain visible as zero.

The period is the preceding 30 days at refresh time. Statistics use retained hourly aggregates plus recent logs and exclude internal warmup traffic. If raw-log retention has already removed a partial hour at the window boundary, that partial hour cannot be recovered precisely from hourly aggregates.

The key is sent only as a Bearer header and stays in the current tab's memory by default. Enable **Remember on this browser** to store it in browser-local storage after successful authentication; use this only on a trusted device. Disconnecting or an invalid-key response removes the stored credential. The page intentionally omits the raw key, key database ID/hash, account/source assignments, pooled account data, client metadata, conversation/archive identifiers, routing identifiers, and detailed failure text.

### Open a key's dashboard as an administrator

Select a key on the **APIs** page and click **Open key dashboard** to see its Overview (including the usage panel) and Group keys tabs without the key itself. This also works for disabled and expired keys, whose holders can no longer sign in to `/key-dashboard`. There is no Install tab: setup scripts contain the raw key, and codex-lb stores only its hash.

Only administrators can open this view; guests and API key holders are refused by the server. It shows the same privacy-safe fields the holder sees and changes nothing: limits, last-used time, and any key remembered on `/key-dashboard` in the same browser stay as they are.

## Image models

Each key has its own list of allowed image models, separate from **Allowed models**. The default is every image model, also for a key whose regular models are restricted. In the key's create or edit dialog, pick names under **Allowed image models**, or tick **Turn off the Images API for this key**. Both apply to `/v1/images/generations`, `/v1/images/edits` and the Codex image endpoints; a model outside the list gets `403 model_not_allowed`. The setting does not cover the built-in `image_generation` tool of the Responses API.

A key created before this setting whose allowed models include `gpt-image-*` names keeps exactly those image models until you change its image list. An enforced model applies to images only when it is an image model.

In the API, send `allowedImageModels`: `null` allows all, `["gpt-image-2"]` allows one, and `[]` turns images off.

## Reserved accounts

**Reserved accounts (preferred)** dedicate accounts to one key: that key uses them first and falls back to its normal pool only while they are unusable, and no other key (nor a keyless request) can use them, including for `/v1/reset-credit`, `/v1/warmup`, a keyed quota-planner warm-now and automation jobs scoped to all accounts (a job that selects the account explicitly still runs on it). An account belongs to at most one key: reserving an account another key holds returns `409 account_reserved_by_other_key`. For a key scoped to assigned accounts, its reserved accounts are added to the assignment. Deleting the key (or the account) releases the reservation. Reserved accounts also serve their key for models restricted under *Subscription model plans*. See [Routing](routing.md#reserved-accounts) for how selection treats them.

## Reasoning effort policies

A key can either enforce one reasoning effort or allow a selected non-empty set of client-requested efforts.
Leave the allowed-efforts selection empty to keep the existing unrestricted behavior. A request that explicitly
sets an effort outside its key's allowlist receives a `403 reasoning_effort_not_allowed` response. Requests that
omit a reasoning effort continue to use the model or upstream default.

The policy evaluates the effort selected by the client, including supported model aliases such as `-xhigh`.
Each configured effort is distinct: allowing `high` does not allow `xhigh`, and allowing `max` does not allow
`ultra`. The proxy still rewrites an allowed `ultra` request to the upstream wire value `max`.

![API key reasoning-effort policy](screenshots/apis-reasoning-efforts.jpg)

For wiring keys into each client, see [Client Setup](client-setup.md).

---

*Specs: [api-keys](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/api-keys) · [api-key-dashboard](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/api-key-dashboard)*
