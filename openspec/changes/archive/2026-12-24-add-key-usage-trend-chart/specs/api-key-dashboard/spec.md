## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: API key self-service usage dashboard

After successful key authentication, the SPA SHALL display the authenticated key's privacy-safe profile, configured limits, lifetime requests, total tokens, cached input tokens, and total cost in the default Overview tab. It SHALL obtain lifetime totals and limit consumption from the existing self-service `/v1/usage` contract and SHALL display recent request logs using the established dashboard grid visual language with only Time, Model, Transport, Status, TTFT, TPS, Tokens, Cost, and Details columns.

The profile presentation MUST distinguish lifecycle metadata from models, MUST display only model values in the policy section, and MUST format non-null lifecycle timestamps in browser-local time as `HH:mm:ss  dd/MM/yyyy`, independent of administrator date preferences. The usage summary cards MUST use distinct semantic accent colors, and the recent-request column widths MUST be balanced for the privacy-safe column set at desktop widths while preserving horizontal overflow on narrow viewports.

Overview SHALL place the key's usage trend panel in the usage limits section: beside the limits, which stack in one column, on viewports of at least 1024 pixels, and below them on narrower ones. The panel SHALL be shown whether or not the key has limits.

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
