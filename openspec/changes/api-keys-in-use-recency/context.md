# Context: API keys in use ranked by latest request

## Purpose

The Overview card answers "which keys are active right now?". Ranking by request count answers "which keys were busiest", which hides a key that just started.

## Decisions

- **Latest qualifying request, not `api_keys.last_used_at`.** `last_used_at` is written by a 30-second write-behind coalescer and is also touched by quota-planner warmups, which the card excludes. A pending touch is `NULL` and could push the newest key out of the top 25. The card therefore uses the latest `request_logs.requested_at` in the window that passes the same filters as the counts.
- **One lookup per key.** The timestamp comes from a correlated `ORDER BY requested_at DESC LIMIT 1` lookup served by `idx_logs_api_key_time`, computed once in a `MATERIALIZED` CTE so the eligibility filter and the ordering reuse it. Hourly folding keeps raw rows (retention ≥ 30 days ≫ the 8 h maximum window), so no rollup column or migration is needed.
- **Eligibility.** During account deletion raw rows can be deleted before rollups are finalized; such a key has a folded count but no qualifying raw row and is dropped from rows and `usedKeyCount`.
- **Freshness.** The Overview polls every 60 s while visible and has a manual refresh; relative ages update on each fetch, not every second.

## Example

Window `1h`, keys: `batch` (900 requests, last at 10:05) and `chat` (3 requests, last at 10:41). Before: `batch`, `chat`. After: `chat` ("4m ago"), `batch` ("40m ago").
