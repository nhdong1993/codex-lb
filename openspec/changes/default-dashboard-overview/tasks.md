## 1. Implementation

- [x] 1.1 Key request-log rows by `JSON.stringify([requestId, requestedAt, occurrence])` in `RecentRequestsTable`.
- [x] 1.2 Add `DASHBOARD_HOME` and the Dashboard item's `home` metadata in `nav-items.ts`; point `/`, signed-in `/auth/pending`, the signed-in `/login` default, the header brand, and the Dashboard pill at it; keep the pill current on both dashboard tabs.
- [x] 1.3 Set `OIDC_DASHBOARD_PATH` to `/dashboard/overview`.
- [x] 1.4 Align the `Signed in on the pending route` scenarios in the open changes `auth-provider-abstraction`, `local-login-policy-and-break-glass`, and `oidc-connect-wizard`.

## 2. Tests

- [x] 2.1 Table regression: a page with an error and a success sharing request id and timestamp shows both; after the page is replaced, only the new rows remain, in order.
- [x] 2.2 Landing: `/`, signed-in `/auth/pending`, signed-in `/login` land on the Overview; the Dashboard tab still opens the workbench; header brand and pill point at the Overview and the pill is current on both tabs; guard fallback stays `/dashboard`.
- [x] 2.3 OIDC success returns `303` with `Location: /dashboard/overview`.
- [x] 2.4 Browser smoke navigation cases follow the new landing.
