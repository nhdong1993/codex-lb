## Why

The Install tab always starts on macOS, so a Windows or Linux holder who copies the first command gets the wrong script. It also stops at "Run in your terminal" without saying how to open one, how to paste, what success looks like, or that Codex must be restarted next. On a 390-pixel phone the secondary script and restore blocks push the guidance far down the page.

## What Changes

- Preselect the operating system the browser reports, say so in one sentence, and keep the choice changeable. Unrecognized systems keep the macOS default with a sentence asking the holder to choose.
- Turn setup into five numbered steps: operating system, options, copy the command, paste it in the terminal (instructions for the selected system), restart Codex once `Codex configured.` appears.
- Give the tab its own look: one surface with the choices on the left and a large command window on the right, a charcoal and mint palette in dark mode, and Copy command visible without scrolling on a 1440x900 desktop.
- Offer `/key-dashboard` in Vietnamese and English with a switch in the header, never mixing the two. The login-token warning and dialog follow the selected language instead of always being Vietnamese.
- Add a light and dark mode button to the header.
- Collapse the script file and restore alternatives into two disclosures. The script filename stays visible.
- Correct the backup note: `auth.json` is replaced only when the login session option is off. State the restart instruction once.
- No change to installer content, exports, masking, the keep-login default, or the need to confirm it.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `api-key-dashboard`: platform preselection, step-by-step installer presentation, page language, and theme control.

## Impact

- Frontend only: `install.ts`, `key-install-panel.tsx`, the key-dashboard header, i18n setup, a Vietnamese locale limited to this page, scoped styles, tests, and the key-install screenshot spec.
- No backend, API, setting, or dependency change.
- Korean and Chinese browsers now see `/key-dashboard` in English. The administrator dashboard keeps its three languages.
