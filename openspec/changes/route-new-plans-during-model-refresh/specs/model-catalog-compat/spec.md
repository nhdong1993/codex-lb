## ADDED Requirements

### Requirement: Plans missing from the registry are published during the refresh cycle

While a leader model-registry refresh cycle runs and a registry snapshot exists, the leader MUST look for active accounts that the snapshot does not hold under their current plan and whose plan has no models in the snapshot. It MUST look before the first account fetch of the cycle, between account fetches whenever at least 60 seconds have passed since the previous look ended, and once before the final publish. Each look MUST try at most three such accounts per plan, sequentially, preferring the accounts tried least often in the cycle, and MUST publish the successful catalogs through the persisted snapshot and the `model_registry` bump without waiting for the remaining accounts of the cycle. An account whose fetch failed MUST remain eligible for later looks of the same cycle, also after another account of its plan was published.

An early publish MUST be additive: it MUST NOT remove or narrow the routing of any other account, plan, model, or service tier, including plans that a model has only through the bootstrap floor, and it MUST NOT change whether account catalogs are authoritative. It MUST treat an account that the snapshot holds under a previous plan as an account with an unknown catalog. The final publish of the cycle MUST retain the accounts published early in that cycle and their catalogs, except where the cycle later fetched a newer catalog for the same account and plan, or where the account was deleted, paused, deactivated, or moved to another plan since. The final publish MUST install the reconciled result as one snapshot. A failed look or fetch MUST NOT stop the refresh cycle, and a failed snapshot write of an early publish MUST be retried on a later look without fetching the catalogs again. Without a registry snapshot the bootstrap catalog remains the gating floor and no early publish takes place.

#### Scenario: First account of a new plan is added while a cycle is running

- **GIVEN** the snapshot covers only `free` accounts and a refresh cycle is fetching them
- **WHEN** an active `plus` account is added and the next look runs
- **THEN** account selection can choose that account for the models it advertises before the cycle's remaining accounts are fetched
- **AND** the `free` accounts stay routable for the models they advertised

#### Scenario: New plan survives the end of the cycle that discovered it

- **GIVEN** a `plus` account was published early in a cycle whose account list was read before that account existed
- **WHEN** the cycle publishes its full result
- **THEN** the `plus` plan and the account's catalog remain in the snapshot

#### Scenario: Early publish keeps accounts that are temporarily unavailable

- **GIVEN** the snapshot holds an account that is rate limited at the moment of an early publish
- **WHEN** another plan is published early
- **THEN** the rate-limited account, its plan and its models remain in the snapshot

#### Scenario: Accounts of a missing plan keep failing

- **GIVEN** every account of a missing plan fails its catalog fetch
- **WHEN** the cycle keeps looking
- **THEN** each look tries at most three of them, and an account that recovers is published on a later look of the same cycle
- **AND** the cycle still refreshes and publishes the other accounts

#### Scenario: Shared model keeps its existing plans on a partial snapshot

- **GIVEN** a non-authoritative snapshot that serves a bootstrap model to `free` accounts through the bootstrap floor
- **WHEN** a `plus` account that advertises the same model is published early
- **THEN** the model is allowed for `plus` and still allowed for `free`

#### Scenario: Snapshot write of an early publish fails once

- **GIVEN** an early publish whose snapshot write fails
- **WHEN** the next look of the cycle runs and the store accepts writes
- **THEN** the snapshot is persisted and the `model_registry` namespace is bumped without another catalog fetch
