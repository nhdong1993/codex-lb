## ADDED Requirements

### Requirement: Administrators define app tags without a deploy

The dashboard settings MUST store a list of app tags, each with an app name, a label of 1 to 32 characters on one line without control characters, and a color from a fixed palette. The list MUST be empty by default, and an empty list MUST leave the built-in classification unchanged. Tags MUST apply when logs are read, so they cover rows recorded before the tag existed, without a restart.

A user agent MUST have one app name, compared without regard to case: for Codex Desktop and the Codex VS Code extension, the client named by a complete `(<client>; <version>)` comment at the end when present; otherwise the text before the first `/` or `(`. A tag MUST apply only when its name equals the app name completely, and MUST then take precedence over the built-in apps. A client named by a Codex host MUST NOT receive the host's tag.

A name entered as a full user agent MUST be stored as its app name. The system MUST reject, without changing any setting, an empty name, a name that already has a tag, a name that would be stored as a different name when saved again, an invalid label, and an unknown color. A stored value that cannot be read MUST be treated as an empty list and MUST NOT fail request logs or settings.

A matched row MUST return `custom:<color>:<label>` as its `clientApp`. The dashboard MUST show the label and color, and MUST show a malformed or unknown code as Other. Every palette color MUST keep a text contrast of at least 4.5:1 in light and dark themes, including on a hovered row.

#### Scenario: Name an application from the dashboard

- **GIVEN** existing request logs with user agent `Android Studio/0.172.0 (Mac OS 13.7.8; x86_64) unknown (Android Studio; 2026.2)` shown as Other
- **WHEN** an administrator saves a tag with that user agent, the label `Android Studio`, and the color `sky`
- **THEN** the tag's name is stored as `android studio`
- **AND** those rows return `custom:sky:Android Studio` on request logs, Overview, and `/key-dashboard` without a restart

#### Scenario: Host and hosted client stay apart

- **GIVEN** a tag for `codex desktop`
- **WHEN** a phone session drives Codex Desktop
- **THEN** its row keeps the built-in Codex Mobile tag

#### Scenario: Reject a second tag for the same application

- **WHEN** an administrator saves tags named `omp` and `OMP/1.0`
- **THEN** the request is rejected and no setting changes

### Requirement: App tag settings are safe to edit

Only a session with write access MUST be able to change app tags, and the settings response MUST return them as null to any other session. An update that omits the tags or sends null MUST keep the stored value, even one that cannot be read, and an empty list MUST remove them all. Changes MUST use the settings version check and MUST record the changed field name in the audit log.

The dashboard MUST show the App tags card only to a session with write access and only when the server returned a list, and other settings cards MUST NOT send the tags. The card MUST list one tag per row in a height-limited, paged table, MUST edit in a dialog that closes with Escape and returns focus to the control that opened it, or to the add button when that control is gone. An edit MUST NOT be saved when the tag it started from was changed or removed in the meantime. The card MUST state that API key owners see the label.

#### Scenario: Guest reads settings

- **WHEN** a guest requests the dashboard settings
- **THEN** `clientAppTags` is null and the App tags card is not shown

#### Scenario: Older server during a rolling update

- **WHEN** the settings response has no `clientAppTags`
- **THEN** the App tags card is not shown, so stored tags cannot be overwritten with an empty list

#### Scenario: Unrelated settings save

- **GIVEN** stored app tags
- **WHEN** an administrator saves another settings card
- **THEN** the app tags are unchanged

## MODIFIED Requirements

### Requirement: API keys in use shows the apps behind each key

Each `apiKeyUsage` row of `GET /api/dashboard/overview` MUST return `clientApps`, the distinct app codes of that key's requests inside the selected `apiKeyWindow`. The codes MUST come from the same classification as the request-log `clientApp`, built-in codes and administrator-defined tags alike, and MUST NOT contain text taken from the user agent. They MUST be ordered by request count descending, then by code. Warmup requests, soft-deleted requests, and requests without a user agent MUST NOT contribute; a key with none left MUST return an empty list. The backend MUST read the apps with a single query limited to the listed keys, and MUST NOT run it when no key is listed.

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
