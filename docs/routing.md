# Routing Strategy Guide

The dashboard setting **Routing strategy** controls how eligible accounts are selected for each request. No strategy can guarantee account-safety outcomes; conservative use still depends on staying within OpenAI terms, using normal request volumes, and avoiding traffic patterns that would be unusual for your accounts.

For low-volume, policy-compliant personal use, start with **Capacity weighted** or **Relative availability** and keep sticky threads enabled. Those strategies preserve session locality while avoiding sudden all-traffic shifts to a single account.

| Routing strategy | Behavior | Trade-offs and recommended use |
|---|---|---|
| Capacity weighted | Prefers accounts with more usable quota headroom. | Good default for mixed pools and normal compliant usage. |
| Relative availability | Draws from the strongest available accounts with configurable weighting. | Smooths distribution while still preferring healthier accounts. |
| Usage weighted | Reacts to observed recent usage. | Useful when usage history should influence selection, but less direct than capacity-based routing. |
| Round robin | Cycles evenly through eligible accounts. | Simple and predictable, but ignores quota shape and reset timing. |
| Fill first | Uses one account heavily before moving on. | Best for controlled drain tests; less conservative for everyday traffic. |
| Sequential drain | Drains accounts in a fixed order. | Useful for maintenance or explicit account rotation, not a normal safety-first default. |
| Reset drain | Prioritizes capacity near reset windows. | Helps consume expiring quota, but can create timing-shaped bursts. |
| Single account | Pins all traffic to one selected active account. | Useful for isolation and debugging; no load balancing. |

Change the strategy live in the dashboard under **Settings → Routing** — no restart required.

## Several sources for one custom model

Create one **Model source** per upstream key or provider, with the same public model/alias and capabilities. Include all intended sources in the client's source assignments. New Responses, Chat Completions, Embeddings and Audio requests share the available sources; each attempt applies its selected source's alias and credential. Embedding sources must serve the same underlying model, or their vectors do not compare.

When a source refuses a request (401, 403, 429, 5xx or `model_not_found`), cannot be reached, or, for streaming Responses, does not start answering in time, codex-lb sends the request to another source before the client sees an error. A running conversation moves too: its earlier encrypted reasoning and item IDs are dropped, and messages, tool calls and tool results are kept. It then stays on the new source until that one fails.

The client still receives the source's error when:

- the conversation was compacted, or uses `previous_response_id` over HTTP, containers or vector stores;
- the source hung on a request that declares a provider-executed tool such as `code_interpreter`, because the tool may already have run;
- an HTTP stream already started;
- the source's request overrides replace `input` or `generate`;
- a Chat request uses audio output, encrypted content or a stored conversation. Such requests always use the first source by name.

A source that refused is skipped for up to 10 minutes, following its `Retry-After`; when all are skipped or at their concurrency limit the answer is 503 `model_source_busy`. A source that hung or lacks the model is only tried last for 60 seconds. Both apply to that model only, and never to a model with a single source.

Response IDs and stored conversation state stay on their recorded source. Ownership is stored in the shared database before delivery, so a follow-up can reach another backend immediately. Unknown state in a pool returns 409 instead of guessing a key. For externally created or pre-upgrade state, temporarily assign the client key only to its known source; successful use records ownership.

To move a model to another source, enable it on the new source, then disable it on the old source (or remove the old source from the key) right away. Conversations that ran on the old source continue on the new one in the same way, and response IDs from the old source (`previous_response_id`) still return 409. While both sources stay enabled, a healthy or saturated source keeps its conversations.

Responses redirects return `502 model_source_redirect` without replay; configure the final endpoint URL. Complete the HA rollout on every backend before enabling a second source for one model. Ownership lasts 30 days after use; load and failure state remain local to each worker.

Owning specification and operational details: [model-source-routing](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/model-source-routing).

## Routing, quotas, and eligibility explainer

### Account eligibility vs displayed status

An account's badge (`Active`, `Paused`, `Limited`, …) is its **displayed status**, derived from the durable account state plus current usage. Eligibility is decided **per request**: the selector can skip an `Active` account because of a cooldown, error backoff, a quota threshold or exhaustion, model/plan incompatibility, or because a thread's continuation state is owned by a different account. `Active` therefore does not mean "will serve the next request".

### Soft sticky routing vs hard Codex continuation affinity

These are two different mechanisms:

