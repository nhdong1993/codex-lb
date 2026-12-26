# Context

- The app is derived from `useragent`, not `useragent_group`: model-source requests store no group.
- Codex builds its user agent as `<originator>/<version> (<os>; <arch>) <terminal> (<client>; <version>)`. For `Codex Desktop` and `codex_vscode` the last part names the client being served, for example `codex_chatgpt_ios_remote` (phone), `codex_exec`, or `Antigravity IDE`.
- An unknown client embedding `Codex Desktop` is `other`, because it is not the Codex app. An unknown IDE running the Codex extension stays `codex_vscode`.
- SDKs and HTTP libraries (`OpenAI/Python`, `node`, `curl`) are grouped as `api_client`: they do not say which application uses them.
- Only Pi shows its operating system. A phone session carries the operating system of the desktop it drives, so showing it for every app would mislead.
- Codex resolves its `persistent` setting to `reasoning.effort: "disabled"` on the wire (`codex-rs/protocol/src/openai_models/reasoning_effort.rs`). In ten days of production logs every `disabled` row came from Codex Desktop or Orca, most with reasoning tokens. Request details and filters keep the recorded value.
- To name an app without a deploy, add an app tag in Settings (change `configure-client-app-tags`). To add a built-in app, add its product name in `app/modules/request_logs/client_app.py` and its label and color in `frontend/src/features/dashboard/request-log-tags.ts`.
