## 1. Implementation

- [x] 1.1 Key request-log rows by `JSON.stringify([requestId, requestedAt, occurrence])` in `RecentRequestsTable`.
- [x] 1.2 Add `DASHBOARD_HOME` and the Dashboard item's `home` metadata in the header's core nav list; point `/`, the header brand, and the Dashboard pill at it; keep the pill current on both dashboard tabs.

## 2. Tests

- [x] 2.1 Table regression: a page with an error and a success sharing request id and timestamp shows both; after the page is replaced, only the new rows remain, in order.
- [x] 2.2 Landing: `/` lands on the Overview; the Dashboard tab still opens the workbench; header brand and pill point at the Overview and the pill is current on both tabs.
- [x] 2.3 Browser smoke navigation cases follow the new landing.
