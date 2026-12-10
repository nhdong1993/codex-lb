## ADDED Requirements

### Requirement: Settings section navigation

The Settings page SHALL present a named navigation landmark whose links select one
destination through `/settings?section=<id>`, and SHALL show only the sections of the
current destination. The current link SHALL carry `aria-current="page"`. Destinations
SHALL be grouped as Basics — General (`general`: appearance, import, reset credits,
telemetry), Access (`access`: the Access card and the Organisation group), API keys
(`api-keys`) — and Advanced — Routing (`routing`), Reliability (`reliability`:
resilience, session bridge, background jobs, upstream timeouts), Network (`network`:
firewall, upstream proxy), Models (`models`: model sources, model catalogue), Quota planner
(`quota-planner`), Sessions (`sessions`: sticky sessions, cache isolation probe), Data
(`data`: data retention, conversation archive).

A destination none of whose sections the session may see SHALL NOT be listed. An unknown
or unavailable destination SHALL fall back to General. Every section keeps its own
permission gate after its destination has been visited. A recognized hash SHALL win over
the `section` parameter: the Access and Organisation deep links, including `?org=1`, open
Access; `#firewall` opens Network; `#model-catalogue` opens Models.

A destination SHALL mount on its first visit and SHALL stay mounted while the Settings
page is open, so that switching destinations neither discards an unsaved draft nor
interrupts an operation the user started. Saving one setting SHALL NOT discard an unsaved
draft of an unrelated setting. The collapsed Organisation group SHALL be the only
collapsed group on the page; it renders in the Access destination below the Access card.

The navigation SHALL NOT cause horizontal page overflow at mobile, tablet, or desktop
widths.

#### Scenario: A draft survives a round trip

- **GIVEN** an operator typed an unsaved upstream timeout in Reliability
- **WHEN** they open General, save an unrelated setting, and return to Reliability
- **THEN** the typed timeout is still in its input

#### Scenario: Read-only guests are not offered write-only destinations

- **WHEN** a guest without the `write` permission opens Settings
- **THEN** the navigation lists neither Access, API keys, nor Sessions
- **AND** opening `/settings?section=api-keys` shows General

#### Scenario: Access deep link opens its destination

- **WHEN** a signed-in person opens `/settings#access` or returns from a company sign-in to `/settings?org=1#oidc`
- **THEN** the Access destination is current and the targeted card is shown

### Requirement: Bounded Settings lists

On the Settings page, the API key, people, sign-in rule, automatic-account token, proxy
endpoint, proxy pool, firewall IP, model source, model context-window override,
additional quota policy, and sticky-session lists SHALL render inside a vertically
scrolling frame no taller than the smaller of half the viewport and 28rem. A list rendered
as a table SHALL keep its header visible while its frame scrolls. Lists loaded in full
SHALL paginate beyond 25 rows, and every row SHALL stay reachable when rows are removed or
the page size changes. Reordering a sign-in rule SHALL act on the complete order, including
across a page boundary.

Model sources SHALL render one table row per source, and each row SHALL offer a read-only
details dialog with the full address and every model, available to read-only sessions.

#### Scenario: A long list does not lengthen the page

- **WHEN** a list grows from 60 to 120 rows
- **THEN** the height of its Settings destination does not change

#### Scenario: Removing the last row of the last page

- **GIVEN** a list of 26 rows showing its second page
- **WHEN** the only row on that page is removed
- **THEN** the remaining 25 rows are shown

#### Scenario: A rule moves across a page boundary

- **GIVEN** 30 sign-in rules
- **WHEN** an admin moves the 25th rule down
- **THEN** the saved order contains all 30 rules with the 25th and 26th exchanged

## MODIFIED Requirements

### Requirement: Settings page

The Settings page SHALL include sections for: routing settings (sticky threads,
reset priority, prompt-cache affinity TTL, weekly pace controls, limit warm-up
controls, and Fast Mode prohibition), password management
(setup/change/remove), TOTP management (setup/disable), API key auth toggle,
API key management (table, create, edit, delete, regenerate), and
sticky-session administration. API key create/edit controls that expose
reasoning effort choices MUST include upstream-supported extended efforts such
as `max` and `ultra`. The guest access and session sections SHALL mount only
for principals holding `security:write`. A signed-in account SHALL reach its own
password and TOTP controls without the `write` permission while password
management is enabled; an anonymous guest SHALL NOT. The API key management
section (including the API key auth toggle), the upstream-proxy administration
query and card, and the sticky-session administration section are write-only
surfaces: they SHALL be mounted, and their data requests issued, only for principals whose session
holds the `write` permission. For read-only principals these surfaces SHALL
NOT mount, SHALL NOT issue their data requests, SHALL NOT render data cached
from an earlier session that held the `write` permission, and SHALL NOT
produce an error banner; the read-only notice remains. When a session loses
the `write` permission, cached responses for these surfaces SHALL be evicted.

