# Tasks

## 1. Tests first

- [x] 1.1 Failing integration test at the product path: with a `free` snapshot and the main pass blocked, an active `plus` account is added; after the next look `LoadBalancer.select_account` selects it for a model only it advertises, the `free` account stays selectable for its model, and a follower registry sees both through the persisted snapshot and bump. Repeat the selection checks after the cycle's final publish.
- [x] 1.2 Scheduler tests: look before the main pass; 60-second gate with a fake clock; final look before the final publish; at most three accounts per plan per look, least-tried first; a failed candidate is tried again on a later look, also after a sibling succeeded without its model; an account with an empty catalog is not refetched; a look that raises does not stop the cycle; cancellation propagates; no early publish without a snapshot; the read session is closed before the fetch; a failed early write is retried once per look without refetching, in one write together with new additions.
- [x] 1.3 Final-publish tests: main-pass fetch of the early account fails while a sibling succeeds without its model; shared slug keeps the Fast tier contributed only by the early account; a `free` account that became `plus` mid-cycle ends as `plus`; both observation orders of early and main results, including an empty catalog; a newer empty or reduced catalog leaves no model behind in its plan; an account that adopts its new plan during the main fetch is recorded under that plan; a moved account whose new-plan fetch failed while a sibling succeeded stays unknown and routable by plan; an account deleted or paused since is gone together with the models only it advertised, whether it was in the cycle's list or added later; a withdrawn account that supplied the only successful main result is gone while retained catalogs stay; a later main result under the observed plan beats an early one under an older plan; a plan adopted during the final look is kept; a rate-limited one stays; the registry is swapped once.
- [x] 1.4 Registry tests for `add_account_catalogs`: nothing else in the snapshot changes; a shared slug on a non-authoritative snapshot keeps its bootstrap plans; plan-only entries stay; two plans in one batch both keep a shared slug, in either order; an account held under a previous plan becomes unknown; a suppressed slug becomes available again and its retained metadata is replaced; the persisted age restarts; no snapshot is a no-op.

## 2. Implementation

- [x] 2.1 `AccountsRepository.list_routable_account_plans`.
- [x] 2.2 `ModelRegistry.add_account_catalogs`.
- [x] 2.3 `ModelRefreshScheduler`: looks, early publish, final merge; `before_account` on `_fetch_with_failover` and its test doubles.

## 3. Verification

- [x] 3.1 Related unit and integration tests, `ruff`, `ty`, strict OpenSpec validation.
