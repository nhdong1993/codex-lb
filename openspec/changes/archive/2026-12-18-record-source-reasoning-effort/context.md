# Context: record reasoning effort on model-source request logs

## Purpose

Show the reasoning effort of source-routed requests in request-log views, like subscription-routed requests already do. The dashboard renders `model (effort, tier)` whenever `reasoningEffort` is set; only the backend row was missing it.

## Decisions

- **Oracle is the final outbound payload.** The effort is read after shaping, source model overrides, API-key enforcement and sanitization, so the log says what the provider actually received. When the final payload carries no effort (none sent, or stripped because the source model does not support reasoning) the row stays empty; no default is inferred from the model.
- **Read-only probe.** Only the reasoning keys (`reasoning`, `reasoning_effort`, `reasoningEffort`, `thinking`, `enable_thinking`) are copied into a probe dict that is normalized with the existing alias rules; the wire payload is never mutated.
- **Per WebSocket turn.** Each source turn reads the effort of its own effective payload; a later turn without effort does not inherit the previous turn's value.
- **Effort only.** Main's `7d4f3c4d3` also changed `reasoning_tokens` parsing for source usage. That part is intentionally not ported here: the fork's Responses path already records reasoning tokens, and the parser change would alter token totals shown for some rows.

## Failure modes and limits

- Rows written before this change stay empty; payloads are not stored, so there is no backfill source.
- An explicit `null` canonical `reasoning.effort` is treated as absent on the logging probe, so a forwarded alias is still recorded. An effort containing NUL or a lone surrogate is logged as empty: PostgreSQL text rejects it and the whole row would otherwise be lost.
- A provider alias such as `reasoningEffort` that survives sanitization on a model without reasoning support is still recorded, because it is forwarded upstream.

## Example

A client sends `/v1/responses` with `reasoning: {"effort": "minimal"}` to a source model whose request override sets `reasoning.effort` to `high`. The provider receives `high`, and the request-log row and `GET /api/request-logs` report `reasoningEffort: "high"`.
