## ADDED Requirements

### Requirement: Image requests use accounts that include image generation

The system SHALL select only accounts whose ChatGPT plan is not `free` for Images generation and edit requests on the `/v1` and `/backend-api/codex` routes, using the plans recorded when the eligible accounts are read at the start of each selection. A plan change recorded after that read takes effect on the next selection. The API key's account scope SHALL still apply. When no such account is usable (none exists, or each one is paused, deactivated, or requires re-authentication; or single-account routing pins a `free` account), the request MUST fail before any upstream call with code `no_plan_support_for_model` and a message stating that image generation needs a paid ChatGPT account: HTTP 503 for a non-streaming Images request, and the single Images `error` event for a streaming one. The system MUST NOT fall back to a `free` account. Responses requests, including those that offer the `image_generation` tool, MUST keep the normal account selection.

#### Scenario: Mixed pool

- **WHEN** the pool has active `free` accounts and one active `plus` account and a client sends an Images request
- **THEN** the request is sent with the `plus` account

#### Scenario: No usable paid account

- **WHEN** every account that is not `free` is paused, deactivated, or requires re-authentication
- **THEN** a non-streaming client receives HTTP 503 `no_plan_support_for_model`, a streaming client receives one `error` event with that code, and no upstream request is made

#### Scenario: API key scope has only Free accounts

- **WHEN** an API key is scoped to `free` accounts and a paid account exists outside that scope
- **THEN** the image request fails without using the account outside the scope

#### Scenario: Single-account routing pins a Free account

- **WHEN** single-account routing selects a `free` account and another paid account exists
- **THEN** the image request fails with `no_plan_support_for_model` and the pin is not overridden

#### Scenario: Ordinary turn that offers the image tool

- **WHEN** a Responses request lists the `image_generation` tool and the pool has only `free` accounts
- **THEN** the request is sent with a `free` account

### Requirement: Image requests ignore the Plan restriction of their internal host model

Images generation and edit requests run on an internal Responses host model that the client did not choose. The system SHALL NOT apply a `modelPlanRoutingPolicies` restriction configured for that host model to them, neither at account selection nor at the check before dispatch. Every other request for the same model MUST keep the restriction.

#### Scenario: Host model restricted to Free

- **GIVEN** the host model is configured with `["free"]` and the pool has an active `free` and an active `plus` account
- **WHEN** a client sends Images requests and Responses requests for the host model in turn
- **THEN** each Images request is sent with the `plus` account and each Responses request with the `free` account
