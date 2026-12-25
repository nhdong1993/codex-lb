## MODIFIED Requirements

### Requirement: Model-source reasoning metadata editor

The dashboard MUST let operators configure the reasoning metadata stored on
model-source models without assuming one global effort vocabulary. The create and
edit dialogs MUST offer the reasoning switch, the supported-effort list, and the
default effort separately for each model ID entered for the source. Each control's
accessible name MUST identify its model.

Saving MUST change the reasoning metadata only of models whose own reasoning
controls were changed. The list MUST paginate beyond 25 models without losing
edits made on another page, and MUST NOT add a second vertical scroll region to
the dialog.

#### Scenario: Edit arbitrary supported reasoning efforts

- **GIVEN** a model source model whose `raw_metadata_json` contains
  `supports_reasoning: true`
- **AND** its `supported_reasoning_levels` include values such as `none` or a
  provider-specific slug
- **WHEN** the dashboard opens the model-source edit form
- **THEN** that model's reasoning controls MUST show those effort slugs without
  dropping or rewriting them
- **AND** saving the form MUST write the edited effort list back into that model's
  `supported_reasoning_levels`
- **AND** a level that stays in the list MUST keep its stored `description`.

#### Scenario: Models of one source keep different efforts

- **GIVEN** a model source with model `a` declaring `low, high` and model `b`
  declaring `none, max`
- **WHEN** the operator opens the edit form
- **THEN** each model's controls show its own efforts and default
- **AND** changing the efforts of `a` and saving leaves the metadata and every other
  field of `b` unchanged

#### Scenario: Reverted reasoning edits change nothing

- **GIVEN** a model with reasoning off
- **WHEN** the operator turns its reasoning on, turns it off again, and saves
- **THEN** the update request carries no model rows

#### Scenario: Edits on different pages are saved together

- **GIVEN** a model source with 26 models
- **WHEN** the operator edits one model on the first page and one on the second page
  and saves
- **THEN** both edits are stored
- **AND** the other 24 models are unchanged

#### Scenario: Normalize stale defaults during save

- **GIVEN** a model whose configured default effort is no longer present in its
  edited supported-effort list
- **WHEN** the operator saves the form
- **THEN** the dashboard MUST replace the stale default with one of that model's
  configured supported efforts
- **AND** it MUST NOT leave `default_reasoning_level` pointing at a removed
  value
- **AND** a default that differs from a listed effort only by letter case MUST count
  as present.

#### Scenario: Seed a first-time reasoning configuration

- **GIVEN** an operator enables reasoning for a model that previously had no
  configured supported-effort list
- **WHEN** the dashboard reveals that model's reasoning metadata controls
- **THEN** the form MUST seed an editable default effort list and default value
  so the operator can save a valid initial configuration
- **AND** the operator MUST still be able to replace that seed with arbitrary
  effort slugs before saving.

#### Scenario: Reasoning enabled without declared efforts

- **GIVEN** a stored model with `supports_reasoning: true` and no
  `supported_reasoning_levels`
- **WHEN** the operator opens the edit form
- **THEN** the model's reasoning switch is on and its effort list is empty

#### Scenario: A removed model does not carry over to the next source

- **GIVEN** the operator enabled reasoning for model `a` in the create form, removed
  `a`, and created the source
- **WHEN** the operator enters `a` again for the next source
- **THEN** its reasoning switch is off
