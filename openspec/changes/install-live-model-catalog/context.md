# Context: installer live model catalog

## Problem

Clients installed from the Install tab used `model_catalog_json = "<CODEX_HOME>/codex-lb-models.json"`. Codex never fetches when that key is set, so new source aliases needed a reinstall. Without it, Codex 0.175 auto-discovers `<base_url>/models` for the custom `codex-lb` provider but caps that implicit response at 1 MiB; a production catalog is about 3.1 MB decoded, so Codex logged `gateway model catalog unavailable error=response body exceeds the 1048576 byte limit` and showed only its 14 bundled models.

## Decision

Write an explicit `model_catalog_url` on the generated provider. Codex 0.166+ applies no body limit to an explicit catalog URL (0.156–0.165 cap it at 1 MiB). A checkbox was rejected: it would not fix any runtime failure and would add an export option on every surface.

## What the client sees

- The runtime picker is the proxy catalog from `<base_url>/models`, key-scoped when proxy authentication is enabled. With proxy authentication off, inference is not key-scoped either, so the picker matches what the client can route.
- Codex applies its own picker rules; a list-visible model that is not API-capable may appear. The default model is still chosen at install time from list-visible API models.
- Codex caches the catalog (`models_cache.json`, about 5 minutes). Changes appear on the next successful network refresh. A restarted client may reuse a fresh cache, so restarting does not guarantee an immediate update.
- On Codex 0.175 the picker is empty on a cold start that is offline or gets 401/403, and after cache expiry when the refresh gets 429. The snapshot file is not an automatic fallback.
- Only the `codex-lb` provider gets the URL. Codex rejects a non-ChatGPT `model_catalog_url` on the built-in `openai` provider. Chats resumed under `openai` through `openai_base_url` discover models depending on auth: with API-key auth they see the bundled list; with a ChatGPT login Codex fetches `/backend-api/codex/models`. If a source model lacks its metadata there, select the `codex-lb` provider.

## Example

```toml
model = "vip1/gpt-6.2-astra"
model_provider = "codex-lb"

[model_providers.codex-lb]
name = "openai"
base_url = "https://codex-lb.example.com/backend-api/codex"
model_catalog_url = "https://codex-lb.example.com/backend-api/codex/models"
```

## Rollback

- Back to the static catalog while keeping codex-lb: delete the `model_catalog_url` line and add root `model_catalog_json = "<CODEX_HOME>/codex-lb-models.json"`, then restart Codex.
- Remove codex-lb: run the offline uninstaller, which restores the files from before the first install.
