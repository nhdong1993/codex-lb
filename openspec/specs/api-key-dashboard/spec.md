# API Key Dashboard Specification

## Purpose

Provide API key holders with a privacy-safe self-service dashboard for their own lifetime usage and recent requests, plus administrator-authorized group usage, without granting access to the password-protected operator dashboard.

## Requirements

### Requirement: Standalone API key dashboard authentication

The SPA SHALL expose `/key-dashboard` outside the dashboard password/session authentication gate. The route MUST present a masked API key input before loading data and MUST authenticate its data requests with the entered API key using the Bearer scheme.

The client MUST NOT place the raw API key in a URL, query-cache key, or log message. The client MAY store the raw key in browser-local storage only after the user explicitly enables “remember on this browser”; the option MUST be disabled by default, successful authentication MUST precede persistence, and invalid authentication or Disconnect MUST remove the stored value. Key-dashboard data requests MUST omit dashboard session cookies and MUST NOT invoke the dashboard-session unauthorized handler when API key authentication fails.

#### Scenario: Open without a dashboard session

- **GIVEN** dashboard password authentication is required
- **WHEN** a user opens `/key-dashboard`
- **THEN** the API key entry screen renders without requesting a dashboard auth session
- **AND** no administrator dashboard data API is requested

#### Scenario: Submit a valid API key

- **WHEN** a user submits an active, unexpired API key
- **THEN** key-dashboard requests send that value in the `Authorization: Bearer <key>` header
- **AND** the self-service dashboard renders
- **AND** the raw key is no longer present in the input

#### Scenario: Remember a valid API key

- **WHEN** the user explicitly enables “remember on this browser” and submits a valid API key
- **THEN** the raw key is persisted only after authentication succeeds
- **AND** reopening the route restores the key and loads the self-service dashboard without password authentication

#### Scenario: Reject or forget a stored API key

- **WHEN** a remembered key becomes invalid or the user activates Disconnect
- **THEN** the stored credential and all cached self-service data are removed
- **AND** the API key entry screen is shown

#### Scenario: Reject an invalid API key independently

- **WHEN** a user submits a missing, unknown, inactive, or expired API key
- **THEN** the key-dashboard API returns 401
- **AND** the API key entry screen shows an authentication error
- **AND** no dashboard password login flow is triggered

#### Scenario: Global proxy auth is disabled

- **GIVEN** `api_key_auth_enabled` is false
- **WHEN** a user requests key-dashboard data
- **THEN** a valid Bearer API key is still required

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

### Requirement: API key scoped recent request logs

The system SHALL expose `GET /api/key-dashboard/request-logs` with `limit` and `offset` pagination. The endpoint MUST derive the API key identifier exclusively from the validated Bearer credential, MUST return only request logs owned by that key, MUST exclude soft-deleted logs, and MUST order results by request time descending with a deterministic newest-first tie break.

The response MUST be defined by a dedicated allowlist schema and MUST NOT contain account identifiers or email, account plan, API key identifier/name/prefix/hash, client IP or user-agent, conversation/archive identifiers, model-source identifiers, upstream-proxy route/pool/endpoint identifiers, or free-form error/failure details. It MAY contain request time and ID, request kind, model and reasoning effort, service tier, transport, normalized status, error code, token/cost totals and breakdown, and latency metrics.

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

### Requirement: Authenticated Codex client setup

The Install tab SHALL offer macOS and Linux Bash scripts and a Windows PowerShell script to configure the shared Codex home used by Codex App, CLI, and IDE extension. It MUST offer script copying, installer file download, and a direct curl setup command. The UI MUST explain that setup configures already-installed clients, uses the current key, backs up and replaces existing configuration, authentication, and model catalog, and requires restarting clients. It MUST state that macOS/Linux setup requires Python 3. It MUST explain that WSL or remote extensions require setup in their own environment.

The system SHALL expose `GET /api/key-dashboard/install-script?platform=macos|linux|windows`, require an active unexpired Bearer API key regardless of global proxy authentication settings, and return only that caller's personalized text installer with no-store caching headers. The installer MUST use the dashboard origin's `/backend-api/codex` endpoint. It MUST export ordered model preferences: the enforced model when one is set, otherwise every allowed model in configured order, otherwise none. On each run it MUST skip preferences absent from the retained catalog and configure the first remaining preference; when no preference remains, including for unrestricted keys, it MUST configure the first retained catalog model. When preferences are skipped, setup MUST report the skipped names and the configured model on standard error without printing the credential. Unsupported platforms MUST be rejected. The script MUST NOT disclose account identities or other keys.

Generated scripts MUST configure `config.toml` and file-backed `auth.json` in `CODEX_HOME` when set, otherwise the user's `.codex` directory, and MUST back up existing files before replacing them. They MUST safely encode credential, endpoint, and model values as data rather than executable input, MUST NOT print the credential, and MUST restrict credential-file access to the current user. Failure to back up existing files MUST stop setup before replacement.

#### Scenario: Configure the current key on each supported platform

- **WHEN** an authenticated user selects macOS, Linux, or Windows in Install
- **THEN** copy and download actions export the platform-appropriate installer with the current key and endpoint
- **AND** the direct command fetches the same installer with Bearer authorization, without putting the key in the URL or executing a failed download
- **AND** visible previews mask the key and the UI warns that copied commands and files contain credentials

#### Scenario: Preserve recoverable existing configuration

