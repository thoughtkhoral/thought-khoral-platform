#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the broker, mediator and Pi SDK worker against an isolated loopback mock."""
import argparse
import base64
from contextlib import ExitStack
import json
import os
from pathlib import Path
import signal
import socket
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import uuid

ISSUER = "http://fixture.invalid/realms/pi"
BROWSER_AUDIENCE = "thought-khoral-pi-fixture-ui"
WORKLOAD_AUDIENCE = "thought-khoral-pi-room-broker"
CLIENT = "thought-khoral-pi-mediator"
AGENT = "74686f75-6768-746b-686f-72616c000005"
PROFILE = "thought-khoral.room-text-turn.v1"
POSTGRES = "docker.io/pgvector/pgvector:0.8.1-pg17-trixie"
PASSWORD = "pi-room-disposable-fixture"


def run(*argv, **kwargs):
    return subprocess.check_output(argv, timeout=180, **kwargs).decode().strip()


def stop(process):
    if process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
        except ProcessLookupError:
            return
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait(timeout=5)


def wait_for(condition, seconds=15):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if result := condition():
            return result
        time.sleep(0.1)
    raise RuntimeError("Pi room fixture condition timed out")


def json_file(path, data):
    with path.open("w", encoding="utf-8") as destination:
        json.dump(data, destination)


def b64(data):
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def jwt(key, audience, subject, lifespan=180, **claims):
    now = int(time.time())
    header = {"alg": "RS256", "kid": "pi-fixture"}
    body = {"iss": ISSUER, "aud": audience, "sub": subject, "iat": now, "exp": now + lifespan, **claims}
    payload = (b64(json.dumps(header).encode()) + "." + b64(json.dumps(body).encode())).encode()
    signature = subprocess.check_output(["openssl", "dgst", "-sha256", "-sign", str(key)], input=payload)
    return payload.decode() + "." + b64(signature)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *_args):
        raise RuntimeError("Unexpected fixture redirect")


opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect())


def http(url, token=None, body=None):
    headers = {"authorization": "Bearer " + token} if token else {}
    if body is not None:
        headers["content-type"] = "application/json"
    request = urllib.request.Request(url, headers=headers,
                                     data=json.dumps(body).encode() if body is not None else None)
    try:
        with opener.open(request, timeout=3) as response:
            data = response.read()
            return response.status, json.loads(data) if data else None
    except urllib.error.HTTPError as error:
        return error.code, None


def new_port():
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        return listener.getsockname()[1]


def build(repo, target, *args):
    subprocess.run(
        ["cargo", *args, "--offline", "--manifest-path", str(repo / "Cargo.toml")],
        check=True, timeout=300, env={**os.environ, "CARGO_TARGET_DIR": str(target)},
    )



def browser_config(path, ui, broker_url, origin, room, tokens):
    # This host fixture issues synthetic tokens for the disposable broker.
    # The application entry point and actual WebSocket protocol are unchanged.
    bootstrap = (Path(__file__).resolve().parent.parent / "ui/thought-khoral-bootstrap.js").read_text()
    authenticator = bootstrap.split("class AuthenticatedSocket", 1)[1].split("await finishAuthorizationCallback();", 1)[0]
    inline = ("class AuthenticatedSocket" + authenticator + "\n"
              + "const tokens = " + json.dumps(dict(zip(["alice", "bob"], tokens))) + ";\n"
              + "const who = new URL(location.href).searchParams.get('fixture');\n"
              + "if (!Object.hasOwn(tokens, who)) throw new Error('Unknown fixture participant');\n"
              + "window.thoughtKhoralWorkspace = { roomId: " + json.dumps(room) + ", "
              + "participantRole: 'human', piRoomTurns: true, getAccessToken: async () => tokens[who], "
              + "createSocket: (url, token) => new AuthenticatedSocket(url, token) };\n"
              + "await import('/src/main.tsx');")
    config = f"""
import base from {json.dumps(str(ui / "vite.config.ts"))};
const fixture = {{
  name: 'pi-room-browser-fixture',
  transformIndexHtml: {{
    order: 'pre',
    handler(html) {{
      return html.replace('<script type="module" src="/src/main.tsx"></script>',
        {json.dumps('<script type="module">' + inline + '</script>')});
    }}
  }}
}};
export default {{
  ...base,
  root: {json.dumps(str(ui))},
  plugins: [...base.plugins, fixture],
  server: {{
    host: '127.0.0.1',
    port: {origin.rsplit(':',1)[-1]},
    strictPort: true,
    proxy: {{
      '/ws': {{ target: {json.dumps(broker_url)}, ws: true }},
      '/api/room-text-turns/v1': {{ target: {json.dumps(broker_url)} }}
    }}
  }}
}};
"""
    path.write_text(config)

