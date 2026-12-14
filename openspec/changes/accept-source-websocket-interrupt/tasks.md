## 1. Implementation

- [x] 1.1 Track the delivered `response.created` id per source turn and acknowledge a matching `response.interrupt` once under the send lock
- [x] 1.2 Ignore stale, repeated, warmup and unmatched interrupts; close the session on an acknowledgement transport failure

## 2. Verification

- [x] 2.1 Integration tests on native and bridged sessions: acknowledgement then continuation with exact usage, stale/repeated ids, warmup, queue full, unsupported controls, disconnect after acknowledgement
- [x] 2.2 Unit tests for duplicate/changed `response.created`, send-lock ordering and acknowledgement write failure
- [x] 2.3 Update `docs/model-source-websocket.md`
