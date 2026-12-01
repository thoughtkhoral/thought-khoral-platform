# Pi room worker

[Current packaged implementation and browser fixture](PLATFORM.md)

The package pins Pi SDK 1.6.1 and validates the room text turn schema from
ThoughtKhoral contracts commit `a6c7d00e876246b24141c3e35119ac62de09b0fc`.
The container uses Node.js 24.15. Each accepted turn runs a fresh, text-only
SDK session with explicit resources, an empty tool list, and no native session
file. SQLite retains the task binding and terminal receipt.

The packaged worker listens on port 9093. Set
`THOUGHT_KHORAL_PI_WORKER_SECRET_FILE` to the mounted mediator bearer and
`THOUGHT_KHORAL_PI_WORKER_STATE_DIR` to a persistent, owner-only directory for
the worker UID. The runtime expects a local proxy at
`http://127.0.0.1:3128/v1/chat/completions`. The worker forwards only the pinned
model and authorized conversation projection. Provider authentication belongs
to the proxy.

- `POST /v1/turns` starts an authorized turn. It returns 202 while running and
  200 with a terminal receipt on exact replay. A changed binding returns 409.
- `GET /v1/receipts/{task}` returns 404 for an unknown task, 202 for an active
  task and 200 with its terminal receipt.
- A deadline abort produces a timeout receipt. Worker restart marks an in-flight
  receipt interrupted. Neither case publishes a partial reply.

Install and run the loopback worker fixtures from this directory.

```sh
npm ci --ignore-scripts
npm test
```

Build the image from the platform repository root.

```sh
podman build --pull=never -f containers/pi-worker.Containerfile -t localhost/thought-khoral-pi-agent:room-mock workers/pi
```

Run `scripts/smoke-pi-room.py` with `--broker` and `--mediator` pointing to the
corresponding Pi worktrees. The script builds both Rust components offline
using their local Cargo cache, applies migrations in a disposable PostgreSQL
container, and invokes one turn as each fixture human. All provider interactions
use a loopback HTTP mock. The fixture uses signed workload tokens and exercises
the mediator dispatcher with an injected fixture token source.
