# Change: route-new-plans-during-model-refresh

## Why

The leader's model refresh fetches the catalog of every active account one after another and publishes the registry only when the last one answers. With about 2,580 active accounts a production cycle takes about 40 minutes, and a restart or deploy starts it again. Until a cycle that includes it finishes, the first account of a plan the registry does not know yet is excluded by plan gating, and requests for models only that plan serves fail with `503 No accounts with a plan supporting model`. On 2026-12-20 a Plus account added to a pool of Free accounts stayed unusable for image generation for that whole window.

An account that joins a plan the registry already knows is not affected: selection falls back to plan-level routing for it.

## What Changes

- While a leader refresh cycle runs, it looks for active accounts whose plan has no models in the current registry snapshot: before the first account fetch, between account fetches once 60 seconds have passed since the previous look, and once more before the final publish.
- Each look fetches at most three such accounts per plan, in sequence, least-tried first, and publishes their catalogs at once through the existing persist and bump path. Failed accounts are tried again on later looks.
- The early publish only adds: a new registry operation adds the accounts to the current snapshot without removing a route. An account that changed plan and has no catalog for the new plan yet becomes unknown, so it is routed by plan.
- The final publish of the cycle keeps the accounts that were published early, unless the main pass fetched a newer catalog for the same plan or the account was removed, paused or moved since.
- Models that only an untried account of an already published plan advertises are not covered; they wait for the main pass, as today.
- A failed look is logged and does not stop the cycle. A failed snapshot write of an early publish is retried on the next look.

Not changed: the main pass stays sequential. Fetching accounts concurrently would shorten the cycle but adds proxy and upstream load and catalog parsing on the replica that also serves traffic, and an account added just after the cycle started would still wait for the rest of it.

No new setting, migration, dependency or API.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-catalog-compat`: ADDED requirement "Plans missing from the registry are published during the refresh cycle".

## Impact

- Code: `app/core/openai/model_refresh_scheduler.py`, `app/core/openai/model_registry.py` (`add_account_catalogs`), `app/modules/accounts/repository.py` (an ID and plan query).
- Load: one two-column query per minute during a cycle; at most three extra accounts per affected plan per look; at most one extra snapshot write per look, only when something was added.
- Worst case: an account added while the scheduler waits between cycles is picked up when the next cycle starts, at most 300 seconds later.