- **GIVEN** existing Codex configuration and authentication files
- **WHEN** the user runs an installer successfully
- **THEN** the old files remain recoverable in a unique private backup directory
- **AND** the new files select codex-lb and authenticate with the exported key

#### Scenario: Skip preferred models missing from the catalog

- **GIVEN** a key allows `codex-auto-review`, `gpt-5.4-mini` and `gpt-5.6-luna` in that order
- **AND** its retained catalog lists `gpt-5.6-luna` but not the hidden or retired first two models
- **WHEN** an exported installer runs
- **THEN** setup succeeds and configures `gpt-5.6-luna`
- **AND** standard error names the skipped models and the configured model

#### Scenario: Fall back when no preferred model is cataloged

- **GIVEN** none of an exported installer's preferred models is in the retained catalog and the catalog is nonempty
- **WHEN** the installer runs
- **THEN** setup configures the first retained catalog model

#### Scenario: Reject invalid installer credentials

- **WHEN** a missing, invalid, inactive, or expired credential requests an installer
- **THEN** the endpoint returns 401 with no script
- **AND** a 401 in the Install tab clears the key-dashboard session without invoking administrator authentication

#### Scenario: Discard stale installer responses

- **WHEN** the platform changes, the user disconnects, or the Install tab unmounts during an installer fetch
- **THEN** a late response MUST NOT restore obsolete script or credential state

### Requirement: Clear and responsive installer presentation

The Install tab SHALL visually distinguish platform selection, the direct terminal command, and file export actions. It SHALL display the selected shell and installer filename and group prerequisite, replacement, remote-environment, and credential-export guidance separately from executable previews. Existing Overview content and installer authentication and export behavior MUST remain unchanged.

The Install tab SHALL show the prerequisite notice before platform selection and SHALL present platform selection, setup options, copying the direct terminal command, running it in a terminal, and restarting Codex as consecutive numbered steps in one primary section, with the direct copy action as its primary action. The terminal step MUST explain how to open a terminal and paste on the selected platform, and the restart step MUST name the message that setup prints on success. Script export and restoring the previous setup SHALL be grouped after that section as secondary alternatives in separate collapsed disclosures, with the installer filename visible while collapsed. Terminal and restart steps and restoring the previous setup MUST remain available when the installer cannot be loaded. Supported Codex clients SHALL be named as plain text, not as control-like elements.

On a 1440 by 900 desktop viewport the direct copy action MUST be visible without scrolling. Below 1024 pixels all steps MUST stack in order.

The presentation MUST support keyboard-operable platform selection with an accessible group name, visible focus, and a selected-state indicator that does not rely only on color. Commands and controls MUST remain readable and operable in light and dark themes at desktop, tablet, and mobile widths without page-level horizontal overflow.

#### Scenario: Choose a platform and export

- **WHEN** a user chooses macOS, Linux, or Windows in Install
- **THEN** the selected platform, shell, command, terminal instructions, filename, and exported content match that choice
- **AND** the direct copy action is distinguishable from script copying and downloading
- **AND** previews remain masked while exports contain the current key

#### Scenario: Use keyboard navigation

- **WHEN** a user navigates to the platform group by keyboard and changes its selection
- **THEN** the selected radio exposes its checked state and visible focus
- **AND** the associated command and export controls update

#### Scenario: Read setup on a narrow screen

- **WHEN** the Install tab is viewed at a 390-pixel viewport in either theme
- **THEN** its cards stack, all setup actions remain usable, and long commands or expanded previews do not cause page-level horizontal overflow
- **AND** prerequisite and security guidance remains visible without expanding the preview

#### Scenario: Follow the primary setup path

- **WHEN** a user opens Install
- **THEN** the prerequisite notice precedes the platform step
- **AND** the platform, options, copy, terminal, and restart steps appear in that order in one section before the collapsed script and restore alternatives
- **AND** the supported clients are listed as text without buttons

#### Scenario: Installer cannot be loaded

- **WHEN** the installer request fails with a server error
- **THEN** a retry action is shown, and the terminal and restart steps and the uninstall command remain available
- **AND** a successful retry restores the copy and download actions

### Requirement: Route recovery preserves standalone key authentication

Administrator route loading, error recovery, and unknown-route handling SHALL coexist with the standalone `/key-dashboard` route. Opening or recovering the key dashboard MUST NOT require an administrator session or load administrator-only data. Unknown administrator routes SHALL render the administrator not-found experience within the existing administrator authentication boundary.

#### Scenario: Key route remains accessible with administrator authentication required

- **GIVEN** the administrator dashboard requires a password and no administrator session exists
- **WHEN** the user opens `/key-dashboard`
- **THEN** the key entry screen renders without an administrator session request
- **AND** valid key authentication loads only that key's self-service data

#### Scenario: Unknown administrator route recovers without taking over the key route

- **GIVEN** the user is admitted to the administrator dashboard
- **WHEN** the user opens an unknown administrator path
- **THEN** a not-found view offers a path back to the dashboard
- **AND** subsequently opening `/key-dashboard` renders the standalone key route

### Requirement: Administrator-managed key usage groups

Administrator API-key creation and editing SHALL accept an optional `usageGroup` name of at most 128 characters after trimming surrounding whitespace. Names SHALL be case-sensitive; blank or null SHALL mean ungrouped. Keys with the same non-empty name SHALL belong to one usage-sharing group. Omitting the property during update MUST preserve membership. Existing keys MUST remain ungrouped after migration. Only callers with dashboard write access SHALL assign or remove membership.

