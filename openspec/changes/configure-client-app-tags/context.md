# Context

- **One name per user agent.** Codex Desktop and the VS Code extension name the client they serve at the end of the user agent, so `Codex Desktop/0.179.0 (…) dumb (nep_studio; 1.0.0)` is `nep_studio`. Any other user agent is named by the text before its first `/` or `(`, so `Android Studio/0.172.0 (…)` is `android studio`.
- **Exact names, no patterns.** A name matches completely or not at all. A tag for `codex desktop` does not catch phone sessions, and a hostile long user agent stays cheap to read.
- **Paste a user agent.** The name is extracted on save, so an administrator can paste the User Agent shown in request details.
- **Built-in apps can be replaced** by tagging their name. A tag for `pi` covers all its operating systems, because they share that name. Two tags with the same label and color appear once per key on Overview.
- **Fixed palette.** Every color keeps a 4.5:1 text contrast in both themes; a free color could not promise that.
- **One string, not a new field.** `/key-dashboard` rejects unknown fields, so an open tab would fail until reloaded. An older frontend shows a custom code as Other.
- **Labels are public to key owners.** They appear on `/key-dashboard`; the form says so. The recognized name is returned to administrators only, because it can name a client hidden from guests.
- **Null or absent is not empty.** The card is hidden unless the server returned a list. During a rolling update an older node omits the field while returning the current version, and saving over a missing list would delete the tags. A save that lands on an older node is ignored; repeat it after the rollout.
