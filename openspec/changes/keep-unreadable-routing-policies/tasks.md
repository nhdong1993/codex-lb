## 1. Specification

- [x] 1.1 Write the proposal and the `account-routing` delta, correct `openspec/specs/account-routing/context.md`, and run strict validation.

## 2. Implementation

- [x] 2.1 Pass omitted or null maps through the settings API and service as "keep the stored value".
- [x] 2.2 Stop echoing both maps from the dashboard settings payload.

## 3. Tests

- [x] 3.1 Integration tests, red before the fix: an unrelated save and a null map keep the exact stored text, native routing stays blocked, and an explicit map repairs it; same preservation for additional-quota policies.
- [x] 3.2 Frontend payload and settings-flow tests: unrelated saves omit both maps; edits and clears are sent.
