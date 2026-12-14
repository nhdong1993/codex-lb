## MODIFIED Requirements

### Requirement: Source sessions implement a bounded sequential Responses profile

A source session SHALL support JSON text `response.create`, normal response events, tool-result continuation and `generate:false`. It MUST process at most one generation at a time, queue at most one later create, and reject excess creates without a reservation. Named `stream_id`, steering and application cancellation events MUST be rejected explicitly without changing an active turn, except `response.interrupt` without `stream_id`, which MUST NOT be rejected, queued, forwarded upstream or billed. When its `response_id` equals the `response.id` of the latest `response.created` event handed to the client for the active non-warmup generation, no earlier `response.interrupt` for that generation was acknowledged, and the generation has not handed off a terminal event, finished or passed its deadline, the session MUST send exactly one `{"type":"response.interrupt.accepted","response_id":<id>}` text event before that generation's terminal event and MUST let the generation continue to its own terminal event and settlement. Any other `response.interrupt` MUST be ignored without a client event. A transport failure while sending the acknowledgement MUST close the session like a downstream disconnect; downstream disconnect SHALL cancel the session. HTTP-only envelope fields MUST NOT be sent upstream, and unsupported background execution MUST be rejected. Malformed, binary or oversized input and slow consumers MUST have bounded error/cleanup behavior. Idle sockets MUST NOT hold inference admission or quota reservations.

Queued work MUST hold no inference admission/reservation, MUST include queue time in its request deadline and MUST revalidate policy and identity at dequeue. Errors for rejected input MUST NOT reference or finalize an unrelated active generation. A successful no-generation warmup forwarded to a native source session MUST settle reported usage when present, or an input estimate with zero estimated output when absent; its reservation MUST use that no-output budget. A bridged warmup MUST instead follow the local-warmup requirement: no reservation, settlement, provider request or request-log row. Estimated usage MUST NOT be recorded as observed upstream usage. Warmup classification MUST use the final effective payload, and unexpected generated output from a native source MUST be withheld and treated as an invalid upstream response.

Every source-bound client message MUST use the same maximum of 16 MiB measured from its original UTF-8 JSON text, including the first create. Oversized creates MUST be rejected with `invalid_request_error` before inference admission, quota reservation or provider dispatch. A rejected initial create MUST leave the socket available for corrected input. Subscription-bound messages MUST retain their existing ingress limits.

#### Scenario: The first source create exceeds the native message limit
- **WHEN** a client submits a source create whose original JSON text exceeds 16 MiB on either route or trailing-slash equivalent
- **THEN** it receives `invalid_request_error` without a reservation or upstream call
- **AND** an identical create on an established source socket MUST be rejected by the same limit
- **AND** a subsequent bounded valid create MUST remain usable

#### Scenario: A new turn arrives immediately after completion
- **WHEN** the preceding terminal event has been sent but its settlement is pending
- **THEN** one subsequent create can wait and cannot dispatch before the preceding attempt has finalized

#### Scenario: Warmup has no generated output
- **WHEN** a native source returns a warmup response for `generate:false`
- **THEN** its returned references and usage follow normal ownership and accounting rules without fabricated generated output

#### Scenario: Warmup omits usage
- **WHEN** a limited-key no-generation warmup on a native source session succeeds without a usage object
- **THEN** it settles an input estimate and zero estimated output, while its request log does not claim observed usage

#### Scenario: Bridged warmup bypasses accounting
- **WHEN** a limited-key no-generation warmup is answered locally by a bridged session
- **THEN** no reservation is created or settled, no provider receives a request and no request-log row is written

#### Scenario: Source is disabled while work waits
- **WHEN** a create is queued and its source is disabled before dequeue
- **THEN** the queued request is denied without a reservation or upstream send and the preceding turn remains independently finalized

#### Scenario: An interrupt for the active generation is acknowledged
- **WHEN** a client sends `response.interrupt` whose `response_id` matches the active generation's delivered `response.created` id on a native or bridged source session
- **THEN** it receives one `response.interrupt.accepted` with that id, the generation still completes with its upstream usage settled once, and the same socket can continue from the completed response

#### Scenario: A stale, repeated or unmatched interrupt is ignored
- **WHEN** a client sends `response.interrupt` with an unknown id, an id of an earlier turn, a repeated id after acknowledgement, or the id of a warmup
- **THEN** no client event is sent for it and no turn is changed, while a third create with one turn active and one queued still receives `websocket_queue_full`

#### Scenario: An unsupported control does not interrupt a turn
- **WHEN** the client sends a named lane, `response.interrupt` with `stream_id`, or another steering/cancel event
- **THEN** the control receives an unsupported-operation error and is not forwarded or billed as a new generation
