## Why

Settings is one long page. With realistic data (40 proxy endpoints, 24 pools, 15
model sources, 30 API keys, 40 firewall IPs, 25 context-window overrides and 50
sticky sessions) it measures 3,987px at 1440x900, and 21,260px once Advanced is
expanded. Six lists account for more than 13,000px of that because they render every
row. Finding one control means scrolling past all the others.

## What Changes

- Split Settings into ten sections chosen from a section navigation
  (`/settings?section=<id>`), in a Basics and an Advanced group. Only the chosen
  section is visible; a section mounts on its first visit and then stays mounted, so
  unsaved drafts and operations in flight survive switching.
- Replace the collapsed Advanced group with those sections. The Organisation group
  keeps its collapsed contract and moves into the Access section. Every existing deep
  link keeps its destination.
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
