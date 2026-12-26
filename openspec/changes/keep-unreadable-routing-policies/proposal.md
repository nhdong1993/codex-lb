## Why

Native routing fails closed while the stored model Plan mapping holds an entry this version cannot read. Saving any other setting rewrote the column from the readable entries only. With `{"gpt-6-luna": ["free"], "bad": ["nope"]}` stored, `PUT /api/settings {"prohibitFastMode": true}` left `{"gpt-6-luna": ["free"]}`: the unreadable restriction was lost, routing opened again, and the audit log did not record a routing change. The additional-quota policy map lost unreadable entries the same way.

## What Changes

- A settings update that omits `modelPlanRoutingPolicies` or `additionalQuotaRoutingPolicies`, or sends null, leaves the stored text of that column untouched.
- The dashboard sends either map only when the operator edits it, instead of echoing the loaded map on every save.
- An explicit map, including `{}`, still replaces the stored value and repairs an invalid one.

## Capabilities

### Modified Capabilities

- `account-routing`: omission preserves the stored value of both maps, including entries that cannot be read.

## Impact

- Backend: `app/modules/settings/api.py`, `app/modules/settings/service.py`. Frontend: `frontend/src/features/settings/payload.ts`.
- No schema, migration, response or `CODEX_LB_*` change.
- An unrelated save no longer repairs an invalid model Plan mapping by accident; the operator must save the mapping itself.
