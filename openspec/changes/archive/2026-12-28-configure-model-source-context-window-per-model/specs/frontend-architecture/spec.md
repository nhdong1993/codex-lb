## ADDED Requirements

### Requirement: Model-source per-model context window editor

The model source create and edit dialogs MUST offer a context window field for each
model ID entered for the source, on the same row as that model's reasoning controls,
one row per model. Each field's accessible name MUST identify its model.

Saving MUST change the stored context window only of models whose own field changed,
and MUST keep every other field of the other models. A cleared field MUST store `null`.
Saving MUST be blocked, with a message naming the model, while a changed field holds
anything other than a whole number from 1 to 2147483647. The rows MUST paginate beyond
25 models without losing edits made on another page, and the dialog MUST NOT overflow
horizontally on desktop, tablet or mobile viewports.

#### Scenario: Models of one source keep different context windows

- **GIVEN** a model source with model `a` storing context window `32768` and model `b`
  storing `4096`
- **WHEN** the operator opens the edit dialog
- **THEN** the row of `a` shows `32768` and the row of `b` shows `4096`
- **AND** changing only the context window of `a` to `65536` and saving sends every
  model, with `a` at `65536` and `b` unchanged in every field

#### Scenario: Reverted context edits change nothing

- **GIVEN** a model storing context window `32768`
- **WHEN** the operator changes it, types `32768` again, and saves
- **THEN** the update request carries no model rows

#### Scenario: Invalid context window blocks saving

- **GIVEN** the operator typed `32,768` into the context window of a model on the second
  page of rows
- **WHEN** the operator saves from the first page
- **THEN** no request is sent and a message names that model
- **AND** a stored value the operator did not change is kept as stored and does not
  block saving

#### Scenario: Context edits on different pages are saved together

- **GIVEN** a model source with 26 models
- **WHEN** the operator changes only the context window of one model on the first page
  and one on the second page, and saves
- **THEN** both values are stored
- **AND** the other 24 models are unchanged
