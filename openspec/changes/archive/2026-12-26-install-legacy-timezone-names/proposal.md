# Install legacy timezone names in the runtime image

## Why

Chrome reports Vietnam as `Asia/Saigon`. The official image is based on Debian 13, which moved such older IANA names from `tzdata` to `tzdata-legacy`, and the image does not install that package. The server therefore cannot resolve the browser's zone and falls back to UTC, so the Overview **Today** window starts at 07:00 in Vietnam and shows less data than `4h` in the morning. Reports counts days in UTC for the same reason, and Automations rejects the browser's own timezone.

## What Changes

- The runtime stage of `Dockerfile` installs `tzdata-legacy` (187 kB download).

The PyPI `tzdata` package was rejected: it makes some malformed names resolve and raises `OSError` for names of 256 characters or more. `Dockerfile.distroless` is based on Debian 12, which still ships these names in `tzdata`.

## Capabilities

### Modified Capabilities

- `deployment-installation`: official Linux images resolve legacy IANA timezone names.

## Impact

No application code, API, schema or setting change. Unresolvable names keep their existing handling. Automations and the quota planner can now store a legacy name; an older image cannot read it, so check the stored timezone names before rolling back.