The page SHALL divide these sections among the destinations defined by
"Settings section navigation". The sections that self-fetch on mount — model
sources, firewall, quota phase planner, and sticky-session administration —
SHALL NOT mount or issue their data requests until their destination is first
opened. The upstream-proxy administration and accounts queries remain
page-level requests issued when the Settings page loads for principals with the
`write` permission; their data feeds the Routing and Upstream Proxy sections.

#### Scenario: Advanced settings collapsed by default

- **WHEN** a user with the `write` permission opens `/settings`
- **THEN** the appearance, import, reset credits, and telemetry sections are visible
- **AND** the routing, upstream proxy, model sources, firewall, quota planner, and sticky-session sections are not mounted
- **AND** the self-fetching sections have not issued their data requests
- **AND** the page-level upstream-proxy admin and accounts queries are still issued

#### Scenario: One interaction expands every advanced section

- **WHEN** a user with the `write` permission activates a destination in the section navigation
- **THEN** every section of that destination mounts and is fully functional without a further expand interaction, except the Organisation group, which keeps its own collapsed contract

#### Scenario: Read-only session does not mount write-only settings surfaces

- **WHEN** a principal whose session lacks the `write` permission opens every available Settings destination
- **THEN** the read-only notice is shown
- **AND** the API key management section, the Upstream Proxy card, and the sticky-session section are not mounted
- **AND** the app does not request `GET /api/api-keys`, `GET /api/settings/upstream-proxy`, or `GET /api/sticky-sessions`
- **AND** no page-level error banner is rendered for those surfaces
- **AND** upstream-proxy data cached from an earlier `write` session, if any, is not rendered
- **AND** the appearance section renders unchanged (its controls are local preferences)
- **AND** the remaining sections (import, reset credits, telemetry, routing, model sources, firewall, quota planner, data retention) render with their controls disabled

#### Scenario: Signed-in viewer keeps its own sign-in controls

- **GIVEN** a signed-in account without the `write` permission and password management enabled
- **WHEN** it opens the Access destination
- **THEN** its own password and TOTP controls render
- **AND** the guest access and session sections are not mounted

#### Scenario: Anonymous guest has no Access destination

- **WHEN** an anonymous guest opens Settings
- **THEN** the section navigation does not offer Access and no password or TOTP control is mounted

#### Scenario: Organisation group is collapsed and silent by default

- **GIVEN** a signed-in admin holding `security:write` on a reverse-proxy install
- **WHEN** the Access destination opens without an Organisation deep link
- **THEN** the Organisation group renders below the Access card as a single collapsed line
- **AND** neither the reverse-proxy card nor the group-to-role rules card is mounted
- **AND** the app has not requested `GET /api/auth-providers`, `GET /api/role-mappings`, `GET /api/role-mappings/assignable-roles` or `GET /api/audit-logs`
- **AND** one interaction expands the group, after which both cards mount and issue those requests

#### Scenario: API key dialog offers extended reasoning efforts

- **WHEN** an operator opens the API key create or edit dialog
- **THEN** the enforced reasoning control offers `Max` and `Ultra` in addition to existing reasoning efforts

#### Scenario: Save weekly pace gap smoothing window

- **GIVEN** the Routing destination is open
- **WHEN** a user selects a weekly pace gap smoothing window from the routing settings section
- **THEN** the app calls `PUT /api/settings` with `weeklyPaceSmoothingMinutes`
- **AND** the saved settings response reflects the selected value

#### Scenario: Save prompt-cache affinity TTL

- **GIVEN** the Routing destination is open
- **WHEN** a user updates the prompt-cache affinity TTL from the routing settings section
- **THEN** the app calls `PUT /api/settings` with the updated TTL and reflects the saved value

#### Scenario: Save staggered idle warm-up setting

