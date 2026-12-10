# Context

Port of the same change on `main` (`16f8f825c`). Sections that exist only there (Access
card, Organisation, model catalogue, session bridge, background jobs, cache probe,
conversation archive) are left out; subscription model plans (Routing, Strategy tab) and
subscription overflow (Routing, Capacity tab) exist only here.

## Decisions

- **Links, not tabs, for the sections.** The section is part of the URL, so it can be
  shared, opened in a new tab, and reached with Back.
- **Visited sections stay mounted in a `hidden` element.** React `<Activity>` was
  considered and rejected: hiding runs effect cleanups, which drops the quota planner's
  save callback. The cost is
  that visited sections keep polling, which is never more than the expanded Advanced
  group did.
- **Firewall comes first in Network**, so the legacy `/firewall` link does not depend on
  the layout of any other card.
- **An open dialog survives Back.** It stays visible until dismissed, so a one-time API
  key is never hidden or lost by a history navigation.

## Example

An operator edits "Connect timeout" in Reliability, opens General to change a reset
credit toggle, and returns. The typed timeout is still there: saving an unrelated
setting does not reset another card's draft.

## Known limits

- Routing tabs are not part of the URL.
- List pagination is client-side, except for sticky sessions, which the server paginates.
