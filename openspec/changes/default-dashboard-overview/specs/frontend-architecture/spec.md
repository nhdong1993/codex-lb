## ADDED Requirements

### Requirement: Dashboard default landing

Ordinary entry points into the dashboard SHALL land on the Overview at `/dashboard/overview`: the site root `/`, an authenticated visit to `/auth/pending`, an authenticated visit to `/login` that is not returning from a same-tab sign-in flow, the header Dashboard navigation item on desktop and mobile, and the redirect after a successful OIDC sign-in. The Dashboard workbench SHALL remain at `/dashboard` and reachable through the Dashboard tab. The Dashboard navigation item SHALL be shown as current (`aria-current="page"`) on `/dashboard` and on `/dashboard/overview`. Route permissions, the route-guard fallback for a page the session cannot use, and route-recovery links SHALL keep using `/dashboard`.

#### Scenario: Site root opens the Overview

- **WHEN** an authenticated session opens `/`
- **THEN** the URL becomes `/dashboard/overview` and the Overview renders
- **AND** activating the Dashboard tab opens the workbench at `/dashboard`

#### Scenario: Signed-in login and pending routes open the Overview

- **WHEN** an authenticated session opens `/auth/pending`, or opens `/login` with no valid same-tab sign-in flow marker
- **THEN** the router redirects to `/dashboard/overview`
- **AND** an authenticated session opening `/login` with a valid same-tab sign-in flow marker still returns to the settings card that started the flow

#### Scenario: Dashboard navigation item

- **WHEN** an operator activates the Dashboard navigation item from another page on desktop or mobile
- **THEN** the SPA navigates to `/dashboard/overview`
- **AND** the item is current on `/dashboard`, `/dashboard/overview`, and `/Dashboard`, and not on `/dashboarding`

#### Scenario: OIDC sign-in success

- **WHEN** the OIDC callback completes a sign-in
- **THEN** the response is a `303` redirect with `Location: /dashboard/overview`

#### Scenario: Guard fallback is unchanged

- **WHEN** a session without `accounts:read` opens `/accounts`
- **THEN** the router redirects to `/dashboard`

### Requirement: Request-log rows match the latest response

The request-log table SHALL render each entry of the current response exactly once and in response order, including entries that share a request id and timestamp. After a refresh or page change, no row from an earlier response that is absent from the current response SHALL remain visible.

#### Scenario: Entries sharing a request id

- **GIVEN** a response with an error entry and a success entry that share a request id and timestamp
- **WHEN** the table renders it
- **THEN** both rows are shown, in response order

#### Scenario: Refresh replaces the rows

- **GIVEN** the table shows an error entry and a success entry that share a request id
- **WHEN** a refresh returns two other entries
- **THEN** the table body shows exactly those two rows, in response order, and the error row is gone

## MODIFIED Requirements

### Requirement: App header brand links to dashboard

The app header brand area SHALL render a `<Link to="/dashboard/overview">` wrapping the
logo and "Codex LB" text so that clicking the brand navigates back to the
dashboard home page, the Overview. The link SHALL preserve the existing visual layout (logo
size, gradient background, text styling) and SHALL include keyboard
focus-visible ring styling matching the project's existing interactive-element
conventions.

#### Scenario: Brand click navigates to dashboard

- **WHEN** an operator clicks the header brand area (logo or "Codex LB" text)
- **THEN** the SPA navigates to `/dashboard/overview`

#### Scenario: Brand link is keyboard-accessible

- **WHEN** an operator tabs to the header brand
- **THEN** the brand area receives a visible focus ring
- **AND** pressing Enter navigates to `/dashboard/overview`

#### Scenario: Brand link preserves visual appearance

- **WHEN** the header renders
- **THEN** the logo and "Codex LB" text appear visually identical to the prior
  non-interactive `<div>` layout