#### Scenario: Assign and remove a member

- **WHEN** an administrator assigns the same group name to two keys in the API-key forms
- **THEN** both keys can see the group's aggregate statistics
- **AND** clearing one key's group removes its access and its entry on subsequent group reads

#### Scenario: Preserve existing installations and updates

- **WHEN** an existing database is upgraded or a key is edited without `usageGroup`
- **THEN** upgrade leaves historical keys ungrouped and unrelated edits preserve existing membership
- **AND** regenerating a key preserves membership

### Requirement: Privacy-safe thirty-day group usage

`GET /api/key-dashboard/group` SHALL require an active, unexpired Bearer key regardless of the global proxy authentication setting. The server MUST derive current membership from persisted data using that credential and MUST NOT accept a caller-selected group or key. Ungrouped keys SHALL receive a null group and an empty member list. Grouped keys SHALL receive current members, including the caller and inactive or expired members, with zero totals for unused keys, sorted by display name with a deterministic tie-break. Deleted or reassigned keys MUST NOT appear.

The response SHALL contain the group name, UTC `from` and `until` timestamps, and per-member display name, masked prefix, caller indicator, request count, total tokens, cached input tokens, and USD cost for `[until - 30 days, until)`. It MUST NOT expose raw keys, hashes, database IDs, peer request logs, limits, account/source/routing assignments, or client identity. Statistics SHALL exclude warmup and limit-warmup requests and include preserved historical usage after account deletion. Retained hourly aggregates SHALL contribute without double counting raw history; unavailable partial-hour edges after raw-log retention SHALL follow the existing usage-rollup boundary semantics.

#### Scenario: Isolate group statistics and the time window

- **GIVEN** keys in two groups have recent and older usage
- **WHEN** a member requests group statistics
- **THEN** only its current group's members and usage within the preceding 30 days are returned
- **AND** caller-supplied selectors cannot expand that scope

#### Scenario: Membership removal takes effect on the next read

- **GIVEN** a member's authentication metadata has been cached
- **WHEN** an administrator removes or changes its group
- **THEN** the next group read uses current persisted membership

#### Scenario: Reject invalid credentials

- **WHEN** a missing, unknown, inactive, or expired key requests the group endpoint
- **THEN** it receives the independent key-dashboard 401 response

#### Scenario: Preserve aggregated history

- **GIVEN** hourly aggregates cover older requests and newer requests remain in raw logs
- **WHEN** a group member loads statistics
- **THEN** folded requests count once and newer requests also contribute

### Requirement: Group keys dashboard tab

The authenticated key dashboard SHALL provide an accessible Group keys tab alongside Overview and Install. It SHALL load group data only when opened, display the 30-day period, group totals and each member's request/token/cache/cost totals, identify the caller, and show a clear ungrouped state directing the holder to an administrator. Group loading errors SHALL offer retry. Refresh SHALL reload the active group's data. Disconnect or any group 401 MUST clear the credential and group data; unmounting or replacing a request MUST discard late responses. The member table MUST remain usable on narrow screens without page-level horizontal overflow.

#### Scenario: Inspect and refresh group usage

- **WHEN** a grouped key opens Group keys and activates Refresh
- **THEN** it sees the group totals and each member's statistics over the fixed 30-day period from a refreshed response

#### Scenario: Ungrouped key and failed requests

- **WHEN** an ungrouped key opens Group keys
- **THEN** it sees a no-group message
- **AND** a failed group request displays an error and retry action

#### Scenario: Leave the group tab or disconnect during loading

- **WHEN** a pending group request completes after the tab unmounts or the user disconnects
- **THEN** its response does not restore old group data or credentials

### Requirement: Daily group usage series

The group response SHALL include, for every member, a `dailyUsage` array containing one entry per UTC calendar date intersecting `[from, until)`. Each entry SHALL contain the date, total tokens, and USD cost for that member. The service MUST include zero-valued entries for dates without usage, preserve the rolling window's partial boundary semantics, and calculate member summary token and cost totals from the same daily values. Retained hourly rollups and raw request windows MUST produce equivalent daily values without double counting.

#### Scenario: Render a dense rolling series

- **WHEN** a grouped key requests usage across a rolling thirty-day window
- **THEN** every member receives the same ordered UTC date sequence
- **AND** unused dates contain zero tokens and zero cost
- **AND** the first or last date may contain only the portion inside the rolling window

#### Scenario: Preserve daily values across aggregation boundaries

- **GIVEN** requests span UTC midnight and some older requests have been folded into hourly rollups
- **WHEN** the group usage endpoint reads the window before and after folding
- **THEN** each request contributes to the UTC date of its request timestamp exactly once
- **AND** the member summary totals equal the sums of its daily series

### Requirement: Interactive daily group chart

The Group keys tab SHALL render a responsive, accessible daily chart after group totals. It MUST provide Tokens and Cost (USD) metric controls, one distinguishable line per member, per-member visibility controls, exact-value tooltips, and an accessible tabular view of the currently selected metric. Toggling metrics or members MUST use the loaded response without another network request. The chart and table MUST remain usable at a 390-pixel viewport without page-level horizontal overflow, and unmounting, disconnecting, refreshing, or receiving a group 401 MUST clear the chart with the rest of group state.

#### Scenario: Compare metrics and members

