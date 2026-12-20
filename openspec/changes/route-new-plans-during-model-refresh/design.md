# Design: route-new-plans-during-model-refresh

## Measurements (production, read-only, 2026-12-20)

- 2,579 active accounts: 2,578 `free`, 1 `plus`. Snapshot: authoritative, 2,579 accounts covered, 0 missing, payload 3.3 MB.
- Last publish 07:16 UTC; the leader restarted about 08:10 and had not published again at 08:39. Reported full cycle: about 40 minutes, so about 0.9 s per account.
- Looking first at accounts that the snapshot does not know costs one fetch in the normal case, because nothing is missing in steady state.

## Why only missing plans

`_filter_accounts_for_model_with_catalog_evidence` uses exact account catalogs only when every selectable account is in `snapshot.account_plans`. One unknown account turns that off and selection uses `plan_types_for_model`. An unknown account of a known plan is therefore already routable. A plan with no models in `snapshot.plan_models` is a **missing plan**: its accounts match nothing.

A **candidate** is an active account that the snapshot does not hold under its current plan, and whose plan is missing or which already failed in an earlier look of this cycle. An account that returned an empty catalog is recorded under its plan and stops being a candidate while its siblings stay candidates. An account that failed stays a candidate after a sibling succeeds, because accounts of one plan can advertise different models.

The guarantee covers the plan, not every account of it. Once a sibling was published, an account that no look has tried is routed by plan for every model its plan is known to serve; a model that only this account advertises becomes routable when the main pass reaches it, as today. Trying a whole imported cohort early would rewrite the snapshot every minute.

An account that moved to a plan the snapshot already knows is out of scope and keeps today's behaviour: the main pass picks it up.

## Approach

1. `AccountsRepository.list_routable_account_plans() -> dict[str, tuple[str, AccountStatus]]`: ID, plan and status where status is neither `PAUSED` nor `DEACTIVATED`, `delete_requested_at` is null and the plan is not empty. Candidates must be `ACTIVE`; the other statuses mean "not removed" in step 5, including `REAUTH_REQUIRED`, which selection routes until the access token expires.
2. `ModelRegistry.add_account_catalogs(catalogs, *, current_plans)`, separate from `update`. `catalogs` maps account ID to plan and models, `current_plans` maps observed account IDs to their current plan. Under the registry lock it builds one new snapshot from copies of the current one and installs it once; without a snapshot it does nothing.
   - Every added account, and every account the snapshot holds under a plan other than its `current_plans` entry, is removed from `account_plans`, `model_accounts` and `model_service_tier_accounts`. The changed accounts become unknown, as the existing requirement for a failed plan change demands, so selection falls back to plan-level routing for them instead of trusting the old plan's catalog.
   - Each added account is recorded under its plan. For each advertised slug the working plan set starts once from the effective published set (`plan_types_for_model(slug)`, which includes the bootstrap floor when it applies) and then collects every plan of the batch. `plan_models`, `model_service_tier_plans` and the account and tier indexes get the same contributions.
   - A slug that is live in `snapshot.models` keeps its entry and only unions service-tier metadata, `_merge_service_tier_metadata(model, existing)`. Any other slug takes the fetched entry, merged across the batch. `metadata_models[slug]` is set to the resulting live entry, so retained metadata never wins over a live model.
   - `model_accounts` keeps an empty set for a model whose last advertiser moved away. `update` treats only a slug without an entry as having unknown provenance, so it still withdraws such a model.
   - Advertised slugs leave `suppressed_model_slugs`. `fetched_at` is set to now, which the codec turns into `refreshed_at`. `account_catalogs_authoritative` and `bootstrap_floor_active` keep their values.
3. In `_refresh_as_leader`, a per-cycle closure `look_for_new_plans(final=False)`:
   - returns if fewer than 60 seconds passed since the end of the previous look and `final` is false (monotonic clock; the first call runs; the end includes the snapshot write, so slow fetches or writes cannot fill the cycle with looks), or if the registry has no snapshot;
   - reads the account plans in its own short session, closed before network I/O, and keeps them as the latest observation;
   - per plan picks the three least-tried candidates of this cycle, loads only those rows with `list_accounts_by_ids`, keeps those still `ACTIVE` on the same plan, detaches them, closes the session, and calls `_fetch_with_failover` with the cycle's string pool;
   - stores the successes in `early_results`; the final look stops here, because the cycle publishes right after it;
   - remembers the snapshot that preceded the first early publish and calls `add_account_catalogs` once for the whole look, then invalidates the selection cache;
   - persists and bumps once at the end of the look when something was added or an earlier early write failed, also when the look itself failed; after a failed write the cycle keeps the catalogs and adds them again before the retry, because a reconcile may have replaced them in between, and does not fetch those accounts again;
   - logs and swallows `Exception`; cancellation propagates.
