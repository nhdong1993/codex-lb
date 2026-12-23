## ADDED Requirements

### Requirement: Install preselects the visitor's operating system

The Install tab SHALL preselect macOS, Linux, or Windows from the operating system reported by the browser, without a network request, permission prompt, or stored preference, and SHALL request the installer only for the selected platform. It MUST name the detected system in text next to the platform choices and tell holders who run Codex elsewhere to choose that system. Phones, tablets, ChromeOS, and unrecognized browsers that can be told apart from a desktop system MUST keep the macOS default and show text asking the holder to choose the system where Codex runs. Detection MUST NOT replace a platform the user selected.

#### Scenario: Recognized desktop system

- **WHEN** a holder opens Install in a desktop browser on Windows
- **THEN** Windows is selected, the first installer request is for Windows, and text states that Windows was detected

#### Scenario: Unrecognized or mobile system

- **WHEN** a holder opens Install on a phone or in a browser whose system is not recognized
- **THEN** macOS stays selected and text asks the holder to choose the system where Codex runs

#### Scenario: Manual choice wins

- **GIVEN** Windows was detected
- **WHEN** the holder selects Linux and then changes a setup option
- **THEN** Linux stays selected

### Requirement: Key dashboard speaks one language at a time

`/key-dashboard` SHALL support Vietnamese and English and SHALL provide a language switch in its header, including before a key is entered. Without a stored choice it MUST use Vietnamese for browsers whose language is Vietnamese and English otherwise. Every user-visible string of the page, including the login-token warning, dialogs, toasts, and error messages, MUST be in the selected language; product names, commands, and values recorded from clients are not translated. The choice MUST persist in this browser separately from the administrator dashboard language, and the document language MUST match it. Switching MUST also update messages already on screen, and MUST NOT send, repeat, or cancel a request, disconnect the key, or change the selected platform. The URL MUST NOT override the stored choice.

#### Scenario: Vietnamese browser

- **WHEN** a holder with a Vietnamese browser and no stored choice opens `/key-dashboard`
- **THEN** the whole page is in Vietnamese and the document language is `vi`

#### Scenario: Switch to English

- **WHEN** the holder selects English
- **THEN** every tab, the login-token warning, its confirmation dialog, and error messages are in English
- **AND** the page is still in English after a reload

#### Scenario: Administrator language is independent

- **WHEN** a holder selects Vietnamese on `/key-dashboard` and later opens the administrator dashboard in the same browser
- **THEN** the administrator dashboard keeps its own language

### Requirement: Key dashboard theme control

`/key-dashboard` SHALL provide a labelled button in its header, including before a key is entered, that switches between light and dark mode immediately and keeps the choice in this browser.

#### Scenario: Switch theme

- **WHEN** a holder activates the button in light mode
- **THEN** the page changes to dark mode and the button offers light mode
- **AND** dark mode is still active after a reload

## MODIFIED Requirements

### Requirement: Clear and responsive installer presentation

The Install tab SHALL visually distinguish platform selection, the direct terminal command, and file export actions. It SHALL display the selected shell and installer filename and group prerequisite, replacement, remote-environment, and credential-export guidance separately from executable previews. Existing Overview content and installer authentication and export behavior MUST remain unchanged.

The Install tab SHALL show the prerequisite notice before platform selection and SHALL present platform selection, setup options, copying the direct terminal command, running it in a terminal, and restarting Codex as consecutive numbered steps in one primary section, with the direct copy action as its primary action. The terminal step MUST explain how to open a terminal and paste on the selected platform, and the restart step MUST name the message that setup prints on success. Script export and restoring the previous setup SHALL be grouped after that section as secondary alternatives in separate collapsed disclosures, with the installer filename visible while collapsed. Terminal and restart steps and restoring the previous setup MUST remain available when the installer cannot be loaded. Supported Codex clients SHALL be named as plain text, not as control-like elements.

On a 1440 by 900 desktop viewport the direct copy action MUST be visible without scrolling. Below 1024 pixels all steps MUST stack in order.

