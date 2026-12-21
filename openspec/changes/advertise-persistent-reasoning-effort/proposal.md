# Advertise the persistent reasoning effort in the Codex catalog

## Why

The upstream Codex model registry now advertises a `persistent` reasoning effort ("Keep working on long-running tasks") for `gpt-6.3-astra`, and the Codex CLI's bundled catalog (rust-v0.179.0) does the same. codex-lb drops it: the Codex-native catalog clamps `supported_reasoning_levels` and `default_reasoning_level` to a fixed vocabulary that lacks `persistent`, so Codex clients behind codex-lb cannot select Persistent mode even though the persistent-mode instructions and turn budget already pass through in `model_messages`.

## What Changes

- Add `persistent` to the vocabulary the Codex-native catalog keeps (`/backend-api/codex/models` and `/v1/models?client_version=`).
- Request handling is unchanged: the reference Codex client (rust-v0.153.0 and later) never sends `persistent` upstream; it sends `reasoning.effort: "disabled"` plus its persistent-mode developer instructions, and codex-lb already forwards both unchanged.
- No wire alias for a literal `persistent`, and no API-key, dashboard, automation or chat-completions support for it: Persistent is a client-side mode the server cannot reproduce by setting an effort.

## Capabilities

### Modified Capabilities

- `model-catalog-compat`: the Codex-native catalog keeps the upstream `persistent` effort.

## Impact

Catalog metadata only, and only for models whose upstream entry declares `persistent`. Codex clients from rust-v0.143.0 parse unknown efforts as custom values, so older clients keep parsing the catalog.
