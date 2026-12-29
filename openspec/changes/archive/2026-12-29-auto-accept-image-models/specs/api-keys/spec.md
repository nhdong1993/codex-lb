## MODIFIED Requirements

### Requirement: API-key model picker includes supported image models

The dashboard `GET /api/models` endpoint MUST include every known supported Images ID, as defined by the adapter's known-model set, even when the subscription catalog omits them or is empty. The known IDs are `gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`, `gpt-image-2.5-sunburst`, `gpt-image-2.5-flare`, `gpt-image-2`, `gpt-image-1.5`, `gpt-image-1` and `gpt-image-1-mini`.

Each ID MUST occur once across subscription, adapter and enabled source entries. On a collision, the public subscription entry MUST keep its metadata. Adapter-provided image entries MUST have `imageOnly=true`, `sourceOnly=false`, `supportedReasoningEfforts=[]` and `defaultReasoningEffort=null`. Names that are admitted only by pattern are not listed.

The API-key create and edit dialogs MUST allow selecting these IDs, saving them in `allowedModels`, and restoring the saved selection when reopened. The Automations model picker MUST exclude image-only adapter entries while continuing to offer eligible subscription models.

#### Scenario: Images remain selectable across registry states

- **GIVEN** a bootstrap, refreshed or empty subscription catalog that omits image models
- **WHEN** the dashboard requests `GET /api/models`
- **THEN** all eight known Images model IDs appear alongside eligible subscription and source entries
- **AND** adapter-provided image entries advertise no reasoning efforts

#### Scenario: Duplicate image IDs appear once

- **GIVEN** a known image ID, for example `gpt-image-2.6-sunburst`, also occurs in the subscription catalog or an enabled model source
- **WHEN** the dashboard requests `GET /api/models`
- **THEN** the ID appears exactly once
- **AND** an existing public subscription entry keeps its metadata

#### Scenario: Create and update an image-restricted key

- **WHEN** an operator creates an API key selecting `gpt-image-2` in the allowed-models picker
- **THEN** the saved key has `allowedModels: ["gpt-image-2"]`
- **AND** reopening the edit dialog restores that selection
- **WHEN** the operator replaces the selection with `gpt-image-1-mini` and saves
- **THEN** reopening the edit dialog shows the updated selection

#### Scenario: Create and update a GPT Image 2.5 restricted key

- **WHEN** an operator creates a key selecting `gpt-image-2.5-sunburst`
- **THEN** saving and reopening preserves that exact allowed-model selection
- **WHEN** the operator replaces the selection with `gpt-image-2.5-flare`
- **THEN** saving and reopening preserves Flare without substituting Sunburst or `gpt-image-2`

#### Scenario: Automation picker excludes image-only models

- **GIVEN** the dashboard model response includes subscription, source-only and image-only entries
- **WHEN** an operator opens the Automations model picker
- **THEN** eligible subscription models are selectable
- **AND** image-only and source-only entries are not offered
