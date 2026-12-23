## 1. Implementation

- [x] 1.1 Publish the Compose dev frontend on `127.0.0.1` only.
- [x] 1.2 Update Vite and the affected frontend, Python, and Rust dependencies.
- [x] 1.3 Exclude the host's `node_modules` from the frontend build context.

## 2. Verification

- [x] 2.1 Add a test that pins the published ports of the `frontend` service.
- [x] 2.2 Start the `frontend` service, check the Docker binding, and load it through `127.0.0.1:5173`.
- [x] 2.3 Run the affected frontend, Python, and Rust checks and strict OpenSpec validation.
- [x] 2.4 Build the frontend image with an older host `node_modules` and check that the locked Vite version is installed.
