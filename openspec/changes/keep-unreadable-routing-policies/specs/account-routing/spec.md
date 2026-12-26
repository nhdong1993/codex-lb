## MODIFIED Requirements

### Requirement: Additional quota routing policy

Each known additional quota MAY have a routing policy of `inherit`, `normal`, `burn_first`, or `preserve`. `inherit` SHALL use the selected account's routing policy. The other values SHALL override account routing policy for requests gated by that additional quota.

A settings update that omits `additionalQuotaRoutingPolicies` or sends null SHALL leave the stored policies unchanged, including entries that cannot be read. The dashboard SHALL send the policies only when the operator edits them.

For additional-quota-gated requests, account selection SHALL use fresh additional-quota usage windows for budget and reset comparison and SHALL NOT reject an account solely because its standard 5h or 7d quota is exhausted.

#### Scenario: additional quota inherits account policy

- **GIVEN** an additional quota has routing policy `inherit`
- **WHEN** the load balancer selects an account for that additional quota
- **THEN** it applies the account's own routing policy

#### Scenario: additional quota override takes precedence

- **GIVEN** an additional quota has routing policy `burn_first`
- **AND** an account with fresh available quota for that additional quota has standard Codex quota exhausted
- **WHEN** the load balancer selects an account for that additional quota
- **THEN** the account remains eligible and is treated as `burn_first` for that selection

#### Scenario: Unrelated save keeps unreadable additional quota policies

- **GIVEN** the stored policies are `{"codex_spark": "preserve", "bad": "nope"}`
- **WHEN** a settings update omits `additionalQuotaRoutingPolicies`
- **THEN** the stored policies text is unchanged

### Requirement: Subscription model Plan settings

Dashboard settings SHALL persist `modelPlanRoutingPolicies` as an exact subscription-model-to-plan-list mapping, defaulting to `{}`. Omission or null in a PUT SHALL leave the stored mapping unchanged, including entries that cannot be read; the dashboard SHALL send the mapping only when the operator edits it; `{}` SHALL clear it. Updates SHALL use existing settings authorization, optimistic versioning, audit, and invalidation contracts.

#### Scenario: Default and partial updates

- **WHEN** an installation upgrades or creates its settings row
- **THEN** its model Plan mapping is empty without seeding model-specific restrictions
- **AND** saving a mapping followed by an unrelated update or a null mapping preserves the saved mapping
- **AND** an explicit empty mapping removes all operator Plan restrictions

#### Scenario: Versioned and authorized updates

- **WHEN** an operator saves a mapping with the current `expectedVersion`
- **THEN** settings return the persisted mapping and an advanced version and audit its changed field
- **AND** a stale version returns 409 without replacing that mapping
- **AND** a guest cannot change the mapping

#### Scenario: Migration round trip

- **GIVEN** an existing settings row at the migration's parent revision
- **WHEN** the schema upgrades to the model Plan revision
- **THEN** the mapping is non-null and empty and unrelated settings are preserved
- **AND** rerunning the upgrade does not overwrite an operator's saved mapping
- **AND** downgrading and re-upgrading removes and recreates only the new field with an empty default

#### Scenario: Invalid stored mapping remains repairable

- **GIVEN** the stored mapping is invalid, for example after a manual edit or after a saved plan stops being recognized
- **WHEN** an operator reads settings
- **THEN** settings return only the stored entries that are still valid instead of failing
- **AND** native routing still fails closed until a settings update that carries the mapping replaces it
- **AND** a PUT with a valid mapping, including `{}`, replaces the invalid stored value

#### Scenario: Unrelated save keeps an invalid stored mapping

- **GIVEN** the stored mapping is `{"gpt-6-luna": ["free"], "bad": ["nope"]}`
- **WHEN** a settings update omits `modelPlanRoutingPolicies` or sends null
- **THEN** the stored mapping text is unchanged and native routing still fails closed