4. `_fetch_with_failover` gets an optional `before_account(account)` callback, awaited before each account of the main pass. Early fetches do not pass it, so there is no recursion. Its 401 retry isolates any exception to the account, like the first attempt, so one account cannot discard the results of others. Test doubles of this function accept the new keyword. The callback also notes when the main pass visits an account that already has an early result, and a later early success clears that note; this gives the order of the two observations.
5. End of cycle, only when the main pass produced results (otherwise the existing all-failed path runs): one final look, which only collects. Without early results the existing `update` call runs unchanged. With early results its inputs are first reconciled per account, against the latest observation:
   - the observed plan of an account fetched by the final look is the plan recorded by that fetch, because authentication can adopt a refreshed row;
   - remove every account that is absent from the observation (deleted, paused or deactivated) from all inputs, and discard every main or early result whose recorded plan is not the observed plan; an account left without a result stays unknown;
   - of the remaining results of one account the newer wins: the early one, unless the main pass visited the account later and has a result, also an empty one;
   - `active_account_plans` is the cycle's list plus the early accounts, with observed plans;
   - rebuild `per_plan_results` from the reconciled accounts, grouped by recorded plan, with `_merge_same_plan_model_results`; a plan the main pass refreshed but that has no result left keeps an empty entry, so `update` withdraws it and still carries over the retained catalogs of its remaining accounts. The unions are never patched, so a superseded or withdrawn catalog leaves no trace.
   `update` takes the snapshot that preceded the early publishes as its carryover source (`carry_over_from`), so a catalog merged early and withdrawn later changes neither the provenance nor the tiers that other plans retain. When a reconcile replaced the cycle's early snapshot, the imported catalog is the newer carryover source and is used instead. There is one registry swap, one cache invalidation and one persist, as today. If no account is left, the existing clear path runs.

## The authoritative flag

The flag keeps its current meaning: complete coverage of the account list the cycle read. Accounts added since are outside that list today as well; selection checks `snapshot.account_plans` against the accounts it is choosing from and falls back to plan-level routing when one is unknown. The early publish neither sets nor clears the flag.

## Replica coherence

- A cancelled persist (lost lease) clears the applied content hash, so the follower reconcile restores the stored snapshot.
- Early publishes can be a minute or less apart from the next publish, so the leader's own invalidation callback may still be loading an older payload. One process-local lock covers the leader's swap, write and hash acknowledgment, and reconcile's check and import or clear; reconcile starts over when the applied state was set or confirmed while it read the store; a revision counter detects this also for a revival with the same content. Upstream fetches and the payload load stay outside the lock.
- Suppression considers the models of the carryover source and every model the cycle published early, also when a reconcile replaced that snapshot, so a model first seen in an early publish and withdrawn later does not turn into a never-known slug that any account may serve.

## Bounds

- Work per look: at most three candidates per plan, in sequence. Three lets one or two broken accounts of a plan coexist with a working one without spending more than a few seconds per look in the normal case (0.9 s per fetch). The count is accounts tried; the existing 401 retry and the once-per-call transport recovery inside `_fetch_with_failover` still apply.
- No per-cycle limit: a candidate that failed is tried again on a later look, so a short upstream outage does not cost the rest of the cycle. Least-tried first reaches the other accounts of a large plan.
- Writes: at most one extra snapshot write per look, and only when something was added or a previous write failed.
- Freshness: an early write follows a successful upstream fetch, so advancing `refreshed_at` does not hide an outage.

## Rejected

- Publishing through `update` with a partial result: its carryover rules drop accounts that are not `ACTIVE` at that moment, replace the bootstrap plan set of a shared slug, and recompute the authoritative flag from a partial view.
- Bounded concurrency for the whole cycle: 8 workers bring the cycle to about 5 minutes, but an account added just after the list is read waits for the rest of that cycle, the 300 s pause and its place in the next one. It also multiplies proxy and upstream load and catalog parsing on the serving leader.
- A second background task: needs its own leader gate and coordination with the final publish of the running cycle.
- Fetching every unknown account early: known plans already route, and a bulk import would rewrite the 3.3 MB payload every minute.

## Timing

With working upstream: during a cycle, at most 60 s plus the account fetch in progress, then the candidates of that look. Between cycles, at most 300 s (the pause) plus the start of the next cycle; the final look at the end of the cycle closes the gap before the pause. Followers apply the snapshot within the invalidation poll.
