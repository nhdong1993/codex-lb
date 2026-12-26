# Configure request-log app tags without a deploy

## Why
The App column recognizes applications from a table in the code, and tag colors live in the frontend code. Naming one new application needs a code change and a rollout of every node.

## What Changes
- Settings › General gains an **App tags** card where an administrator adds, edits, and removes applications: a name to recognize, a label, and a color from a fixed palette.
- A custom tag is applied when logs are read, so it also covers existing rows, on request logs, Overview, and `/key-dashboard`.
- `clientApp` and `clientApps` may carry `custom:<color>:<label>` next to the built-in codes. No response field is added to the log APIs.
- `GET /api/settings` returns `clientAppTags` to administrators and null to guests. `PUT /api/settings` accepts it.

## Impact
One additive column, `dashboard_settings.client_app_tags_json`, default `[]`. With no tags nothing changes. No routing, authentication, or accounting change. An older image refuses the new Alembic revision, so rolling back needs a build that keeps it; removing every tag restores the previous display without a deploy.
