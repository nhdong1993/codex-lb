## 1. Implementation

- [x] 1.1 Images routes require a paid plan in account selection.
- [x] 1.2 Return `no_plan_support_for_model` before any upstream call when no paid account is usable.

## 2. Tests

- [x] 2.1 Mixed pool uses the paid account on generations and edits.
- [x] 2.2 No usable paid account fails before upstream, streaming and non-streaming.
- [x] 2.3 API key account scope still applies.
- [x] 2.4 A Responses turn that offers the image tool still uses a Free account.
- [x] 2.5 Single-account routing pinned to a Free account reports the paid requirement.
