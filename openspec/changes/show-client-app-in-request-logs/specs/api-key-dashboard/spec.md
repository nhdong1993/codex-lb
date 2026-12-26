## MODIFIED Requirements

### Requirement: API key scoped recent request logs

The system SHALL expose `GET /api/key-dashboard/request-logs` with `limit` and `offset` pagination. The endpoint MUST derive the API key identifier exclusively from the validated Bearer credential, MUST return only request logs owned by that key, MUST exclude soft-deleted logs, and MUST order results by request time descending with a deterministic newest-first tie break.

The response MUST be defined by a dedicated allowlist schema and MUST NOT contain account identifiers or email, account plan, API key identifier/name/prefix/hash, client IP or user-agent, conversation/archive identifiers, model-source identifiers, upstream-proxy route/pool/endpoint identifiers, or free-form error/failure details. It MAY contain request time and ID, request kind, the calling app as a `clientApp` code, built-in or defined by an administrator, that never carries text from the user agent, model and reasoning effort, service tier, transport, normalized status, error code, token/cost totals and breakdown, and latency metrics.

#### Scenario: Return only the authenticated key's logs

- **GIVEN** request logs exist for two different API keys
- **WHEN** one key calls `GET /api/key-dashboard/request-logs`
- **THEN** every returned row belongs to the authenticated key
- **AND** no input parameter can select the other key

#### Scenario: Redact account and API key information

- **WHEN** an authenticated key requests recent logs
- **THEN** no response object contains an account or API key identity field
- **AND** no response object contains client, conversation, source, proxy-route, or free-form failure identity/detail fields

#### Scenario: Paginate newest logs

- **GIVEN** the authenticated key has more logs than the requested limit
- **WHEN** it requests a page with `limit` and `offset`
- **THEN** the response contains the corresponding newest-first slice
- **AND** returns `total` and `hasMore` pagination metadata scoped to that key

### Requirement: API key self-service usage dashboard

After successful key authentication, the SPA SHALL display the authenticated key's privacy-safe profile, configured limits, lifetime requests, total tokens, cached input tokens, and total cost in the default Overview tab. It SHALL obtain lifetime totals and limit consumption from the existing self-service `/v1/usage` contract and SHALL display recent request logs using the established dashboard grid visual language with only Time, App, Model, Effort, Transport, Status, TTFT, TPS, Tokens, Cost, and Details columns.

The profile presentation MUST distinguish lifecycle metadata from models, MUST display only model values in the policy section, and MUST format non-null lifecycle timestamps in browser-local time as `HH:mm:ss  dd/MM/yyyy`, independent of administrator date preferences. The usage summary cards MUST use distinct semantic accent colors, and the recent-request column widths MUST be balanced for the privacy-safe column set at desktop widths while preserving horizontal overflow on narrow viewports.

The page SHALL provide accessible Overview and Install tabs, refresh, pagination, and disconnect actions. Disconnecting MUST clear the in-memory credential, any remembered credential, and cached key-dashboard data and return to the API key entry screen.

#### Scenario: Render lifetime statistics and recent logs

- **WHEN** a valid API key has profile, usage, configured limits, and request-log history
- **THEN** Overview is selected and renders its name, masked prefix, active state, lifecycle timestamps, and enforced model or allowed models (all models when unrestricted)
- **AND** renders limit consumption and reset information
- **AND** renders lifetime request, token, cached-token, and cost totals with distinct accents
- **AND** renders its newest request rows with balanced column widths
- **AND** the profile does not display reasoning, service-tier, traffic-class, or transport policy fields

#### Scenario: Format lifecycle timestamps consistently

- **WHEN** a lifecycle timestamp represents 8:05:09 on 1 August 2026 in the browser timezone
- **THEN** it displays `08:05:09  01/08/2026` regardless of locale or administrator date format
- **AND** missing expiry and last-use dates retain their Never and Not used yet labels

#### Scenario: Hide sensitive grid columns and details

- **WHEN** the self-service Overview renders
- **THEN** raw key, key hash, database ID, account/source assignments, pooled account usage, and internal routing fields are absent
- **AND** Account, Plan, and API Key columns are absent
- **AND** request details do not display administrator-only identity or routing fields

#### Scenario: Refresh and paginate

- **WHEN** the user refreshes or changes the request-log page
- **THEN** the page requests data for the same in-memory API key
- **AND** never exposes the key in the browser URL

#### Scenario: Disconnect from the key dashboard

- **WHEN** the user activates Disconnect
- **THEN** the credential, remembered value, cached self-service data, and installer state are cleared from the browser
- **AND** the API key entry screen is shown again
- **AND** a subsequent successful login starts in Overview