- **WHEN** a user switches from Tokens to Cost or hides a member
- **THEN** axes, tooltip values, table values, and visible lines update to that selection
- **AND** the other members' values remain available without refetching

#### Scenario: Use the accessible daily table

- **WHEN** a user expands the daily data disclosure
- **THEN** a labeled table lists each UTC date and the selected metric for every visible member
- **AND** the table remains keyboard operable and scrollable within the chart card on narrow screens

### Requirement: Automatic refresh of the active key dashboard tab

While connected, the key dashboard SHALL refresh the data of the active Overview or Group keys tab every 30 seconds while the browser document is visible, and SHALL refresh it once when the document becomes visible again. It MUST NOT refresh while the document is hidden and MUST NOT refresh the Install tab automatically.

Automatic refreshes MUST NOT show a loading indicator or clear displayed data. A non-401 failure MUST keep the displayed data and show an error alert that is removed after the next successful refresh; a 401 MUST disconnect as defined for other key-dashboard requests. An automatic refresh MUST NOT start while a request of the same tab is pending and MUST NOT abort a pending request. A manual Refresh, request-log page change, or connect MUST still run, and the response of a superseded automatic refresh MUST be discarded.

The usage trend panel follows its own schedule. On Overview, every automatic refresh SHALL reload the profile and usage; it SHALL reload request logs only while the first log page is displayed and MUST keep a later page unchanged. On Group keys, automatic refreshes MUST keep the selected chart metric, the open daily table, and each member's visibility, identifying members by name and masked prefix rather than position.

#### Scenario: Refresh the visible Overview

- **WHEN** a connected holder keeps Overview open on the first log page for 30 seconds in a visible browser tab
- **THEN** the profile, usage, and request logs are requested again with the same in-memory key
- **AND** the new values replace the old ones without a loading indicator

#### Scenario: Pause while hidden

- **WHEN** the browser tab is hidden for longer than 30 seconds and then becomes visible
- **THEN** no key-dashboard request is sent while hidden
- **AND** exactly one refresh of the active tab starts when it becomes visible

#### Scenario: Keep a later log page

- **WHEN** the holder views the second request-log page and an automatic refresh runs
- **THEN** usage and profile are refreshed
- **AND** request logs are not requested and the displayed page is unchanged

#### Scenario: Background failure

- **WHEN** an automatic refresh fails with a server error
- **THEN** the previously displayed data remains with an error alert
- **AND** the alert disappears after the next successful refresh
- **AND** a 401 instead returns to the API key entry screen and removes any remembered key

#### Scenario: Refresh group usage without losing chart choices

- **WHEN** a holder hides a member in the daily chart and an automatic refresh returns the members in a different order
- **THEN** the refreshed totals are displayed and the same member stays hidden

#### Scenario: No overlap and no Install refresh

- **WHEN** a tab's request is still pending at the next 30-second tick
- **THEN** no second automatic request starts and the pending request is not aborted
- **AND** a manual Refresh during a pending automatic Overview refresh shows the manual response
- **AND** while Install is open no profile, usage, log, group, or installer request is sent automatically

### Requirement: Installer refreshes the authorized native model catalog

Every execution of an exported installer MUST fetch `/api/key-dashboard/models` using only the exported codex-lb Bearer key, retain only list-visible API models, preserve their complete native metadata, and write `codex-lb-models.json` in the selected Codex home. The written file is a private install-time snapshot; the installer MUST NOT configure a root `model_catalog_json`. It MUST instead set `model_catalog_url` in `[model_providers.codex-lb]` to the safely encoded provider base URL followed by `/models?tool_mode=direct`, so Codex discovers the proxy catalog at runtime and uses direct tool calls instead of code mode. It MUST NOT expose upstream credentials, source assignments, or server-side alias mappings.

The catalog endpoint MUST require an active unexpired Bearer API key regardless of global proxy authentication settings, reuse native catalog serialization and key/source scoping, and return private no-store responses without consuming inference limits.

For a key assigned model sources and no subscription accounts, the exported provider SHALL enable WebSockets only when its nonempty eligible Responses source set is entirely streaming, whether each source is served natively or through the HTTP/SSE bridge, and runtime/global policy permits source WebSocket. Otherwise that source-only provider MUST use HTTP Responses. Mixed, account-only and unassigned key providers SHALL retain WebSocket support. Export MUST determine this policy from authenticated assignments and capabilities without exposing them. The installer MUST back up and protect the catalog alongside configuration and authentication. Failed downloads, redirects, invalid or empty catalogs, unsafe target paths, and backup failures MUST stop setup before replacement and MUST NOT print the credential or response body.

Eligibility MUST be evaluated before streaming filtering. Eligibility MUST use the effective routed model after key model enforcement, alias resolution and fast-mode prohibition, while preserving exact source alias precedence, model permissions and source assignment scope. The provider WebSocket flag MUST be fixed at export. Re-running an existing export MUST refresh its catalog without changing that embedded flag; a new export MUST evaluate current assignment, capability and global transport policy.

An allowlisted name with no eligible enabled Responses source after effective model routing MUST NOT count as an incapable member of the installer aggregate. Eligible nonstreaming Responses candidates MUST still disable WebSocket preference. If no eligible Responses candidate remains, including when an enforced model has none, a source-only installer MUST disable WebSockets.

#### Scenario: Allowlist includes a model outside Responses eligibility

