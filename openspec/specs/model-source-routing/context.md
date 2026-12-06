# Model Source Routing — Context

## Purpose

Capability-based routing and accounting for OpenAI-compatible model sources,
including field-preserving embeddings forwarding.

This capability keeps source selection separate from subscription-account
routing: embeddings traffic is served only by sources that declare the
embeddings capability, while Responses/chat/audio continue to use their own
capability gates. Field presence (including explicit nulls) is preserved on
embeddings forwards so compatible sources see the same payload shape the
client sent.

## Reasoning metadata capture

Source-routed Responses and Chat Completions extract `reasoning_effort` read-only from the final outbound payload (after request shaping, source overrides, and reasoning sanitization) so the request log matches what was actually sent upstream without mutating wire bytes. Provider-reported `reasoning_tokens` (`output_tokens_details.reasoning_tokens` on Responses and `completion_tokens_details.reasoning_tokens` on Chat) are parsed as a subset of `output_tokens` without estimating missing values or double-counting them into output tokens, cost, or API-key quota settlement. On Chat error paths that omit `usage` to keep billing persistence unchanged (`usage_settlement_failed`), reported `reasoning_tokens` are threaded separately so reasoning visibility is preserved.
