FROM docker.io/library/node:24.15-slim@sha256:682f301a9e8e5731d4bb1889182a2186fe65a312cc81ae86cea6038ef8b1603f

WORKDIR /opt/thought-khoral-pi-worker
COPY package.json package-lock.json ./
RUN npm ci --omit=dev --ignore-scripts --no-audit --no-fund
COPY contracts/ contracts/
COPY src/ src/

ENV THOUGHT_KHORAL_PI_WORKER_STATE_DIR=/var/lib/thought-khoral-pi-worker \
    THOUGHT_KHORAL_PI_WORKER_SECRET_FILE=/run/secrets/pi-worker
USER 10001:10001
EXPOSE 9093
ENTRYPOINT ["node", "src/main.mjs"]
