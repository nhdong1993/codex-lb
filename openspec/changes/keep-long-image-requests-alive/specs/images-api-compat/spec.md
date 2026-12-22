## ADDED Requirements

### Requirement: Long image requests keep the client connection alive

A non-streaming `/v1/images/generations` or `/v1/images/edits` request, or its `/backend-api/codex` alias (with or without the duplicated `/v1/` prefix), SHALL wait for its result until 90 seconds after HTTP ingress. If the result is still pending when that wait ends, it SHALL commit HTTP 200 with `Content-Type: application/json` and the rate-limit headers, SHALL send one JSON whitespace byte immediately and one per effective SSE keepalive interval while the result is pending, and SHALL then send the JSON body, so the complete body remains valid JSON. An interval of zero SHALL disable the periodic bytes. The 90 seconds SHALL include time spent before the route handler and the wait for the first upstream frame. A request whose result is ready when the wait ends SHALL keep its status, headers, and body unchanged.

An error that occurs after HTTP 200 is committed SHALL be delivered as the OpenAI error envelope in that body. Logs and metrics for the route SHALL record the status the error would have had. An unexpected failure or cancelled upstream work SHALL use a generic `server_error` envelope that does not expose the exception.

When the client disconnects after the commit, the image request SHALL run to completion and settle its reservation once from the captured usage. When the server cancels the request itself, the image request SHALL be cancelled, and SHALL have released its reservation or handed it to the persistence-drained settlement, before the cancellation propagates.

A streaming image request SHALL emit SSE comment keepalives on the effective SSE keepalive interval while the upstream stream is silent after its first frame, without changing the image events.

#### Scenario: Slow image arrives after whitespace

- **WHEN** a non-streaming image request is still running 90 seconds after ingress, including when upstream has sent no frame yet
- **THEN** the client receives HTTP 200 and JSON whitespace on the keepalive interval, followed by the image envelope
- **AND** the whole body parses as that envelope

#### Scenario: Fast image is unchanged

- **WHEN** a non-streaming image request finishes or fails before the wait ends
- **THEN** the response carries its own status, a `Content-Length`, and no leading whitespace

#### Scenario: Late failure uses the error envelope

- **WHEN** the image request fails after HTTP 200 was committed
- **THEN** the body is an OpenAI error envelope
- **AND** the `images_route_complete` entry records the failure status and outcome

#### Scenario: Client leaves during the wait

- **WHEN** the client disconnects after the commit, before or while the body is being sent
- **THEN** the image request completes and its reservation is settled exactly once

#### Scenario: Server cancels the waiting request

- **WHEN** the request task is cancelled while the image is pending
- **THEN** the image request is cancelled, and its reservation is released or handed to the persistence-drained settlement, before the cancellation propagates

#### Scenario: Silent image stream sends comments

- **WHEN** a streaming image request receives no upstream event for the keepalive interval
- **THEN** the client receives an SSE comment
- **AND** the image events and their order are unchanged