- **GIVEN** a source-only key permits a nonempty streaming Responses set and also a Chat-only, disabled or unassigned model
- **WHEN** a new installer is exported on any supported platform
- **THEN** names with no eligible Responses candidate MUST NOT disable WebSocket for that eligible set
- **AND** the streaming models retain their catalog WebSocket preference

#### Scenario: Install custom aliases with agent metadata

- **GIVEN** a source-only key can access a streaming Responses source without native WebSocket support and with public alias `cd/gpt-6-astra`
- **WHEN** its installer runs successfully
- **THEN** the local catalog contains the public alias and its native instructions, tool capabilities, and agent metadata
- **AND** inaccessible, disabled, non-streaming, and hidden models are not installed
- **AND** the provider supports WebSocket, its turns are bridged to the source over HTTP, and credentials contain only the codex-lb key

#### Scenario: Install an opted-in source-only key

- **GIVEN** every eligible Responses source/model for a source-only key streams and runtime/global policy permits WebSocket
- **WHEN** a newly exported installer runs successfully
- **THEN** its provider supports WebSocket and its catalog preserves the verified model transport preferences
- **AND** no source identity or upstream secret is exported

#### Scenario: Refresh the catalog on repeat runs

- **GIVEN** an exported script and an existing local catalog
- **WHEN** the operator adds an allowed alias and the user reruns the same script
- **THEN** the newly fetched catalog replaces the previous one and includes the alias
- **AND** the previous catalog remains in the private backup directory

#### Scenario: Runtime picker follows catalog changes without reinstalling

- **GIVEN** proxy API-key authentication is enabled and a client is configured by a newly exported installer
- **WHEN** the operator grants alias B and withdraws alias A after installation, and Codex refreshes its model catalog
- **THEN** Codex requests `<provider base URL>/models?tool_mode=direct` with the installed credential and lists B but not A
- **AND** the installer is not run again and the install-time snapshot is not read

#### Scenario: Disable WebSockets for source-only assignments

- **GIVEN** a key has assigned model sources and no assigned accounts, and its eligible source/model set includes a nonstreaming Responses model or is empty
- **WHEN** its installer is exported and run on any supported platform
- **THEN** the provider disables WebSockets even if the catalog includes native models or a source uses a native model slug

#### Scenario: Preserve WebSockets for mixed assignments

- **GIVEN** a key has both assigned accounts and assigned model sources
- **WHEN** its installer is exported and run
- **THEN** the provider enables WebSockets even if its model allowlist contains only source models preferring HTTP
- **AND** installed per-model transport preferences remain unchanged and HTTP-only streaming source turns are bridged

#### Scenario: Preserve WebSockets for account-only and unassigned keys

- **WHEN** a key with only assigned accounts or no explicit assignments exports and runs its installer
- **THEN** the provider enables WebSockets regardless of catalog preferences

#### Scenario: Refresh catalog without overriding exported assignment policy

- **GIVEN** an installer exported with a provider WebSocket flag
- **WHEN** catalog preferences, source capabilities or global transport policy change and the same script is rerun
- **THEN** the catalog refreshes while the exported provider flag remains unchanged
- **AND** exporting a new script uses current assignments, capabilities and global policy

#### Scenario: Capability changes require a new export

- **GIVEN** a source-only installer was exported with WebSocket disabled and the eligible sources later become entirely streaming
- **WHEN** the old installer is rerun
- **THEN** it refreshes the catalog but keeps its embedded WebSocket flag disabled
- **AND** a newly exported installer evaluates the current capability and can enable WebSocket

#### Scenario: Failed refresh preserves the client setup

- **WHEN** catalog download or validation fails, or a catalog target is a symlink or non-file
- **THEN** existing configuration, authentication and catalog files remain unchanged
- **AND** the script exits with an actionable error without printing credentials

#### Scenario: Optional proxy authentication does not bypass installer scope

- **GIVEN** global proxy authentication is disabled
- **WHEN** an installer downloads its catalog
- **THEN** the endpoint still validates the supplied key and scopes the catalog to its model/source policy
- **AND** missing, invalid, expired or inactive keys are rejected with 401

### Requirement: Client setup redirects the built-in provider

Generated installers MUST write root `openai_base_url` with the same endpoint as the configured `codex-lb` provider. File-backed authentication MUST use the current exported key. Setup MUST preserve session/history files and project configuration, and MUST NOT change machine or user environment variables. The UI MUST explain restarting clients and the remaining scope of explicit profile/CLI overrides.

#### Scenario: Resume a built-in-provider chat after changing endpoint and key

- **GIVEN** a persisted chat created with the built-in OpenAI provider and an old endpoint/key
- **WHEN** the installer configures a new endpoint/key and the user resumes through the built-in provider
- **THEN** requests use the new endpoint and file-backed key
- **AND** inherited `OPENAI_BASE_URL` and `OPENAI_API_KEY` values do not redirect those requests on the supported client
- **AND** the old chat history remains available

#### Scenario: Keep project and environment configuration intact

- **WHEN** setup runs with inherited endpoint variables and a project-local `.codex/config.toml`
- **THEN** it writes the endpoint override to user configuration without modifying project files or persistent environment settings
- **AND** its uninstall restores the previous user config, including the previous endpoint override or its absence

### Requirement: Offline uninstall restores the original client setup

