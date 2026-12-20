# Stream source chat completions live for limited keys

## Why

A limited key's streaming `/v1/chat/completions` request to a model source was buffered until the source finished, so the client received no byte and no keepalive. On 2026-12-20 an `xhigh` request took 142 seconds and Cloudflare answered 524 at 120 seconds, while the request was still charged and logged as a success. Nearly every key has a limit. Relaying bytes live is not enough on its own: the source emits nothing while the model reasons, and one that runs on Bun completes its response headers only with the first body chunk.

## What Changes

- Streaming chat completions routed to a model source are relayed live for every key, with SSE keepalives in silent gaps.
- When the source has not sent its response headers within 30 seconds, the proxy starts the client's `200` stream and keeps it alive while the source opens.
- A limited key settles like a source-routed Responses stream: from the source's `usage`, otherwise at an estimate once content was delivered; released when nothing was delivered or the source failed.
- **Behaviour change:** a failure after the `200` is sent arrives as an SSE error chunk followed by `data: [DONE]` instead of an HTTP `502` (limited keys) or an aborted connection (other keys). Source rejections within 30 seconds keep their HTTP status.
- The 16 MiB buffer for limited-key chat streams and its `source_stream_buffer_limit_exceeded` error are gone.

## Impact

- Code: `app/modules/proxy/api.py`, `app/modules/proxy/source_dispatch.py`, `app/modules/model_sources/forwarding.py`.
- No new setting, schema or migration. Non-stream chat completions are unchanged.
