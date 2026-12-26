## ADDED Requirements

### Requirement: Request logs identify the calling app

The request-log API and the API-key self-service request-log API MUST return `clientApp`, a built-in code or an administrator-defined tag, derived from the stored user agent when the row is read. The code MUST NOT contain text taken from the user agent. A user agent the system does not recognize MUST return `other`, and a row without a user agent MUST return null. A Codex host that runs on behalf of another client MUST be attributed to that client when the client is recognized. Pi MUST be distinguished by operating system when its user agent states one.

`clientApp` is a display hint and MUST NOT affect authentication, routing, or accounting. Dashboard guests MAY receive it, while the full user agent stays redacted for them.

#### Scenario: Phone session driving the desktop app

- **GIVEN** a stored user agent `Codex Desktop/0.179.0 (Mac OS 27.2.1; arm64) unknown (codex_chatgpt_ios_remote; 1.2026.342)`
- **WHEN** an administrator, a guest, or the owning API key reads the row
- **THEN** `clientApp` is `codex_mobile`
- **AND** the guest and key-owner responses do not contain the user agent

#### Scenario: Unrecognized or missing user agent

- **WHEN** a row has an unrecognized user agent
- **THEN** `clientApp` is `other`
- **AND** a row without a user agent returns null

### Requirement: Request logs show calling app and effort as tags

The request-log table MUST offer an App column and an Effort column on the dashboard and on the API-key self-service page. Each built-in app MUST have its own tag color, with Pi platforms sharing one. The efforts low, medium, high, xhigh, max, and ultra MUST each have their own tag color; persistent mode MUST have a highlighted animated tag; any other effort MUST use a neutral tag, and a missing app or effort MUST show a placeholder. Tag text MUST keep a contrast of at least 4.5:1 in light and dark themes, including on a hovered row. The Model column MUST NOT repeat the effort.

A recorded effort of `disabled` MUST be shown as `persistent`, because Codex sends persistent mode under that name, and the tag MUST reveal the recorded value. The animation MUST stop when the browser asks for reduced motion.

A column layout saved before these columns existed MUST show both of them and keep its hidden columns and widths. Upgrading it MUST NOT overwrite the saved entry an earlier dashboard version reads.

#### Scenario: Read an app and effort at a glance

- **WHEN** a request from Codex TUI used effort `xhigh`
- **THEN** its row shows a `Codex TUI` tag and an `xhigh` tag
- **AND** the Model cell shows the model without the effort

#### Scenario: Recognize persistent mode

- **WHEN** a Codex request in persistent mode was recorded with effort `disabled`
- **THEN** its row shows the highlighted `persistent` tag
- **AND** the tag's tooltip states that it was sent as `disabled`

#### Scenario: Upgrade a customized layout

- **GIVEN** a browser that saved a layout with Plan hidden before these columns existed
- **WHEN** the operator opens the dashboard
- **THEN** App and Effort are visible and Plan stays hidden
- **AND** hiding App afterwards is restored on the next visit
