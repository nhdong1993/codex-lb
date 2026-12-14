## Why

Codex 0.177.x sends `{"type":"response.interrupt","response_id":…,"mode":"discard_partial_items"}` on the Responses WebSocket when a subagent result or a steer message is waiting and the model uses Responses Lite. Source sessions reject every non-`response.create` frame with `400 unsupported_operation`; Codex treats that `error` as a failed turn and drops the stream, so the main turn ends with an error and the request is logged `cancelled / client_disconnected`.

## What Changes

- Source sessions (native and bridged HTTP/SSE) accept `response.interrupt` without `stream_id`. For the active non-warmup generation whose delivered `response.created` id matches, they send one `response.interrupt.accepted` and let the generation finish normally (upstream usage, one settlement).
- Stale, repeated or unmatched interrupts are ignored without an error. They never use the create queue, so `websocket_queue_full` is unchanged.
- Named `stream_id` events, `response.cancel` and other steering stay rejected.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `model-source-websocket`: bounded sequential profile acknowledges `response.interrupt` for the active generation.

## Impact

- Code: `app/modules/proxy/source_websocket.py`.
- No settings, schema or migration. Inference is not stopped early: a drained turn still runs to completion.
