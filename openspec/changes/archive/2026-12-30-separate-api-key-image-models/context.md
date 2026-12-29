# Context

## Why the new column has four states
`allowed_models` has a second writer: the DShop shop inserts keys with plain SQL, compares the stored list as a set on a retry, and rewrites it on renewal. The list therefore cannot be cleaned up, and a key must be able to say "not configured" as well as "all".

| `allowed_image_models` | Meaning |
|---|---|
| SQL `NULL` | Not configured: the image names in `allowed_models`, or every image model when there are none |
| JSON `null` | Every image model, chosen explicitly |
| JSON list | Exactly these names |
| `[]` or malformed | The Images API is off |

`[]` means "none" here and "all" in `allowed_models`. The regular list keeps its old meaning because existing clients send it.

Example: a shop key stores `["vip2/gpt-6.2-sol", "gpt-image-2"]`. Its owner may use `gpt-image-2` only. An operator picks `gpt-image-2.6-flare` for images: the column becomes `["gpt-image-2.6-flare"]`, `allowed_models` stays byte-identical, and a renewal that rewrites `allowed_models` does not change images.

## Edits that touch only one list
- A new regular list without image names keeps the inherited image names. Without this rule, editing regular models would silently open every image model.
- Clearing the regular list of such a key moves the inherited image names into the new column. From then on the key no longer follows image changes the shop makes in `allowed_models`.
- A list of image names only is not split: an empty regular list means "all" and would open regular models.

## Limits
- "Off" covers `/v1/images/*` and its Codex alias. A Responses request can still carry the built-in `image_generation` tool, as before.
- A request that omits `model` uses the dashboard default. When the key does not allow that model, the answer is 403.
- The shop writes without a cache bump, so its changes reach running replicas when the 60-second key cache expires.

## Rollout and rollback
- Do not save API keys on the dashboard until every replica runs the new version, also when a rollout is interrupted. An older replica ignores `allowedImageModels`, and a regular-model edit on it drops the inherited image names.
- An older image refuses the new Alembic revision, so going back needs a build that keeps the column. Once a key has an explicit image policy, that build must also keep the check on the Images routes; otherwise keys with images turned off can use them again. Verify such a build with one key set to `[]` and one restricted key.
- A key dashboard tab opened before the rollout refuses the new profile field on its next refresh and shows a load error. Reload the page. A new page served by an older replica derives both panels from the old mixed list.
- Back up the `api_keys` table before the rollout.
