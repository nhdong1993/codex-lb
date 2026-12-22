# Keep long image requests alive

## Why
A non-streaming image request sends nothing until the image is finished. Cloudflare drops a proxied request that stays silent for about two minutes, so an image that takes longer is generated and charged but never reaches the client. Production saw this on 2026-12-22: three requests of 133-143 s ended as `success` in codex-lb while the client side had closed the connection.

## What Changes
- A non-streaming image request still running 90 s after ingress commits HTTP 200 and sends JSON whitespace on the SSE keepalive interval until the JSON body is ready. Requests that finish earlier are unchanged.
- An error found after that point is delivered as the usual OpenAI error envelope with HTTP 200, because the status line is already sent.
- Streaming image requests send SSE comment keepalives while upstream is silent.

## Impact
`/v1/images/*` and the `/backend-api/codex/images/*` aliases. No setting, persistence, or accounting change.
