## Why

Codex can loop in code mode: one local session on 2026-12-25 sent 208 consecutive `exec` calls containing only `text("")`, each a separate model request. Clients set up by the exported installer run code mode because the catalog advertises `tool_mode: code_mode_only`. Codex 0.179 reads that model value before the `code_mode` and `code_mode_only` feature flags, so the installer cannot turn it off with config flags.

## What Changes

- Exported installers write `model_catalog_url = "<base_url>/models?tool_mode=direct"`.
- `GET /backend-api/codex/models` accepts that opt-in value and advertises `tool_mode: "direct"` for every entry. Requests without it, or with any other value, are unchanged.
- This is temporary. See [context](context.md) for how to turn it back.

## Capabilities

### Modified Capabilities

- `api-key-dashboard`: the installer opts its clients into direct tool calls.
- `model-catalog-compat`: the Codex catalog has an opt-in direct tool mode view.

## Impact

- Backend: `app/modules/key_dashboard/install.py`, `app/modules/proxy/api.py`.
- Tests: installer unit and integration tests.
- Existing clients change only after running a newly exported installer. No setting, schema or migration.