- **Soft sticky routing** (the `Sticky threads` toggle and session/thread locality) is a *preference*: keep requests for the same session on the same account when possible, mostly to preserve warm upstream prompt caches. When the preferred account is unavailable or over the sticky thresholds, traffic can move.
- **Hard Codex continuation affinity** binds a request to the account that owns its continuation state — an explicit Codex turn state, a stored `previous_response_id`/conversation, or uploaded file ids. This binding is **not controlled by `Sticky threads`**: turning the toggle off does not make owner-bound requests portable. codex-lb releases the binding only when it can prove the request is a safe, account-neutral replay (or the continuation is migrated).

If a thread's owner account becomes unavailable, requests that still require that owner can fail with `No available accounts` even though the rest of the pool is healthy. Starting a fresh thread (no continuation state) routes normally.

### Primary vs secondary quota, used vs remaining

- **Primary quota** is the short **5-hour** usage window.
- **Secondary quota** is the longer window: **weekly** on most plans, or **monthly** on plans that report only a monthly window (the monthly window is normalized into the secondary slot for routing).

Account pages display each window as **percent remaining**; the sticky reallocation thresholds in Settings are **percent used**. A `Sticky secondary threshold` of `70` means "move sticky sessions off an account once more than 70% of its secondary (weekly or monthly) window has been used" — in quota terms, once less than 30% remains. Note that routing evaluates thresholds against reported usage **plus temporary in-flight pressure** (concurrent requests and leased tokens), so reallocation can begin slightly before the raw account-page numbers reach the threshold. The size of that pressure (in-flight penalty per request, leased-token weight), the account lease TTL, the overload isolation window and the error-rate weighting switch are dashboard settings under **Settings → Advanced → Routing → Capacity → Routing weights and overload isolation**; a field left empty inherits the environment value or the default.

### Prefer earlier reset

When enabled and several accounts are otherwise eligible, selection is restricted to the accounts whose selected quota window (5h or weekly) resets soonest. Weekly resets are compared in whole-day buckets; when the selected window has no known reset time, the other window is used as a fallback. The preference applies to the `Capacity weighted`, `Usage weighted`, and `Fill first` strategies; the fixed-order and draw-based strategies (`Round robin`, `Relative availability`, `Sequential drain`, `Reset drain`, `Single account`) ignore it.

### Limit warm-up

Limit warm-up sends **one small real request** (using the configured warm-up model and prompt) to an opted-in account when one of its quota windows is confirmed to have newly reset, verifying that the account responds. It consumes a small amount of quota. The optional staggered idle mode additionally pre-starts the 5h window of idle opted-in accounts before traffic arrives; the configured cooldown applies to these staggered idle probes, while ordinary reset-confirmed probes fire once per confirmed reset. An opted-in Free account whose monthly quota is completely unused receives one initial warm-up on its first eligible usage refresh, and never again through this path, because a Free account's sliding monthly reset is never confirmed as a reset. Accounts opt in individually (`Enable warm-up` in account actions); the last attempt's result, model, and time are shown on the account list entry.

## Subscription-exhaustion overflow to a model source

