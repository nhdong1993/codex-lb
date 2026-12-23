## Why

The header of `/key-dashboard` scrolls away with the page, so Refresh, the language and theme controls, and Disconnect are out of reach in a long request log. The administrator dashboard already keeps its header in view.

## What Changes

- Pin the `/key-dashboard` header to the top of the viewport, before and after a key is entered.
- Reserve its height when the browser scrolls a focused element into view, so keyboard focus is never hidden under it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `api-key-dashboard`: pinned header.

## Impact

- Frontend styling only. The tab list is not pinned, and administrator pages do not change.
