## ADDED Requirements

### Requirement: Source models are listed after subscription models

Model catalogs served to clients and to the dashboard model list MUST place OpenAI-compatible source models after subscription-backed models, ordered alphabetically by model slug without regard to case. In the Codex-native catalog every source model entry MUST carry a `priority` greater than that of every subscription-backed entry, increasing in the same alphabetical order, because Codex clients sort by `priority`. Subscription-backed entries MUST keep their upstream `priority`. When two enabled sources expose the same slug, the ordering MUST NOT change which source's entry is listed.

#### Scenario: Codex client lists source models last

- **GIVEN** a subscription model with upstream priority 9 and enabled Responses-capable sources exposing `vip/b`, `Hole/a` and `http/c`
- **WHEN** a client reads the Codex-native catalog and sorts entries by `priority`
- **THEN** the subscription model comes first, followed by `Hole/a`, `http/c`, `vip/b`

#### Scenario: OpenAI-compatible and dashboard lists use the same order

- **GIVEN** the same models
- **WHEN** a client calls `GET /v1/models` or the dashboard loads its model list
- **THEN** the subscription model comes before the source models and the source models are in alphabetical order
