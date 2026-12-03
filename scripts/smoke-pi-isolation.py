#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Run the real Pi kernel policy, proxy and worker against isolated TLS fixtures."""
import argparse
import ipaddress
import json
from contextlib import ExitStack
from pathlib import Path
import subprocess
import tempfile
import time
import uuid

PROXY = "localhost/thought-khoral-pi-provider:dev"
MEDIATOR = "localhost/thought-khoral-pi-mediator:dev"
HOST = "api.enmaas.devshift.net"
PROVIDER_KEY = "pi-fixture-provider-credential"
INVOCATION_KEY = "pi-fixture-invocation-credential"
WORKLOAD_KEY = "pi-fixture-workload-credential"

TLS_SERVER = r'''
import http.server,json,socket,ssl,threading
class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self,*args): pass
    def do_POST(self):
        body=json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        assert self.path=="/v1/chat/completions"
        assert self.headers.get("Authorization")=="Bearer pi-fixture-provider-credential"
        assert body["model"]=="rits/meta-models/Muse-Spark-Open-816B-A42B-NVFP4" and body["stream"] is True
        assert not body.get("tools")
        assert json.loads(body["messages"][1]["content"])["entries"][-1]["text"]=="isolated mock turn"
        self.send_response(200); self.send_header("Content-Type","text/event-stream"); self.end_headers()
        for delta,finish in [({"role":"assistant","content":"isolated mock reply"},None),({},"stop")]:
            event={"id":"isolation","object":"chat.completion.chunk","created":1,"model":body["model"],"choices":[{"index":0,"delta":delta,"finish_reason":finish}]}
            self.wfile.write(("data: "+json.dumps(event)+"\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")
class IPv6(http.server.ThreadingHTTPServer):
    address_family=socket.AF_INET6
    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6,socket.IPV6_V6ONLY,1)
        super().server_bind()
context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
context.load_cert_chain("/fixture/ca.pem","/fixture/key.pem")
for family,address in [(http.server.ThreadingHTTPServer,("0.0.0.0",443)),(IPv6,("::",443))]:
    server=family(address,Handler)
    server.socket=context.wrap_socket(server.socket,server_side=True)
    threading.Thread(target=server.serve_forever,daemon=True).start()
threading.Event().wait()
'''

WORKER_PROBE = r'''
import hashlib,http.client,json,pathlib,sys,time,uuid
from datetime import datetime,timedelta,timezone
from contextlib import closing
token=pathlib.Path("/run/secrets/pi-worker").read_text()
task,room,actor,event=(str(uuid.uuid4()) for _ in range(4))
value={"profileVersion":"thought-khoral.room-text-turn.v1","agentId":"74686f75-6768-746b-686f-72616c000005",
       "taskId":task,"roomId":room,"requesterId":actor,"triggerEventId":event,"revision":1,
       "expiresAt":(datetime.now(timezone.utc)+timedelta(seconds=30)).isoformat(),
       "entries":[{"eventId":event,"sequence":1,"authorId":actor,"authorRole":"human","text":"isolated mock turn"}],
       "decisions":[]}
value["contextDigest"]=hashlib.sha256(json.dumps(value,sort_keys=True,separators=(",",":")).encode()).hexdigest()
headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"}
def call(method,path,body=None):
    with closing(http.client.HTTPConnection("thought-khoral-pi-agent",9093,timeout=3)) as con:
        con.request(method,path,body,headers)
        reply=con.getresponse()
        return reply.status,reply.read()
status,_=call("POST","/v1/turns",json.dumps(value).encode())
assert status==202,status
for _ in range(100):
    code,body=call("GET","/v1/receipts/"+task)
    if code==200:
        result=json.loads(body)
        assert result.get("status")=="completed" and result.get("text")=="isolated mock reply",result.get("code")
        print("The worker completed TLS mock inference through the pinned proxy.")
        break
    assert code==202,code
    time.sleep(.1)
else: raise RuntimeError("no terminal Pi receipt")
'''

DIRECT_PROBE = r'''
const net = require('node:net');
async function denied(host) {
  await new Promise((resolve,reject) => {
    const socket = net.connect({host,port:443});
    socket.setTimeout(650);
    socket.once('error', resolve);
    socket.once('timeout', () => { socket.destroy(); resolve(); });
    socket.once('connect', () => { socket.destroy(); reject(new Error('worker reached the provider directly')); });
  });
}
Promise.all(process.argv.slice(1).map(denied)).then(async () => {
  const health = await fetch('http://127.0.0.1:3128/health', {signal:AbortSignal.timeout(2000)});
  if (health.status !== 200) throw Error('loopback proxy was unreachable');
  console.log('Worker direct IPv4 and IPv6 connections denied; loopback proxy reachable.');
}).catch(error => { console.error(error.message); process.exitCode = 1; });
'''

