#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Mint and verify the Pi service token in a disposable Keycloak realm."""
from contextlib import ExitStack
import json
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parent.parent
PROBE = r'''
import base64,json,time,urllib.parse,urllib.request,urllib.error
url="http://pi-keycloak:8080/realms/thought-khoral/protocol/openid-connect/token"
body=urllib.parse.urlencode(dict(grant_type="client_credentials",client_id="thought-khoral-pi-mediator",
                                client_secret="pi-workload-fixture-only")).encode()
opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))
for _ in range(60):
    try:
        with opener.open(urllib.request.Request(url,data=body),timeout=3) as response:
            token=json.load(response)["access_token"]
        break
    except (OSError,urllib.error.URLError):
        time.sleep(.7)
else:
    raise RuntimeError("Disposable Keycloak did not mint the Pi token")
claims=json.loads(base64.urlsafe_b64decode(token.split(".")[1]+"==="))
aud=claims["aud"] if isinstance(claims["aud"],list) else [claims["aud"]]
assert claims["azp"]=="thought-khoral-pi-mediator"
assert "thought-khoral-pi-room-broker" in aud and "thought-khoral-room-gateway" not in aud
assert claims["exp"]-claims["iat"] in (240,241)
print("Keycloak minted a distinct Pi workload audience and a token below the broker ceiling.")
'''


def run(*args, timeout=25):
    result = subprocess.run(args, capture_output=True, timeout=timeout)
    if result.returncode:
        raise RuntimeError(f"{args[0]} {args[1]} fixture failed ({result.returncode}): {result.stderr.decode().strip()}")
    return result.stdout.decode().strip()


def main():
    prefix = "tk-pi-id-" + uuid.uuid4().hex[:8]
    with tempfile.TemporaryDirectory(prefix=prefix, dir="/private/tmp") as directory, ExitStack() as cleanup:
        fixture = Path(directory) / "thought-khoral-realm.json"
        realm = json.loads((ROOT / "keycloak/thought-khoral-dev-realm.json").read_text())
        client = json.loads((ROOT / "keycloak/pi-mediator-client.json").read_text())
        assert "secret" not in client and all(row["clientId"] != client["clientId"] for row in realm["clients"])
        realm["clients"].append({**client, "secret": "pi-workload-fixture-only"})
        fixture.write_text(json.dumps(realm))
        fixture.chmod(0o644)
        network = prefix + "-internal"
        run("podman", "network", "create", "--internal", network)
        cleanup.callback(run, "podman", "network", "rm", network)

        def service(name, alias, *args):
            identifier = run("podman", "run", "--pull=never", "-d", "--name", prefix + name,
                             "--network", network, "--network-alias", alias, *args)
            cleanup.callback(run, "podman", "rm", "-f", identifier)
            return identifier

        database = service("-db", "pi-keycloak-db", "--tmpfs", "/var/lib/postgresql/data",
                           "-e", "POSTGRES_DB=keycloak", "-e", "POSTGRES_USER=fixture",
                           "-e", "POSTGRES_PASSWORD=pi-keycloak-disposable-only",
                           "docker.io/pgvector/pgvector:0.8.1-pg17-trixie", "postgres", "-c", "shared_buffers=16MB")
        for _ in range(40):
            probe = subprocess.run(["podman", "exec", database, "pg_isready", "-h", "127.0.0.1",
                                    "-d", "keycloak", "-U", "fixture"], capture_output=True, timeout=4)
            if probe.returncode == 0:
                break
            time.sleep(.25)
        else:
            raise RuntimeError("Disposable identity database unavailable")
        service("-keycloak", "pi-keycloak", "--volume", str(fixture) + ":/opt/keycloak/data/import/thought-khoral-realm.json:ro",
                "-e", "KC_DB=postgres", "-e", "KC_DB_URL=jdbc:postgresql://pi-keycloak-db:5432/keycloak",
                "-e", "KC_DB_USERNAME=fixture", "-e", "KC_DB_PASSWORD=pi-keycloak-disposable-only",
                "-e", "KC_HOSTNAME=http://pi-keycloak:8080", "-e", "KC_HTTP_ENABLED=true",
                "-e", "JAVA_OPTS_KC_HEAP=-Xms48m -Xmx220m",
                "-e", "JAVA_OPTS_APPEND=-XX:ActiveProcessorCount=2 -XX:MaxMetaspaceSize=190m",
                "localhost/thought-khoral-keycloak:dev", "start", "--optimized", "--import-realm")
        print(run("podman", "run", "--rm", "--pull=never", "--network", network, "--entrypoint", "python3",
                  "localhost/thought-khoral-pi-provider:dev", "-B", "-c", PROBE, timeout=80))


if __name__ == "__main__":
    main()
