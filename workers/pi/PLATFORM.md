# Opt-in Pi platform profile

The Pi overlay is `compose.pi.yaml`. It adds a namespace owner, EnMaaS
proxy, SDK worker, and standalone mediator to the base Compose stack. The
broker enables Pi for only the supplied fixture room and human UUIDs.

## Deployment inputs

- `THOUGHT_KHORAL_PLATFORM_ROOT` and `THOUGHT_KHORAL_PI_MEDIATOR_SOURCE` select
  the platform source and reviewed mediator checkout.
- `THOUGHT_KHORAL_PI_BROKER_IMAGE` selects the reviewed broker image with the Pi
  routes. The database needs migration `0008_room_text_turns.sql`. For an
  initialized database, apply it through the explicit migration procedure.
- `THOUGHT_KHORAL_PI_UI_IMAGE` selects the reviewed workspace UI image. The
  overlay mounts `ui/pi-room-turns.json` read-only so the workspace checks the
  broker for admission when a human enters a room.
- `THOUGHT_KHORAL_PI_ROOM_ADMISSION_JSON` supplies `roomId` and `humanIds`.
- The worker has address `10.109.90.2` on the internal `10.109.90.0/24` network
  by default. If it overlaps an existing network, set both
  `THOUGHT_KHORAL_PI_INTERNAL_CIDR` and `THOUGHT_KHORAL_PI_WORKER_ADDRESS`
  to the reviewed replacement.

Import [the Pi client template](../../keycloak/pi-mediator-client.json) into the
development Keycloak realm using an authenticated administrator. Import it as
a separate confidential service client. Load its generated credential into the
native Podman secret `thought-khoral-pi-workload`. The template grants the Pi
broker audience and uses a 240-second access-token lifespan.

Create two other native Podman secrets using protected local inputs.
`thought-khoral-pi-invocation` is the shared worker bearer for the mediator
and worker. `thought-khoral-pi-provider` is the EnMaaS bearer for the proxy.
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
provider credential, and calls `https://api.enmaas.devshift.net/v1/chat/completions`
with certificate and hostname validation. Upstream redirects fail closed.
Loss of proxy health or policy drift stops the namespace owner and its
dependents. The mediator's private checkpoint and the worker's receipts use
separate named volumes.

The provider network in the working overlay supports external HTTPS. Use a
disposable internal provider network and synthetic tokens for preparation.
Render the overlay with `podman-compose -f compose.yaml -f compose.pi.yaml config`.
Use the reviewed images with `up --no-build` after building the required
profile images.
The runtime proof `scripts/smoke-pi-isolation.py` exercises the actual images
using a disposable TLS endpoint. `scripts/smoke-pi-keycloak.py` verifies the
client's token with a disposable realm.