CHECK_SECRET_MOUNTS = r'''
import os,pathlib,stat,sys
directory=pathlib.Path("/run/secrets")
mounts=[item for item in directory.iterdir() if item.name!="rhsm"]
assert sorted(item.name for item in mounts)==sorted(sys.argv[1:])
for item in mounts:
    assert item.stat().st_uid==os.getuid()
    assert stat.S_IMODE(item.stat().st_mode)==0o400
    assert item.read_bytes()
'''


def run(*args, input=None):
    result = subprocess.run(args, input=input, capture_output=True, timeout=35)
    if result.returncode:
        raise RuntimeError(f"{args[0]} {args[1]} exited {result.returncode}: {result.stderr.decode().strip()}")
    return (result.stdout + (result.stderr if args[1] == "logs" else b"")).decode().strip()


def inspect(kind, target):
    return json.loads(run("podman", kind, "inspect", target))[0]


def wait_for(condition, seconds=12):
    until = time.monotonic() + seconds
    while time.monotonic() < until:
        if condition():
            return
        time.sleep(.2)
    raise RuntimeError("isolation fixture did not reach the expected state")


def succeeds(*args):
    return subprocess.run(args, capture_output=True, timeout=5).returncode == 0


def main(worker_image):
    nonce = uuid.uuid4().hex[:8]
    project = f"tk-pi-net-{nonce}"
    names = run("podman", "network", "ls", "--format", "{{.Name}}").splitlines()
    used = [ipaddress.ip_network(row["subnet"]) for name in names
            for row in inspect("network", name).get("subnets", []) if ":" not in row["subnet"]]
    candidates = (ipaddress.ip_network(f"10.109.{index}.0/24") for index in range(120, 150))
    available = [candidate for candidate in candidates if not any(candidate.overlaps(other) for other in used)]
    internal_cidr, provider_cidr = available[:2]
    endpoint = str(internal_cidr.network_address + 2)
    provider_v6 = f"fd77:{nonce[:4]}:{nonce[4:]}::/64"
    policy = ["--pull=never", "--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges"]

    with tempfile.TemporaryDirectory(prefix=project, dir="/private/tmp") as temporary, ExitStack() as cleanup:
        folder = Path(temporary)
        folder.chmod(0o755)
        run("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1",
            "-subj", "/CN=" + HOST, "-addext", "subjectAltName=DNS:" + HOST,
            "-keyout", str(folder / "key.pem"), "-out", str(folder / "ca.pem"))
        (folder / "key.pem").chmod(0o444)

        def network(suffix, *args):
            name = project + suffix
            run("podman", "network", "create", "--internal", *args, name)
            cleanup.callback(run, "podman", "network", "rm", name)
            assert inspect("network", name)["internal"]
            return name

        internal = network("-internal", "--subnet", str(internal_cidr))
        provider = network("-provider", "--ipv6", "--subnet", str(provider_cidr), "--subnet", provider_v6)

        def secret(suffix, value):
            name = project + suffix
            run("podman", "secret", "create", name, "-", input=value.encode())
            cleanup.callback(run, "podman", "secret", "rm", name)
            return name

        def mount(name, target, uid):
            return ["--secret", f"{name},target={target},uid={uid},gid={uid},mode=0400"]

        provider_secret = secret("-provider-key", PROVIDER_KEY)
        invocation_secret = secret("-worker-key", INVOCATION_KEY)
        workload_secret = secret("-workload-key", WORKLOAD_KEY)
        state = project + "-state"
        run("podman", "volume", "create", state)
        cleanup.callback(run, "podman", "volume", "rm", state)

        def container(suffix, *args):
            name = project + suffix
            identifier = run("podman", "run", "-d", "--name", name, *policy, *args)
            cleanup.callback(run, "podman", "rm", "-f", identifier)
            return identifier

        tls = container("-tls", "--network", provider, "--network-alias", HOST,
                        "--sysctl", "net.ipv4.ip_unprivileged_port_start=443", "--volume", str(folder) + ":/fixture:ro", "--entrypoint", "python3",
                        PROXY, "-B", "-c", TLS_SERVER)
        positive = "import socket,sys; [(socket.create_connection((addr,443),2).close()) for addr in sys.argv[1:]]"
        try:
            wait_for(lambda: succeeds("podman", "exec", tls, "python3", "-B", "-c", positive, "127.0.0.1", "::1"))
        except RuntimeError:
            if inspect("container", tls)["State"]["Running"]:
                run("podman", "exec", tls, "python3", "-B", "-c", positive, "127.0.0.1", "::1")
            raise RuntimeError(run("podman", "logs", tls) or "TLS fixture exited without logs")
        mock = inspect("container", tls)["NetworkSettings"]["Networks"][provider]
        ipv4, ipv6 = mock["IPAddress"], mock["GlobalIPv6Address"]
        assert ipaddress.ip_address(ipv4) in provider_cidr
        assert ipaddress.ip_address(ipv6) in ipaddress.ip_network(provider_v6)
        for family, host in [("IPv4", ipv4), ("IPv6", ipv6)]:
            print(f"Checking the disposable {family} provider route.", flush=True)
            run("podman", "run", "--rm", *policy, "--network", provider, "--entrypoint", "python3",
                PROXY, "-B", "-c", positive, host)

        owner = container("-owner", "--user", "0:0", "--cap-add", "NET_ADMIN",
                          "--network", f"{internal}:ip={endpoint},alias=thought-khoral-pi-agent",
                          "--network", provider, "--tmpfs", "/run",
                          "--sysctl", "net.ipv4.ip_forward=0", "--sysctl", "net.ipv6.conf.all.forwarding=0",
                          "-e", "THOUGHT_KHORAL_PI_WORKER_ADDRESS=" + endpoint,
                          "-e", "THOUGHT_KHORAL_PI_INTERNAL_CIDR=" + str(internal_cidr),
                          "--entrypoint", "python3", PROXY, "-B", "/opt/pi/pi-egress.py")
        wait_for(lambda: succeeds("podman", "exec", owner, "test", "-f", "/run/pi-policy-ready"))
        paths = inspect("container", owner)["NetworkSettings"]["Networks"]
        assert set(paths) == {internal, provider}
        assert paths[internal]["IPAddress"] == endpoint
        assert paths[provider]["GlobalIPv6Address"]
        for family in ("iptables", "ip6tables"):
            rules = run("podman", "exec", owner, family, "-S").splitlines()
            for direction in ("INPUT", "OUTPUT", "FORWARD"):
                assert next(line for line in rules if line.startswith(f"-A {direction} ")) == f"-A {direction} -j THOUGHT_PI_{direction}"
                assert f"-A THOUGHT_PI_{direction} -j DROP" in rules
        print("IPv4 and IPv6 routes and default-deny kernel rules verified.", flush=True)

        namespace = ["--network", "container:" + owner, "--pid", "container:" + owner]
        proxy = container("-proxy", *namespace, "--volume", str(folder / "ca.pem") + ":/fixture/ca.pem:ro",
                          "-e", "SSL_CERT_FILE=/fixture/ca.pem", *mount(provider_secret, "pi-provider", 10004), PROXY)
        wait_for(lambda: succeeds("podman", "exec", proxy, "python3", "-B", "/opt/pi/pi-provider.py", "--health"))
        worker = container("-worker", *namespace, "--tmpfs", "/tmp",
                           "--volume", state + ":/var/lib/thought-khoral-pi-worker:U",
                           "-e", "THOUGHT_KHORAL_PI_WORKER_STATE_DIR=/var/lib/thought-khoral-pi-worker/state",
                           *mount(invocation_secret, "pi-worker", 10001), worker_image)
        worker_health = "fetch('http://127.0.0.1:3128/health').then(x=>process.exit(x.status===200?0:1)).catch(()=>process.exit(1))"
        wait_for(lambda: succeeds("podman", "exec", worker, "node", "-e", worker_health))
        run("podman", "exec", proxy, "python3", "-B", "-c", CHECK_SECRET_MOUNTS, "pi-provider")
        worker_secrets = """const fs = require('node:fs');
const list = fs.readdirSync('/run/secrets').filter(name => name !== 'rhsm');
const st = fs.statSync('/run/secrets/pi-worker');
if (list.join(',') !== 'pi-worker' || st.uid !== process.getuid() || (st.mode & 511) !== 256) process.exit(1);"""
        run("podman", "exec", worker, "node", "-e", worker_secrets)
        run("podman", "run", "--rm", *policy, "--network", "none",
            *mount(invocation_secret, "pi-worker", 10001), *mount(workload_secret, "pi-workload", 10001),
            "--entrypoint", "/bin/sh", MEDIATOR, "-ec",
            'test "$(ls -1 /run/secrets | grep -vx rhsm | xargs)" = "pi-worker pi-workload"; '
            'test "$(stat -c %a:%u /run/secrets/pi-workload)" = 400:10001; test -r /run/secrets/pi-worker')
        print("Provider, invocation and workload credential mounts verified for their recipients.", flush=True)
        print(run("podman", "exec", worker, "node", "-e", DIRECT_PROBE, ipv4, ipv6), flush=True)
        print(run("podman", "run", "--rm", *policy, "--network", internal,
                  *mount(invocation_secret, "pi-worker", 10004), "--entrypoint", "python3",
                  PROXY, "-B", "-c", WORKER_PROBE), flush=True)
        run("podman", "stop", "-t", "1", proxy)
        wait_for(lambda: not inspect("container", owner)["State"]["Running"])
        wait_for(lambda: not inspect("container", worker)["State"]["Running"])
        print("Proxy loss stopped the namespace owner and worker.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker-image", required=True, help="reviewed standalone Pi worker image")
    main(parser.parse_args().worker_image)
