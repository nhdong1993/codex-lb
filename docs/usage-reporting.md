# Usage Reporting

codex-lb records the token counts reported in the terminal Responses API event. It does not retokenize prompts or responses, and it does not estimate hidden reasoning usage.

For direct Codex traffic over HTTP or WebSocket, the reported buckets have these relationships:

- `input_tokens` includes the full input count; cached input is reported as a subset.
- `output_tokens` includes all generated output, including reasoning tokens.
- `reasoning_tokens` is the reported reasoning subset of `output_tokens`.
- Total tokens are `input_tokens + output_tokens`. Do not add cached input or reasoning tokens again.

## Dashboard

On Overview, the **Apps** column of **API keys in use** shows the applications each key was used from in the selected window, most used first, with the same tags as the request-log App column described next.

The **Request Logs** App column shows which application made the call, recognized from its user agent: Codex App, Codex TUI, Codex VS Code, Pi, and others. SDKs and HTTP libraries appear as **API client**, and unrecognized applications as **Other**. An administrator can name more applications in **Settings › General › App tags**: paste the User Agent from a request's details, then choose a label and a color. The tag applies at once to existing logs too, replaces the built-in tag of the same application, and is visible to API key owners on their own dashboard. The Effort column shows the recorded reasoning effort; when a policy or model source overrides the effort a client asked for, it is the overridden value. Codex sends its persistent mode as `disabled`, so the column shows those requests as **persistent**.

The **Request Logs** token cell shows total tokens, with reported cached-input and reasoning counts underneath. Open **Details** to see the exact reported reasoning count and its relationship to output tokens.

The **Reports** page shows the reported reasoning total for the selected date range and filters. Its coverage count states how many requests supplied a reasoning value. The daily breakdown and CSV export include the same reasoning field.

## Account Inventory

The **Accounts** page shows two donut charts: accounts by plan and accounts by status. Each chart includes the total account count and category counts with percentages. Status groups distinguish Active, Paused, Rate limited, Quota exceeded, Re-auth required and Deactivated.

These totals cover all loaded accounts in Detail, List and Grid views, even while the account list is filtered or paginated. For example, two Plus accounts and one Pro account show Plus 2 (66.7%) and Pro 1 (33.3%). Each saved workspace account counts separately. The charts update with account data; they describe inventory rather than available routing capacity.

## Missing Usage

A reported zero remains `0`. A missing value remains unknown and appears as `—` in the daily report or is omitted from request details. codex-lb does not turn missing usage into zero.

Reasoning usage may be missing when the upstream terminal event does not include it, when a stream ends before that event arrives, or for older request-log rows. The dashboard does not backfill those rows. Custom OpenAI-compatible model sources do not currently feed reasoning details into this reporting path.

---

*Spec: [frontend-architecture](https://github.com/Soju06/codex-lb/tree/main/openspec/specs/frontend-architecture)*