A successful installer MUST create a local credential-free uninstaller for its platform and show its invocation in terminal output and Install guidance. Uninstall MUST operate offline without a valid API key and resolve its Codex home from its own location. Setup MUST record the baseline before the first install managed by this version, retain that baseline across repeat installs, and back up current owned files before uninstall restores or removes them. Files originally absent MUST be absent after uninstall. Chat history and unrelated files MUST remain unchanged.

State and original backups MUST be validated before replacement, including schema version, allowed file names, path confinement, file types, and recorded hashes. Unsafe paths, malformed state, missing/corrupt required backups, or backup failures MUST abort without replacing client files. Missing lifecycle state MUST make uninstall a no-op. Uninstall MUST remove its lifecycle state only after successful restoration and MUST retain recovery backups.

#### Scenario: Reinstall then uninstall offline

- **GIVEN** an original configuration and auth plus an absent catalog
- **WHEN** the user installs, changes endpoint/key by rerunning setup, then runs the local uninstaller without network access
- **THEN** the original configuration and authentication are restored exactly and the catalog is removed
- **AND** the latest installed files remain recoverable in a private uninstall backup

#### Scenario: Preserve a fresh client's sessions

- **GIVEN** no original configuration, auth or catalog
- **WHEN** setup creates them, the user creates chats, and later uninstalls
- **THEN** the generated files and lifecycle state are removed and chat/session files remain

#### Scenario: Refuse damaged or unsafe restore state

- **WHEN** the state points outside the Codex home, a managed target or backup is a symlink/non-file, or an original backup is missing or changed
- **THEN** install and uninstall fail before replacing managed client files

#### Scenario: Repeat uninstall safely

- **WHEN** uninstall runs after its lifecycle state has already been removed
- **THEN** it exits successfully without changing any client files

### Requirement: Preserve HTTPS in installer exports behind a proxy

The authenticated installer endpoint SHALL accept an optional `scheme=https` query parameter that upgrades the exported provider, root OpenAI, and catalog URLs to HTTPS while preserving the request base URL's authority and path. It MUST reject other scheme values and MUST preserve existing request-scheme behavior when omitted. HTTPS dashboard script fetches and copied terminal commands MUST include this hint; HTTP dashboard requests MUST omit it. The hint MUST NOT affect authentication, proxy trust, or credential scope.

#### Scenario: HTTPS dashboard behind an HTTP proxy

- **GIVEN** the public dashboard uses HTTPS but the application sees an HTTP request
- **WHEN** the user exports an installer or copies its terminal command for any supported platform
- **THEN** the export request includes `scheme=https`
- **AND** both client endpoints and the catalog URL use HTTPS at the original request authority

#### Scenario: Local HTTP setup and invalid hints

- **WHEN** an HTTP dashboard exports an installer without the hint
- **THEN** generated URLs preserve the request scheme
- **AND** a request with `scheme=http`, an arbitrary URL, or another unsupported scheme receives 422 without an installer

### Requirement: Identify installer catalog requests to edge filters

Every generated platform installer MUST use the explicit `codex-lb-installer/1.0` user agent when downloading the authorized catalog. A catalog HTTP 403 MUST report that access was forbidden and direct the user to check HTTPS and proxy or firewall rules, without claiming that the key is invalid. Download failures MUST NOT print credentials or response bodies, follow redirects, or replace existing client files.

#### Scenario: Edge rejects the generic runtime signature

- **GIVEN** an edge filter rejects generic Python or PowerShell signatures but accepts the explicit installer user agent
- **WHEN** a valid exported installer fetches the catalog
- **THEN** the request carries Bearer authorization, JSON acceptance, and the installer user agent and setup succeeds

#### Scenario: Access remains forbidden

- **WHEN** catalog download returns HTTP 403 with a response body containing sensitive content
- **THEN** setup stops with HTTPS and proxy or firewall guidance and the existing client files remain unchanged
- **AND** neither the body nor the credential appears in output

### Requirement: Installer can keep the Codex login session

`GET /api/key-dashboard/install-script` SHALL accept `keep_login=true`. Such an installer MUST configure the `codex-lb` provider with `requires_openai_auth = true` and `http_headers` sending the exported key as `x-codex-lb-api-key`, MUST carry over only a top-level `cli_auth_credentials_store` value of `file`, `keyring` or `auto` from the previous configuration and otherwise leave it unset, and MUST neither create nor replace `auth.json`, while still downloading the catalog with the exported key and writing configuration and catalog with existing backup and protection. It MUST state that `auth.json` was not changed without printing the key. A first install recorded by a keep-login installer MUST mark `auth.json` as unmanaged so the offline uninstaller neither restores nor deletes it; a later installer that replaces `auth.json` MUST make that run's pre-replacement copy (or its absence) the restore point. Installers exported without the option MUST keep the API-key `auth.json` behavior.

The Install tab SHALL offer a "keep login session" checkbox checked by default. While checked it MUST show a visually highlighted warning, in the page language, that Codex sends its login access token to the codex-lb server on every request, MUST export installers and commands with `keep_login=true`, and MUST require confirming a warning dialog in the page language before copying the command or script or downloading the script. Unchecking MUST export the API-key installer without the dialog.

#### Scenario: Keep an existing ChatGPT login

- **GIVEN** a Codex home whose `auth.json` holds a ChatGPT login
- **WHEN** a `keep_login` installer runs successfully
- **THEN** `auth.json` is byte-for-byte unchanged
- **AND** the provider sends the API key in `x-codex-lb-api-key`

#### Scenario: No login yet

