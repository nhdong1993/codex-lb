## 1. Specification

- [x] 1.1 Author proposal, context, tasks and both deltas; update the URL sentence in the active deltas that modify the same requirement.
- [x] 1.2 Sync the canonical specs and validate with `npx --yes @fission-ai/openspec@1.11.0`.

## 2. Implementation

- [x] 2.1 The installer writes the direct tool mode catalog URL on every platform.
- [x] 2.2 `GET /backend-api/codex/models` handles the opt-in value.

## 3. Verification

- [x] 3.1 Unit and integration tests cover the installer URL and the opt-in, default and unknown values.
- [x] 3.2 Real Codex CLI check with a local mock: the installed client offers `exec_command` and not `exec`; without the parameter it offers `exec`.
