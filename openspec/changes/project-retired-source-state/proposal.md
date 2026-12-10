## Why

Operators move a public model between sources: enable it on source B, disable it on source A, and later back. Every Codex conversation that already ran on A then fails each turn with `409 model_source_owner_unavailable`, because Codex resends the encrypted reasoning and upstream item ids that A produced, and a reference owned by another source is never projected away. The conversation stays broken until the user opens a new session. On 2026-10-26 two such swaps between CLIProxyAPI and ch-relay caused 261 refusals across all HA replicas (see `context.md`).

## What Changes

- An owner source is **retired** for a request when it is not among the enabled Responses sources that offer the request's public model within the API key's allowed sources (source disabled, model disabled or removed, Responses support removed, or source no longer assigned to the key). Request-specific filters (streaming capability, sub-agent blocking) and load state (saturation, cooldown) do not retire an owner.
- The same-source stale-revision projection from `project-stale-source-state` also applies when the conflicting owner is retired: the input prefix ending at the last item carrying retired or stale state is projected (reasoning and completed web/tool-search items dropped, item ids stripped, call ids kept) and sent to the candidate source.
- A live owner other than the candidate still blocks the candidate. Anchors (`previous_response_id`, `conversation`, `prompt`, containers, vector stores), compaction content, unresolved call ids, `item_reference` items and empty projections owned by a retired source keep the existing 409.
- A projected dispatch never fails over and never records the retired references under the new source.
- The live-source lookup runs only when a rejected candidate has an owner that is neither itself nor another candidate. Its failure returns the existing `502 model_source_lookup_failed`.
- WebSocket: a create on a fresh or reconnected session uses the same projection; a socket bound to the old source still needs a reconnect.
- No setting, migration or API change.

## Capabilities

### Modified Capabilities

- `model-source-routing`: refine "Source response continuity preserves credential ownership" for retired owners.
- `model-source-websocket`: extend the projection exception of "Source ownership is durable before event delivery" to retired owners.

## Impact

- Backend: `_resolve_source_response_candidates`, `_project_stale_source_input` and the owner predicate in `app/modules/proxy/api.py`.
- Tests: `tests/integration/test_source_stale_revision_projection.py` (swap by key assignment, source toggle, model toggle, A->B->A, live owners excluded by request filters, retired anchors, lookup failure, WebSocket).
- Docs: `docs/routing.md`, `docs/model-source-websocket.md`.

## Dependencies

Both deltas are supersets of the `project-stale-source-state` deltas for the same requirements. Sync and archive `project-stale-source-state` before this change.

## Non-goals

- Pools where two live sources own parts of one transcript (still 409).
- Recovering `previous_response_id`-anchored turns or compacted conversations.
- Logging pre-dispatch refusals to `request_logs`.