The presentation MUST support keyboard-operable platform selection with an accessible group name, visible focus, and a selected-state indicator that does not rely only on color. Commands and controls MUST remain readable and operable in light and dark themes at desktop, tablet, and mobile widths without page-level horizontal overflow.

#### Scenario: Choose a platform and export

- **WHEN** a user chooses macOS, Linux, or Windows in Install
- **THEN** the selected platform, shell, command, terminal instructions, filename, and exported content match that choice
- **AND** the direct copy action is distinguishable from script copying and downloading
- **AND** previews remain masked while exports contain the current key

#### Scenario: Use keyboard navigation

- **WHEN** a user navigates to the platform group by keyboard and changes its selection
- **THEN** the selected radio exposes its checked state and visible focus
- **AND** the associated command and export controls update

#### Scenario: Read setup on a narrow screen

- **WHEN** the Install tab is viewed at a 390-pixel viewport in either theme
- **THEN** its cards stack, all setup actions remain usable, and long commands or expanded previews do not cause page-level horizontal overflow
- **AND** prerequisite and security guidance remains visible without expanding the preview

#### Scenario: Follow the primary setup path

- **WHEN** a user opens Install
- **THEN** the prerequisite notice precedes the platform step
- **AND** the platform, options, copy, terminal, and restart steps appear in that order in one section before the collapsed script and restore alternatives
- **AND** the supported clients are listed as text without buttons

#### Scenario: Installer cannot be loaded

- **WHEN** the installer request fails with a server error
- **THEN** a retry action is shown, and the terminal and restart steps and the uninstall command remain available
- **AND** a successful retry restores the copy and download actions

### Requirement: Installer can keep the Codex login session

`GET /api/key-dashboard/install-script` SHALL accept `keep_login=true`. Such an installer MUST configure the `codex-lb` provider with `requires_openai_auth = true` and `http_headers` sending the exported key as `x-codex-lb-api-key`, MUST carry over only a top-level `cli_auth_credentials_store` value of `file`, `keyring` or `auto` from the previous configuration and otherwise leave it unset, and MUST neither create nor replace `auth.json`, while still downloading the catalog with the exported key and writing configuration and catalog with existing backup and protection. It MUST state that `auth.json` was not changed without printing the key. A first install recorded by a keep-login installer MUST mark `auth.json` as unmanaged so the offline uninstaller neither restores nor deletes it; a later installer that replaces `auth.json` MUST make that run's pre-replacement copy (or its absence) the restore point. Installers exported without the option MUST keep the API-key `auth.json` behavior.

The Install tab SHALL offer a "keep login session" checkbox checked by default. While checked it MUST show a visually highlighted warning, in the page language, that Codex sends its login access token to the codex-lb server on every request, MUST export installers and commands with `keep_login=true`, and MUST require confirming a warning dialog in the page language before copying the command or script or downloading the script. Unchecking MUST export the API-key installer without the dialog.

#### Scenario: Keep an existing ChatGPT login

- **GIVEN** a Codex home whose `auth.json` holds a ChatGPT login
- **WHEN** a `keep_login` installer runs successfully
- **THEN** `auth.json` is byte-for-byte unchanged
- **AND** the provider sends the API key in `x-codex-lb-api-key`

#### Scenario: No login yet

- **GIVEN** a Codex home without `auth.json`
- **WHEN** a `keep_login` installer runs
- **THEN** no `auth.json` is created and the user is told to sign in to Codex

#### Scenario: Uninstall keeps the client login

- **GIVEN** a keep-login install after which the user signed in or Codex renewed its login
- **WHEN** the offline uninstaller runs
- **THEN** `auth.json` keeps the current login while configuration and catalog are restored

#### Scenario: Confirm before exporting a keep-login installer

- **WHEN** a user copies the command or script, or downloads the script, with the checkbox checked
- **THEN** a warning dialog in the page language appears and the export happens only after confirmation
