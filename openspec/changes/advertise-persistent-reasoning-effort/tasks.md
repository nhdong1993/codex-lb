# Tasks

## 1. Catalog

- [x] 1.1 Add `persistent` to `_CODEX_WIRE_REASONING_EFFORTS` in `app/modules/proxy/api.py`.
- [x] 1.2 Add integration coverage on `/backend-api/codex/models` and `/v1/models?client_version=0.179.0`: the declared `persistent` level, its order, description, default and `model_messages` survive; models that do not declare it never gain it; unknown efforts stay filtered.
- [x] 1.3 Add Responses coverage that a Codex persistent-mode request (`reasoning.effort: "disabled"` with its developer instructions) reaches upstream unchanged.

## 2. Verification

- [x] 2.1 Run the targeted integration tests.
- [x] 2.2 Run strict OpenSpec validation and ruff on the changed files.
