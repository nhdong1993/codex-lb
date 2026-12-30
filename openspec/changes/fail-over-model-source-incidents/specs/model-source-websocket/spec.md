## MODIFIED Requirements

### Requirement: Source ownership is durable before event delivery

All response, item, call, encrypted and hosted-resource references introduced by source output MUST be recorded before their containing event is delivered, within the exact client-key/public-model/source-revision scope. Conflicting, unavailable or invalidated owners MUST fail closed, except where `model-source-routing` lets another source or revision continue the conversation from a projected transcript. Changing transport or HA replica alone MUST NOT authorize another source/credential. Publication failure MUST withhold the affected output, terminate the attempt and prohibit replay. Reconnection MUST NOT silently remove an anchor or reconstruct missing connection-local history.

#### Scenario: A reconnect reaches a different replica
- **WHEN** a continuation uses an ID delivered by a source on another replica
- **THEN** it resolves only to the recorded eligible owner
- **AND** missing upstream state returns a safe continuity error without cross-source retry

#### Scenario: A provider reports a stale response anchor
- **WHEN** the selected provider reports a recognized missing previous response after reconnect
- **THEN** the Codex-native route exposes sanitized `previous_response_not_found` and the public route exposes `stream_incomplete`
- **AND** neither envelope reveals the raw provider message, missing anchor or endpoint

#### Scenario: Ownership publication fails
- **WHEN** persistence fails before an output reference is delivered
- **THEN** that event is withheld, attempt cleanup completes and no other source receives a replay

#### Scenario: A reconnected session continues after source reconfiguration
- **GIVEN** a source's token, endpoint or upstream-model mapping changed after it served earlier turns of a conversation
- **WHEN** a socket bound to the earlier revision receives another create
- **THEN** that create MUST still receive the reconnect-required turn error and MUST NOT be forwarded
- **AND WHEN** the client reconnects and sends a create carrying the full input without `previous_response_id`
- **THEN** the source MUST receive the projected input defined by `model-source-routing`, and earlier-revision anchors MUST still fail closed

#### Scenario: A reconnected session continues after its model moved to another source
- **GIVEN** source A served earlier turns of a conversation and the model has since moved to source B
- **WHEN** the client reconnects and sends a create carrying the full input without `previous_response_id`
- **THEN** B MUST receive the projected input defined by `model-source-routing`, and anchors owned by A MUST still fail closed

### Requirement: Reused connections preserve source identity and recheck permission

Every create MUST recheck current key policy, source enablement/capability and transport identity. A session MUST NOT reuse its upstream for a changed source, credential revision, public model or upstream model. A required identity or source/subscription backend change MUST return a reconnect-required turn error without forwarding through the existing connection. A bridged session MAY instead move to another permitted source of the same public model when its own source fails, as defined by "HTTP-only streaming sources are served to WebSocket clients through an HTTP/SSE bridge"; a disabled source or changed credential still requires a reconnect. Already admitted work MUST retain its cleanup/settlement owner.

#### Scenario: A credential rotates between turns
- **WHEN** the source credential changes after a completed turn and another create arrives
- **THEN** the old socket receives no new request and the client receives a reconnect or continuity error as applicable

### Requirement: Source WebSocket attempts preserve settlement and safe retry boundaries

Source admission MUST precede quota reservation. Each attempt MUST settle or release exactly once and produce one source-attributed log. Existing source usage policy MUST apply: successful limited-key responses without usage settle an estimate; cancellation after content delivery follows the existing estimate policy; pre-content cancellation and failure/truncated responses release. A turn that is not bound to a native session MAY try at most five distinct eligible sources, for a proven pre-send connection failure or eligible handshake rejection and, when bridged, under the HTTP retry rules. After send begins, ambiguous delivery MUST NOT cause automatic replay, except the bridged retry after a header or first-frame deadline and the single replay of a bridged turn that failed before any event was handed to the client, as defined by the HTTP retry rules and by "Bridged turns replay one pre-content source failure". Continuations of a native session MUST NOT switch sources. Prior settlement/admission release MUST finish before cooldown writes or another reservation. A source WebSocket MUST retain transport-level keepalive pings without treating a delayed pong as a response-stream failure; first-frame, stream-idle and total-turn deadlines remain authoritative bounds for stalled work.

