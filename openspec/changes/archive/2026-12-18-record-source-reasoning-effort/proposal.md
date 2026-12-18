## Why

Request logs for traffic routed to a model source never record `reasoning_effort`, so the Overview request-log grid shows the model without its effort for source requests while subscription requests show `model (effort, tier)`. Main fixed this in `7d4f3c4d3`; the fork branch running in production does not have it.

## What Changes

- Extract the normalized reasoning effort read-only from the final outbound source payload (after shaping, source overrides, API-key enforcement and sanitization) and store it on the request-log row.
- Covers source-routed Responses over HTTP (streaming and non-streaming), Responses over WebSocket (native and bridged, including compaction triggers) and Chat Completions (non-streaming, streaming, buffered limited-key streams and every terminal row of those paths).
- Embeddings and audio rows keep `reasoning_effort` empty.
- The `reasoning_tokens` part of `7d4f3c4d3` is not ported.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `model-source-routing`: source request logs record the outbound reasoning effort.

## Impact

- Code: `app/modules/proxy/request_policy.py`, `app/modules/proxy/source_dispatch.py`, `app/modules/proxy/api.py`.
- No settings, schema, migration, wire payload, settlement, token or cost change. Existing rows are not backfilled.
