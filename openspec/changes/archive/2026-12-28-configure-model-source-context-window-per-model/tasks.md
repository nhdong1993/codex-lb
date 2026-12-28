## 1. Regression coverage

- [x] 1.1 Add dialog tests for per-model context prefill, isolated edits, clearing, reverting, ID reordering, invalid values on another page, and create-form pruning while a request is pending; confirm they fail on the shared field.
- [x] 1.2 Extend the browser smoke test: 768px viewport, no horizontal overflow in either dialog, and a 26-model context edit saved and reopened through the real API.

## 2. Editor

- [x] 2.1 Hold context window drafts per model ID and rewrite only changed models.
- [x] 2.2 Show one row per model with its context window and reasoning controls in a wider dialog, and update the en, ko and zh-CN copy.

## 3. Verification

- [x] 3.1 Run the model-sources and i18n tests, typecheck, lint and the dashboard browser smoke test.
- [x] 3.2 Validate this change with strict OpenSpec validation.
- [x] 3.3 Capture desktop, tablet and mobile screenshots in light and dark themes.
