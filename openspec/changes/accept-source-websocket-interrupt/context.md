# Context: acknowledge response.interrupt on source sessions

## Purpose

Keep Codex main turns alive when a subagent finishes (or the user steers) during a turn routed to a model source.

## Evidence

- Codex 0.177.3 `codex-rs/core/src/session/turn.rs` (mailbox preemption, steer) sends `ResponseInterrupt::Drain` when the model's catalog entry has `use_responses_lite`; `codex-rs/codex-api/src/endpoint/responses_websocket.rs` writes it as `response.interrupt` for both `Drain` and `Cancel`.
- `Drain` waits for the response's own terminal event and needs no acknowledgement; unknown events such as `response.interrupt.accepted` are ignored. `Cancel` waits for `response.interrupt.accepted|failed` with the same `response_id` and still for completion, bounded by a short client deadline.
- Production incident 2026-12-14 03:39:46Z: request log `cancelled / client_disconnected`, source HTTP request `499 abort`, client error `unsupported_operation` "Source sessions support sequential response.create events only".

## Decisions

- **Acknowledge, don't stop.** The turn keeps running so usage comes from the source and settlement is unchanged. Stopping the source stream would need a synthesized terminal and estimated usage.
- **Match the id the client saw.** The id is taken when `response.created` is handed to the client: bridged sessions hold the lifecycle prefix until visible output and a replayed attempt has a new id. Each `response.created` before the acknowledgement replaces it (missing id clears it), matching Codex, which updates its id on every `Created`.
- **One acknowledgement per generation, checked under the send lock** so it can never follow the terminal event; a duplicate would be a protocol error for `Cancel`.
- **Silence for everything else.** `response.interrupt.failed` would make Codex retire the socket; a stale command must not reach a later turn.
- **Checked against the real deadline**, not only the polled lifecycle flag, so a turn already timing out is not acknowledged.
- **A failed acknowledgement write ends the session**: nothing is handed off after it, so a terminal waiting for the write lock settles as a disconnect instead of a delivered success.
- **The acknowledgement is a control frame**: it is not passed through turn accounting, so it never marks content as delivered.

## Failure modes and limits

- A Codex `Cancel` whose deadline passes before the turn completes drops the socket; the turn then settles as `cancelled / client_disconnected` like any disconnect.
- A provider that reuses the same `response.id` across turns of one socket can get a late interrupt acknowledged on the later turn; the generation itself is not changed.
- An interrupt sent before the first create is still handled by the shared WebSocket router and rejected.

## Example

```
client → {"type":"response.create",…}
server → {"type":"response.created","response":{"id":"resp_1",…}} … deltas …
client → {"type":"response.interrupt","response_id":"resp_1","mode":"discard_partial_items"}
server → {"type":"response.interrupt.accepted","response_id":"resp_1"}
server → … remaining events … {"type":"response.completed",…}
```
