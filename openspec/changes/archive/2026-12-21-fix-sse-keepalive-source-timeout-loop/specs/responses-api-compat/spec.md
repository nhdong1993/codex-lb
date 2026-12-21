## ADDED Requirements

### Requirement: SSE keepalives are emitted only for idle upstream gaps

The proxy MUST emit a generated SSE keepalive only when the configured keepalive interval elapses without a result from the stream source. A timeout raised by the source itself, including expiry of a model source's total budget, MUST end the stream through the normal source-error path and MUST NOT be treated as an idle gap.

#### Scenario: Source total budget expires mid-stream

- **GIVEN** a source-routed streaming Responses request that has already delivered an event
- **WHEN** the source raises a timeout because its total budget expired
- **THEN** the stream ends with that error
- **AND** no keepalive frame is emitted for it

#### Scenario: Idle gap still receives keepalives

- **WHEN** the source produces nothing for longer than the keepalive interval and has not failed
- **THEN** the client receives a keepalive frame and the stream continues
