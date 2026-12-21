# Context: persistent reasoning effort

## Evidence (2026-12-21)

- Production `model_registry_snapshot`: `gpt-6.3-astra` advertises `low, medium, high, xhigh, max, ultra, persistent` with `model_messages.persistent_instructions` and `model_messages.persistent_turn_budget` (`budget_seconds: 86400`).
- Codex rust-v0.179.0 `codex-rs/models-manager/models.json` advertises the same seven efforts for `gpt-6.3-astra` (`minimal_client_version: 0.177.0`).
- `codex-rs/protocol/src/openai_models/reasoning_effort.rs`: `ReasoningEffort::Persistent => Custom("disabled")` ("Keep persistent in local settings; the Responses API calls it disabled"). rust-v0.153.0 `core/src/client.rs` already performs this mapping; rust-v0.143.0 already parses unknown effort strings as `Custom`.

## Decisions

- Only the catalog vocabulary changes. The request path needs nothing because standard clients send `disabled`, which codex-lb forwards unchanged.
- No `persistent -> disabled` wire alias (unlike `ultra -> max`): no supported client sends the literal, and an alias would also rewrite requests to model sources that declare `persistent`.
- No API-key enforcement of `persistent`: the mode is client-side developer instructions plus a turn deadline; enforcing only the effort would send `disabled` without persistent mode.

## Known limit

An API key with `allowedReasoningEfforts` rejects the `disabled` effort with `reasoning_effort_not_allowed`, so Persistent mode does not work through such keys. This predates the change and needs its own contract if wanted.

## Example

`GET /backend-api/codex/models` for an upstream `gpt-6.3-astra` entry now returns `supported_reasoning_levels` ending in `{"effort": "persistent", "description": "Keep working on long-running tasks"}`; a typo such as `provider-specific` is still dropped.
