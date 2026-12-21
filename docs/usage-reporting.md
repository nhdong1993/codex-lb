# Usage Reporting

codex-lb records the token counts reported in the terminal Responses API event. It does not retokenize prompts or responses, and it does not estimate hidden reasoning usage.

For direct Codex traffic over HTTP or WebSocket, the reported buckets have these relationships:

- `input_tokens` includes the full input count; cached input is reported as a subset.
- `output_tokens` includes all generated output, including reasoning tokens.
- `reasoning_tokens` is the reported reasoning subset of `output_tokens`.
- Total tokens are `input_tokens + output_tokens`. Do not add cached input or reasoning tokens again.

## Dashboard

The **Request Logs** token cell shows total tokens, with reported cached-input and reasoning counts underneath. Open **Details** to see the exact reported reasoning count and its relationship to output tokens.

On `/dashboard/overview`, principals with `api_keys:read:all` also see a compact **API keys in use** list scoped to an independent activity window (`30m`, `1h` default, `4h`, `8h`, or **Today** via `apiKeyWindow`). **Today** counts from midnight in your browser's timezone (UTC if the server cannot resolve it) and rolls over to the new day at the next refresh after midnight. It lists up to 25 existing API keys, one row each, with the most recently used key first (then by request count and total tokens), shown as columns under a header that stays visible while scrolling: key, how long ago its last request was, requests, total tokens, errors, and a **Limit** bar for the key's most-used limit rule (percent and window, orange from 70% and red from 90%; tap or press Enter on it to list every rule with its model filter and current/maximum values; `—` when the key has no limit; an expired window shows 0% until it resets) (cached input counts and error rates on hover), together with the total active key count in the window and an inline expand/collapse toggle when more than 12 keys are active. Keyless traffic, warmup probes, soft-deleted logs, and deleted keys are excluded, so the sum of displayed keys can be lower than the top-level Activity totals. While an account deletion is still running, a key's counts can briefly include that account's requests until the deletion finishes. The card also shows how many account **stream slots** each key holds right now, summed over all replicas: a badge with the slot count and how long the oldest slot has been held, the total next to the key count, and a list of keys holding slots that are not in the activity list. A slot is an upstream stream lease, not a request: a WebSocket can keep its slot between turns, an idle HTTP bridge releases it, and model-source traffic is not counted. Figures typically lag about 70 seconds; `partial` means some replicas did not report and `Stream slots: —` means no replica sample was available. Spec: [frontend-architecture](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/frontend-architecture). Callers without `api_keys:read:all` do not receive per-key attribution on Overview or weekly pace cards.

The **Reports** page shows the reported reasoning total for the selected date range and filters. Its coverage count states how many requests supplied a reasoning value. The daily breakdown and CSV export include the same reasoning field.

## Missing Usage

A reported zero remains `0`. A missing value remains unknown and appears as `—` in the daily report or is omitted from request details. codex-lb does not turn missing usage into zero.

Reasoning usage may be missing when the upstream terminal event does not include it, when a stream ends before that event arrives, or for older request-log rows. The dashboard does not backfill those rows. OpenAI-compatible model sources feed the effective outbound `reasoning_effort` and provider-reported `reasoning_tokens` (`output_tokens_details.reasoning_tokens` on Responses and `completion_tokens_details.reasoning_tokens` on Chat Completions) into this same reporting path without estimating missing counts or double-counting them into output tokens or cost.

*Spec: [model-source-routing](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/model-source-routing)*

## Pricing and Missing Costs

codex-lb refreshes OpenAI text-token pricing hourly from models.dev. Compatible LiteLLM data supplies missing tier rates and additional models. Price lookups use the in-memory catalog; an upstream outage falls back to the last successful disk cache and bundled pricing snapshot. These amounts use API-equivalent token prices, not ChatGPT subscription credit multipliers.

When a model's price becomes available, retained subscription requests with missing costs are repaired automatically in small batches. Their dashboard, report, account, and API-key usage aggregates are corrected in the same transaction. Existing costs, including zero, and API-key limit counters are preserved. Requests whose raw logs have already been deleted by retention cannot be reconstructed.

The Codex client-version fallback is also retained across restarts. Bundled prices and the stable Codex version are maintained by a daily update workflow that opens a reviewable PR. Operators do not need an extra API key or configuration setting.

*Spec: [upstream-metadata](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/upstream-metadata)*

---

*Spec: [frontend-architecture](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/frontend-architecture)*

## Sorting account quota

On the Accounts page, use the sort selector to order accounts by status or by remaining 5-hour, weekly, or monthly quota, in either direction. Unknown quota values stay last; zero means a known exhausted quota. The choice lasts while the page is open and does not change request routing. The default remains **Most reset credits**.

Spec: [frontend-architecture](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/frontend-architecture).
