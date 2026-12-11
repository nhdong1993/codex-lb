## Why

Exported installers pin Codex to a static `model_catalog_json` snapshot, so newly granted or withdrawn model-source aliases reach a client only after the installer is run again. Removing the pin does not help: Codex 0.175 treats the generated provider (`name = "openai"`, HTTPS base URL) as a gateway, auto-discovers `<base_url>/models` with a 1 MiB body limit, and the production catalog decodes to about 3.1 MB (`model_messages`, `base_instructions`). Codex logs `response body exceeds the 1048576 byte limit` and silently falls back to its bundled models. An explicit provider `model_catalog_url` has no such limit from Codex 0.166.

## What Changes

- Installers write `model_catalog_url = "<base_url>/models"` under `[model_providers.codex-lb]` and no longer write a root `model_catalog_json`, on Unix and Windows.
- The install-time download of `/api/key-dashboard/models` stays: it validates the key, chooses the default model and keeps the export-time WebSocket policy. `codex-lb-models.json` is still written as a private snapshot, so backup, restore and the offline uninstaller are unchanged.
- The Install tab notice no longer asks users to rerun the script to refresh models.

## Capabilities

### Modified Capabilities

- `api-key-dashboard`: installer configures runtime catalog discovery for the `codex-lb` provider instead of pinning the snapshot.

## Impact

- Backend: `app/modules/key_dashboard/install.py`, `app/modules/key_dashboard/install_catalog.py`.
- Frontend copy: `keyDashboard.install.backupNotice` (en, ko, zh-CN).
- Tests: installer unit and integration tests.
- Clients need Codex ≥ 0.166 for production-sized catalogs. Existing installs keep their static pin until they run a newly exported installer once.
