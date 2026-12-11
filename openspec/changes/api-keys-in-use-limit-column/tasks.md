## 1. Backend

- [x] 1.1 Integration tests: limits per row, expired/equal/future reset handling, read-only, one SQL query for many rows and none for zero rows; permission gate forbids the lookup on denied overview and projections.
- [x] 1.2 `DashboardRepository.api_key_limits_for`, `DashboardApiKeyUsageRow.limits`, service wiring.

## 2. Frontend

- [x] 2.1 Component tests: header columns, limit cell percent/window, detail toggle with model filter and sub-cent cost, `—` without rules.
- [x] 2.2 Schema field (optional), column grid with sticky header, limit cell and detail toggle, i18n (en/ko/zh-CN).

## 3. Verify

- [x] 3.1 Real backend JSON rendered at 320/375/768/1440 light and dark: no overflow, header visible after scroll.
- [x] 3.2 Sync main spec, context and docs; validate change and specs strictly.
