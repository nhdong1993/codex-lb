# Show the calling app in request logs

## Why
Operators and API-key owners cannot tell which application made a request without opening its details, and key owners cannot see it at all. The effort is buried in the model label.

## What Changes
- Request logs return `clientApp`, a closed code derived from the stored user agent when the row is read. Existing rows get it without a migration.
- The request-log table gains App and Effort columns with one color per app and per effort level, on the dashboard and on `/key-dashboard`. The Model column no longer repeats the effort; request details still do.
- Saved column layouts are upgraded to show both columns and are stored under a new key, so an earlier dashboard version still finds its own entry.

## Impact
Request-log responses gain one nullable field. A `/key-dashboard` tab opened before the update rejects the new field and must be reloaded once. No migration, setting, routing, or accounting change.