def main(options):
    broker = options.broker.resolve(strict=True)
    mediator = options.mediator.resolve(strict=True)
    worker_fixture = (options.worker / "fixtures/room-mock.mjs").resolve(strict=True)
    broker_target = (options.broker_target or broker / "target").resolve()
    mediator_target = (options.mediator_target or mediator / "target").resolve()
    build(broker, broker_target, "build", "--bin", "thought-khoral-room-gateway")
    build(mediator, mediator_target, "test", "--lib", "--no-run")
    os.umask(0o077)
    with tempfile.TemporaryDirectory(prefix="tk-pi-room-") as temp, ExitStack() as cleanup:
        directory = Path(temp)
        box = run("podman", "run", "--pull=never", "--detach",
                  "--name", "tk-pi-room-" + uuid.uuid4().hex[:10],
                  "--publish", "127.0.0.1::5432", "--tmpfs", "/var/lib/postgresql/data",
                  "-e", "POSTGRES_DB=pi_fixture", "-e", "POSTGRES_USER=pi_fixture",
                  "-e", "POSTGRES_PASSWORD=" + PASSWORD, POSTGRES)
        cleanup.callback(run, "podman", "rm", "-f", box)
        port = run("podman", "port", box, "5432/tcp").rsplit(":", 1)[1]
        wait_for(lambda: subprocess.run(
            ["podman", "exec", box, "pg_isready", "-h", "127.0.0.1", "-U", "pi_fixture"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=4).returncode == 0)

        def sql(value):
            return run("podman", "exec", "-i", box, "psql", "-X", "-Atq", "-v", "ON_ERROR_STOP=1",
                       "-U", "pi_fixture", "-d", "pi_fixture", input=value.encode())

        for migration in sorted((broker / "migrations").glob("*.sql")):
            sql(migration.read_text())

        room, other_room, alice, bob = (str(uuid.uuid4()) for _ in range(4))
        for test_room, text, delivery, audience in [
            (room, "public fixture seed", "room", []),
            (room, "targeted fixture canary", "mentioned", [bob]),
            (other_room, "other room fixture canary", "room", []),
        ]:
            sequence = 2 if audience else 1
            mentions = [{"type": "participant", "id": bob, "token": "bob"}] if audience else []
            payload = json.dumps({"text": text, "delivery": delivery, "mentions": mentions,
                                  "audienceIds": audience})
            sql(f"INSERT INTO room_events(event_id,room_id,sequence,request_id,event_type,"
                f"actor_id,actor_role,payload,occurred_at) VALUES "
                f"('{uuid.uuid4()}','{test_room}',{sequence},'{uuid.uuid4()}','message.created',"
                f"'{alice}','human','{payload}'::jsonb,CURRENT_TIMESTAMP);")

        key = directory / "fixture-key"
        run("openssl", "genpkey", "-algorithm", "RSA", "-pkeyopt", "rsa_keygen_bits:2048",
            "-out", str(key), stderr=subprocess.DEVNULL)
        modulus = run("openssl", "rsa", "-in", str(key), "-noout", "-modulus").split("=", 1)[1]
        jwks = {"keys": [{"kid": "pi-fixture", "kty": "RSA", "alg": "RS256", "use": "sig",
                          "n": b64(bytes.fromhex(modulus)), "e": "AQAB"}]}
        actor_tokens = [jwt(key, BROWSER_AUDIENCE, actor, lifespan=600, n2n_role="human",
                            name=display_name) for actor, display_name in [(alice, "Alice Human"), (bob, "Bob Human")]]
        ui_origin = f"http://127.0.0.1:{new_port()}" if options.browser_ui else "http://127.0.0.1:8082"

        def launch(argv, name, environment=None):
            log = cleanup.enter_context((directory / f"{name}.log").open("wb"))
            process = subprocess.Popen(argv, env=environment, stdout=log, stderr=log, start_new_session=True)
            cleanup.callback(stop, process)
            return process

        address = f"127.0.0.1:{new_port()}"
        broker_url = f"http://{address}/"
        launch([broker_target / "debug/thought-khoral-room-gateway"], "broker", {
            **os.environ,
            "DATABASE_URL": f"postgres://pi_fixture:{PASSWORD}@127.0.0.1:{port}/pi_fixture",
            "THOUGHT_KHORAL_LISTEN_ADDRESS": address,
            "THOUGHT_KHORAL_OIDC_ISSUER": ISSUER,
            "THOUGHT_KHORAL_OIDC_AUDIENCE": BROWSER_AUDIENCE,
            "THOUGHT_KHORAL_OIDC_JWKS": json.dumps(jwks),
            "THOUGHT_KHORAL_ALLOWED_ORIGINS": ui_origin,
            "THOUGHT_KHORAL_PI_ROOM_ADMISSION_JSON": json.dumps({"roomId": room, "humanIds": [alice, bob]}),
        })

        def health():
            try:
                return http(broker_url + "health")[0] == 200
            except urllib.error.URLError:
                return False

        wait_for(health)
        worker_dir, mediator_dir = directory / "worker", directory / "mediator"
        worker_dir.mkdir(mode=0o700)
        mediator_dir.mkdir(mode=0o700)
        worker_secret = "worker-fixture-" + uuid.uuid4().hex
        capture = directory / "requests.jsonl"
        ready = directory / "worker.port"
        worker_config = directory / "worker.json"
        json_file(worker_config, {"stateDirectory": str(worker_dir), "workerSecret": worker_secret,
                                   "capture": str(capture), "ready": str(ready)})
        launch(["node", worker_fixture, worker_config], "worker")
        wait_for(ready.is_file)
        stop_file = directory / "stop"
        fixture = directory / "mediator.json"
        json_file(fixture, {"broker": broker_url, "worker": f"http://127.0.0.1:{ready.read_text()}/",
                            "workloadToken": jwt(key, WORKLOAD_AUDIENCE, "pi-fixture", lifespan=240, azp=CLIENT),
                            "timeoutSeconds": 225 if options.browser_ui else 45,
                            "workerSecret": worker_secret, "stateDir": str(mediator_dir), "stop": str(stop_file)})
        mediator_run = launch(["cargo", "test", "--offline", "--lib", "--manifest-path", mediator / "Cargo.toml",
                               "pi_mediator::tests::run_platform_room_fixture", "--", "--ignored", "--exact"],
                              "mediator", {**os.environ, "CARGO_TARGET_DIR": str(mediator_target),
                                            "THOUGHT_KHORAL_PI_FIXTURE_FILE": str(fixture)})
        if options.browser_ui:
            ui = options.browser_ui.resolve(strict=True)
            config = directory / "vite.pi-fixture.mjs"
            browser_config(config, ui, broker_url, ui_origin, room, actor_tokens)
            browser = launch(["node", ui / "node_modules/vite/bin/vite.js", "--config", config], "vite")

            def browser_ready():
                if browser.poll() is not None:
                    raise RuntimeError("Browser fixture UI could not start")
                try:
                    return opener.open(ui_origin, timeout=2).status == 200
                except urllib.error.URLError:
                    return False

            wait_for(browser_ready)
            print(json.dumps({"alice": ui_origin + "/?fixture=alice", "bob": ui_origin + "/?fixture=bob",
                              "room": room, "completionFile": str(options.browser_done)}), flush=True)
            wait_for(options.browser_done.is_file, 210)
            replies = sql(f"SELECT payload->>'text' FROM room_events WHERE room_id='{room}' "
                          f"AND actor_id='{AGENT}' ORDER BY sequence").splitlines()
            assert replies == ["Pi fixture reply 1", "Pi fixture reply 2"]
        else:
            api = broker_url + "api/room-text-turns/v1/"
            for index, token in enumerate(actor_tokens, 1):
                request = {"profileVersion": PROFILE, "agentId": AGENT, "requestId": str(uuid.uuid4()),
                           "roomId": room, "delivery": "room", "text": f"Public fixture turn {index}"}
                status, accepted = http(api + "turns", token, request)
                assert status == 202, status
                assert http(api + "turns", token, request) == (202, accepted)
                task_path = api + f"rooms/{room}/tasks/{accepted['taskId']}"

                def completed():
                    status, view = http(task_path, actor_tokens[index % 2])
                    assert status == 200, status
                    assert view["state"] in ("reserved", "running", "completed"), view["state"]
                    return view if view["state"] == "completed" else None

                view = wait_for(completed, 25)
                assert sql(f"SELECT payload->>'text' FROM room_events WHERE event_id='{view['replyEventId']}'"
                           f" AND room_id='{room}' AND actor_id='{AGENT}'") == f"Pi fixture reply {index}"
        stop_file.touch()
        assert mediator_run.wait(timeout=10) == 0
        requests = [json.loads(line) for line in capture.read_text().splitlines()]
        assert len(requests) == 2
        for index, request in enumerate(requests, 1):
            assert request == {
                "number": index, "path": "/v1/chat/completions", "expectedModel": True,
                "unauthenticatedLocalProxy": True, "noTools": True, "publicSeed": True,
                "privateSeed": False, "crossRoomSeed": False, "sawPriorPiReply": index == 2,
                "trigger": ("@pi-agent " if options.browser_ui else "") + f"Public fixture turn {index}",
            }
        assert sql(f"SELECT count(*) FROM room_events WHERE room_id='{room}' AND actor_id='{AGENT}'") == "2"
        print("Pi room mock passed: two humans, two SDK turns, two persisted replies, private canaries excluded.")
        if options.browser_ui and options.browser_report:
            json_file(options.browser_report, {"browserFixture": True, "identity": "signed disposable fixture tokens",
                                               "provider": "loopback mock", "requests": requests, "replies": 2})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ["broker", "mediator"]:
        parser.add_argument("--" + name, type=Path, required=True)
        parser.add_argument("--" + name + "-target", type=Path)
    parser.add_argument("--worker", type=Path, required=True, help="standalone Pi agent checkout")
    parser.add_argument("--browser-ui", type=Path)
    parser.add_argument("--browser-done", type=Path)
    parser.add_argument("--browser-report", type=Path)
    options = parser.parse_args()
    if bool(options.browser_ui) != bool(options.browser_done):
        parser.error("--browser-ui and --browser-done must be supplied together")
    if options.browser_done and options.browser_done.exists():
        parser.error("browser completion file already exists")
    main(options)
