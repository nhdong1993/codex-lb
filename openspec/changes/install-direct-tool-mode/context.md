# Context

## Decision

The catalog URL carries the choice because it keeps the live catalog, affects only clients that run the new installer, and can be reversed on the server. Rejected alternatives: config feature flags (tested, no effect), a static catalog file (loses live updates), changing the catalog for everyone (outside the request), and the install version header (already sent by installed clients and tied to forced upgrades).

`direct` is written explicitly instead of removing the field, so a client's own `code_mode_only = true` cannot bring code mode back.

## Example

A client installed by the new script requests `/backend-api/codex/models?tool_mode=direct&client_version=0.179.0`. An entry stored with `tool_mode: code_mode_only` is returned with `tool_mode: direct`, and Codex offers `exec_command` instead of `exec`.

## Limits

- Direct mode may send more requests per shell command than code mode does.
- The cause of the empty `exec` calls is not known; it was only seen with one model-source alias. Direct mode avoids that path and does not fix the cause.
- Chats resumed under the built-in `openai` provider do not read this catalog URL.

## Turning code mode back on

Stop handling the parameter on the server and write the plain URL in the installer. Installed clients keep working: at their next successful catalog refresh each model returns to its own `tool_mode`, without running the installer again.
