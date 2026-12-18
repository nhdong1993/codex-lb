# Context: API keys in use — held stream slots

## Purpose

Answer "how many sessions or parallel tasks is this key holding right now?" from Overview without a new endpoint, accurately across replicas.

## Decisions

- **Unit is an account stream slot, not a logical turn.** Stream leases already exist per key in the load balancer. A native WebSocket keeps its slot between turns, an idle HTTP bridge releases it, and a bridge reconnect can briefly hold two. The UI therefore says "stream slots" and shows age without a "hung" color. A per-turn registry would need hooks on five proxy surfaces and was deliberately not built; revisit if logical request counts, per-turn age, or model-source coverage are required (`shortcut:` in `app/modules/proxy/api_key_stream_slots.py`).
- **Aggregation via the ring heartbeat.** Each replica (one worker per instance, unique `instance_id`) writes a timestamped sample every 10 s into `bridge_ring_members.inflight_json`. A separate column is required because a non-null `metadata_json` already means "has a bridge endpoint".
- **Snapshot is read-only.** It uses the detached runtime copy that expires stale leases the way selection does, so leaked leases never inflate the count and no admission state changes.
- **Explicit sample state.** `unavailable` (no fresh member with a valid sample) is never shown as zero; `partial` marks a sum missing at least one fresh replica (for example during a rolling deploy where old replicas do not write the column).

## Failure modes

- Snapshot exception: the replica writes `NULL`, its heartbeat still refreshes, Overview shows `partial`.
- Writer clock skew: samples more than 30 s from the reader are rejected; acquisition times are clamped to the request time.
- Disabled stream caps (≤ 0 = unlimited): key-name lookups run in batches of 500 so a large live set cannot exceed driver bind limits.
- Latency: nominally about 70 s in a foreground tab (10 s heartbeat + 60 s overview poll); background tabs do not poll.

## Example

Replica A holds two slots for `prod-key` (oldest 14 min) and replica B one more (3 min). Overview shows `prod-key` with a `⇄ 3 · 14m` badge and `3 stream slots` in the header. A key that has held one slot for 2 h but finished no request in the window appears under **Holding slots outside the list above**.
