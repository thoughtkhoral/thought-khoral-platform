# SPDX-License-Identifier: Apache-2.0
FROM docker.io/library/rust:1.93-slim AS build

WORKDIR /source
COPY Cargo.toml Cargo.lock ./
COPY src/ src/
COPY vendor/ vendor/
COPY contracts/ contracts/
RUN cargo build --locked --release --bin thought-khoral-pi-mediator

FROM docker.io/library/debian:trixie-slim
RUN apt-get update \
    && apt-get install --yes --no-install-recommends ca-certificates \
    && rm -rf /var/lib/apt/lists/*
COPY --from=build /source/target/release/thought-khoral-pi-mediator /usr/local/bin/
USER 10001:10001
ENTRYPOINT ["/bin/sh", "-ec", "umask 077; mkdir -p \"$THOUGHT_KHORAL_PI_MEDIATOR_STATE_DIR\"; THOUGHT_KHORAL_PI_MEDIATOR_CLIENT_SECRET=$(cat /run/secrets/pi-workload); THOUGHT_KHORAL_PI_WORKER_SECRET=$(cat /run/secrets/pi-worker); export THOUGHT_KHORAL_PI_MEDIATOR_CLIENT_SECRET THOUGHT_KHORAL_PI_WORKER_SECRET; exec /usr/local/bin/thought-khoral-pi-mediator"]
