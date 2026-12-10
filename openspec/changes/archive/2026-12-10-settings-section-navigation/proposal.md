## Why

Settings is one long page, and its lists render every row, so the page grows with the
data (21,260px measured on `main` at 1440x900 with Advanced expanded and realistic lists). Finding one control means scrolling past all the others.

## What Changes

- Split Settings into ten sections chosen from a section navigation
  (`/settings?section=<id>`), in a Basics and an Advanced group. Only the chosen
  section is visible; a section mounts on its first visit and then stays mounted, so
  unsaved drafts and operations in flight survive switching.
- Replace the collapsed Advanced group with those sections. `/firewall` and
  `/settings?advanced=1` keep working. Which session may see or change a card is
  unchanged.
- Bound long Settings lists in a scroll frame with a sticky table header, and paginate
  them past 25 rows.
- Render model sources as one table row each, with a read-only details dialog.
- Split the Routing card into four tabs, and keep the Reset/Save actions of the two
  long draft forms (upstream timeouts, quota planner) visible while they are edited.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `frontend-architecture`: Settings layout, legacy firewall link, route scroll
  behavior, and bounded Settings lists.

## Impact

- Dashboard frontend, its tests, the three locales, and the Settings breadcrumbs in
  `docs/`.
- No API, permission, schema, persistence, dependency or configuration change.