> Shipping in stages. This release ships the designation control and its preflight so a source can be prepared; the overflow routing described below lands in a later release and is not active until then. Owning spec: [model-source-routing](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/model-source-routing); design: issue [#2123](https://github.com/Soju06/codex-lb/issues/2123), which supersedes the earlier proposals in #428 and #1664.

**Settings → Routing → Capacity → "Overflow to model source when all subscription accounts are exhausted"** designates one OpenAI-compatible model source with Responses support as the place new requests go when the whole subscription pool is out of usage. It is **orthogonal to `Routing strategy`**: the strategy still decides which subscription account serves a request while any account can; overflow only answers the question "what happens when none can". Default **off**; the setting names an operator-owned paid source, so it can never be a default.

### Trigger

Overflow triggers only on **pool-wide usage exhaustion** — the exact condition that today returns `429 usage_limit_reached` with `resets_at` (every eligible account is `QUOTA_EXCEEDED` or `RATE_LIMITED` with used ≥ 100 % evidence). It never triggers on per-account capacity caps, API-key fair-share throttles, transient upstream errors, authentication failures, or a single account's rate limit: those keep their current answers.

### Eligibility

- New conversations, or requests without prior reasoning, on standard Responses models. The **gpt-5.6 family cannot overflow in this version** (its Responses-Lite / code-mode request bodies are not portable to an OpenAI-compatible source); the preflight marks those models.
- Unscoped API keys only. A key scoped to a set of sources already routes to them directly and never overflows; the preflight counts such keys.
- Background jobs never overflow.
- Declare the non-function tool types your source accepts (`custom`, `apply_patch`, `web_search`, `shell`, `tool_search`) on its model entries (`supports_search_tool`, `experimental_supported_tools` in the model's raw metadata). The preflight lists the undeclared types per model, together with missing vision, missing streaming, missing pricing (the cost tile shows $0) and a context window that is missing or smaller than the registry's (Codex compacts on the registry's arithmetic, so a smaller window fails every turn with a pre-stream 400).

### Stickiness and the drain window

A conversation that received source output is **pinned** to the source and stays there (7-day idle limit; compaction is unavailable on the source). Turning overflow **off** stops fresh overflow immediately and arms a drain deadline: conversations already on the source keep working for at most 7 more days, then expire. While that is running the dashboard shows the date by which every pinned conversation has expired (`subscriptionOverflowPinsExpireBy`, the switch-off time plus 7 days) — not the drain deadline itself (`subscriptionOverflowDrainUntil`, the switch-off time plus 29 days), which additionally spans the 21-day tombstone grace during which an expired conversation is still recognised as pinned and handled like one on a disabled source instead of being treated as new. Designating a source again clears both.

### Kill switches

| Action | Effect |
|---|---|
| Set the control to **Off** | No new overflow; pinned conversations drain for ≤ 7 days. |
| Disable the source (or the model on it) | Immediate. Reasoning-bearing pinned conversations end with an error; the others return to subscription accounts. |
| Delete the source | Clears the designation and arms the drain window in the same transaction; pinned conversations behave as for a disabled source. |

### Client behaviour

- WebSocket sessions cannot be served by a source. A pinned conversation arriving over WebSocket is answered with HTTP `426`, which makes Codex switch **that session** to HTTP until restart.
- Codex retry semantics for answers on this path: `429` is not retried (`retry_429: false`) and surfaces as "exceeded retry limit, last status: 429" — a source's own rate limit is therefore visible only as that message; `5xx` is retried (`retry_5xx: true`) through the usual reconnect ladder; `400 invalid_request_error` is rendered immediately.
- `/status` shows the subscription pool, not the source. Forked conversations may replay reasoning the source cannot read. While overflow is on, routing depends on the proxy database being reachable.
- Limited API keys stream live and are charged an estimate when the source omits usage or the client disconnects mid-answer; fast mode is served at standard tier on the source.

### Note on the bridge's usage-limit answer

Since the WP-E fix in #2124 the HTTP Responses session bridge returns the pool's `429 usage_limit_reached` immediately instead of waiting out the capacity window, so a client sees the same exhaustion answer on both the direct and the bridged path — the answer overflow later replaces.

### Reserved accounts

An account can be reserved for one API key (`Reserved accounts (preferred)` in the API key dialog, or `reservedAccountIds` on `/api/api-keys`). Requests with that key use its reserved accounts first, even when they are fuller than the rest of the pool, and fall back to the key's normal pool only while every reserved account is unusable (quota exhausted, cooling down, paused or deactivated). No other key and no keyless request ever selects a reserved account; a conversation of another key that is owned by it fails closed instead of moving. `single_account` routing keeps using the configured account; if that account is reserved, only its key is served and other requests fail with `No available accounts`. With API key authentication disabled every request is keyless, so reserved accounts sit idle.

**Subscription model plans.** When a model is restricted to some Plans under Settings → Routing → *Subscription model plans*, a key still uses its own reserved accounts for that model even when their Plan is not in the list; the shared pool it falls back to keeps the restriction, and other keys see no change. The exemption covers only that Plan list (catalog entitlement, quota and scope still apply) and follows the current reservation: a released account is restricted again at the next check. A continuation whose `previous_response_id` owner cannot be found does not use the exemption, so it stays in the restricted pool. The automatic service-tier fallback for restricted models still looks only at the listed Plans. See [account-routing](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/account-routing).

---

*Specs: [account-routing](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/account-routing) · [frontend-architecture](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/frontend-architecture) · [model-source-routing](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/model-source-routing) · [usage-refresh-policy](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/usage-refresh-policy)*