#### Scenario: Admission changes during effective-policy lookup
- **WHEN** another request fills a portable initial request's selected source while its effective policy is being checked
- **THEN** preparation MUST retry another eligible candidate within the original deadline and revalidate that candidate's effective policy before reservation
- **AND** a continuation whose owner is only saturated MUST NOT switch sources

#### Scenario: A reservation heartbeat encounters a transient database error
- **WHEN** a reservation touch fails transiently during an active generation
- **THEN** later heartbeat intervals MUST retry the touch or terminate the generation with owned cleanup
- **AND** a single failed touch MUST NOT silently stop refresh for the rest of the generation

#### Scenario: Disconnect occurs during an uncertain send
- **WHEN** transmission of `response.create` has begun and the upstream disconnects without a response
- **THEN** the attempt is finalized and no source receives an automatic replay

#### Scenario: A limited-key client leaves after receiving content
- **WHEN** the client disconnects after content delivery and usable terminal usage is absent
- **THEN** existing source estimation/settlement applies once and all admission claims are released

#### Scenario: A usage-bearing terminal is withheld before any delivery
- **WHEN** the client disconnects while a successful terminal with reported usage is waiting for ownership publication or a downstream write lock and no content has been handed to the client transport
- **THEN** the native attempt MUST release its reservation without charging the withheld usage
- **AND** a successful terminal already handed to the transport MUST retain successful settlement

#### Scenario: A connection retry selects a source with a longer timeout
- **WHEN** a portable generation retries a proved pre-send connection failure against an eligible source with a longer timeout
- **THEN** its deadline MUST NOT exceed the earliest source/request deadline already applied to that generation

#### Scenario: A disconnect races terminal delivery
- **WHEN** the client disconnects while a known failure terminal is being published or sent
- **THEN** the attempt releases its reservation even if earlier content or usage was observed
- **AND** a successful terminal handed to the downstream transport retains successful settlement, including warmup input estimation, while a terminal withheld by ownership persistence does not count as delivered

#### Scenario: A terminal send times out after delivery
- **WHEN** a terminal has been handed to the downstream transport and that send later times out or disconnects
- **THEN** the observed terminal retains its accounting result and the session closes without emitting a contradictory second terminal error

#### Scenario: Retry preparation stalls
- **WHEN** source preparation stalls after a pre-send connection failure
- **THEN** the original request deadline bounds the retry preparation and timeout does not reset that deadline

#### Scenario: Provider delays pong while response work is active

- **WHEN** an opted-in source delays its WebSocket pong beyond the transport library's default heartbeat interval while response events remain within the configured first-frame, stream-idle and total-turn deadlines
- **THEN** the proxy MUST keep the source connection available for the response and MUST NOT report `model_source_stream_truncated` solely because the pong was delayed

#### Scenario: Response deadlines still bound a silent source

- **WHEN** a source sends no response event within the configured first-frame or stream-idle deadline
- **THEN** the proxy MUST close the source connection and return its existing timeout error with exactly-once settlement

### Requirement: HTTP-only streaming sources are served to WebSocket clients through an HTTP/SSE bridge

On both public Responses WebSocket route families and their trailing-slash equivalents, a source turn whose eligible candidates include no source declaring native Responses WebSocket support SHALL be served by issuing one streaming HTTP Responses request per turn to an eligible enabled streaming Responses source. When any eligible candidate declares native support, the native source session MUST be used as before. When the selected model has no eligible streaming Responses source, an unbound turn MUST keep failing with `model_source_requires_http_transport` after upgrade. A socket bound to a bridged session MUST keep its public model and bridged mode, and MUST keep its source while that source is available. When that source is cooling, demoted after a hang, or fails the turn under the HTTP retry rules, the turn MUST move to another permitted source that can continue the conversation, and the session MUST then stay bound to that source and continue from the projected transcript. Sources added or removed during a turn MUST NOT relax its ownership and repeat checks. Any other change of source, source revision or model MUST yield the existing `websocket_reconnect_required` error. Source authorization, assignments, aliases, overrides, ownership validation, subscription-anchor precedence, security routing, admission, quota reservation, request budgets and cleanup MUST be the same as for native source sessions.

