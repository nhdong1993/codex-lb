## ADDED Requirements

### Requirement: API keys have a separate image-model policy

Each API key MUST have an image-model policy that is independent of its regular allowed models. The API MUST expose it as `allowedImageModels` in create and update requests and in every API key response: `null` allows every image model, a non-empty list allows exactly those names, and `[]` allows none. Each submitted name MUST be an admitted image model name; any other string MUST return HTTP 400. A value that is not a list of strings MUST be refused with the dashboard's HTTP 422 validation error, as for `allowedModels`. A refused request MUST change nothing.

A key without a policy of its own MUST use the image names in its stored `allowed_models`, and MUST allow every image model when that list has none. An explicit policy, including an explicit `null`, MUST take precedence over those names. A stored policy that cannot be read MUST allow no image model.

In API key responses, `allowedModels` MUST NOT contain image names, except when the stored list has nothing else. In that case it MUST be returned unchanged, and the key MUST continue to deny regular models.

An update that sends only `allowedModels` without any image name MUST NOT change the effective image policy. An update that sends only `allowedImageModels` MUST NOT change the stored `allowed_models`. An `allowedModels` value that contains image names MUST be stored as given.

`enforcedModel` MUST be checked against the image policy when it is an image model, and against `allowedModels` otherwise. Updates that carry `allowedModels`, `allowedImageModels` or `enforcedModel` MUST be serialized per key from the first read to the commit, on SQLite and PostgreSQL.

#### Scenario: Default allows every image model

- **GIVEN** a key whose stored `allowed_models` is absent or lists only regular models, and that has no image policy
- **WHEN** the key is read
- **THEN** `allowedImageModels` is `null`

#### Scenario: Existing image names stay in force

- **GIVEN** a key that stores `["gpt-5.6-luna", "gpt-image-2"]` and has no image policy
- **WHEN** the key is read
- **THEN** `allowedModels` is `["gpt-5.6-luna"]` and `allowedImageModels` is `["gpt-image-2"]`
- **WHEN** an operator changes only the regular models
- **THEN** `allowedImageModels` is still `["gpt-image-2"]`

#### Scenario: Explicit policy survives an external rewrite

- **GIVEN** a key with an explicit image policy
- **WHEN** another writer replaces its stored `allowed_models`, with or without image names
- **THEN** the explicit image policy stays in force

#### Scenario: Concurrent edits cannot undo a restriction

- **WHEN** one update sets `allowedImageModels` to `[]` while another clears the regular models of the same key
- **THEN** the key ends with no allowed image model
- **WHEN** one update enforces an image model while another restricts images to a different model
- **THEN** the second update to commit is rejected with HTTP 400

### Requirement: Dashboard edits the image-model policy separately

The API key create and edit dialogs MUST offer a control for allowed image models, separate from the regular model picker, with every image model as the default and a choice that turns the Images API off. Its wording MUST name the Images API, because the built-in `image_generation` tool is not covered. The regular picker MUST NOT offer image models. The model filter of a usage limit MUST offer both.

The edit dialog MUST send `allowedModels` and `allowedImageModels` only when the respective selection changed. The API key table and detail MUST show an image policy that is restricted or off, and MUST NOT describe a list of image names only as unrestricted regular access.

When a response to a request that carried `allowedImageModels` does not contain the field, the backend predates it: an update MUST be reported as failed, and a creation MUST still show the new key once together with a warning in place of the success message.

#### Scenario: Create a key with images turned off

- **WHEN** an operator creates a key and turns the Images API off
- **THEN** the request carries `allowedImageModels: []` and reopening the key shows the Images API as off

#### Scenario: Rename keeps both policies untouched

- **WHEN** an operator changes only the name of a key
- **THEN** the request carries neither `allowedModels` nor `allowedImageModels`

#### Scenario: An older replica answers

- **WHEN** a create request with an image policy is answered without `allowedImageModels`
- **THEN** the new key is shown once and a warning says that the image policy was not applied
- **AND** no success message is shown

## MODIFIED Requirements

### Requirement: API-key model picker includes supported image models

The dashboard `GET /api/models` endpoint MUST include every known supported Images ID, as defined by the adapter's known-model set, even when the subscription catalog omits them or is empty. The known IDs are `gpt-image-2.6-sunburst`, `gpt-image-2.6-flare`, `gpt-image-2.5-sunburst`, `gpt-image-2.5-flare`, `gpt-image-2`, `gpt-image-1.5`, `gpt-image-1` and `gpt-image-1-mini`.

Each ID MUST occur once across subscription, adapter and enabled source entries. On a collision, the public subscription entry MUST keep its metadata. Adapter-provided image entries MUST have `imageOnly=true`, `sourceOnly=false`, `supportedReasoningEfforts=[]` and `defaultReasoningEffort=null`. Names that are admitted only by pattern are not listed.

The API-key create and edit dialogs MUST allow selecting these IDs in the image-model control, saving them in `allowedImageModels`, and restoring the saved selection when reopened. The Automations model picker MUST exclude image-only adapter entries while continuing to offer eligible subscription models.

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

- **WHEN** an operator creates an API key selecting `gpt-image-2` in the image-model control
- **THEN** the saved key has `allowedImageModels: ["gpt-image-2"]`
- **AND** reopening the edit dialog restores that selection
- **WHEN** the operator replaces the selection with `gpt-image-1-mini` and saves
- **THEN** reopening the edit dialog shows the updated selection

#### Scenario: Create and update a GPT Image 2.5 restricted key

- **WHEN** an operator creates a key selecting `gpt-image-2.5-sunburst`
- **THEN** saving and reopening preserves that exact image-model selection
- **WHEN** the operator replaces the selection with `gpt-image-2.5-flare`
- **THEN** saving and reopening preserves Flare without substituting Sunburst or `gpt-image-2`

#### Scenario: Automation picker excludes image-only models

- **GIVEN** the dashboard model response includes subscription, source-only and image-only entries
- **WHEN** an operator opens the Automations model picker
- **THEN** eligible subscription models are selectable
- **AND** image-only and source-only entries are not offered