- **GIVEN** the Routing destination is open
- **WHEN** a user toggles staggered idle limit warm-up from the routing settings section
- **THEN** the app calls `PUT /api/settings` with the updated value and reflects the saved value

#### Scenario: Save Fast Mode prohibition

- **GIVEN** the Routing destination is open
- **WHEN** a user enables or disables the Fast Mode prohibition control in the routing settings section
- **THEN** the app calls `PUT /api/settings` with `prohibitFastMode`
- **AND** reflects the saved value

#### Scenario: View sticky-session mappings

- **GIVEN** the Sessions destination is open
- **WHEN** a user opens the sticky-session section on the Settings page
- **THEN** the app fetches sticky-session entries and displays each mapping's kind, account, timestamps, and stale/expiry state

#### Scenario: Purge stale prompt-cache mappings

- **GIVEN** the Sessions destination is open
- **WHEN** a user requests a stale purge from the sticky-session section
- **THEN** the app calls the sticky-session purge API and refreshes the list afterward

### Requirement: Legacy firewall route expands Advanced and targets the firewall section

The `/firewall` route SHALL redirect to `/settings?advanced=1#firewall`.
Opening Settings with hash `#firewall` SHALL open the Network destination on
first render so the firewall section mounts and is in view. Opening Settings
with `advanced=1` and no recognized hash SHALL open the Routing destination.
The firewall section SHALL expose `id="firewall"`. Opening `/settings` without
those markers SHALL open General.

#### Scenario: Legacy /firewall deeplink shows the firewall section

- **WHEN** an operator opens `/firewall`
- **THEN** the SPA navigates to `/settings?advanced=1#firewall`
- **AND** the Network destination is the current one in the section navigation
- **AND** the firewall section heading is in view without a further click

#### Scenario: Plain Settings stays collapsed

- **WHEN** an operator opens `/settings` without `advanced=1` and without `#firewall`
- **THEN** the General destination is open
- **AND** the firewall section is not mounted

### Requirement: Dashboard route transitions preserve intentional scroll behavior

The dashboard SPA MUST reset the window to the top when a client-side `PUSH` or `REPLACE` navigation changes the final destination pathname and the destination has no hash. A compatibility route that immediately replaces itself with a hashed destination MUST be treated as part of that hash-target navigation rather than as an independent destination. The same rule MUST apply to desktop and mobile top-level navigation. The SPA MUST NOT perform that reset for browser-history `POP` navigation, same-path query changes, or destinations with a hash. The one exception is a `PUSH` navigation that changes the Settings destination through the section navigation: after that navigation commits, the Settings page MUST show the new destination from the top, and the scroll position of the history entry being left MUST be preserved.

#### Scenario: Desktop top-level navigation opens the destination at the top

- **GIVEN** a desktop user has scrolled a dashboard page below its heading
- **WHEN** the user activates a top-level link to a different pathname without a hash
- **THEN** the destination opens with `window.scrollY` equal to `0`
- **AND** the destination heading is visible in the viewport

#### Scenario: Mobile top-level navigation opens the destination at the top

- **GIVEN** a mobile user has scrolled a dashboard page below its heading
- **WHEN** the user opens the header menu and activates a top-level link to a different pathname without a hash
- **THEN** the destination opens with `window.scrollY` equal to `0`
- **AND** the destination heading is visible in the viewport

#### Scenario: Browser history keeps its restoration position

- **GIVEN** the browser has a stored scroll position for an earlier pathname
- **WHEN** the user returns through back or forward history navigation
- **THEN** the route shell does not reset the window scroll position

#### Scenario: Query-only navigation keeps the current position

- **GIVEN** the user is viewing a dashboard pathname at a nonzero scroll position
- **WHEN** an in-app filter or view change updates only that pathname's query string
- **THEN** the route shell does not reset the window scroll position

#### Scenario: Settings and Firewall hashes retain target scrolling

- **WHEN** navigation targets `/settings?advanced=1#firewall` directly or through the `/firewall` or `/firewall/` compatibility redirect
- **THEN** the route shell does not reset the window to the top
- **AND** the existing Settings hash behavior brings the Firewall target into view

#### Scenario: Changing the Settings destination starts at the top and Back restores

- **GIVEN** the user has scrolled a Settings destination to a nonzero position
- **WHEN** the user activates another destination in the section navigation
- **THEN** the new destination is shown with `window.scrollY` equal to `0`
- **AND** browser Back returns to the earlier destination at its earlier scroll position
