# Show the apps behind each API key on Overview

## Why
The **API keys in use** table shows how much each key is used, but not which applications use it. Operators have to search the request logs key by key.

## What Changes
- Each `apiKeyUsage` row gains `clientApps`: the closed app codes seen for that key in the selected window, most used first.
- The table gains an **Apps** column that shows them with the same tags as the request-log App column. Below 1024 px the tags sit on their own line under the key.

## Impact
One extra indexed read of `request_logs` per overview request that has active keys, limited to the listed keys and the selected window. No migration, endpoint, setting, routing, or accounting change.
