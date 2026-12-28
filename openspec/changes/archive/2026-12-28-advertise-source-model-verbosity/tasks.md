## 1. Regression coverage

- [x] 1.1 Cover exact-boolean verbosity, the Codex verbosity enum after trimming, and the forced `prefer_websockets: false` in the source catalog unit tests; confirm they fail on the permissive reader.
- [x] 1.2 Check the three real catalog responses (`/backend-api/codex/models`, `/v1/models?client_version=…`, `/v1/models` metadata) for a valid and an invalid default verbosity.

## 2. Catalog

- [x] 2.1 Publish only Codex-valid `default_verbosity` and never `prefer_websockets` for source models.

## 3. Verification

- [x] 3.1 Run the catalog unit and integration tests and Ruff.
- [x] 3.2 Validate this change with strict OpenSpec validation.