The bridged HTTP request MUST NOT carry `type`, `generate` or a client-supplied `previous_response_id`, and MUST request streaming. Source SSE events of type `error` or `response.*` MUST be relayed to the client as WebSocket JSON text messages in source order, after model-identity restoration and durable ownership publication. Provider failure events MUST be sanitized as on native source sessions. SSE comments, `[DONE]` and other typed events MUST be dropped. Unparseable event data, events without a string type and events carrying `stream_id` MUST fail the turn with `model_source_invalid_event`. A body that ends before a terminal event MUST fail with `model_source_stream_truncated`. A source HTTP error before the stream MUST be delivered as a WebSocket `error` event carrying the HTTP route's redacted error envelope and status. When no replacement source is selectable, the last source error MUST be returned instead of a busy or ownership error. A turn deadline that expires while the source request is opening MUST fail with 504 `model_source_timeout` after the request is closed, and MUST NOT be retried or replayed. The source HTTP response MUST be closed before the turn's admission is released. Request logs MUST record `transport=websocket` and `upstream_transport=openai_compatible_http`.

#### Scenario: A source-only key uses an HTTP-only source over WebSocket
- **GIVEN** a source-only key permitted to a streaming Responses model whose only source lacks native WebSocket support
- **WHEN** the client upgrades and sends `response.create` for that model
- **THEN** the upgrade is accepted, the source receives one streaming HTTP Responses request without `type`, `generate` or `previous_response_id`
- **AND** the client receives the source's `response.*` events in order with the public model identity
- **AND** the request log records `transport=websocket` and `upstream_transport=openai_compatible_http` and the reservation is settled once

#### Scenario: A non-streaming source still requires HTTP
- **GIVEN** a mixed key and a Responses source model without streaming support, which is not in the subscription model registry
- **WHEN** the client sends `response.create` for that model after the upgrade
- **THEN** the turn fails with `model_source_requires_http_transport` and no source request or reservation is made

#### Scenario: Native support is preferred
- **WHEN** an eligible candidate for the requested model declares native Responses WebSocket support
- **THEN** the turn uses the native source session and no bridged HTTP request is made

#### Scenario: A vendor event is not relayed
- **WHEN** the source stream contains a `codex.rate_limits` event or an SSE comment
- **THEN** the client does not receive it and the turn continues

#### Scenario: The source rejects the request before streaming
- **WHEN** the source answers the bridged HTTP request with status 429 or 5xx before any event
- **THEN** the client receives a WebSocket `error` event with that status and the redacted HTTP envelope
- **AND** the reservation is released and no subscription account receives the turn

#### Scenario: The only source rejects a portable first turn
- **GIVEN** one eligible HTTP-only streaming source for the model
- **WHEN** it answers a portable first bridged turn with status 429
- **THEN** the client receives that 429 envelope rather than `model_source_busy`, and the reservation is released once

#### Scenario: The turn deadline expires while the source request opens
- **WHEN** the remaining turn budget runs out before the source returns headers or its first event
- **THEN** the client receives 504 `model_source_timeout`, the request log records that timeout rather than a client departure, and no other source receives the turn

#### Scenario: The client leaves during a bridged turn
- **WHEN** the client disconnects while the source is streaming
- **THEN** the source HTTP response is closed before admission is released and the turn settles with the existing cancellation policy

#### Scenario: A bridged session outlives its source

- **GIVEN** a bridged session whose earlier turns were answered by source A, and source B offers the same model to the key
- **WHEN** A answers the next turn with 503 or sends no headers before its deadline
- **THEN** the client receives B's answer on the same socket, B receives no item ID or encrypted content of A, and later turns go to B

#### Scenario: The session's source is already resting

- **WHEN** a turn begins while the bound source is cooling or demoted and another source can continue the conversation
- **THEN** the turn goes to the other source without waiting for the failing one
- **AND** it stays when the overrides of either source replace the input or change `generate`

