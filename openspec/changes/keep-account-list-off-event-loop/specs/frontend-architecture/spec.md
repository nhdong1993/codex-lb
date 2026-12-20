## ADDED Requirements

### Requirement: Account list does not block the event loop

`GET /api/accounts` MUST build the account summaries, including token decryption, outside the event loop thread. When it lists the whole account pool, it MUST NOT bind the listed account ids into the additional-quota queries. Quotas of accounts that are not listed SHALL NOT appear in the response.

#### Scenario: Large pool is listed

- **GIVEN** a pool of thousands of accounts
- **WHEN** a dashboard client calls `GET /api/accounts`
- **THEN** the account summaries are built in a worker thread
- **AND** the additional-quota queries carry no account id filter

#### Scenario: Account marked for deletion has additional quotas

- **GIVEN** an account marked for background deletion that has additional-quota history
- **WHEN** a dashboard client calls `GET /api/accounts`
- **THEN** neither the account nor its quotas appear in the response
