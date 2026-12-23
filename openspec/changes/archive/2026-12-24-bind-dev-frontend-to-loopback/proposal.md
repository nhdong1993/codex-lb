# Bind the Compose dev frontend to loopback

## Why

The `frontend` service in `docker-compose.yml` runs the Vite dev server and published port 5173 on every host interface. A dev server serves source files and runs plugin code on request, and CVE-2026-140097 turned that exposure into remote code execution for anyone who could reach the port.

## What Changes

- Publish the dev frontend as `127.0.0.1:5173:5173`.
- The container listener stays on `0.0.0.0`, which Docker port publishing needs. Other containers on the Compose network can still reach it.
- Keep the host's `node_modules` out of the frontend build context, so an old local install cannot overwrite the versions installed from the lockfile.
- Raise the locked versions of Vite and the runtime dependencies with known advisories.

## Impact

- With Docker Engine 28.0.0 or newer, the dev frontend is no longer reachable from other machines on the network. Older engines let hosts on the same network segment reach ports published to loopback. Someone who needs that can publish the port again in a local Compose override file.
- The dashboard served by `server` on port 2455 is unchanged.
