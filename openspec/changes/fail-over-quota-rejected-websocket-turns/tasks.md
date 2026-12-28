## 1. Specification

- [x] 1.1 Write the proposal and both deltas, update `responses-api-compat/context.md`, and run strict validation.

## 2. Implementation

- [x] 2.1 Release the dispatch pin and the old create lease when upstream refuses a direct WebSocket turn for quota before accepting it, and allow a second quota replay.
- [x] 2.2 Refuse to replay a quota terminal that reports output.
- [x] 2.3 Pass upstream reset hints to account health on replay and on finalization.
- [x] 2.4 Drop the selection-time pin; select replacements under the turn's refreshed API-key policy.
- [x] 2.5 Drop the `burn_first` precondition on budget-pressure reallocation.

## 3. Tests

- [x] 3.1 `tests/integration/test_websocket_quota_failover.py`: real selection and persistence with faked upstream sockets, red before the fix.
- [x] 3.2 Unit coverage for sticky reallocation and for a dispatched body that stays on its owner.
