# Local platform implementation

Follow the [root MVP foundation implementation plan](https://github.com/thoughtkhoral/thought-khoral/blob/main/.ai/specs/how/n2n-mvp-foundation-implementation-plan.md), the [ThoughtKhoral identity migration design](https://github.com/thoughtkhoral/thought-khoral/blob/main/.ai/specs/how/thoughtkhoral-identity-migration.md), and the root governance decisions before changing this project.

Implementation begins only after the relevant task is approved. Local composition must remain rootless, use explicit health checks, and keep credentials out of tracked files.

The accepted local [ThoughtKhoral identity decision](../decisions/002-thoughtkhoral-identity.md) renames this project to `thought-khoral-platform`. The `n2n.room.v1` wire value, database identifiers, and persisted values remain unchanged.

## Runtime identity

Compose uses project name `thought-khoral` and `thought-khoral-` service and
image names for PostgreSQL, Keycloak, the room gateway, memory engine,
agent-egress owner, reference agent, agent gateway, and workspace UI. The logical
volume `thought-khoral-postgres-data` is declared external and resolves to the
existing physical volume `n2n_postgres-data`; this exact legacy name is a
persisted-data compatibility exception, not an active product identity. By
default, build contexts consume the sibling room-gateway, memory-engine,
agent-gateway, and workspace-UI projects. `scripts/build-remote.sh` accepts
one immutable tag or commit for each of those four source repositories,
checks out each in the equivalent temporary sibling layout, and validates
that every required source path exists before starting Compose.
`THOUGHT_KHORAL_SOURCE_ROOT` selects that staged root without changing the
Containerfile paths.

### Approved build-input correction — 2026-11-19

The maintainer-approved [build-input amendment](package-build-inputs-proposal.md)
implements the existing [local MVP composition/start criteria](../what/local-mvp.md).
The build stages must retain their existing compiler and verification commands
and receive the following existing inputs in addition to their manifests and
source files:

| Build stage | Existing inputs required by the integrated code |
| --- | --- |
| Agent gateway | Its patched A2A `vendor/` and pinned `contracts/` directories. |
| Reference agent | The same gateway library's `vendor/` and `contracts/` directories. |
| Workspace UI | Its pinned `contracts/` and verification `scripts/` directories, including the published and candidate profile checks run by `prebuild`. |

The added COPY directives correct missing build inputs; they grant no new
runtime behavior or authority. Contract bytes, dependency locks, verification
hooks, runtime identities, networking and volume mappings remain unchanged by
this platform amendment. The amendment records approvals, exact image IDs,
failed attempts and the passing default-stack smoke; no new decision or What
behavior is introduced.

The gateway receives `THOUGHT_KHORAL_ALLOWED_ORIGINS`,
`THOUGHT_KHORAL_LISTEN_ADDRESS`, `THOUGHT_KHORAL_OIDC_AUDIENCE`,
`THOUGHT_KHORAL_OIDC_ISSUER`, `THOUGHT_KHORAL_OIDC_JWKS_URL`, and
`THOUGHT_KHORAL_SESSION_AUTH_TIMEOUT_MS`. Its entrypoint resolves the JWKS URL
into `THOUGHT_KHORAL_OIDC_JWKS`, which is the variable consumed by the gateway.
The UI bootstrap is served as `thought-khoral-bootstrap.js`, discovers the
application through the `thought-khoral-app-module` metadata name, and provides
authentication and socket adapters through `window.thoughtKhoralWorkspace`.
The bootstrap exposes an optional `roomId` suggestion plus `onEnterRoom` and
`onLeaveRoom` callbacks. It never supplies the hardcoded retained-room fallback
and never joins a room during module evaluation.

Kubernetes uses namespace `thought-khoral-dev`, ThoughtKhoral-prefixed resource
names, `app.kubernetes.io/part-of: thought-khoral`, and the
`thought-khoral.redhat.com/environment` label. The identity realm and client
use ThoughtKhoral names. Standard PostgreSQL and Keycloak environment-variable
names remain unchanged because they are external image interfaces.

## Compatibility boundary

### Approved conversation HTTP proxy correction — 2026-11-30

The maintainer approved the root
[routing correction](https://github.com/thoughtkhoral/thought-khoral/blob/main/.ai/specs/how/task9-browser-api-routing-proposal-2026-11-30.md)
after deployed same-origin catalog/defaults GETs returned the SPA HTML fallback
while direct broker GETs correctly returned JSON authentication errors.

The UI nginx host must forward only `/api/agent-conversations/v1/` to the
existing room gateway, preserving the full request path/query, method/body,
Authorization and Origin headers. A `proxy_pass` without a URI preserves the
public prefix. Keep `/ws` forwarding and static/deep-link behavior unchanged.
Do not expose `/internal`, add a generic `/api` proxy, redirect the client to
another origin, relax auth/CORS, log credentials or change protocol behavior.

`scripts/tests/ui-conversation-proxy.py` exercises actual nginx in disposable
internal-only test resources with a synthetic broker and synthetic bearer text.
It verifies catalog/default/error/POST forwarding, existing WebSocket headers,
static content and absence of internal-route forwarding. Retain the original
image's failing result, candidate mounted-config success and rebuilt baked-image
success. Cleanup must remove only label-verified owned resources on errors/signals.
`scripts/tests/ui-conversation-proxy-interruption.py` verifies SIGTERM/SIGINT both
during startup and during ordinary teardown. Teardown must defer interruption
until every owned resource has been checked, then fail the interrupted run.
Build only the UI production image from approved platform sources and unchanged
UI commit `29a940012adfeb796f59c5b89b00cab7a4d0df68`; record its exact image ID.
Preserve historical profile/image records. This approves local correction/tests
and rebuild only; changed-image activation and all provider use remain separate.

After any gateway address change, validate/reload nginx and verify the browser
WebSocket path. Dynamic-DNS redesign is outside this correction.

The PostgreSQL database and role remain `n2n`, the physical volume remains
`n2n_postgres-data`, and existing PostgreSQL and Keycloak database passwords
remain `n2n-dev-only`. Existing database contents stay in that volume, the
OIDC role claim remains `n2n_role`, and `n2n.room.v1` remains the wire contract.
These data and protocol values are documented exceptions, not active platform
identity aliases. The Keycloak bootstrap administrator password remains
`n2n-admin-dev-only` because an existing imported realm stores that credential
semantics; changing its environment value would not migrate persisted state.
The ThoughtKhoral realm allocates distinct fixture user UUIDs because Keycloak
stores user primary keys globally across realms. Reusing the legacy realm's
fixture UUIDs would collide during import; allocating new rows leaves every
legacy realm row and previously persisted room event unchanged.

## Local A2A isolation and fail-stop

Root [decision 007](https://github.com/thoughtkhoral/thought-khoral/blob/main/.ai/specs/decisions/007-a2a-agent-gateway-foundation.md) and the [local egress fail-stop design](../../../docs/superpowers/specs/2026-09-23-agent-egress-fail-stop-design.md) govern the deterministic reference deployment. Compose builds the separate agent gateway and reference-agent binaries, with distinct local bearer credentials, no database credentials or host-published agent ports, non-root UIDs 10001 and 10002, read-only filesystems, and dropped capabilities. The trusted `thought-khoral-agent-egress` sidecar alone has `NET_ADMIN`. It installs default-deny IPv4/IPv6 OUTPUT policy before agent startup, permits reference-agent loopback only, and permits gateway access only to the room gateway, Keycloak, and configured DNS resolver. In `--hold` mode it refreshes room/identity peer IPs without retaining a stale allowance after resolution or policy-update failure.

Both agents share the egress container's network and PID namespaces. Exiting the egress PID 1 stops both processes, including after an unrecoverable firewall-write failure. Recovery recreates the owner and dependents together; restarting one agent alone is not an isolation recovery procedure. Kubernetes uses a one-shot egress init container and CNI NetworkPolicy rather than this Compose PID fail-stop model. Local smoke checks cover the two skills, durable progress and cited terminal results, authorized-context filtering, and egress restrictions; a separate controlled-exit check covers sidecar fail-stop and recovery. This does not establish production workload identity, mutual TLS, remote admission, or a production egress guarantee.

## Verification

`scripts/test-bootstrap.mjs` checks the host source before the live smoke path:
the bootstrap must retain PKCE/session-authentication markers, expose an
optional query room and URL-only lifecycle callbacks, and contain neither a
hardcoded room fallback nor a client-side `room.join`. `scripts/smoke.sh`
rejects legacy Compose service/container identities, checks the complete
eight-service Compose roster, probes readiness of PostgreSQL, Keycloak, room
gateway, memory engine, and UI, and checks that the egress owner and both agent
containers are running. It then launches `scripts/browser-smoke.mjs`, which
starts with an
empty in-memory cookie jar, performs OAuth 2.0 Authorization Code with PKCE as
the documented `alice` development fixture, exchanges the returned code, opens
the UI WebSocket with the browser Origin, sends `session.authenticate`, and
explicitly joins the fixture room through the retained v1 protocol. The probe succeeds only
when the token actor and room replay responses prove an authenticated connected
room; access and refresh tokens are never printed.

`scripts/validate-kube.sh` scans every N2N occurrence. Wire and claim
compatibility terms are allowed only as exact YAML `value` scalars; database
identifiers and persisted credentials are allowed only as the exact value of
their expected environment entry, and the database URL and readiness command
must match their complete intended forms. An allowed term appearing elsewhere
on a line never exempts that line. `scripts/test-validate-kube.sh` copies the
real manifests into an isolated fixture and proves that active legacy labels,
an `n2n_role` metadata key, and an app name that also contains
`n2n.room.v1` are rejected before Podman parsing. The release check then asks
rootless Podman to parse every workload manifest and performs narrowly scoped
Compose cleanup without deleting the external PostgreSQL volume.
