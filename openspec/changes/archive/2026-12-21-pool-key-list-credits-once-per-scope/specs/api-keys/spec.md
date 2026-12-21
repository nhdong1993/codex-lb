## ADDED Requirements

### Requirement: API key list pools credits once per account scope

Within one `GET /api/api-keys/` request, the system MUST compute pooled credit data at most once for each distinct account scope, where a scope is the set of assigned account ids together with the account-assignment scope flag. Keys with the same scope SHALL receive the same pooled credit values. The system MUST NOT reuse pooled credit data across requests.

#### Scenario: Keys without assigned accounts share one computation

- **GIVEN** many API keys without assigned accounts
- **WHEN** a dashboard client calls `GET /api/api-keys/`
- **THEN** pooled credit data is computed once for all of them

#### Scenario: Different scopes keep their own values

- **GIVEN** keys without assigned accounts, keys assigned to different account sets, and a scoped key whose assigned accounts were all deleted
- **WHEN** a dashboard client calls `GET /api/api-keys/`
- **THEN** each key reports the pooled credits of its own scope
- **AND** the scoped key without accounts reports zero capacity and null remaining percentages

#### Scenario: New usage appears on the next request

- **WHEN** an account's usage changes between two `GET /api/api-keys/` calls
- **THEN** the second response reflects the new usage
