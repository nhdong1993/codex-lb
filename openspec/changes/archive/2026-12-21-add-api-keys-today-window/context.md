# Context: Today window for Overview "API keys in use"

## Decisions

- **Viewer-local day.** "Today" starts at midnight in the browser's timezone, sent as `timezone`. Server-local midnight was rejected: containers usually run in UTC and viewers sit in other zones. A rolling 24h window was rejected: it answers a different question and the Overview timeframe already offers 24h.
- **Server derives the date.** The server converts its single `now` into the viewer's timezone, takes that calendar date, and converts its midnight back to naive UTC. A calendar day can be 23 to 25 hours long across DST, so the start is never computed as `now - 24h`.
- **Lenient timezone.** Same rule as Reports: any name `zoneinfo.ZoneInfo` resolves is used, otherwise UTC. Browsers only send real zone names; there is no allow-list.
- **Cache key.** The Today query key includes the timezone (a request input). It does not include the local date: the server recomputes the start on every request, and Overview polls every 60 seconds in the foreground and refetches on focus, so the card rolls over to the new day within about one or two refresh cycles after midnight. Other windows keep their keys, so the default `1h` entry stays shared with the status bar.

## Example

At `2026-06-01T23:59:59Z` a viewer in `Asia/Ho_Chi_Minh` (UTC+7) is already on 2026-06-02. `GET /api/dashboard/overview?apiKeyWindow=today&timezone=Asia/Ho_Chi_Minh` aggregates `[2026-06-01T17:00:00Z, 2026-06-01T23:59:59Z)`. Without `timezone` the same request aggregates from `2026-06-01T00:00:00Z`.

## Failure modes

- Invalid timezone: silently UTC, like Reports.
- Right after midnight the window is only minutes long, so the card can be nearly empty; that is the intended meaning of Today.
- Two older active changes (`api-keys-in-use-recency`, `api-keys-in-use-limit-column`) also modify this requirement and are already reflected in the canonical spec; archive them without re-applying their deltas, or archive this change last, so the Today text is not overwritten.
