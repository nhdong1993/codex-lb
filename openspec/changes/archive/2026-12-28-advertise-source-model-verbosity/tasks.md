## 1. Regression coverage

- [x] 1.1 Cover exact-boolean support and the Codex verbosity enum after trimming for operator metadata; confirm they fail on the permissive reader.
- [x] 1.2 Check `/backend-api/codex/models`, `/v1/models?client_version=…` and `/v1/models` metadata for a valid and an invalid operator default.

## 2. Catalog

- [x] 2.1 Publish only Codex-valid operator `default_verbosity`.

## 3. Verification

- [x] 3.1 Run the catalog unit and integration tests and Ruff.
- [x] 3.2 Validate this change with strict OpenSpec validation.
