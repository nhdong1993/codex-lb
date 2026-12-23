## ADDED Requirements

### Requirement: Administrator view of any key dashboard

The system SHALL expose `GET /api/api-keys/{key_id}/dashboard/overview`, `/request-logs`, and `/group` to dashboard principals with the administrator role only. Authorization MUST be decided before the key is looked up: a guest principal MUST receive 403 `admin_access_required`, and a request without a dashboard principal MUST receive 401, whether or not the key exists and even when it carries a valid API key credential. These endpoints MUST be read-only.

Each endpoint SHALL serve active, disabled, and expired keys, and MUST return 404 when the key does not exist when the request arrives, including a deleted key whose request history is retained. Successful responses MUST be sent with `Cache-Control: private, no-store`.

`overview` SHALL return the same profile as `/api/key-dashboard/profile` and the same usage as `/v1/usage` for that key; `request-logs` and `group` SHALL return the same data as their key-dashboard counterparts. All three MUST use the same allowlist schemas and MUST NOT expose the raw key, its hash, its database identifier, account or model-source identities, client identity, or free-form failure details.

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
