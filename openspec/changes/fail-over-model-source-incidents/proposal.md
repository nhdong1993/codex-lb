## Why

Two model sources can offer the same public model, but a source incident still reaches the client in the common cases. Codex conversations carry encrypted reasoning, so they never fail over: the client gets the source's 503, 504 or a 409 until an operator disables the source. A source that hangs is not avoided at all, and Chat Completions, Embeddings and Audio always use the first source by name.

## What Changes

- A conversation moves to another permitted source when its own source refuses, cannot be reached, hangs or is resting. The existing projection removes the old source's encrypted reasoning and item IDs; messages, tool calls and results stay. The conversation then stays on the new source.
- Header and first-frame timeouts, and `model_not_found`, are retried on another source. After a timeout only a request that is safe to repeat moves.
- Failure state is kept per source and model. A hang or a missing model only lowers the source's priority for 60 seconds; explicit refusals keep today's cooldown and 503.
- With several sources, the item IDs of finished tool calls are sent only to the source that made them. Before, a conversation that rotated between sources carried them along.
- A client WebSocket bridged to HTTP sources moves in place, before the first visible output.
- Chat Completions, Embeddings and Audio share the sources of a model and fail over between them.
- The API key and its sources are read again before each retry; retries start within 115 seconds.
- No setting, migration or API change.

## Capabilities

### Modified Capabilities

- `model-source-routing`: balancing, failover, continuity, header deadline; new requirement for Chat, Embeddings and Audio.
- `model-source-websocket`: ownership exception, bridged session identity, retry boundaries, replay target.

## Impact

- Backend: `app/modules/proxy/source_pool.py`, `app/modules/proxy/api.py`, `app/modules/proxy/source_websocket.py`, `app/modules/model_sources/forwarding.py`, `app/modules/model_sources/repository.py`.
- Tests: `tests/integration/test_model_source_failover.py`, `tests/unit/test_source_pool.py`.
- Docs: `docs/routing.md`, `docs/model-source-websocket.md`.

## Dependencies

The deltas for "Source response continuity preserves credential ownership" and "Source ownership is durable before event delivery" are supersets of `project-retired-source-state`. Sync and archive that change first.
