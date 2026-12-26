## Why

A model row with reasoning On takes two lines: the IDs and switches, then an effort list
and a default. With several models the list is hard to scan and shows few rows at once.

## What Changes

- Give every model exactly one line. The Reasoning cell summarizes the setting, such as
  `low · 7` for a default and seven efforts.
- Move the Auto / On / Off choice, the effort list and the default into a popover opened
  from that summary.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `frontend-architecture`: how the model-source reasoning editor presents each row.

## Impact

- Dashboard only: the model rows editor, one new string in en, ko and zh-CN, tests.
- Saved metadata, save rules and new-row inheritance do not change.
