## Why

Operators asked whether Overview can show how many sessions or parallel tasks each API key is holding right now, to spot hung work. The **API keys in use** card only counts completed requests from request logs. The load balancer already tracks account stream leases per key, but only in each replica's memory, and production runs several replicas.

## What Changes

- Each replica publishes, on its existing 10 s ring heartbeat, a read-only per-key snapshot of the account stream leases it holds into a new nullable `bridge_ring_members.inflight_json` column.
- `GET /api/dashboard/overview` (authorized `apiKeyUsage` path only) sums fresh replica samples: each row gains `streamSlots` and `oldestSlotAcquiredAt`, and the summary gains `streamSlots { status: ok | partial | unavailable, slotCount, keyCount, unlistedKeys }`, so keys holding slots but outside the 25 activity rows stay visible.
- The card shows the slot total, a badge with count and oldest-held age beside each key, a partial/unavailable state, and a scrolling list of live keys outside the activity rows.

## Capabilities

### New Capabilities

- None.

### Modified Capabilities

- `frontend-architecture`: requirement "Dashboard overview active API key usage summary" (live stream slots in the summary contract, ring sample publication, card rendering).

## Impact

- Migration `20261218_000000_add_bridge_ring_inflight_json` (nullable column, reversible).
- Backend: `app/modules/proxy/{api_key_stream_slots,load_balancer,ring_membership}.py`, `app/main.py`, `app/modules/dashboard/{repository,schemas,service}.py`, `app/db/models.py`.
- Frontend: `frontend/src/features/dashboard/{schemas.ts,components/dashboard-overview-page.tsx}`, i18n.
- No new endpoint and no new setting.
