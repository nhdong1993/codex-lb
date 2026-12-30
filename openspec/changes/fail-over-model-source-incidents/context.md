# Context

## Purpose

Enable the same model on two sources and let an incident on one pass unnoticed.

Example: a Codex session has run ten turns on source A when A starts to answer 503. Turn eleven is sent to A, refused, and answered by source B on the same socket. B receives the ten turns without A's encrypted reasoning. Turn twelve goes to B directly, and stays there after A recovers.

## Decisions

- **Projection instead of a shared conversation.** Encrypted reasoning is readable only by the account that made it. Dropping it costs some quality on the first turn after a move; keeping it makes the new source reject the request.
- **The latest owner keeps the conversation.** A moved conversation contains state from both sources. Following the last recorded item avoids a 409 and avoids moving back on every recovery.
- **Two levels of failure state.** A replay of 494,364 production attempts (30 days, 2,497 timeouts, random split over three replicas) showed that avoiding a source for 60 seconds after its first timeout prevents 49 % of the timeouts and moves 0.67 % of healthy requests. Waiting for a second timeout prevents 32 %. Because one timeout is weak evidence, it only lowers priority and never causes a 503.
- **A timeout may hide a finished request.** The first source might still execute it, so only a transcript without provider-executed tools is repeated.
- **115 seconds.** Cloudflare drops a response without a first byte after about 120 to 125 seconds.
- **Item IDs of finished tool calls.** They do not bind a conversation, so it may still rotate, but they mean nothing to another account. Removing them costs one more ownership query per Responses request with history, only for models with several sources (user decision, 2026-12-30).
- **Overrides.** A source that replaces the input or `generate` answers a different request, so it neither replaces nor is replaced.

## Limits

- A conversation that was compacted, or that uses `previous_response_id` over HTTP, containers or vector stores, stays on its source and receives its error.
- A source that goes silent after its first frame is not replaced (2 cases in 45 days), nor is an HTTP stream that fails after status 200.
- With several sources, a new conversation that declares `code_interpreter` is refused with 409, as before.
- Failure state is local to each replica.
- Chat history from one provider that carries other private fields, such as reasoning signatures, is not recognised; keep one source for such models.
- Equivalent embedding sources must serve the same underlying model, or their vectors do not compare.

## Rollout

Deploy every replica before enabling a second source for a model. A replica on the previous version returns 409 for a conversation that already moved. To go back, disable one of the two sources before the rollback; no schema change is involved.
