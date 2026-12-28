## MODIFIED Requirements

### Requirement: Account-bound retries remain on their dispatch owner

The proxy MUST bind a Responses request body that is not a canonical
account-neutral fresh replay to the account that first receives that exact
body. Every later selection for that request MUST treat the dispatch owner as a
strict required account across HTTP streaming, HTTP bridge, and direct
WebSocket transports.

The proxy MUST NOT exclude the dispatch owner and send the retained body to a
different account during stale-anchor recovery, retryable account failure,
Trusted Access migration or degradation, bridge reconnect, or WebSocket account
switching. If the required owner is unavailable, the proxy MUST fail closed
without dispatching the retained body to another account.

As the only exception, a direct WebSocket turn that upstream refuses with a
quota or usage-limit error before accepting it MUST move to another account in
the same request. The refusing account was chosen by ordinary selection and did
not run the turn, so having received the body MUST NOT count as ownership. The
exception MUST NOT apply when the turn carries a client `previous_response_id`,
a pinned uploaded file, a turn state or a conversation, when any event of the
response was already sent to the client, when another request shares the socket, or when the
refusal reports output items, output tokens or reasoning tokens. Connection
telemetry without a sequence number, such as `codex.rate_limits`, is not an
event of the response and MUST NOT prevent the move. A hard session
mapping MUST stay authoritative during the replacement selection. The proxy MUST
send one turn to at most three accounts through this exception, MUST release the
refusing account's response-create lease before selecting the next account, MUST
select it within the API-key policy refreshed for that turn, and MUST surface
the upstream quota error when the last account refuses as well.

The proxy MUST record every quota refusal on a direct WebSocket with the reset
time that upstream reported, so an exhausted account is not selected again
before that time. When a terminal frame carries the refusal and ends the turn,
the API-key reservation MUST be settled before that record is written.

The proxy MAY perform one forced authentication refresh and replay a retained
account-bound body on the same dispatch owner. It MUST NOT use that refresh to
exclude the owner or migrate the body to another account, and a permanent
authentication failure MUST remain terminal for the bound body.

The proxy MAY clear the dispatch-owner binding only after verified recovery
replaces the exact wire body and the replacement passes the canonical
account-neutral-fresh-replay predicate. Removing `previous_response_id` alone
MUST NOT make retained account-scoped input portable.

Proxy-owned operation metadata that will be added at the send boundary MUST
remain bound to the current account unless an explicit operation-rebind path
replaces that identity before account selection. Installing a verified fresh
body and clearing its dispatch-owner binding MUST occur as one state
transition.

#### Scenario: Encrypted reasoning remains on its first dispatch account

- **GIVEN** account A first receives a Responses request containing encrypted
  reasoning or another account-scoped retained item
- **WHEN** a pre-visible retry excludes account A or requests a differently
  authorized account
- **THEN** the proxy does not dispatch the retained body to account B
- **AND** the retry fails closed when account A is unavailable

#### Scenario: Verified account-neutral fresh replay may change accounts

- **GIVEN** verified recovery removes a stale continuation anchor
- **AND** the exact replacement body contains only canonical account-neutral
  fresh input
- **WHEN** normal retry selection chooses account B
- **THEN** the proxy may dispatch the replacement body to account B

#### Scenario: Confirmed pre-dispatch failure does not create an owner

- **GIVEN** account A is selected for a nonportable Responses body
- **WHEN** transport evidence confirms the request failed before any upstream
  bytes were dispatched
- **THEN** the proxy does not record account A as the dispatch owner
- **AND** normal retry selection may dispatch the body first on account B

#### Scenario: HTTP bridge preserves payload ownership

- **GIVEN** an HTTP bridge request has already dispatched a nonportable body to
  account A
- **WHEN** pre-created recovery or reconnect selection excludes account A
- **THEN** the bridge does not submit that body on account B

#### Scenario: Direct WebSocket preserves payload ownership

- **GIVEN** a direct WebSocket request has already dispatched a nonportable body
  to account A
- **WHEN** retry handling prepares an account switch
- **THEN** the proxy rejects the switch unless the exact replacement body is a
  canonical account-neutral fresh replay

#### Scenario: Bound authentication refresh stays on the owner

- **GIVEN** a nonportable body is bound to account A
- **WHEN** account A reports a refreshable authentication failure before
  visible output
- **THEN** the proxy may refresh and replay once on account A
- **AND** it does not dispatch the retained body to account B

#### Scenario: HTTP bridge operation identity remains on its owner

- **GIVEN** an HTTP bridge retry retains a proxy-owned operation identity
- **AND** no explicit operation rebind has replaced that identity
- **WHEN** retry selection evaluates another account
- **THEN** the bridge requires the current operation owner

#### Scenario: Existing settlement ordering is unchanged

- **GIVEN** an API-key reservation requires settlement during the failed retry
- **WHEN** account health is updated
- **THEN** required settlement still completes before deferred health writes

#### Scenario: Quota refusal before acceptance moves the turn

- **GIVEN** a direct WebSocket turn with encrypted reasoning and no client
  `previous_response_id`, file, turn state or conversation
- **WHEN** account A refuses it with `usage_limit_reached` before
  `response.created`
- **THEN** the proxy sends the same body to account B in the same request
- **AND** the client receives only account B's response
- **AND** the thread's soft mapping points to account B

#### Scenario: Telemetry precedes the refusal

- **WHEN** account A sends `codex.rate_limits` without a sequence number and
  then refuses the turn with `usage_limit_reached`
- **THEN** the proxy sends the same body to account B in the same request

#### Scenario: Every tried account is out of quota

- **WHEN** three accounts in a row refuse the turn for quota
- **THEN** the client receives the upstream quota error
- **AND** no fourth account receives the body because of a quota refusal

#### Scenario: Owned turn is refused for quota

- **GIVEN** a turn owned by account A through a client `previous_response_id`,
  a pinned file, a turn state, a conversation or a hard session mapping
- **WHEN** account A refuses it for quota
- **THEN** the proxy does not send the body to another account

#### Scenario: Refusal reports a reset time

- **WHEN** the refusal carries `resets_at` or `resets_in_seconds`
- **THEN** the account stays unavailable until that time instead of the default
  cooldown

#### Scenario: Handshake refusal before dispatch

- **WHEN** account A refuses the WebSocket handshake with a usage-limit error
- **THEN** account A does not become the dispatch owner
- **AND** the body may be sent for the first time to account B
