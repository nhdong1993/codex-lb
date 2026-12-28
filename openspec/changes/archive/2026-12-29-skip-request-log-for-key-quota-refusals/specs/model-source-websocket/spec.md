## ADDED Requirements

### Requirement: Turns refused by the key's own limits are not dispatched attempts

A source WebSocket turn whose quota reservation is refused with 429 by the API key's own limits is not a dispatched attempt. This includes a refusal caused by a limit that was removed or reset while the reservation was being taken, which HTTP Responses does not log either. It MUST NOT produce a request-log row or a dispatch result, on the first turn, on a later turn of the same socket and when a replacement attempt is refused. Attempts dispatched earlier for the same turn MUST keep their rows. A 429 returned by a provider, and a reservation that fails with any other status, MUST still be logged as an error.

#### Scenario: An exhausted key keeps sending turns

- **GIVEN** an API key that has reached one of its limits
- **WHEN** a client sends source turns over new or already used WebSocket sessions
- **THEN** each turn receives the 429 `rate_limit_error` that HTTP Responses returns
- **AND** no request-log row and no dispatch result is recorded for those turns

#### Scenario: The provider refuses the turn

- **GIVEN** an API key with remaining quota
- **WHEN** the source answers the turn with 429
- **THEN** the attempt is logged with `status = error` and its reservation is released

#### Scenario: A replacement attempt is refused

- **GIVEN** a turn whose first source failed and was logged
- **WHEN** the key has no quota left for the attempt on another source
- **THEN** only the first attempt has a request-log row
