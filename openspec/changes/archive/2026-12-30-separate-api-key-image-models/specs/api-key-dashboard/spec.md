## ADDED Requirements

### Requirement: Assigned models are shown as regular and image panels

Overview, on `/key-dashboard` and in the administrator view of a key, MUST show the assigned models across the full width of the profile card in two panels, regular models and image models. They MUST sit side by side on viewports of at least 1024 pixels and stack on narrower ones, without horizontal page overflow.

Each assigned model MUST be shown as its own item with its exact full name, as clients must send it. Names MUST be ordered alphabetically and grouped by the part before the first `/`, with names without a prefix first. A panel with an explicit list MUST show how many models it has.

A panel MUST say so instead of listing names when every model is allowed, when the Images API is off for the key, and when the key allows no regular model because its list has image names only. An enforced model MUST be shown as enforced in the panel of its own kind. When the enforced model is an image model, the regular panel MUST say that the key has no regular model, because the enforced name also replaces the model of regular requests. When the profile has no `allowedImageModels` field, the page MUST derive both panels from the model list alone.

#### Scenario: Mixed regular and image models

- **GIVEN** a key that allows `vip2/gpt-6.2-sol`, `gpt-6-luna` and the image model `gpt-image-2`
- **WHEN** Overview renders
- **THEN** the regular panel counts 2 models and lists `gpt-6-luna` before `vip2/gpt-6.2-sol`
- **AND** the image panel lists only `gpt-image-2`

#### Scenario: Default image access

- **GIVEN** a key without an image policy and without image names in its model list
- **WHEN** Overview renders
- **THEN** the image panel says that all image models are allowed

#### Scenario: Images API is off

- **GIVEN** a key that allows no image model
- **WHEN** Overview renders
- **THEN** the image panel says that the Images API is off for this key

## MODIFIED Requirements

### Requirement: Privacy-safe API key profile

The system SHALL expose `GET /api/key-dashboard/profile` using the same mandatory Bearer API key validation as the other self-service endpoints. The response MUST use a dedicated allowlist schema and MAY contain the key name, masked stored prefix, active state, creation/expiration/last-use timestamps, allowed and enforced model settings, the allowed image models, allowed and enforced reasoning settings, enforced service tier, traffic class, and transport policy override.

The response MUST NOT contain the raw key, key hash, key database identifier, account or source assignments, pooled account usage, usage-section configuration, or internal routing identifiers.

#### Scenario: Return details for the authenticated key

- **WHEN** an active, unexpired API key requests its profile
- **THEN** the endpoint returns only metadata and policy belonging to that validated key
- **AND** no input parameter can select another key

#### Scenario: Exclude secrets and assignments

- **WHEN** a key profile is returned
- **THEN** the response contains neither the raw key nor its hash or database identifier
- **AND** the response contains no account assignment, source assignment, pooled usage, or internal routing data

#### Scenario: Reject an invalid profile credential

- **WHEN** a missing, unknown, inactive, or expired API key requests the profile
- **THEN** the endpoint returns 401 using the key-dashboard error format

### Requirement: API key self-service usage dashboard

After successful key authentication, the SPA SHALL display the authenticated key's privacy-safe profile, configured limits, lifetime requests, total tokens, cached input tokens, and total cost in the default Overview tab. It SHALL obtain lifetime totals and limit consumption from the existing self-service `/v1/usage` contract and SHALL display recent request logs using the established dashboard grid visual language with only Time, Model, Transport, Status, TTFT, TPS, Tokens, Cost, and Details columns.

The profile presentation MUST distinguish lifecycle metadata from models, MUST display only model values in the policy section, as specified in "Assigned models are shown as regular and image panels", and MUST format non-null lifecycle timestamps in browser-local time as `HH:mm:ss  dd/MM/yyyy`, independent of administrator date preferences. The usage summary cards MUST use distinct semantic accent colors, and the recent-request column widths MUST be balanced for the privacy-safe column set at desktop widths while preserving horizontal overflow on narrow viewports.

Overview SHALL place the key's usage trend panel in the usage limits section: beside the limits, which stack in one column, on viewports of at least 1024 pixels, and below them on narrower ones. The panel SHALL be shown whether or not the key has limits.

The page SHALL provide accessible Overview and Install tabs, refresh, pagination, and disconnect actions. Disconnecting MUST clear the in-memory credential, any remembered credential, and cached key-dashboard data and return to the API key entry screen.

#### Scenario: Render lifetime statistics and recent logs

- **WHEN** a valid API key has profile, usage, configured limits, and request-log history
- **THEN** Overview is selected and renders its name, masked prefix, active state, lifecycle timestamps, and assigned regular and image models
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
