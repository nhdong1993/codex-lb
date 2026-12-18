## 1. Backend

- [x] 1.1 Unit tests: keyed stream-only snapshot, stale TTL, non-mutation, payload parser bounds, merge states; ring heartbeat/register payload; snapshot failure degrades to NULL.
- [x] 1.2 Migration, model column, snapshot module, load balancer accessor, ring writer, heartbeat loop.
- [x] 1.3 Integration tests: fresh/stale/partial/unavailable aggregation, unlisted keys (0/25/26, rank #26, deleted), batched name lookup, permission gates, exact-shape and rollup parity updates, migration round trip, end-to-end through the real writer.

## 2. Frontend

- [x] 2.1 Component and schema tests: badge, total, partial/unavailable, unlisted list.
- [x] 2.2 Schema fields (optional), badge, header total, unlisted list, i18n (en/ko/zh-CN).

## 3. Verify

- [x] 3.1 Real backend JSON rendered at 320/375/768/1440 light and dark: no overflow.
- [x] 3.2 Sync main spec, context and docs; validate change and specs strictly.
