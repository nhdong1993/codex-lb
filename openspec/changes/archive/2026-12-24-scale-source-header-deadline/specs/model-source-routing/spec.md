## ADDED Requirements

### Requirement: The source header deadline grows with the request body

For a streaming Responses request to a model source, the proxy MUST wait for the source's response headers at most 20 seconds plus one second for each whole MiB (1,048,576 bytes) of the serialized outbound body. That deadline MUST NOT exceed 80 seconds or the source's total budget. On expiry the proxy MUST answer `504` with code `model_source_timeout`, release the source connection, and report the applied deadline in both the error message and the warning log.

The outbound body MUST be serialized once, and the proxy MUST NOT keep its serialized copy while it waits for the first response frame. Chat completions streams MUST NOT be subject to this deadline.

#### Scenario: A small body keeps the 20 second deadline

- **GIVEN** an outbound body smaller than 1 MiB
- **WHEN** the source sends no response headers
- **THEN** the request fails with `504 model_source_timeout` at 20 seconds

#### Scenario: A large body that needs more than 20 seconds succeeds

- **GIVEN** an outbound body of 45,100,000 bytes
- **WHEN** the source sends its response headers after 20 seconds and before 63 seconds
- **THEN** the client receives the source's stream with status `200`
- **AND** the source received the same bytes and headers as before this change

#### Scenario: A large body to a hung source still fails

- **GIVEN** an outbound body of 45,100,000 bytes
- **WHEN** the source sends no response headers
- **THEN** the request fails with `504 model_source_timeout` at 63 seconds
- **AND** the message and the warning log report `63s`

#### Scenario: The deadline has a ceiling

- **GIVEN** an outbound body of 61 MiB
- **WHEN** the source sends no response headers
- **THEN** the request fails at 80 seconds

#### Scenario: The source's total budget is shorter

- **GIVEN** a source with a total budget of 40 seconds and an outbound body of 45,100,000 bytes
- **WHEN** the source sends no response headers
- **THEN** the request fails at 40 seconds and reports `40s`
