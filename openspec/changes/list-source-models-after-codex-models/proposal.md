# Change: list-source-models-after-codex-models

## Why

Codex clients sort the model picker by each entry's `priority`, lowest first. Subscription models carry upstream priorities starting at 1, while every model-source entry is built with priority 0, so source models fill the top of the picker ahead of the codex-lb models, and their order among themselves follows the source row order rather than anything a user can scan.

## What Changes

- Model-source entries are ordered alphabetically by model slug, ignoring case, in the Codex catalog, `GET /v1/models` and the dashboard model list.
- Model-source entries get priorities that start above every upstream priority and increase in that order, so Codex clients list them after the subscription models.
- Subscription models keep the upstream order and priority. Codex clients also use the first listed model as the default, so reordering them would change defaults.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-catalog-compat`: ADDED requirement "Source models are listed after subscription models".

## Impact

- Code: `app/modules/model_sources/catalog.py`.
- Clients that have no configured model and took a source model as their default because it sorted first now default to the first subscription model.
- No setting, migration or payload field change.
