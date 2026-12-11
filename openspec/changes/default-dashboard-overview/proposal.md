## Why

Operators open the dashboard to see whether the pool is healthy and traffic is flowing, which is what the Overview tab answers. Today every ordinary way into the app (the site root, sign-in, the header brand, the Dashboard nav pill) lands on the heavier Dashboard workbench, so they click the Overview tab every time.

Operators also report that error rows in the request-log grid stay pinned at the top after auto-refresh. The grid keys rows by `requestId`, but one request id can carry more than one log row (for example a success row and an error row). Duplicate React keys leave the previous render's row in the DOM, so an old error row survives above the new page.

## What Changes

- Ordinary entry points land on `/dashboard/overview`: `/`, an authenticated visit to `/auth/pending`, an authenticated visit to `/login` without a same-tab sign-in flow, the header brand, the Dashboard nav pill (desktop and mobile), and the redirect after a successful OIDC sign-in.
- The Dashboard nav pill stays current (`aria-current="page"`) on both `/dashboard` and `/dashboard/overview`. Route permissions, the route-guard fallback, and route-recovery links keep using `/dashboard`.
- The request-log grid renders every entry of the latest response once, in response order, including entries that share a request id and timestamp.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `frontend-architecture`: default dashboard landing; header brand destination; request-log row identity.

## Impact

Frontend plus one server redirect constant (`OIDC_DASHBOARD_PATH`). No API, schema, migration, setting, dependency, or navigation item changes. The `/dashboard` workbench URL is unchanged.
