## ADDED Requirements

### Requirement: Source-routed chat completion streams are live for every API key

For streaming chat completions served by an OpenAI-compatible model source, the proxy SHALL relay each complete SSE event as it arrives for every API key, including keys with token or cost limits. While the source is silent it SHALL emit SSE comment keepalives at the configured interval, never inside an event. The stream MUST end at the source's `[DONE]` even when the source keeps its body open.

#### Scenario: Limited key receives content while the source is still generating

- **GIVEN** an API key with a token limit and a source that emits a content chunk and then goes silent
- **WHEN** the key streams a chat completion routed to that source
- **THEN** the client receives the content chunk and then keepalive comments while the source is silent
- **AND** every source event reaches the client whole and with its fields unchanged, even when the source paused in the middle of it

### Requirement: A slow source chat open does not leave the client without bytes

When a chat source has not sent its response headers within 30 seconds, the proxy MUST start the client's `200` event stream and keep it alive while the source opens. A client that leaves meanwhile MUST cancel the open and release the source connection.

#### Scenario: Source withholds its headers while it reasons

- **GIVEN** a source that sends its response headers only with its first token
- **WHEN** 30 seconds pass without them
- **THEN** the client receives a `200` event stream with keepalive comments, followed by the source's events

### Requirement: Late source chat failures are reported in the stream

A source rejection whose response was read before the client's `200` is sent MUST keep its HTTP status. Once the `200` is sent, a source failure -- a late rejection, a lost connection, an `error` event, an empty stream for a limited key -- MUST be reported as one error chunk followed by `data: [DONE]`, after which the stream ends. The request log MUST record the failure.

#### Scenario: Source rejects the request after the stream started

- **GIVEN** a client stream that started before the source answered
- **WHEN** the source answers `429`
- **THEN** the client receives the error envelope as an error chunk followed by `data: [DONE]`
- **AND** the reservation is released and the request log records the error and the upstream status

### Requirement: Limited-key source chat streams settle once the stream ends

As a scoped exception to failing closed on missing source `usage`, a limited key's streaming chat reservation SHALL be finalized from the source's `usage` when the stream completed with it. Without `usage`, or when the client left early, it MUST be finalized at the reported `usage`, else at the source-routed Responses estimate, only if generated content (text, reasoning, refusal or tool-call data) was handed to the client. Otherwise, and whenever the source failed, it MUST be released.

#### Scenario: Client leaves after content was delivered

- **WHEN** a limited key disconnects after receiving a content chunk and before the source reported `usage`
- **THEN** the reservation is finalized at the estimate and the request log records `cancelled`

#### Scenario: Client leaves before content was delivered

- **WHEN** a limited key disconnects after receiving only the role chunk or keepalives
- **THEN** the reservation is released and the request log records `cancelled`

#### Scenario: Source breaks off without usage

- **WHEN** a source ends its stream after content without a finish reason, `[DONE]` or `usage`
- **THEN** the client receives an error chunk, the reservation is released and the request log records `error model_source_stream_truncated`

#### Scenario: Source completes without usage or content

- **WHEN** a source ends its stream with a stop chunk and no `usage` and no content
- **THEN** the reservation is released and the request log records `error usage_unavailable`

## MODIFIED Requirements

### Requirement: Disconnect cleanup settles source-chat reservations

When a source-chat request is cancelled or its streaming body is closed, the proxy MUST close the upstream iterator, settle or release its API-key reservation, and write or explicitly abort the source request-log row despite repeated cancellation delivery. The reservation MUST be released unless it belongs to a limited key that was handed generated content.

#### Scenario: Client disconnects during source stream

- **WHEN** the downstream client disconnects before source-stream completion and before generated content was handed to it
- **THEN** the reservation is released and the source request is logged as an aborted/error request.
