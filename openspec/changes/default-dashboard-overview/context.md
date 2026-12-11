# Context

## Decisions

- **Keep both URLs.** `/dashboard` stays the workbench and `/dashboard/overview` the Overview. Moving the workbench would break `/dashboard?conversationId=…` links (the Overview itself links there) and bookmarks. Only entry points change.
- **Nav `to` stays `/dashboard`.** `routePermission` matches nav items by prefix of `to`; pointing `to` at `/dashboard/overview` would leave `/dashboard` unguarded. The Dashboard item gets a separate `home` link target; its current state uses react-router `matchPath({ path: "/dashboard", end: false })`, the same rule `NavLink` applies (case-insensitive, `/` boundary). Other items keep `NavLink`.
- **Fallbacks stay `/dashboard`.** The route guard and route-recovery links are recovery paths, not ordinary navigation; the guard renders not-found when `/dashboard` itself is denied, which avoids a redirect loop.
- **OIDC success goes straight to `/dashboard/overview`.** One client navigation fewer than `/`; if the landing ever becomes configurable or per-session, redirect to `/` instead and let the SPA decide.
- **Row key is a tuple, not an API field.** `JSON.stringify([requestId, requestedAt, occurrence])` is unique within a page for any request id (a `#n` suffix could collide with an id like `r#2`) and stays stable across polls for rows with distinct timestamps. Adding the database id to the API would be a contract change for a rendering bug.

## Failure mode (before)

Page 1: `[error r1 10:00:00, ok r1 10:00:00]` (same request id). Auto-refresh returns `[ok r2 10:00:05, ok r3 10:00:06]`. With `key={requestId}` React reconciles one `r1` fiber and never deletes the other, so the grid shows `[error r1, ok r2, ok r3]`: the error row stays pinned at the top.

## Verification note

The duplicate-key cause was reproduced in a component test. Production rows could not be inspected for this change, so whether every reported occurrence came from duplicate ids is unverified; a newly written error can still legitimately lead the feed because the list is ordered by `requested_at DESC, id DESC`.

## Fork port (production branch `feature/multi-file-account-import`)

This branch has no OIDC, `/login`, `/auth/pending`, route guard or `nav-items.ts`, so the port keeps only the root redirect, header brand, Dashboard pill (its `home` lives in the header's own nav list) and the request-log row keys.
