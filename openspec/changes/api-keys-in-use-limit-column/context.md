# Context: API keys in use — columns and limit progress

## Purpose
Let an operator see, on Overview, which recently used keys are close to their limits, and compare keys column by column.

## Decisions
- One bar per key, for the rule with the highest `currentValue / maxValue`; production keys have 0–2 rules (mostly weekly and daily `total_tokens`). All rules are one tap away in an inline detail line, so the row stays one line on desktop.
- Expiry uses the enforcement predicate `resetAt < now` (`ApiKeysRepository.reset_expired_limits`, `_lazy_reset_expired_limits`); at equality enforcement still uses the stored counter, so Overview does too. Lifetime rules never expire. The dashboard only projects the value and never resets rows.
- Limits are loaded with one `IN (...)` query over at most 25 key IDs, only on the authorized path and only when rows exist.
- Cost rules are stored in microdollars; amounts below $0.01 keep up to six decimals so a valid tiny cap never reads `$0.00`.

## Example
A key used 2 minutes ago with a daily 5M-token rule at 4.75M and a weekly 20M rule at 8M shows `95% · Daily` in red; tapping it lists `Tokens Daily: 4.75M / 5M (95%)` and `Tokens Weekly: 8M / 20M (40%)`.
