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

## Header deadline and request size

The header wait of a streaming Responses open also covers uploading the body, so a fixed 20 seconds cut 30-45 MB requests that were still being served, and clients resent the same body in a loop. The deadline is `min(20 + whole MiB of the body, 80, source total budget)` seconds: 45,100,000 bytes get 63 seconds.

- One second per MiB is about twice the time measured for successful 30-40 MB requests. That sample was cut off by the old limit, so treat the coefficient as a starting policy and revisit it if large requests still time out.
- The client receives no byte before the first source frame. The 80 second ceiling plus the 30 second first-frame wait stays below the roughly 120 seconds after which Cloudflare answers 524.
- The cost is that a large request to a hung source fails later, after up to 80 seconds.
