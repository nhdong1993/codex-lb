## 1. Pattern admission (Phase 1)

- [x] 1.1 Write failing tests for admission (12 real IDs, malformed names, 64/65 characters, trailing newline), profile selection for unknown names, route forwarding for 2.6 and unknown names, emitted metric/log labels, pricing and picker collision.
- [x] 1.2 Implement the pattern predicate, profile branches, bounded labels and pricing entries; convert old rejection assertions that now admit, keeping rejection coverage with malformed names.

## 2. Dashboard-managed default (Phase 2)

- [x] 2.1 Write failing tests for the migration (parent, single head, data kept, round trip), settings service/API provenance and tri-state PUT, audit, and route behaviour after PUT and reset through the real overlay.
- [x] 2.2 Add the column and migration, update pinned-head tests, wire overlay, settings schemas/service/repository/API and `resolve_public_image_model`; update tiers and regenerate the settings reference.

## 3. Dashboard UI and docs (Phase 3)

- [x] 3.1 Write failing component and integration (MSW) tests for show, save, clear, reset, read-only, old-backend GET and PUT, and suggestions.
- [x] 3.2 Implement the Models row, mutation guard and i18n; capture before/after screenshots.
- [x] 3.3 Sync main specs and context, archive the change and validate.
