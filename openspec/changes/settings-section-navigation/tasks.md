## 1. Contract

- [x] 1.1 Validate this change strictly and archive it on a temporary copy of the current main spec.

## 2. Lists

- [x] 2.1 Add the shared scroll frame and client pagination, and apply them to the Settings lists.
- [x] 2.2 Render model sources as table rows with a read-only details dialog.

## 3. Layout

- [x] 3.1 Add the section navigation, first-visit mounting, and deep-link resolution.
- [x] 3.2 Split Routing into tabs and keep long-form actions visible.
- [x] 3.3 Translate new copy and update breadcrumbs in docs and specs.

## 4. Verification

- [x] 4.1 Run frontend tests, lint and typecheck.
- [x] 4.2 Measure every section in a browser at 390, 768 and 1440px, light and dark.
- [x] 4.3 Run the dashboard browser-smoke suite.

## Sync note

Open changes that also modify the "Settings page" requirement
(`guest-ui-hides-restricted-surfaces`, `access-settings-card`,
`role-mappings-and-organization-group`) must be synced before this one; their wording
still describes the collapsed Advanced group.

Archive refuses to drop scenario titles of a MODIFIED requirement, so "Advanced settings
collapsed by default", "One interaction expands every advanced section" and "Plain Settings
stays collapsed" keep their names; their steps describe the destinations.
