# Scale the source header deadline with the request body size

## Why

A streaming Responses request to a model source must receive response headers within 20 seconds, and that wait also covers uploading the body. Bodies of 30-45 MB regularly need more: on 2026-12-24 the proxy answered `504 model_source_timeout` after 20.0 s while the source was still working. The client resent the same body after each 504, so the session looped: 124 times in 26 hours, mostly from three sessions.

## What Changes

- The header deadline of a streaming Responses open is `min(20 + whole MiB of the outbound body, 80, source total budget)` seconds. A body under 1 MiB keeps exactly 20 seconds.
- The 504 message and the warning log report the deadline that was applied. A source whose total budget is shorter than 20 seconds no longer reports `20s`.
- The body is serialized once and sent as those bytes. The bytes and headers on the wire are unchanged.

## Basis and assumptions

- Successful 30-40 MB requests took about 0.45 s per MB in total at the source gateway, so 1 s per MiB leaves roughly twice that. The sample is cut off by the old 20 s limit, so the coefficient is a starting policy, not a measured upload rate.
- The client receives no byte before the first source frame, and the first-frame phase may add 30 seconds. 80 + 30 stays below the roughly 120 seconds after which Cloudflare answers 524.

## Impact

- Code: `app/modules/model_sources/forwarding.py`.
- A large request to a hung source now fails after up to 80 seconds instead of 20.
- Connect, first-frame and idle limits, chat completions, error codes and failover are unchanged. No new setting, schema or migration.
