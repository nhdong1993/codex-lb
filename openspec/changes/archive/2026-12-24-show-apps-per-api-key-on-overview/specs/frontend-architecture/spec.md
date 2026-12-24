## ADDED Requirements

### Requirement: API keys in use shows the apps behind each key

Each `apiKeyUsage` row of `GET /api/dashboard/overview` MUST return `clientApps`, the distinct app codes of that key's requests inside the selected `apiKeyWindow`. The codes MUST come from the same closed classification as the request-log `clientApp` and MUST NOT contain text taken from the user agent. They MUST be ordered by request count descending, then by code. Warmup requests, soft-deleted requests, and requests without a user agent MUST NOT contribute; a key with none left MUST return an empty list. The backend MUST read the apps with a single query limited to the listed keys, and MUST NOT run it when no key is listed.

The **API keys in use** table MUST show the apps of each key as the same tags as the request-log App column, without hiding any. From 1024 px wide they MUST have their own **Apps** column with a placeholder for a key without apps; on narrower screens they MUST appear on their own line under the key. The page MUST NOT overflow horizontally, and MUST still load when an older backend omits `clientApps`.

#### Scenario: Key used from several apps

- **GIVEN** a key with three Codex phone-session requests and two Codex Desktop requests of different versions inside the window, and one `curl` request before it
- **WHEN** the operator opens Overview with that window
- **THEN** the row returns `clientApps: ["codex_mobile", "codex_app"]`
- **AND** the Apps column shows the tags `Codex Mobile` and `Codex App` in that order

#### Scenario: Key without a known user agent

- **WHEN** every request of a key in the window lacks a user agent
- **THEN** `clientApps` is empty and the Apps column shows a placeholder

#### Scenario: Older requests are folded into rollups

- **WHEN** the hourly fold runs over requests inside the selected window
- **THEN** `clientApps` is the same before and after the fold
