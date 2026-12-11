## 1. Backend

- [x] 1.1 Compute `lastRequestAt` once per candidate key (materialized CTE, correlated indexed lookup with the aggregation filters), drop keys without it, then count, order by `lastRequestAt DESC, requestCount DESC, totalTokens DESC, apiKeyId ASC`, and limit 25.
- [x] 1.2 Add `last_request_at` to `ApiKeyUsageAggregateRow`, `DashboardApiKeyUsageRow` and the service mapping.

## 2. Frontend

- [x] 2.1 Accept optional `lastRequestAt` in `DashboardApiKeyUsageRowSchema`.
- [x] 2.2 Render the card as one compact row per key with relative age; keep 12/25 expansion, reset, tooltips and stale states; bounded scroll in both states.
- [x] 2.3 Compact Overview spacing, tiles and chart on phones, including the loading skeleton.

## 3. Tests

- [x] 3.1 Integration: recency ordering across the 25 cutoff, warmup/soft-delete do not promote, ties, UTC JSON, fold parity, deletion-chunk exclusion, single indexed lookup in the SQLite plan.
- [x] 3.2 Frontend: server order and relative age, skew → "just now", legacy row without the field, refresh reorders without duplicates, 12/25 expansion.
- [x] 3.3 Screenshots at 320, 375, 768 and desktop in light and dark, before/after on mobile; PostgreSQL `EXPLAIN` and parity run.
