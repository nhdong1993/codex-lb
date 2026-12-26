## MODIFIED Requirements

### Requirement: Model-source reasoning metadata editor

The dashboard MUST let operators configure the reasoning metadata stored on
model-source models without assuming one global effort vocabulary. Each model row of
the create and edit dialogs MUST offer an Auto, On or Off reasoning choice and, for On,
that model's supported-effort list and default effort. Each control's accessible name
MUST identify its model. The model list MUST scroll inside a bounded frame.

Each model MUST take one line, apart from validation messages. The line MUST summarize
reasoning as Auto, Off, or, for On, the matching default effort and the number of
listed efforts, leaving out what is not stored. Activating the summary MUST open that
model's reasoning controls over the list; Escape MUST close them, return focus to the
summary, and leave the dialog open. Edits apply to the form immediately.

Auto MUST store no reasoning keys, so a matching registry model is inherited. Off MUST
store `supports_reasoning: false`. On MUST store `supports_reasoning: true` with the
listed efforts and default. Saving MUST change the reasoning metadata only of rows whose
own reasoning changed.

A pasted row MUST start with the reasoning of the stored model it names or, for
`alias=target`, of its target, even when the target's row was removed or renamed in the
form. Any other new row MUST start with the reasoning every listed row shares, or Auto
when they differ.

#### Scenario: Edit arbitrary supported reasoning efforts

- **GIVEN** a model source model whose `raw_metadata_json` contains
  `supports_reasoning: true`
- **AND** its `supported_reasoning_levels` include values such as `none` or a
  provider-specific slug
- **WHEN** the dashboard opens the model-source edit form
- **THEN** that model's reasoning controls MUST show those effort slugs without dropping
  or rewriting them
- **AND** saving the form MUST write the edited effort list back into that model's
  `supported_reasoning_levels`
- **AND** a level that stays in the list MUST keep its stored `description`.

#### Scenario: Models of one source keep different efforts

- **GIVEN** a model source with model `a` declaring `low, high` and model `b`
  declaring `none, max`
- **WHEN** the operator opens the edit form
- **THEN** each row summarizes its own default and effort count, and its reasoning
  controls show its own efforts
- **AND** changing the efforts of `a` and saving leaves the metadata of `b` unchanged

#### Scenario: Normalize stale defaults during save

- **GIVEN** a model whose default effort is no longer present in its edited
  supported-effort list
- **WHEN** the operator saves the form
- **THEN** the dashboard MUST replace the stale default with one of that model's
  configured supported efforts
- **AND** it MUST NOT leave `default_reasoning_level` pointing at a removed
  value
- **AND** a default that differs from a listed effort only by letter case MUST count
  as present.

#### Scenario: Corrected effort text keeps the default

- **GIVEN** a model declaring `low, max` with default `max`
- **WHEN** the operator mistypes the effort list, restores it to `low, max`, and saves
- **THEN** the default is still `max`
- **AND** the update request carries no model rows

#### Scenario: Seed a first-time reasoning configuration

- **GIVEN** an operator turns reasoning on for a model whose row has no
  supported-effort list
- **WHEN** the dashboard reveals that model's reasoning metadata controls
- **THEN** the form MUST seed an editable default effort list and default value
  so the operator can save a valid initial configuration
- **AND** the operator MUST still be able to replace that seed with arbitrary
  effort slugs before saving.

#### Scenario: Stored values are shown as they are

- **GIVEN** a stored model with `supports_reasoning: true` and no
  `supported_reasoning_levels`, and another with levels but no default
- **WHEN** the operator opens the edit form
- **THEN** the first row's summary is On and its effort list is empty
- **AND** the second row's summary is On with the effort count, and its default is blank

#### Scenario: Alias of a removed model keeps its reasoning

- **GIVEN** a source whose models declare different efforts
- **WHEN** the operator removes model `a` and pastes `alias=a`
- **THEN** the new row has the efforts and default stored on `a`
- **AND** saving keeps the stored level descriptions

#### Scenario: Inactive efforts stay out of the summary

- **GIVEN** a model row that is On with efforts `low, max`
- **WHEN** the operator switches it to Off
- **THEN** its summary is Off and does not name the efforts
- **AND** switching it back to On before saving restores `low, max`
