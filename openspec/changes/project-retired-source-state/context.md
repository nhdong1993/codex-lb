# Context: continue Codex sessions after a model moves to another source

## Incident (2026-10-26)

Codex Desktop reported, for public models on `codex-lb.clawd.io.vn`:

```
unexpected status 409 Conflict: The request's upstream state has no unambiguous available
source. Use its original source or resend portable full context without upstream-owned state.
```

Evidence from production (read-only):

- The production build already contained `project-stale-source-state`. No
  `source_stale_state_projected` log line was written, so the 18/10 projection never applied.
- 01:34-01:51 UTC: `http/gpt-6-astra`, `http/gpt-6-sol`, `http/gpt-6.1-sol` and
  `ch-relay/gpt-6-astra` were enabled on CLIProxyAPI (`src_21c2`) and disabled on ch-relay
  (`src_a5a2`). 07:17:33 and 07:17:40: swapped back. Each swap was followed within seconds by a
  burst of `model_source_owner_unavailable` on all three HA replicas (261 refusals in 72 h).
- `request_logs` shows about 470 requests on these models served by `src_21c2` (revision
  `03fcd9ec`) between the swaps. Their reasoning and item ids are owned by `src_21c2`.
- The operator wants each model served by one source at a time, and wants to be able to switch
  back and forth.

## Root cause

`_resolve_source_response_candidates` rejects a candidate when any owner of the request's
references is another source (`any(owner_id != candidate.id ...)` before the projection branch).
The 18/10 change projected only the candidate's *own earlier revision*, and explicitly kept a
foreign owner as a 409 ("Let other pool members take the projected transcript. Rejected. Known
ownership must not cause a switch."). After a swap the owner is a different source that no
longer serves the model, so no candidate is ever eligible and every later turn fails.

## Decision

Treat an owner that is **retired for this request** like an earlier revision of the candidate.

- `live_ids` = ids returned by `list_responses_sources_for_model(model,
  allowed_source_ids=<key's allowed sources>)` with no streaming filter, taken before the
  sub-agent filter. An owner outside `live_ids` is retired: its source is disabled, the model is
  disabled or removed there, Responses support was removed, or the key is no longer assigned to it.
- An owner inside `live_ids` that is not the candidate is live. It still blocks the candidate,
  whether it is a candidate itself (possibly saturated or cooling) or was filtered out for this
  request (HTTP-only model on a streaming request, sub-agent blocking for a spawned sub-agent).
  "Known ownership must not cause a switch" keeps protecting every owner that can still serve.
- When every non-candidate owner is retired and some owner is retired or stale, the candidate
  gets the existing prefix projection. The only change in `_project_stale_source_input` is the
  owner predicate used for the boundary and for the post-shaping check: an owner is replaced when
  it is `(candidate, earlier revision)` or retired. The final re-check is unchanged: every
  remaining owner must be `(candidate, current revision)`, so anchors, compaction content and
  unresolved call ids of a retired owner still fail with 409.
- `live_ids` is loaded lazily, once per resolution, only when a rejected candidate has an owner
  that is neither itself nor another candidate. Requests that never reach that branch pay
  nothing. A lookup failure returns the existing `502 model_source_lookup_failed`.
- No setting. Like the 18/10 projection, this restores availability without forwarding opaque
  state across credentials.

Why this is safe: the projection removes exactly the opaque values (encrypted reasoning, upstream
item ids) that bind a transcript to a credential. What reaches the new source is the API key's
own plain conversation (messages, tool calls and results), sent to a source the operator
configured for that public model. Forwarding the opaque state instead would fail upstream (the
new backend cannot decrypt it) or replay another credential's state.

## Alternatives considered

- **Keep both sources enabled (pool) to drain old conversations.** Works without code, but new
  conversations are spread over both sources (least in-flight, random tie; no weights), which the
  operator does not want, and conversations still alive when the old source is finally disabled
  break anyway.
- **Rewrite ownership rows to the new source.** Rejected: the new source cannot decrypt the old
  reasoning, and it is the cross-credential replay the fence exists to prevent.
- **Treat a retired owner's keys as unknown.** Smaller, but a single-source candidate would then
  forward the old encrypted state.
- **Use the request's candidate list as the live set.** Rejected: an owner excluded only by the
  streaming filter or by sub-agent blocking would look retired and its conversation would be
  switched away.

## Operator procedure

- Swap order: enable the model on the new source, then disable it on the old source right after.
  Disabling first leaves a gap where no source serves the model. During the few seconds both are
  enabled the model is a pool: conversations owned only by the old source still go there, and a
  transcript that already holds state from both sources gets 409 until the old source is off.
- Each swap drops the reasoning of the prefix produced by the retired source. Messages, tool
  calls and tool results are kept.
- Keeping both sources enabled for a long time keeps the existing pool rules: a transcript with
  state from both live sources fails with 409.
- WebSocket clients reconnect after a source change; the first full-context create on the new
  connection is projected.

## Failure modes

- Owner disabled by mistake for a short time: conversations that land in that window are
  projected (reasoning lost) instead of failing. Accepted; it was a hard failure before.
- Owner live but filtered for the request: still refused, as before.
- Lookup failure: 502 without dispatch.
- Retired anchor (`previous_response_id` and similar): 409 without dispatch.
- Retryable upstream error after projection: no failover; the candidate is non-portable.

## Example

Turn 1 on A produced `rs_1` (encrypted), `fc_1`/`call_1`, `msg_1`. The operator enables the model
on B and disables it on A. Turn 2 sends:

```
[user u0, reasoning rs_1{enc}, function_call fc_1/call_1, function_call_output call_1,
 message msg_1 (assistant), user u1]
```

A is not in `live_ids`, so B projects the prefix ending at `msg_1` and receives:

```
[user u0, function_call call_1 (no id), function_call_output call_1, message (assistant, no id), user u1]
```

B answers with `rs_2`, `msg_2`. The operator swaps back (enable on A, disable on B). Turn 3 sends
the original transcript plus `rs_2`, `msg_2`, `u2`. For candidate A, owners are A (current
revision, `rs_1`/`msg_1`) and B (retired, `rs_2`/`msg_2`). The boundary is `msg_2`; A receives the
whole prefix projected, then `u2`.