- **GIVEN** a Codex home without `auth.json`
- **WHEN** a `keep_login` installer runs
- **THEN** no `auth.json` is created and the user is told to sign in to Codex

#### Scenario: Uninstall keeps the client login

- **GIVEN** a keep-login install after which the user signed in or Codex renewed its login
- **WHEN** the offline uninstaller runs
- **THEN** `auth.json` keeps the current login while configuration and catalog are restored

#### Scenario: Confirm before exporting a keep-login installer

- **WHEN** a user copies the command or script, or downloads the script, with the checkbox checked
- **THEN** a warning dialog in the page language appears and the export happens only after confirmation

### Requirement: Install preselects the visitor's operating system

The Install tab SHALL preselect macOS, Linux, or Windows from the operating system reported by the browser, without a network request, permission prompt, or stored preference, and SHALL request the installer only for the selected platform. It MUST name the detected system in text next to the platform choices and tell holders who run Codex elsewhere to choose that system. Phones, tablets, ChromeOS, and unrecognized browsers that can be told apart from a desktop system MUST keep the macOS default and show text asking the holder to choose the system where Codex runs. Detection MUST NOT replace a platform the user selected.

#### Scenario: Recognized desktop system

- **WHEN** a holder opens Install in a desktop browser on Windows
- **THEN** Windows is selected, the first installer request is for Windows, and text states that Windows was detected

#### Scenario: Unrecognized or mobile system

- **WHEN** a holder opens Install on a phone or in a browser whose system is not recognized
- **THEN** macOS stays selected and text asks the holder to choose the system where Codex runs

#### Scenario: Manual choice wins

- **GIVEN** Windows was detected
- **WHEN** the holder selects Linux and then changes a setup option
- **THEN** Linux stays selected

### Requirement: Key dashboard speaks one language at a time

`/key-dashboard` SHALL support Vietnamese and English and SHALL provide a language switch in its header, including before a key is entered. Without a stored choice it MUST use Vietnamese for browsers whose language is Vietnamese and English otherwise. Every user-visible string of the page, including the login-token warning, dialogs, toasts, and error messages, MUST be in the selected language; product names, commands, and values recorded from clients are not translated. The choice MUST persist in this browser separately from the administrator dashboard language, and the document language MUST match it. Switching MUST also update messages already on screen, and MUST NOT send, repeat, or cancel a request, disconnect the key, or change the selected platform. The URL MUST NOT override the stored choice.

#### Scenario: Vietnamese browser

- **WHEN** a holder with a Vietnamese browser and no stored choice opens `/key-dashboard`
- **THEN** the whole page is in Vietnamese and the document language is `vi`

#### Scenario: Switch to English

- **WHEN** the holder selects English
- **THEN** every tab, the login-token warning, its confirmation dialog, and error messages are in English
- **AND** the page is still in English after a reload

#### Scenario: Administrator language is independent

- **WHEN** a holder selects Vietnamese on `/key-dashboard` and later opens the administrator dashboard in the same browser
- **THEN** the administrator dashboard keeps its own language

### Requirement: Key dashboard theme control

`/key-dashboard` SHALL provide a labelled button in its header, including before a key is entered, that switches between light and dark mode immediately and keeps the choice in this browser.

#### Scenario: Switch theme

- **WHEN** a holder activates the button in light mode
- **THEN** the page changes to dark mode and the button offers light mode
- **AND** dark mode is still active after a reload

### Requirement: Administrator view of any key dashboard

The system SHALL expose `GET /api/api-keys/{key_id}/dashboard/overview`, `/request-logs`, `/group`, and `/usage-trend` to dashboard principals with the administrator role only. Authorization MUST be decided before the key is looked up: a guest principal MUST receive 403 `admin_access_required`, and a request without a dashboard principal MUST receive 401, whether or not the key exists and even when it carries a valid API key credential. These endpoints MUST be read-only.

Each endpoint SHALL serve active, disabled, and expired keys, and MUST return 404 when the key does not exist when the request arrives, including a deleted key whose request history is retained. Successful responses MUST be sent with `Cache-Control: private, no-store`.

`overview` SHALL return the same profile as `/api/key-dashboard/profile` and the same usage as `/v1/usage` for that key; `request-logs`, `group`, and `usage-trend` SHALL return the same data as their key-dashboard counterparts. All four MUST use the same allowlist schemas and MUST NOT expose the raw key, its hash, its database identifier, account or model-source identities, client identity, or free-form failure details.

Viewing MUST NOT persist any change to the key, its limits, or its last-used time. A limit whose window has already elapsed SHALL be reported with its reset usage and next reset time without being written.

The `/api/key-dashboard/*` endpoints MUST continue to derive the key only from the Bearer credential and MUST NOT accept a dashboard session or a key selector.

#### Scenario: Administrator reads any key

- **GIVEN** an active, a disabled, and an expired key
- **WHEN** an administrator requests each dashboard endpoint for each key
- **THEN** every response is 200 and contains only that key's allowlisted data
- **AND** the disabled and expired keys are still rejected by the Bearer endpoints

#### Scenario: Other principals are refused

- **WHEN** a guest, an unauthenticated client, or a client holding only a valid API key requests any of the endpoints for an existing or unknown key
- **THEN** the guest receives 403 and the others receive 401 when guest access is off
- **AND** the response does not reveal whether the key exists

#### Scenario: Deleted key with retained history

