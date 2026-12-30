## 1. Specification

- [x] 1.1 Write proposal, context and deltas; run `openspec validate fail-over-model-source-incidents --strict`.

## 2. Backend

- [x] 2.1 Keep failure state per source and model with a cooldown and a demotion; add `resting` and `recovered`; mark redirected rejections and unreleased attempts as not retry-safe.
- [x] 2.2 Let the candidate resolver release a conversation from a resting or failed owner, project it to the candidate, and report which sources keep the client's operation.
- [x] 2.3 HTTP Responses: re-read the key before each retry, restrict retries after a timeout, bound them by 115 seconds.
- [x] 2.4 WebSocket bridge: move a bound session on open failures and resting sources; prefer another source for the pre-content replay.
- [x] 2.5 Chat, Embeddings and Audio: list equivalent sources, one shared retry loop, one shared end for a failed attempt.

## 3. Tests

- [x] 3.1 `tests/integration/test_model_source_failover.py`: both route families, stream and non-stream, moves A->B->B and A->B->A, anchors, hangs, budget, withdrawn access, overrides, WebSocket sessions, Chat, Embeddings, Audio, failed and cancelled releases.
- [x] 3.2 `tests/unit/test_source_pool.py`: per-model state, demotion, recovery, classification.
- [x] 3.3 Tests whose expectation changed with the behaviour:
  - `test_encrypted_history_survives_backend_change_and_rejects_mixed_owners`: state of two owners now follows the latest one; the upstream stub rejects foreign ciphertext, so it also proves the projection.
  - `test_state_projection_cannot_remove_still_fails_closed[foreign-owner]`: removed; inline state of another live source is projected (covered by the A->B->A test). Its anchor, compaction and unresolved-call cases are unchanged.
  - `test_replayed_output_item_resolves_owner_and_rejects_mixed_history[message]`: the anchor's owner answers and the other source's message is sent without its ID; the unresolved call of another source is still refused.
  - `test_pool_projection_stays_on_the_owner_without_failover`: renamed to `..._until_it_fails`; a projected request may now move.
  - `test_a_live_owner_is_never_switched_away[cooling]`: removed; a failing owner releases its conversation. Saturated, HTTP-only and sub-agent cases are unchanged.

## 4. Documentation

- [x] 4.1 Update `docs/routing.md` and `docs/model-source-websocket.md`.
