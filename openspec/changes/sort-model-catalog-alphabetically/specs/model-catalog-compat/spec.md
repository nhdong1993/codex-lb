## ADDED Requirements

### Requirement: Model catalogs are listed alphabetically with source models last

`GET /v1/models`, the Codex-native catalog and the dashboard model list MUST place subscription-backed models first and OpenAI-compatible source models after them, each group ordered alphabetically by model slug without regard to case. In the Codex-native catalog the visible entries MUST carry `priority` values that increase in that same order, because Codex clients sort by `priority`; the upstream `priority` MUST NOT be passed through for them. The registry snapshot MUST keep the upstream `priority`. When two enabled sources expose the same slug, the ordering MUST NOT change which source's entry is listed.

#### Scenario: Codex client lists both groups alphabetically

- **GIVEN** subscription models `gpt-6.1-sol` with upstream priority 1 and `gpt-6-astra` with upstream priority 2, and enabled Responses-capable sources exposing `vip/b`, `Hole/a` and `http/c`
- **WHEN** a client reads the Codex-native catalog and sorts the visible entries by `priority`
- **THEN** the order is `gpt-6-astra`, `gpt-6.1-sol`, `Hole/a`, `http/c`, `vip/b`

#### Scenario: OpenAI-compatible and dashboard lists use the same order

- **GIVEN** the same models
- **WHEN** a client calls `GET /v1/models` or the dashboard loads its model list
- **THEN** the models are listed in that same order
