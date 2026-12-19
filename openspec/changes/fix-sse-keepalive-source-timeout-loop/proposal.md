# End the stream when the source itself times out

## Why
The SSE keepalive injector caught every `TimeoutError` as an idle gap. When the source raised its own `TimeoutError` (a model source's total budget, 600 s by default), the finished chunk task was read again immediately, so keepalives were emitted in a tight loop. While the client stayed connected the node was slow; once the client disconnected, writes no longer yielded to the event loop and the node hung until it was replaced. Production logs match this pattern five times (2026-10-11 on all three nodes, 2026-12-18, 2026-12-19).

## What Changes
- A `TimeoutError` raised by the source ends the stream like any other source error; only a wait with no source result emits a keepalive.

## Impact
Streaming HTTP Responses and chat completions. No API, setting, persistence, or timeout value changes: a request that exceeds its source budget is still cut off.
