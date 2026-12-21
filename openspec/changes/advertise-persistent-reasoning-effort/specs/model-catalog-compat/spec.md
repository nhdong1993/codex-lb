# model-catalog-compat Delta

## ADDED Requirements

### Requirement: Codex-native catalog advertises the upstream persistent effort

Every Codex-native catalog entry returned by `GET /backend-api/codex/models` or
`GET /v1/models?client_version=<version>` MUST keep a `persistent` reasoning
level, in its upstream order and with its upstream description, when the model's
catalog metadata declares it, and MUST keep `persistent` as
`default_reasoning_level` when that is the declared default. An entry whose
metadata does not declare `persistent` MUST NOT gain it. When no API-key
reasoning-effort policy (`allowedReasoningEfforts` or an enforced effort)
applies to the request, the proxy MUST forward a Responses request carrying
`reasoning.effort: "disabled"`, the value the Codex client sends for Persistent
mode, without rewriting that effort; requests under such a policy keep the
existing API-key effort behavior.

#### Scenario: Astra advertises Persistent through codex-lb

- **GIVEN** the model registry holds `gpt-6.3-astra` with efforts `low`,
  `medium`, `high`, `xhigh`, `max`, `ultra`, and `persistent`
- **WHEN** a Codex client requests `GET /backend-api/codex/models` or
  `GET /v1/models?client_version=0.179.0`
- **THEN** the entry advertises all seven efforts in that order, including
  `persistent` with its upstream description
- **AND** its `model_messages` persistent-mode fields are preserved

#### Scenario: Models that do not declare Persistent do not gain it

- **GIVEN** a model whose catalog metadata declares no `persistent` effort
- **WHEN** a Codex client requests the Codex-native catalog
- **THEN** that entry does not advertise `persistent`

#### Scenario: A Persistent-mode request reaches upstream unchanged

- **GIVEN** the request is not subject to an API-key reasoning-effort policy
- **WHEN** a Codex client sends a Responses Lite request for `gpt-6.3-astra`
  with `reasoning.effort: "disabled"` and its persistent-mode developer message
  in the input prefix
- **THEN** the upstream payload carries `reasoning.effort: "disabled"` and the
  same input items in the same order
