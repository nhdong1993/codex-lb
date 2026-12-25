## ADDED Requirements

### Requirement: Codex catalog offers an opt-in direct tool mode view

When `GET /backend-api/codex/models` is requested with the query value `tool_mode=direct`, every returned model entry MUST carry `tool_mode: "direct"`, overriding a value declared by bootstrap, upstream or model-source metadata. All other response fields MUST be identical to the ordinary response. A request without the parameter, or with any other value, MUST return the ordinary catalog with each model's original `tool_mode`. The override MUST NOT change stored metadata, `GET /v1/models` or `GET /api/key-dashboard/models`.

#### Scenario: Client opts into direct tool calls

- **GIVEN** the catalog has a model declaring `tool_mode=code_mode_only` and a model declaring none
- **WHEN** a client requests the Codex catalog with `tool_mode=direct`
- **THEN** both entries carry `tool_mode: "direct"`
- **AND** every other field matches the ordinary response

#### Scenario: Ordinary clients keep the original tool mode

- **WHEN** a client requests the Codex catalog without `tool_mode`, or with an unknown value
- **THEN** the response is 200 and each entry keeps its original `tool_mode`