### Requirement: Bridged turns replay one pre-content source failure

The first attempt of a WebSocket turn bridged to an HTTP/SSE source MUST hold back every event until its first visible output. Held-back events are the lifecycle prefix and output-free events. The lifecycle prefix is `response.created`, `response.in_progress` and `response.queued` events whose `response.output` is absent or empty, and `response.metadata` events carrying no fields other than `type`, `metadata`, `headers`, `response_id` and `sequence_number`. Output-free events are: `response.output_item.added` and `response.output_item.done` whose item `type` is `reasoning`; every `response.reasoning_summary_part.*`, `response.reasoning_summary_text.*` and `response.reasoning_text.*` event; and, while all text of an assistant `message` is empty after trimming whitespace, `response.output_item.added` and `response.output_item.done` of that `message`, `response.content_part.added` and `response.content_part.done` with empty text, and `response.output_text.delta`, `response.output_text.done`, `response.refusal.delta` and `response.refusal.done` with empty text. Every other `error` or `response.*` event, including an unknown event type, is visible output. A held-back event MUST NOT be published to source ownership or handed to the client. When visible output arrives, or when the held-back events exceed the existing 2 MiB withheld-bytes bound, the held-back events MUST be published and delivered first, in source order, the attempt MUST no longer be replayable, and the turn MUST continue as before. A terminal observed while held-back events are being delivered MUST NOT count as handed off until that terminal itself is handed to the client transport. While events are held back, after the source response has delivered its first body bytes, a source body that resets or ends without a terminal event, or a failure terminal whose sanitized upstream error code is `server_is_overloaded`, MUST finalize the attempt as failed (closed response, released reservation and admission, one request log) without delivering its events, and MUST re-send the turn once. The replacement MUST go to another permitted source that has not failed in this turn, when fewer than five sources were tried, the failed body declared no provider-executed tool, and one can repeat the turn from a portable transcript without changing its operation; every later attempt of the turn MUST keep that restriction. Otherwise it MUST go to the same source, even while that source is demoted, source revision and public model with the same reconstructed request body, and MUST NOT go to a source that failed earlier in the turn. A `response.completed` terminal that arrives while every earlier event of the attempt is still held back, and whose `response.output` holds only reasoning items and assistant messages without non-empty text or refusal, is an empty completion: the attempt MUST be finalized as a success that settles its reported usage, or the existing estimate when a limited key lacks reported usage, with `error_code = model_source_empty_completion` on its request log and an `inconclusive` trial result, MUST NOT be published to source ownership or kept as a continuable transcript, MUST NOT deliver any of its events, and the turn MUST be re-sent once like a replayable failure. A `response.incomplete` terminal MUST release the held-back events and MUST NOT be replayed. The replacement MUST be prepared through regular turn preparation bound to the session identity; when preparation for the same source yields a different effective request body, the replacement MUST be discarded without a request log and the original failure returned. The replacement MUST take a fresh admission claim and reservation, MUST remain bounded by the original turn deadline, and MUST relay its events without holding them back or being replayed again. A `2xx` source response whose body fails before its first chunk MUST keep the existing open-failure handling. No replay MAY occur after any event of the attempt was handed to the client, for any other failure code or error class, for native source sessions, warmups, timeouts, client disconnect, ownership or settlement failure, or while the server drains. When the replacement cannot be prepared, the client MUST receive the original failure as a WebSocket `error` event, which is `model_source_empty_completion` with status 502 for an empty completion; a replacement whose reservation is refused MUST be finalized and reported like any refused turn.

#### Scenario: A reset before content is replayed invisibly
- **GIVEN** a bridged session whose source sends `response.created`, `response.in_progress` and `response.metadata` and then resets the connection
- **WHEN** the source answers the replayed request with a complete response
- **THEN** the client receives only the replacement's events, including exactly one `response.created`
- **AND** the source received two identical request bodies, the request log has an error row with `model_source_stream_truncated` followed by a success row, and the first reservation is released while the second is settled

