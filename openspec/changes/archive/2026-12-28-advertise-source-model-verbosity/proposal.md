## Why

Operators copy upstream model metadata into a source model's `raw_metadata_json`.
Codex parses `default_verbosity` as its `low | medium | high` enum and rejects the
whole catalog on any other value, so a typo such as `xhigh` would break every model
for that client. Production has no such value today (20 source models declare
`low`); this closes the gap before one appears. Port of main 058f369e9, verbosity
part only: on this branch source models can use WebSocket, so `prefer_websockets`
keeps its existing pool-based rule.

## What Changes

- An operator-declared `default_verbosity` is published only when the trimmed value
  is `low`, `medium`, or `high`; otherwise it is `null`.
- A test pins the `1455:1455` OAuth callback mapping in both stock compose files.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-catalog-compat`: operator-declared source verbosity is Codex-parseable.

## Impact

- `app/modules/model_sources/catalog.py` and its tests; the Codex catalog and
  `/v1/models` metadata for source models.
- No API, schema, persistence, dependency or configuration change.
