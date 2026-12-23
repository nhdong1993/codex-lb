## ADDED Requirements

### Requirement: Compose dev frontend is published on loopback only

The Docker Compose `frontend` service runs a development server that is not hardened for untrusted clients. `docker-compose.yml` MUST publish its port on the host's IPv4 loopback address only and MUST NOT publish it on any other host interface.

#### Scenario: Dev frontend port mapping names loopback

- **WHEN** `docker-compose.yml` is inspected
- **THEN** the only published port of the `frontend` service is `127.0.0.1:5173:5173`

#### Scenario: Developer opens the dev frontend locally

- **WHEN** the `frontend` service is running and a browser on the Docker host opens `http://127.0.0.1:5173`
- **THEN** the dashboard dev frontend is served

### Requirement: Compose dev frontend runs the locked dependencies

The Docker Compose `frontend` image MUST run the dependency versions installed from `frontend/bun.lock`. Its build context MUST exclude the host's `node_modules`.

#### Scenario: Host has an older dependency install

- **GIVEN** `frontend/node_modules` on the host holds versions older than `frontend/bun.lock`
- **WHEN** the `frontend` image is built
- **THEN** the image contains the versions from `frontend/bun.lock`
