# SPDX-License-Identifier: Apache-2.0
FROM docker.io/library/debian:bookworm-slim@sha256:3783cc01769c7b2b1b83a5c5ad96c815348e28ed7da68e2e3687004faa906251
COPY proxy/debian-packages-aarch64.lock /opt/codex/debian-packages.lock
RUN test "$(dpkg --print-architecture)" = arm64 \
    && apt-get update \
    && xargs apt-get install --yes --no-install-recommends --no-upgrade < /opt/codex/debian-packages.lock \
    && rm -rf /var/lib/apt/lists/*
COPY proxy/pi-provider.py scripts/pi-egress.py /opt/pi/
USER 10004:10004
ENTRYPOINT ["python3", "-B", "/opt/pi/pi-provider.py"]
