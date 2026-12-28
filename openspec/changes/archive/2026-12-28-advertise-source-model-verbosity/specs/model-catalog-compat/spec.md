## ADDED Requirements

### Requirement: Source-model operator verbosity is Codex-parseable

When a source model's `raw_metadata_json` declares `support_verbosity`, the
Codex catalog entry and the `/v1/models` entry metadata MUST report
`support_verbosity` as `true` only when the declared value is the JSON boolean
`true`. When the operator declares `default_verbosity` and verbosity is
supported, both entries MUST report it only when the declared value, trimmed
of surrounding whitespace, is exactly `low`, `medium`, or `high`; any other
declared value MUST be reported as `null`, because Codex rejects the whole
catalog on an unknown verbosity.

#### Scenario: Unknown operator verbosity is not published

- **GIVEN** a Responses-capable source model whose `raw_metadata_json` sets `"support_verbosity": true` and `"default_verbosity": "xhigh"`
- **AND** another whose `raw_metadata_json` sets `"support_verbosity": true` and `"default_verbosity": " medium "`
- **WHEN** a client calls `GET /backend-api/codex/models` or `GET /v1/models`
- **THEN** both entries report `support_verbosity` as `true`
- **AND** the first reports `default_verbosity` as `null`
- **AND** the second reports `default_verbosity` as `medium`

#### Scenario: Non-boolean verbosity support is off

- **GIVEN** a source model whose `raw_metadata_json` sets `"support_verbosity"` to `1` or `"true"`
- **WHEN** its catalog entry is generated
- **THEN** it reports `support_verbosity` as `false` and `default_verbosity` as `null`