- **GIVEN** a deleted key whose request logs are retained
- **WHEN** an administrator requests any of the endpoints with its identifier
- **THEN** the response is 404 and contains no log

#### Scenario: Viewing leaves limits alone

- **GIVEN** a key with a daily limit whose reset time has passed
- **WHEN** an administrator reads its overview
- **THEN** the limit is reported with zero usage and its next reset time
- **AND** the stored limit and the key's last-used time are unchanged

### Requirement: Administrator key dashboard page

The APIs page SHALL offer an action in the key details, in both the Detail and List views, that opens `/apis/{key_id}/dashboard`. The page SHALL show the key dashboard's Overview and Group keys tabs using the administrator dashboard's language and navigation, and MUST NOT offer Install or Disconnect. The action and the page content MUST be shown only while the session is initialized, authenticated, and has the administrator role.

When any request of the page answers 401, 403, or 404, the page MUST remove the displayed key data and MUST NOT show it again because of a retry, a late response, or a later error. It MAY load the key afresh once the server has confirmed the administrator session again and answers the new requests; data received before the denial MUST NOT reappear. Other failures SHALL keep the displayed data and show an error. The page MUST NOT read, change, or clear the credential remembered by `/key-dashboard`.

The page SHALL follow the key dashboard's automatic refresh rules for the active tab.

#### Scenario: Open a key from the APIs page

- **WHEN** an administrator selects a key and activates "Open key dashboard"
- **THEN** that key's Overview is shown without entering a credential
- **AND** Group keys is available and Install is not

#### Scenario: Guest opens the address directly

- **WHEN** a guest opens `/apis/{key_id}/dashboard`
- **THEN** the page explains that administrator access is required and requests no key data
- **AND** the APIs page does not offer the action

#### Scenario: Access is lost while viewing

- **GIVEN** an administrator is viewing a key
- **WHEN** a refresh answers 403 or 404 and later requests fail with 500
- **THEN** the key data is removed and does not return
- **AND** a key remembered by `/key-dashboard` is still remembered

### Requirement: Hourly usage trend of a key

`GET /api/key-dashboard/usage-trend` SHALL require an active, unexpired Bearer key regardless of the global proxy authentication setting, MUST derive the key only from that credential, and MUST be sent with `Cache-Control: private, no-store` and `Vary: Authorization`. The response SHALL contain only `hours`: exactly 168 consecutive UTC hours in ascending order, ending with the hour that contains the request time. Each entry SHALL contain the hour's start, request count, total tokens, and USD cost of that key, with zeros for unused hours.

Statistics SHALL exclude warmup and limit-warmup requests. Retained hourly aggregates and raw logs MUST produce the same request and token counts without double counting, including after raw logs have been pruned; an hour's cost MAY differ by one millionth of a dollar from rounding. Beyond what authenticating a key already does, the endpoint MUST NOT write.

#### Scenario: Dense week

- **WHEN** a key with sparse usage requests its trend, in the middle of an hour or exactly on the hour
- **THEN** it receives 168 consecutive hours ending with the current one
- **AND** usage before the first hour is not included

#### Scenario: Aggregated history

- **GIVEN** older requests have been folded into hourly aggregates and their raw logs deleted
- **WHEN** the key requests its trend
- **THEN** every request still counts exactly once in the hour it was made

#### Scenario: Selector cannot widen the scope

- **WHEN** a key holder adds another key's identifier to the request
- **THEN** only the usage of the presented key is returned
- **AND** a missing, unknown, inactive, or expired key receives the independent key-dashboard 401 response

### Requirement: Usage trend panel

Overview SHALL show the presented key's hourly trend as a compact line panel with a metric choice of Requests, Tokens, and Cost and a window choice of 24h (the last 24 hourly entries) and 7D (all entries), starting with Requests and 24h. It SHALL state the total and the hourly peak of the selection, and pointing at the line SHALL state that hour's browser-local time and value. The panel shows consumption and MUST NOT be presented as a historical percentage of a limit.

The panel SHALL load separately from the rest of Overview: a pending or failed trend MUST NOT delay, hide, or mark as failed any other data, and a failure SHALL keep the last loaded trend with a short notice. It SHALL reload on a manual Refresh, every 5 minutes while the document is visible, and when the document becomes visible again, keeping the selected metric and window. Changing the metric or window MUST NOT send a request. Leaving Overview or disconnecting MUST cancel a pending request, a 401 MUST disconnect the holder, and lost administrator access MUST remove the panel with the other key data.

#### Scenario: Compare windows and metrics

- **WHEN** a holder switches from Requests to Tokens and from 24h to 7D
- **THEN** the line, total, and peak change to that selection without another request

#### Scenario: Slow or failed trend

- **WHEN** the trend request is still pending or answers with a server error
- **THEN** the profile, limits, totals, and request logs are displayed as usual

### Requirement: Pinned key dashboard header

The header of `/key-dashboard` SHALL stay at the top of the viewport, above the page content, while the page scrolls, including before a key is entered. An element that receives keyboard focus MUST NOT be scrolled to a position hidden under the header.

#### Scenario: Scroll a long page

- **WHEN** a holder scrolls any tab at a desktop, tablet, or phone width
- **THEN** the header stays in view and its controls remain usable

#### Scenario: Move focus back to scrolled content

- **WHEN** a holder presses Tab from the header while the next control has been scrolled out of view
- **THEN** that control is shown in full below the header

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
