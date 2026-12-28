## ADDED Requirements

### Requirement: Dashboard edits the context window per model row

The create and edit source forms SHALL show a Context window input on every model row instead of one source-wide Context Window field. The edit form MUST load each row with that model's stored context window. Saving MUST send each row's own value: a whole decimal number from 1 to 2147483647 is saved as that number, and a blank row is saved as `null`. The form MUST refuse any other text (for example `0`, `2147483648`, `32,768`, `1e5` or `128k`), report the error on that row, and MUST NOT submit; a failed Save MUST clear the model filter so the row error is visible. Changing only one row's context window MUST update the saved models while every other model keeps its stored value, and retyping an equivalent number MUST NOT count as a change.

A row added with the Add button MUST start with the context window every row has in common when all rows hold the same valid number, and blank otherwise. A bulk-pasted entry MUST start with the stored context window of the model it matches by public ID, else of the row or model named by its upstream target, else the shared value, else blank. The value shown in the row is the value that is saved; saving MUST NOT replace it with a stored or shared value. A bulk paste that adds no row MUST keep the rows being filled in. This replaces the source-wide context window that rows added in the edit form previously received.

While at least one enabled row has a blank context window, the form SHALL show one note stating that a blank value sets no override for that model, that the model's metadata decides first, then a matching registry model, then the default context window in tokens. Disabled rows MUST NOT trigger the note.

#### Scenario: Each model keeps its own context window

- **GIVEN** a source whose models `m0`, `m1` and disabled `m2` store 131072, 256000 and 500000
- **WHEN** an operator opens the edit form, changes only `m1` to 272000 and saves
- **THEN** the update sends `m0` with 131072, `m1` with 272000 and `m2` with 500000

#### Scenario: Clearing a row saves null

- **WHEN** an operator clears the context window of `m0` and saves
- **THEN** the update sends `m0` with a `null` context window and leaves the other models unchanged

#### Scenario: Invalid text is refused on its row

- **WHEN** an operator enters `32,768` in a row hidden by the model filter and saves
- **THEN** the form does not submit, the filter is cleared and the row shows the error

#### Scenario: A pasted alias starts from the model it targets

- **GIVEN** an operator removed the row for `m0`, which stores 131072
- **WHEN** the operator pastes `alias=m0`
- **THEN** the new `alias` row shows 131072
- **AND** clearing that value before saving sends `alias` with a `null` context window
