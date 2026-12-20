# Pool key-list credits once per account scope

## Why

`GET /api/api-keys/` computed the pooled credit fields once per API key, without yielding. Keys without assigned accounts all pool the same accounts, so the same result was computed again for each of them. On 2026-12-20 production had 162 such keys and 3,087 accounts: opening the API key page blocked a node's event loop for 7-8 seconds, every request on that node stood still, and HAProxy marked it DOWN. All 23 DOWN events in a 2.5 hour window coincided with one of these requests.

## What Changes

- The list computes pooled credits once per distinct account scope within a request and reuses the result for every key with that scope.
- Response fields and values are unchanged, and nothing is kept between requests.

## Impact

- Code: `app/modules/api_keys/service.py`.
- No setting, schema or migration.
- Cost now grows with the number of distinct scopes rather than the number of keys.
