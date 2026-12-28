## 1. Specification

- [x] 1.1 Write the proposal and delta, update `docs/model-source-websocket.md`, and run strict validation.

## 2. Implementation

- [x] 2.1 Discard a source WebSocket turn whose quota reservation is refused by the key's limits.

## 3. Tests

- [x] 3.1 Assert request-log rows and dispatch results in `test_source_quota_errors_match_http_without_new_reservations`, red before the fix.
