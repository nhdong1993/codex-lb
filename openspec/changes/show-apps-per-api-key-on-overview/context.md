# Context

- Apps are classified from the stored `useragent`, as in the request-log App column. `useragent_group` is empty for model-source requests (about 97% of production traffic on 2026-12-24), so neither it nor the report rollups that store it can answer this.
- Rows are grouped by key and user agent in SQL, then classified in Python, so versions of one app merge into one tag. In production, 25 keys over 24 hours (30k rows) took about 50 ms.
- The apps are read right after the usage totals, not in the same statement. A request arriving in between can show its app one refresh before its count.
- Example: a key used 300 times from Codex Desktop, 40 times from a phone, and twice from `curl` shows **Codex App**, **Codex Mobile**, **API client**.
