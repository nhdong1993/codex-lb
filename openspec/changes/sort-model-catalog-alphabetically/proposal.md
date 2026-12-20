# Change: sort-model-catalog-alphabetically

## Why

Codex clients sort the model picker by each entry's `priority`, lowest first. Subscription models carry upstream priorities starting at 1, while every model-source entry was built with priority 0, so source models filled the top of the picker. Neither group was in an order a user can scan. The operator wants codex-lb models first, then source models, each group in alphabetical order.

## What Changes

- The Codex catalog, `GET /v1/models` and the dashboard model list show subscription models first and model-source entries after them, each group ordered alphabetically by model slug, ignoring case.
- In the client catalogs the proxy assigns `priority` from that order instead of passing the upstream value through: subscription models count up from 1, source models from 1000.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-catalog-compat`: ADDED requirement "Model catalogs are listed alphabetically with source models last".

## Impact

- Code: `app/core/openai/model_registry.py`, `app/modules/model_sources/catalog.py`, `app/modules/proxy/api.py`, `app/modules/dashboard/api.py`.
- A Codex client without a configured model uses the first visible entry as its default, so that default becomes the alphabetically first visible model instead of the one upstream ranks first. Clients with a configured model are not affected.
- The registry snapshot keeps the upstream `priority`. No setting, migration or payload field change.
