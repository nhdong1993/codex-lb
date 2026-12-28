## Why

Codex turns on Free accounts keep failing with `previous_response_owner_unavailable` ("Previous response owner account is unavailable; retry later."). In six days production logged 452 of them, all on direct WebSockets and none carrying a client `previous_response_id`. Three defects combine:

1. When upstream refuses a turn for quota before accepting it, the transparent replay reconnects, but the turn is still pinned to the account that just refused it, because its encrypted reasoning is not account-neutral. The reconnect cannot succeed. The client then re-sends the same body, which ordinary selection sends to another account, where it worked 252 times with no `invalid_encrypted_content`.
2. That replay recorded the refusal without `resets_at` / `resets_in_seconds`, so an account out of monthly quota was benched for about 30 seconds and picked again.
3. A session stayed on an account above its budget threshold whenever some other account marked `burn_first` was itself blocked.

## What Changes

- A direct WebSocket turn refused for quota before acceptance moves to another account inside the same request. At most three accounts are tried this way.
- The dispatch pin is no longer recorded when an account is merely selected, only when the body is sent.
- Account health keeps the reset time that upstream reported.
- Replacement selection uses the API-key policy refreshed for the turn, not the one from the socket handshake.
- Budget-pressure reallocation no longer depends on an unrelated `burn_first` account being selectable.

Turns owned through a client `previous_response_id`, an uploaded file, a turn state, a conversation or a hard session mapping still fail closed. HTTP streaming and the HTTP bridge keep their behavior: production shows no such failure there.

## Capabilities

### Modified Capabilities

- `responses-api-compat`: quota refusal exception to dispatch ownership on direct WebSockets.
- `account-routing`: budget-pressure reallocation and blocked `burn_first` accounts.

## Impact

- Code: `app/modules/proxy/_service/websocket/{helpers,mixin}.py`, `app/modules/proxy/_service/support.py`, `app/modules/proxy/_load_balancer/sticky_selection.py`.
- No schema, migration, API or `CODEX_LB_*` change; the limit reuses the existing three-account constant.
