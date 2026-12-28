## Why

Operators copy upstream model metadata into a source model's `raw_metadata_json`.
The catalog now reads the verbosity fields from it, which needs two guards. Codex
parses `default_verbosity` as its `low | medium | high` enum and rejects the whole
catalog on any other value, so a typo such as `xhigh` would break every model for
that client. And upstream metadata often sets `prefer_websockets: true`, while the
proxy only serves source models over HTTP (the websocket path answers
`model_source_requires_http_transport`), so advertising it contradicts the
transport contract.

## What Changes

- Source-model catalog entries publish `support_verbosity` from metadata only when
  it is the JSON boolean `true`.
- `default_verbosity` is published only when verbosity is on and the trimmed value
  is `low`, `medium`, or `high`; otherwise it is `null`.
- `prefer_websockets` is always `false` for source models, whatever the metadata
  says.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-catalog-compat`: source-model Codex catalog entries carry verbosity from
  metadata and never prefer websockets.

## Impact

- `app/modules/model_sources/catalog.py` and its tests; the Codex catalog
  (`/backend-api/codex/models`, `/v1/models?client_version=…`) and `/v1/models`
  metadata for source models.
- No API, schema, persistence, dependency or configuration change. Stored
  metadata is unchanged; only how it is read changes.
