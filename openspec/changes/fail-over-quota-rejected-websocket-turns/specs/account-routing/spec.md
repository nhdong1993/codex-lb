## ADDED Requirements

### Requirement: Blocked burn-first accounts do not hold sessions on exhausted accounts

When a soft session mapping points to an account above its budget threshold, or to one whose rate limit resets too far away to wait for, the proxy MUST move the session to a better eligible account. Whether an unrelated `burn_first` account exists or can currently be selected MUST NOT affect that decision. When no better account is eligible, the session MUST stay on its account. A session on a `burn_first` account keeps that account until it becomes unselectable.

#### Scenario: Unrelated burn-first account is blocked

- **GIVEN** a session mapped to an account at 100% of its long window
- **AND** a `burn_first` account that is rate limited
- **AND** a healthy account with remaining budget
- **WHEN** the session sends its next request
- **THEN** the healthy account serves it and becomes the mapped account

#### Scenario: No better account

- **GIVEN** the same session and blocked `burn_first` account, and no healthy account
- **WHEN** the session sends its next request
- **THEN** it stays on its mapped account

#### Scenario: Owner resets far away and nothing can replace it

- **GIVEN** a session mapped to an account that is rate limited for 30 minutes, and no selectable account
- **WHEN** the session sends its next request
- **THEN** the request fails and the session mapping is kept
