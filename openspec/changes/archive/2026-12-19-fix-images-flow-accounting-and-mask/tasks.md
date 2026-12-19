# Tasks

## 1. Implementation

- [x] 1.1 Prefer `gpt-6-luna` in the shared host resolver.
- [x] 1.2 Correct the mask instruction.
- [x] 1.3 Carry captured image tokens through the request-log rewrite and recompute cost.
- [x] 1.4 Settle or release the reservation on non-streaming and first-frame failures.
- [x] 1.5 Limit the Codex edit alias to 16 images.

## 2. Specs and docs

- [x] 2.1 Sync `images-api-compat` and `usage-refresh-policy`, including edit event names.
- [x] 2.2 Update capability context and the settings reference.

## 3. Verification

- [x] 3.1 Run the image, probe, request-log and rollup tests.
- [x] 3.2 Run strict change validation and main spec validation.
