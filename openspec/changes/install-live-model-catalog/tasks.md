## 1. Specification

- [x] 1.1 Author proposal, context, tasks and the `api-key-dashboard` delta; replace the pin sentence in the two active deltas that modify the same requirement.
- [x] 1.2 Sync the delta sentence and new scenario into the canonical spec; validate with `npx --yes @fission-ai/openspec@1.11.0 validate install-live-model-catalog --strict` and `validate --specs`.

## 2. Installer

- [x] 2.1 `build_install_script` writes `model_catalog_url` in the `codex-lb` provider table.
- [x] 2.2 Unix and Windows catalog setup stop writing the root `model_catalog_json` and keep writing the snapshot.
- [x] 2.3 Update the Install notice copy in en, ko and zh-CN.

## 3. Verification

- [x] 3.1 Unit and integration tests assert the provider URL, no root pin, and a managed static-to-live upgrade that keeps the restore baseline.
- [x] 3.2 Real Codex CLI freshness check: install once, change the runtime catalog, observe the change without reinstalling, in both auth modes.
