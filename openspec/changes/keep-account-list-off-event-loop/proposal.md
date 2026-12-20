# Keep the account list off the event loop

## Why

`GET /api/accounts` took 4-5 seconds on production with 3,095 accounts (measured 2026-12-20). About 1.4 seconds of it decrypted every account's tokens on the event loop, so every other request on that node stood still, close to the 2 second HAProxy check timeout that marks a node DOWN. About 1.8 seconds went to the additional-quota queries, which bound all 3,095 account ids into each of some 30 statements although the whole pool was being listed.

## What Changes

- Account summaries are built in a worker thread.
- When the whole pool is listed, the additional-quota queries run without an account id filter. Accounts that are not listed are still dropped from the result.
- Response fields and values are unchanged.

## Impact

- Code: `app/modules/accounts/service.py`. `GET /api/fleet/summary` uses the same method and gains the same behavior.
- No setting, schema or migration.
