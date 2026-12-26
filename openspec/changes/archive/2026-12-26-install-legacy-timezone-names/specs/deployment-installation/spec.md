## ADDED Requirements

### Requirement: Official Linux images resolve legacy timezone names

The official Linux container images MUST include the backward-compatible IANA timezone names (for example `Asia/Saigon`, `Asia/Calcutta` and `Europe/Kiev`) in the timezone database the server uses, because browsers still report them. A malformed or unknown name MUST remain unresolvable.

#### Scenario: Browser reports a legacy timezone name

- **GIVEN** the server runs in an official Linux image and the time is `2026-12-26T00:10:00Z` (07:10 in Vietnam)
- **WHEN** an authorized client requests `GET /api/dashboard/overview?apiKeyWindow=today&timezone=Asia/Saigon`
- **THEN** the window starts at `2026-12-25T17:00:00Z`, the same as for `Asia/Ho_Chi_Minh`

#### Scenario: Malformed timezone name stays unresolvable

- **WHEN** the same request carries `timezone=America.Argentina/Buenos_Aires`
- **THEN** the window starts at UTC midnight
