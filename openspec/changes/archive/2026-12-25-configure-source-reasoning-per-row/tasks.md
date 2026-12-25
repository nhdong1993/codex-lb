## 1. Regression coverage

- [x] 1.1 Cover per-row prefill, isolated edits, Auto / On / Off, reverted edits, and new-row inheritance; confirm the tests fail on the source-wide editor.
- [x] 1.2 Extend the browser smoke test with a per-row edit saved and reopened through the real API.

## 2. Editor

- [x] 2.1 Hold reasoning on the model row and rewrite metadata only for changed rows.
- [x] 2.2 Add the Reasoning column and the On detail line, remove the source-wide controls, and update the en, ko and zh-CN copy.

## 3. Verification

- [x] 3.1 Run the model-sources and i18n tests, typecheck, lint and the dashboard browser smoke test.
- [x] 3.2 Validate this change with strict OpenSpec validation.
- [x] 3.3 Capture desktop, tablet and mobile screenshots in light and dark themes.
