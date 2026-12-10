## ADDED Requirements

### Requirement: Settings section navigation

The Settings page SHALL present a named navigation landmark whose links select one
destination through `/settings?section=<id>`, and SHALL show only the sections of the
current destination. The current link SHALL carry `aria-current="page"`. Destinations
SHALL be grouped as Basics — General (`general`: appearance, import, reset credits,
telemetry), Access (`access`: guest access, password, session, TOTP), API keys
(`api-keys`) — and Advanced — Routing (`routing`), Reliability (`reliability`:
resilience, upstream timeouts), Network (`network`: firewall, upstream proxy), Models
(`models`: model sources), Quota planner (`quota-planner`), Sessions (`sessions`: sticky
sessions), Data (`data`: data retention).

A destination none of whose sections the session may see SHALL NOT be listed. An unknown
or unavailable destination SHALL fall back to General. Every section keeps its own
permission gate after its destination has been visited. A recognized hash SHALL win over
the `section` parameter: `#firewall` opens Network.

A destination SHALL mount on its first visit and SHALL stay mounted while the Settings
page is open, so that switching destinations neither discards an unsaved draft nor
interrupts an operation the user started. Saving one setting SHALL NOT discard an unsaved
draft of an unrelated setting.

The navigation SHALL NOT cause horizontal page overflow at mobile, tablet, or desktop
widths.

#### Scenario: A draft survives a round trip

- **GIVEN** an operator typed an unsaved upstream timeout in Reliability
- **WHEN** they open General, save an unrelated setting, and return to Reliability
- **THEN** the typed timeout is still in its input

#### Scenario: Read-only sessions are not offered Access

- **WHEN** a session without write access opens Settings
- **THEN** the navigation does not list Access
- **AND** opening `/settings?section=access` shows General
- **AND** the API keys and Sessions destinations are listed and their controls are disabled

#### Scenario: Access closes when write access is lost

- **GIVEN** an operator has opened the Access destination
- **WHEN** the session loses write access
- **THEN** the guest access, password, session, and TOTP sections unmount and General is shown

### Requirement: Bounded Settings lists

On the Settings page, the API key, proxy endpoint, proxy pool, firewall IP, model source,
subscription model plan, additional quota policy, and sticky-session lists SHALL render inside a vertically
scrolling frame no taller than the smaller of half the viewport and 28rem. A list rendered
as a table SHALL keep its header visible while its frame scrolls. Lists loaded in full
SHALL paginate beyond 25 rows, and every row SHALL stay reachable when rows are removed or
the page size changes. Editing or removing a subscription model plan SHALL keep the plans
on other pages.

Model sources SHALL render one table row per source, and each row SHALL offer a read-only
details dialog with the full address, every model, and any missing-context-window warning,
available to read-only sessions.

#### Scenario: A long list does not lengthen the page

- **WHEN** a list grows from 60 to 120 rows
- **THEN** the height of its Settings destination does not change

#### Scenario: Removing the last row of the last page

- **GIVEN** a list of 26 rows showing its second page
- **WHEN** the only row on that page is removed
- **THEN** the remaining 25 rows are shown

#### Scenario: A plan on the second page is removed

- **GIVEN** 26 subscription model plans
- **WHEN** an operator removes the one on the second page
- **THEN** the saved policies contain the other 25

## MODIFIED Requirements

### Requirement: Settings page

The Settings page SHALL include sections for: routing settings (sticky threads,
reset priority, prompt-cache affinity TTL, weekly pace controls, limit warm-up
controls, and Fast Mode prohibition), password management
(setup/change/remove), TOTP management (setup/disable), API key auth toggle,
API key management (table, create, edit, delete, regenerate), and
sticky-session administration. API key create/edit controls that expose
reasoning effort choices MUST include upstream-supported extended efforts such
as `max` and `ultra`.

The page SHALL divide these sections among the destinations defined by
"Settings section navigation". The sections that self-fetch on mount — API key
management, model sources, firewall, quota phase planner, and sticky-session
administration — SHALL NOT mount until their destination is first opened. The
upstream-proxy administration, accounts, and model-source list queries remain
page-level requests issued when the Settings page loads; their data feeds the
Routing and Upstream Proxy sections. The guest access and password sections SHALL
mount only with write access; the session section SHALL also require password
management to be enabled, and the TOTP section SHALL require both of those and an
active password session.

#### Scenario: Advanced settings collapsed by default

- **WHEN** a user opens `/settings`
- **THEN** the appearance, import, reset credits, and telemetry sections are visible
- **AND** the routing, upstream proxy, model sources, firewall, quota planner, and sticky-session sections are not mounted
- **AND** the page-level upstream-proxy admin and accounts queries are still issued

#### Scenario: One interaction expands every advanced section

- **WHEN** a user activates a destination in the section navigation
- **THEN** every section of that destination mounts and is fully functional without a further expand interaction

#### Scenario: TOTP needs password management

- **GIVEN** a session with write access and an active password session
- **WHEN** password management is disabled
- **THEN** the Access destination mounts neither the session nor the TOTP section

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
