## 1. Regression coverage

- [x] 1.1 Cover per-row parsing, validation, loading, seeding and saving in the form unit tests; confirm they fail before the change.
- [x] 1.2 Cover the edit and create dialogs: one-row change, clear, equivalent retype, rename, disabled row, invalid value behind a filter, Add and paste seeding, cleared pasted alias.
- [x] 1.3 Cover the real API flow and dialog width in the browser smoke suite.

## 2. Dashboard

- [x] 2.1 Move the context window into each model row and remove the source-wide field.
- [x] 2.2 Widen the create and edit dialogs.
- [x] 2.3 Update the default-context note and locales.

## 3. Verification

- [x] 3.1 Run the model-source and i18n tests, typecheck, ESLint and the browser smoke suite.
- [x] 3.2 Validate this change with strict OpenSpec validation.
