# ThoughtKhoral local MVP platform

## Implementation status

The published compatibility baseline is `60ec83c`. The platform includes
`22bb139` for the gateway workload token lifetime, and the provider-isolated
Codex browser retry passed. The opt-in Pi Compose overlay uses a worker image
built by the independent Pi agent project and a dedicated provider proxy.
Two Keycloak fixture users completed live Pi turns against a self-hosted
model and replayed the replies after reload.
[Pi agent repository](https://github.com/thoughtkhoral/thought-khoral-pi-agent) · [Pi operator guide](docs/pi-local.md) · [Project specifications](.ai/specs/README.md#current-applicability) · [Documentation index](docs/README.md)

Timed readiness checkpoint — 2026-11-25: provider-isolated testing passed over
662.743 seconds with 22 samples and two-human catalog/default reads
before and after. Codex/mediator were then stopped; seven base services are healthy,
with zero conversation/recovery work and no provider calls. The
[owning operational checkpoint](.ai/specs/how/task9-runtime-compatibility.md) preserves the scope and outstanding gates at that checkpoint.

Earlier operational checkpoint — 2026-11-25: all eleven corrected images and
authenticated model/default reads passed on internal-only Codex networking.
The bounded eleven-minute observation was still pending at that point. Codex and mediator
are off; seven base services are healthy, with no conversation allocations or
model/provider calls. The [owning execution checkpoint](.ai/specs/how/task9-runtime-compatibility.md)
distinguishes these subchecks from full acceptance. A new observation window
requires separate approval; the original admission expiry was not renewed.

[Project documentation](docs/README.md) · [Documentation requirements](.ai/specs/what/public-documentation.md)

## Existing database ready — 2026-11-25

The approved existing-database upgrade is complete; the actual database passes
the required conversation schema check and earlier data/permissions are preserved.
See the [maintenance checkpoint](docs/codex-verification.md#existing-database-readiness--2026-11-25)
and [owning specification](.ai/specs/how/task9-runtime-compatibility.md#existing-database-maintenance--2026-11-25).
Base availability is restored. Codex remains off pending separate review of the
corrected stack's activation; local source changes remain unmerged/unpublished.

## Local loopback correction — 2026-11-24

This isolated branch contains the approved narrow TCP teardown correction;
[verification details](docs/codex-verification.md#local-loopback-health-verification--2026-11-24)
derive from the [owning specification](.ai/specs/how/task9-runtime-compatibility.md).
Actual kernel and packaged-image tests now complete health-check teardown,
retaining UID/egress limits and the one-second fail-stop watchdog. The exact
packaged image passed 660.005 seconds and proxy-loss fail-stop. This is local work;
existing-data upgrades, source publication and changed-input activation remain
separately gated. Earlier checkpoints below retain their dated scope.

## Current workspace context — 2026-11-20

The exact packaged-v1.1 acceptance profile is implemented and reviewed at local source `996e1887234b8958a315279aa3d5aa194a7fad52`. Profile SHA-256 is `7106f7e41a6bc13feab8a0b51fccde9b47fefca2d63980d551ed929eac1c1a71`. Forty-six profile/historical-guard tests and actual credential-free image/source preflight passed. The verified local ARM64 image passed ten package/startup probes and byte-identical native capture; this is not full packaged-stack/private-DNS/browser/live acceptance.

This checkout contains the reviewed released-v1.1 implementation. The
maintainer authorized coordinated integration on 2026-11-23. Frozen component
acceptance commits remain unchanged; packaged/browser/live gates remain open.

Derived from the [local specification index](.ai/specs/README.md) and
[root workspace authority](https://github.com/thoughtkhoral/thought-khoral/blob/main/.ai/specs/how/workspace-state.md).
The cited tests retain their original source identities; this documentation
refresh adds no activation, publication or runtime acceptance.

MVP / active development. This repository composes the local development stack;
it is not a production deployment distribution.

For the cross-project Codex conversation status and remaining gates, see the [shared status guide](https://github.com/thoughtkhoral/thought-khoral/blob/main/docs/codex-conversation-status.md).

This independent project builds the
[room gateway](https://github.com/thoughtkhoral/thought-khoral-room-gateway),
[memory engine](https://github.com/thoughtkhoral/thought-khoral-memory-engine),
[agent gateway](https://github.com/thoughtkhoral/thought-khoral-agent-gateway),
and [workspace UI](https://github.com/thoughtkhoral/thought-khoral-workspace-ui),
then composes them with PostgreSQL/pgvector and Keycloak. The default source
build uses checked-out sibling repositories. The stack runs through rootless
Podman without host networking.

The local source-build path expects the platform, room gateway, memory engine,
agent gateway, and UI repositories to be checked out as sibling directories.
See the [local
specification index](.ai/specs/README.md), the [repository
map](https://github.com/thoughtkhoral/thought-khoral/blob/main/docs/repository-map.md),
and the [organization contribution guide](https://github.com/thoughtkhoral/.github/blob/main/CONTRIBUTING.md).

The Compose project is `thought-khoral`. Its services and local image tags are:

| Service | Image |
| --- | --- |
| `thought-khoral-postgres` | `localhost/thought-khoral-postgres:dev` |
| `thought-khoral-keycloak` | `localhost/thought-khoral-keycloak:dev` |
| `thought-khoral-room-gateway` | `localhost/thought-khoral-room-gateway:dev` |
| `thought-khoral-memory-engine` | `localhost/thought-khoral-memory-engine:dev` |
| `thought-khoral-reference-agent` | `localhost/thought-khoral-reference-agent:dev` |
| `thought-khoral-agent-gateway` | `localhost/thought-khoral-agent-gateway:dev` |
| `thought-khoral-agent-egress` | `localhost/thought-khoral-agent-egress:dev` |
| `thought-khoral-workspace-ui` | `localhost/thought-khoral-workspace-ui:dev` |

The stack uses the `thought-khoral-network` network. Its logical
`thought-khoral-postgres-data` volume is an explicit compatibility mapping to
the pre-migration external volume `n2n_postgres-data`, so the identity rename
does not abandon persisted PostgreSQL and Keycloak state.

## Verified maintenance checkpoint — 2026-11-19

The [approved build-input correction](.ai/specs/how/package-build-inputs-proposal.md)
is pushed at `74ac640`. All three corrected image builds and the default
eight-service smoke passed at the recorded source inputs. The containers were
subsequently stopped/removed and the external database volume preserved.
This deterministic HTTP/WebSocket smoke does not close Codex Task 9 opt-in
packaged-stack, rendered-browser or live-provider acceptance. See the
[opt-in Codex guide](docs/codex-local.md) for its separate evidence and gates.

## Prerequisites

- A running rootless Podman machine
- `podman-compose`
- `curl`
- For full local builds, the room gateway, memory engine, agent gateway, and
  UI repositories checked out beside this platform repository
- For pinned remote builds, immutable commit or release-tag refs for all four
  component repositories and network access to their GitHub remotes

## Start and verify

The Compose stack declares the logical volume `thought-khoral-postgres-data` as
external and maps it to the physical volume `n2n_postgres-data` by default
(override with `THOUGHT_KHORAL_POSTGRES_VOLUME`). Create that volume when it is
absent; `podman-compose up` does not create it, and `podman-compose down` does
not delete it.

```sh
podman volume exists n2n_postgres-data || podman volume create n2n_postgres-data
podman-compose up --build -d
bash scripts/smoke.sh
bash scripts/validate-kube.sh
```

After changing any locally checked-out component, recreate the service
containers so they use the newly built images:

```sh
podman-compose up --build -d --force-recreate
```

To build from pinned GitHub revisions rather than local sibling directories,
provide one ref for each source-built component:

```sh
sh scripts/build-remote.sh <gateway-ref> <memory-engine-ref> <agent-gateway-ref> <ui-ref>
bash scripts/smoke.sh
```

The helper validates all four staged source manifests before invoking Compose.
Its offline staging test is `sh scripts/test-build-remote.sh`; a live remote
build still requires those revisions to be published and reachable.

Open <http://localhost:8082>. Sign in through the ThoughtKhoral development
realm using one of these local-only accounts:

| Identity | Password | Retained `n2n_role` claim |
| --- | --- | --- |
| `alice` | `alice-dev-only` | `human` |
| `bob` | `bob-dev-only` | `human` |
| `facilitator-agent` | `agent-dev-only` | `agent` |

After login, the document title is `ThoughtKhoral workspace` and the browser
shows the explicit room-entry screen. Enter a valid room UUID, such as
`10000000-0000-4000-8000-000000000001`, and choose **Enter room** to reach the
authenticated collaborative room. The UI uses OAuth 2.0
Authorization Code with PKCE. Its browser socket sends a
`session.authenticate` JSON-RPC request containing the access token as its
first application message; the gateway never receives a token in a URL.

Stop only this Compose stack without deleting its named PostgreSQL volume:

```sh
podman-compose down
```

## Room v2 rehearsal

The room v2 profile runs beside the base stack on loopback ports 15432
(PostgreSQL), 18080 (room gateway), 18081 (Keycloak), and 18082 (workspace).
It uses a fresh database and Keycloak realm, separate Brief and Reference
Agent images and credentials, and private volumes for worker and dispatcher
receipts. The existing agent egress namespace confines both workers to
loopback. The gateways and workers are selected by immutable image ID or
repository digest.

Build each artifact separately from the workspace root. For local builds,
the Containerfiles under `thought-khoral-platform/containers/` are
`postgres.Containerfile`, `gateway.Containerfile`,
`agent-gateway.Containerfile`, `reference-agent.Containerfile`, and
`ui.Containerfile`. Build the Brief Agent using
`thought-khoral-agent-gateway/containers/brief-agent.Containerfile` with
`thought-khoral-agent-gateway` as the build context. The PostgreSQL image
must include the room v2 migrations. Build the base Keycloak, memory
engine, and egress images from the recipes listed in `compose.yaml` if
they are missing locally.

Set these variables to the selected artifacts. For local artifacts, use
`sha256:` followed by the ID from
`podman image inspect --format '{{.Id}}' IMAGE`.

- `THOUGHT_KHORAL_MULTI_AGENT_POSTGRES_IMAGE`
- `THOUGHT_KHORAL_MULTI_AGENT_ROOM_GATEWAY_IMAGE`
- `THOUGHT_KHORAL_MULTI_AGENT_AGENT_GATEWAY_IMAGE`
- `THOUGHT_KHORAL_MULTI_AGENT_BRIEF_AGENT_IMAGE`
- `THOUGHT_KHORAL_MULTI_AGENT_REFERENCE_AGENT_IMAGE`
- `THOUGHT_KHORAL_MULTI_AGENT_WORKSPACE_UI_IMAGE`

From the platform repository, create a private directory in a location
shared with the Podman machine, then compose the fixture.

```sh
mkdir -p ../.worktrees
export THOUGHT_KHORAL_MULTI_AGENT_RUN_DIR="$(mktemp -d "$(cd ../.worktrees && pwd)/room-v2.XXXXXX")"
node scripts/multi-agent-compose.mjs config
node scripts/multi-agent-compose.mjs up
node scripts/multi-agent-compose.mjs ps
```

Open the printed room URL in two isolated browser sessions and sign in
as Alice and Bob using the development accounts above. Alice publishes a
brief with a unique marker. Bob selects the Reference Agent and submits
the brief event ID as the entire `summarize-context` input. Verify the
result contains the marker and that its citation focuses the published
brief. Next, Alice submits the same ID through the Brief Agent's
`request-summary` skill. Verify one linked Reference Agent child, correct
requester and executor attribution, and the same ordered transcript after
reloading both sessions. Send a targeted message with a separate marker
and verify it stays out of Bob's transcript and both workers' issued
inputs. Record the selected image IDs and exact source revisions alongside
the observations.

Use `node scripts/multi-agent-compose.mjs down` with the same inputs to
stop the fixture. The generated realm and state are confined to the
rehearsal directory and volumes. The overlay can be verified without
starting services with `python3 scripts/tests/multi-agent-compose.py`.
The [2026-12-08 rehearsal record](docs/room-v2-rehearsal-2026-12-08.md)
lists the verified observations and artifact identities.

## Compatibility boundary

ThoughtKhoral is the active product and runtime identity. The existing
`n2n.room.v1` protocol, PostgreSQL database and role `n2n`, physical
`n2n_postgres-data` volume, development-only persisted credential values
`n2n-dev-only` and `n2n-admin-dev-only`, and `n2n_role` OIDC claim remain
unchanged for wire and persisted-data compatibility. Existing database
contents, record fields, and values in that volume remain unchanged as well.
These values are not aliases for new platform resources. The external volume
must already exist; it is created by the pre-migration stack and is
intentionally not deleted by `podman-compose down`.

## Local security boundary

Every password in this repository is intentionally marked `dev-only` and is
limited to the disposable local realm. Do not reuse these values or these
manifests in a production deployment. The tracked files contain no production
credentials. Host ports bind to loopback in Compose, containers cannot gain
privileges, and writable paths are explicit volumes or temporary filesystems.

The Kubernetes files mirror the ThoughtKhoral Compose service and environment
names. The validation script rejects active pre-migration labels, then passes each
workload manifest to `podman play kube --replace --start=false`;
Kubernetes-only Namespace and Service resources remain in the same files for
cluster parity.

## Local A2A reference-agent boundary

The two application services run non-root with read-only filesystems, all
capabilities dropped, no host ports, and no database credentials. The reference
agent uses UID 10002 and binds only `127.0.0.1:9090`; the gateway uses UID 10001.
They share the trusted `agent-egress` container's network and PID namespaces.
That container installs IPv4 and IPv6 default-deny OUTPUT filters before
either application starts and remains running to refresh allowed peer IPs.
The reference agent can use loopback only. The gateway additionally reaches
only the resolved room and Keycloak services on TCP 8080 and the configured
DNS resolver on UDP/TCP 53. Original-destination matching supports Kubernetes
Service DNAT. Compose refreshes the peer allowlist when service IPs change;
failed resolution revokes stale peer access.

Compose uses an internal network shared only with room gateway and Keycloak.
Kubernetes uses a NET_ADMIN init container plus `agent-egress-policy.yaml`;
apply all files in `kube/` with a NetworkPolicy-capable CNI. Adapt the DNS
selector to the cluster's DNS labels when needed. Podman does not enforce
NetworkPolicy, so its kernel filter remains mandatory. Setup failure prevents
application startup. Only the credential-free egress container has NET_ADMIN;
neither agent can change the filter. If the egress PID 1 exits, both agent
processes stop with their shared PID namespace rather than continuing under a
stale allowlist. Recover by recreating the egress owner and both dependent
containers together, then rerun `bash scripts/smoke-agent-egress.sh` and
`node scripts/smoke-agent-gateway.mjs`. The local all-service recovery command
is `podman-compose -f compose.yaml up -d --no-build --force-recreate`.
Kubernetes uses a one-shot egress init container plus CNI NetworkPolicy, not
this Compose PID fail-stop mechanism. No routable A2A Service exists.

The broker owns the five-minute lease. The dispatcher publishes at most three
distinct progress updates and one terminal update per invocation. Polling is
configurable; unsupported lease-duration and progress-rate settings are rejected.

`bash scripts/smoke.sh` authenticates the local Alice fixture, creates a fresh
room, invokes `summarize-context` and `extract-action-items`, and requires the
durable sequence of three progress events followed by exactly one cited terminal
result for each task. Its packet-capture harness creates a hidden Bob-only
targeted message and verifies that the authorized Alice packet excludes it.
After each terminal result, it continues observing the task for two seconds
(eight local polling intervals) and rejects any post-terminal lifecycle event,
including a delayed second success.

The local gateway client requests a 240-second access-token lifespan. Keycloak
can cross a second boundary between setting the issued-at and expiry claims.
The room gateway enforces a 300-second maximum on the signed claim difference.
For an existing dev realm, update the access-token lifespan on the
`thought-khoral-agent-gateway` client to four minutes. Startup realm import
only initializes a new realm.

`agent-gateway-client-dev-only` is the disposable local Keycloak client
credential; `reference-agent-inbound-dev-only` is the distinct local A2A
inbound bearer secret. The reference-agent receives only the latter, so it
cannot mint gateway workload tokens. Neither is a production secret.
Production deployment must inject managed service credentials and a distinct
inbound secret, then add workload identity and mTLS without changing the room
or A2A authority boundaries. Do not commit production credentials,
certificates, or private keys.
