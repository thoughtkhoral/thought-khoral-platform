# Opt-in Pi platform profile

The Pi overlay is `compose.pi.yaml`. It adds a namespace owner, provider
proxy, SDK worker, and standalone mediator to the base Compose stack. The
broker enables Pi for only the supplied fixture room and human UUIDs.

## Verified implementation

The platform candidate `783a5a3` packages the Pi worker, provider proxy and
mediator. Its disposable checks verified IPv4 and IPv6 isolation, proxy
shutdown, the workload token audience and baked Nginx forwarding. The separate
two-human Safari fixture used signed synthetic tokens through Vite and a
loopback mock. In the local packaged Compose fixture, two Keycloak users
completed two live turns against a self-hosted model.
Both browsers displayed the two shared replies before and after reload.

The verified live images pin a private endpoint and model. For your own
compatible Chat Completions endpoint, the proxy image needs your endpoint pin
and both the worker and proxy images need the same model pin. The loopback
mock below provides a local verification path without a live provider.

| Local browser candidate | Verified image ID |
| --- | --- |
| `localhost/thought-khoral-workspace-ui:pi-room-browser` | `sha256:d734f9e15c730746050a05ba9431d16ffbd3c0bc18b10e4898ad28ed87c955a5` |
| `localhost/thought-khoral-room-gateway:pi-room-browser` | `sha256:bd71ed221f2fba37871f84472893062835c1cd5a4b5ef8609aa396350868c504` |

[Platform specification](../.ai/specs/README.md#pi-room-text-turn-candidate)

## Deployment inputs

- `THOUGHT_KHORAL_PLATFORM_ROOT` and `THOUGHT_KHORAL_PI_MEDIATOR_SOURCE` select
  the platform source and reviewed mediator checkout.
- `THOUGHT_KHORAL_PI_BROKER_IMAGE` selects the reviewed broker image with the Pi
  routes. The database needs migration `0008_room_text_turns.sql`. For an
  initialized database, apply it through the explicit migration procedure.
- `THOUGHT_KHORAL_PI_UI_IMAGE` selects the reviewed workspace UI image. The
  overlay mounts `ui/pi-room-turns.json` read-only so the workspace checks the
  broker for admission when a human enters a room.
- `THOUGHT_KHORAL_PI_WORKER_IMAGE` selects the reviewed standalone worker
  image. Build it from the `thought-khoral-pi-agent` checkout and supply its
  immutable image ID or registry digest. The platform pulls together the
  supplied image, state volume, invocation secret and network namespace.
- `THOUGHT_KHORAL_PI_ROOM_ADMISSION_JSON` supplies `roomId` and `humanIds`.
- The worker has address `10.109.90.2` on the internal `10.109.90.0/24` network
  by default. If it overlaps an existing network, set both
  `THOUGHT_KHORAL_PI_INTERNAL_CIDR` and `THOUGHT_KHORAL_PI_WORKER_ADDRESS`
  to the reviewed replacement.

Import [the Pi client template](../keycloak/pi-mediator-client.json) into the
development Keycloak realm using an authenticated administrator. Import it as
a separate confidential service client. Load its generated credential into the
native Podman secret `thought-khoral-pi-workload`. The template grants the Pi
broker audience and uses a 240-second access-token lifespan.

Create two other native Podman secrets using protected local inputs.
`thought-khoral-pi-invocation` is the shared worker bearer for the mediator
and worker. `thought-khoral-pi-provider` is the provider bearer for the proxy.
The Compose long syntax sets owner and mode on each mount. Keep each secret's
contents distinct and outside the checkout.

## Network boundary

The worker and proxy share the owner's network and PID namespaces. The owner
has the only network administration capability. The worker can open sockets
to the loopback proxy. The mediator reaches the worker's IPv4 listener on the
private Pi network. The proxy is the sole UID allowed to originate upstream
HTTPS or use the namespace's configured resolvers. IPv4 and IPv6 forwarding
are disabled and the owner verifies both filter tables while it runs.

The proxy accepts a bounded streaming POST for the pinned model, injects its
provider credential, and calls the pinned HTTPS Chat Completions endpoint
with certificate and hostname validation. Upstream redirects fail closed.
Loss of proxy health or policy drift stops the namespace owner and its
dependents. The owner logs a fixed `pi_egress_shutdown reason=...` record for
startup, forwarding, firewall checks, and proxy health failures. Before tearing
down a failed disposable fixture, call `capture(project)` from
`scripts/pi-fixture-diagnostics.py` to record the reason, service states, memory
counters, and aggregate turn counts. The mediator's private checkpoint and the
worker's receipts use separate named volumes.

The provider network in the working overlay supports external HTTPS. Use a
disposable internal provider network and synthetic tokens for preparation.
Render the overlay with `podman-compose -f compose.yaml -f compose.pi.yaml config`.
Use the reviewed images with `up --no-build` after building the required
profile images.
Run `python3 -B scripts/smoke-pi-isolation.py --worker-image "$THOUGHT_KHORAL_PI_WORKER_IMAGE"`
to exercise the standalone image with the platform proxy and a disposable TLS
endpoint. `scripts/smoke-pi-keycloak.py` verifies the client's token with a
disposable realm.

## Run the mock room fixture

From the workspace root, use the broker and mediator repositories and the
standalone worker checkout with its Node dependencies installed. The runner
uses the local Cargo cache, a disposable PostgreSQL container and a loopback
provider. The HTTP-only fixture submits two fixture turns itself.

```sh
python3 -B thought-khoral-platform/scripts/smoke-pi-room.py \
  --broker thought-khoral-room-gateway \
  --mediator thought-khoral-agent-gateway \
  --worker thought-khoral-pi-agent
```

For the interactive browser variant, install the workspace UI dependencies in
`thought-khoral-workspace-ui` first. Pass `--browser-ui` for that checkout,
`--browser-done` for a new completion file, and `--browser-report` for a
sanitized report path. The runner prints separate fixture URLs for Alice and
Bob. Alice selects **Pi Agent** and sends `Public fixture turn 1`. Bob sends
`@pi-agent Public fixture turn 2`. After both users see the two replies and
replay survives reload, create the completion file at the printed path. The
runner then verifies the two persisted replies, continuation context and
exclusion canaries before cleanup.