#### Scenario: An overloaded failure before content is replayed
- **WHEN** the first attempt's source stream sends `response.created` followed by `response.failed` with error code `server_is_overloaded`
- **THEN** the client does not receive that failure, the turn is re-sent once, and the first row records `upstream_error_code = server_is_overloaded`

#### Scenario: A reset during reasoning is replayed
- **WHEN** the first attempt's source stream sends `response.created` and a reasoning item and then resets the connection
- **THEN** the client receives only the replacement's events and the first row stores `failure_detail = source_bridge events=created,output_item handed_off=none replay=eligible`

#### Scenario: A failure after content is not replayed
- **WHEN** the source resets the connection after a non-empty `response.output_text.delta` was relayed
- **THEN** the client receives `model_source_stream_truncated` and the source receives no second request

#### Scenario: Other failure codes are not replayed
- **WHEN** the first attempt fails before content with a failure terminal whose code is `server_error`
- **THEN** the client receives the held-back events followed by the sanitized failure, and no replay occurs

#### Scenario: The replacement fails too
- **WHEN** both the first attempt and its replacement reset before content
- **THEN** the client receives the replacement's `response.created` and `model_source_stream_truncated`, the source receives exactly two requests, and both rows are errors with released reservations

#### Scenario: The replacement cannot be admitted
- **WHEN** the first attempt resets before content and the bound source has no free admission for the replacement
- **THEN** the client receives the original `model_source_stream_truncated` error and only the first attempt is logged

#### Scenario: Refreshed policy changes the replacement body
- **WHEN** the first attempt resets before content and the source's request overrides changed after it was dispatched
- **THEN** no second request is sent and the client receives the original `model_source_stream_truncated` error

#### Scenario: An outsized prefix is relayed
- **WHEN** the held-back events exceed the withheld-bytes bound and the source then resets
- **THEN** the client has received those events in order followed by `model_source_stream_truncated`, and no replay occurs

#### Scenario: An empty completion is replayed invisibly and charged
- **GIVEN** a bridged session whose source sends `response.created`, a reasoning item, an assistant `message` whose only text is `""`, and `response.completed` with usage of 11 input and 5 output tokens
- **WHEN** the source answers the replayed request with a message whose text is `done`
- **THEN** the client receives only the replacement's events, including exactly one `response.created`, and the source received two identical request bodies
- **AND** the request log has a `success` row with `error_code = model_source_empty_completion`, 11 input and 5 output tokens, followed by a `success` row without an error code, and both reservations are settled

#### Scenario: Reasoning followed by visible output is delivered in order
- **WHEN** the first attempt sends a reasoning item and then a non-empty text delta or a function call item
- **THEN** the client receives the reasoning item before that output, in source order, and no replay occurs

#### Scenario: A completion that carries its answer only in the envelope is delivered
- **WHEN** the first attempt sends `response.created` and then `response.completed` whose `response.output` holds a message with text `done`, without any output-item events
- **THEN** the client receives both events and the source receives one request

#### Scenario: An incomplete answer after reasoning is not replayed
- **WHEN** the first attempt sends a reasoning item and then `response.incomplete`
- **THEN** the client receives those events unchanged and the source receives one request

#### Scenario: The replacement completes empty too
- **WHEN** both the first attempt and its replacement complete empty
- **THEN** the client receives the replacement's events unchanged, the source receives exactly two requests, and only the first row carries `model_source_empty_completion`

#### Scenario: An empty completion whose replacement cannot be admitted
- **WHEN** the first attempt completes empty and the bound source has no free admission for the replacement
- **THEN** the client receives the WebSocket error `model_source_empty_completion` and only the first attempt is logged, as a success with its usage

#### Scenario: Another source answers the replay

- **GIVEN** two permitted sources of the model
- **WHEN** the session's source resets, reports `server_is_overloaded` or completes empty before content
- **THEN** the other source receives the replay and the client sees only its events

#### Scenario: The replay does not go back

- **WHEN** source A refuses a turn, source B opens it and then resets before content, and A's cooldown has ended
- **THEN** the replay goes to B, not to A
