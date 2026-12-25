## 1. Regression coverage

- [x] 1.1 Add dialog tests for per-model prefill, isolated edits, reverted edits, retained drafts across pages, and create-form pruning; confirm they fail on the shared editor.
- [x] 1.2 Extend the browser smoke test: one real vertical scroller, and a 26-model edit saved and reopened through the real API.

## 2. Editor

- [x] 2.1 Hold reasoning drafts per model ID and rewrite metadata only for changed models.
- [x] 2.2 Replace the shared reasoning controls with one row per model ID and update the en, ko and zh-CN copy.

## 3. Verification

- [x] 3.1 Run the model-sources and i18n tests, typecheck, lint and the dashboard browser smoke test.
- [x] 3.2 Validate this change with strict OpenSpec validation.
- [x] 3.3 Capture desktop, tablet and mobile screenshots in light and dark themes.
