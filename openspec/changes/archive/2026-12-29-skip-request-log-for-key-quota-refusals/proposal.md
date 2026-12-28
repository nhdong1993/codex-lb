## Why

An API key that is over its own limit keeps getting 429, and on source WebSocket sessions every refusal also wrote a request-log row with `status=error`. On 2026-12-28 one customer script that opened a new Codex session about once a second left 3,423 such rows in 51 minutes: 88% of that day's logged errors, although nothing had failed. HTTP Responses and subscription WebSockets refuse the same request without a row.

The source WebSocket builds its dispatch record before it reserves quota, so a refusal was finalized as a failed dispatch.

## What Changes

- A source WebSocket turn refused by the key's own limits writes no request-log row and no dispatch result. The client still receives the same 429.
- Provider 429s and operational reservation failures (revoked key, database error, timeout) keep their error rows.

## Capabilities

### Modified Capabilities

- `model-source-websocket`: local quota refusals are not dispatched attempts.

## Impact

- Code: `app/modules/proxy/source_websocket.py`.
- Request Logs no longer show that a key is being refused; the key's limit usage does.
- No schema, migration, API or `CODEX_LB_*` change. Existing rows are not touched.
