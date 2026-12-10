## 1. Specification

- [x] 1.1 Write proposal, context and the `model-source-routing` and `model-source-websocket` deltas (supersets of `project-stale-source-state`); run `openspec validate project-retired-source-state --strict`.

## 2. Backend

- [x] 2.1 Replace `_owned_by_earlier_revision` with an owner predicate that also accepts owners outside the live source set; use it for the projection boundary and the post-shaping check in `_project_stale_source_input`. Keep the final re-check (every remaining owner is the candidate's current revision).
- [x] 2.2 In `_resolve_source_response_candidates`, keep rejecting a candidate when any owner is another candidate or another live source. Load the live source set lazily (`list_responses_sources_for_model` within the key's allowed sources, no streaming filter) only when an owner is neither the candidate nor another candidate; a lookup failure returns `502 model_source_lookup_failed`. Log the projection reason (`revision` or `retired`).

## 3. Tests

- [x] 3.1 HTTP, both route families, stream and non-stream: swap by key assignment, by source toggle and by model toggle, then resend the full transcript; expect 200 on the new source with the projected prefix. Swap back (A->B->A) and expect the same on A.
- [x] 3.2 Live owners still block: saturated or cooling owner, owner excluded by the streaming filter, owner excluded by sub-agent blocking. No dispatch to the other source.
- [x] 3.3 Retired anchor (`previous_response_id`) still 409; live-source lookup failure returns 502; both without dispatch.
- [x] 3.4 WebSocket: after a swap, a new connection's full-transcript create reaches the new source with the projected input.
- [x] 3.5 Re-point the `foreign-owner` guard of `test_state_projection_cannot_remove_still_fails_closed` to a live owner; run the existing source and ownership suites serially and record every changed expectation.

## 4. Docs

- [x] 4.1 Update `docs/routing.md` and `docs/model-source-websocket.md`.
- [x] 4.2 Run ruff and `openspec validate --specs`.

## Notes

- 2026-10-26, 3.5: expectations changed by the new requirement, each recorded here.
  - `test_source_stale_revision_projection.py::test_state_projection_cannot_remove_still_fails_closed[foreign-owner]`: the other owner was a non-existent `src_other`, which is now a retired owner and gets projected. It now seeds a live, key-assigned source, so the case keeps meaning "state owned by another live source still 409".
  - `test_source_pool_codex_client_messages.py::test_fresh_client_message_keeps_known_owner_after_expansion_on_another_replica[encrypted-*]`: after the owner source is disabled, its inline encrypted reasoning is now dropped and the message continues on another pool member (200) instead of 409. The `response` (anchor) variant still expects 409. The stub upstream now returns a fresh reasoning id and ciphertext per call, as real upstreams do; reusing the owned id made the new source's reply fail ownership publication (502), which is the fence working as intended.
  - Unrelated baseline failures, identical on the base commit `5cbbf9985`: 16 cases of `test_model_source_websocket_error_contract.py::test_unavailable_source_owner_preserves_http_error_envelope`.
