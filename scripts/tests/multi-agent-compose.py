#!/usr/bin/env python3
"""Check the real Podman Compose plan without activating services."""
import os
import json
from pathlib import Path
import shlex
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[2]
IMAGES = ("POSTGRES", "ROOM_GATEWAY", "AGENT_GATEWAY", "BRIEF_AGENT", "REFERENCE_AGENT", "WORKSPACE_UI")
ENV = {
    f"THOUGHT_KHORAL_MULTI_AGENT_{name}_IMAGE": "sha256:" + str(index) * 64
    for index, name in enumerate(IMAGES, 1)
}
ENV.update(
    THOUGHT_KHORAL_PLATFORM_ROOT=str(ROOT),
    THOUGHT_KHORAL_MULTI_AGENT_REALM="/tmp/fixture-realm.json",
    THOUGHT_KHORAL_MULTI_AGENT_BRIEF_ID="50000000-0000-4000-8000-000000000001",
    THOUGHT_KHORAL_MULTI_AGENT_ADMISSIONS_JSON="[]",
    THOUGHT_KHORAL_MULTI_AGENT_DELEGATIONS_JSON="[]",
    THOUGHT_KHORAL_MULTI_AGENT_BRIEF_SECRET="brief-test-only",
    THOUGHT_KHORAL_MULTI_AGENT_REFERENCE_SECRET="reference-test-only",
    THOUGHT_KHORAL_MULTI_AGENT_GATEWAY_SECRET="workload-test-only",
    THOUGHT_KHORAL_POSTGRES_PORT="15432",
    THOUGHT_KHORAL_KEYCLOAK_PORT="18081",
    THOUGHT_KHORAL_GATEWAY_PORT="18080",
    THOUGHT_KHORAL_UI_PORT="18082",
    THOUGHT_KHORAL_NETWORK_NAME="fixture-multi-network",
    THOUGHT_KHORAL_POSTGRES_VOLUME="fixture-multi-postgres",
    THOUGHT_KHORAL_EGRESS_NAME="fixture-multi-egress",
)


def compose(overlay=False, env=None):
    args = ["podman-compose", "-p", "fixture-multi", "-f", "compose.yaml"]
    if overlay:
        args += ["-f", "compose.multi-agent.yaml"]
    return subprocess.run(
        args + ["config", "--services"], cwd=ROOT, capture_output=True, text=True, timeout=20,
        env={key: value for key, value in os.environ.items() if not key.startswith("THOUGHT_KHORAL_")} | (env or {}),
    )

def generated():
    with tempfile.TemporaryDirectory() as tmp:
        engine = Path(tmp) / "podman"
        engine.write_text('#!/usr/bin/env python3\nimport sys\nprint("[]" if "ps" in sys.argv else "")\n')
        engine.chmod(0o700)
        result = subprocess.run([
            "podman-compose", "--podman-path", str(engine), "--dry-run", "--verbose",
            "-p", "fixture-multi", "-f", "compose.yaml", "-f", "compose.multi-agent.yaml",
            "up", "--no-start", "--no-build",
        ], cwd=ROOT, capture_output=True, text=True, timeout=30, env=os.environ | ENV)
        if result.returncode:
            raise AssertionError(result.stderr)
        commands = [
            shlex.split(line[line.index(str(engine)):])
            for line in result.stderr.splitlines() if str(engine) + " create " in line
        ]
        return {
            next(arg.split("=", 1)[1] for arg in command if arg.startswith("--name=")): command
            for command in commands
        }


class MultiAgentCompose(unittest.TestCase):
    def test_base_keeps_legacy_endpoints_and_has_no_room_skill_workers(self):
        result = compose()
        self.assertEqual(result.returncode, 0, result.stderr)
        services = result.stdout.splitlines()
        self.assertEqual(len(services), 8)
        self.assertNotIn("thought-khoral-brief-agent", services)

    def test_overlay_requires_explicit_images_and_secrets(self):
        result = compose(True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("THOUGHT_KHORAL_MULTI_AGENT", result.stderr)

    def test_profile_keeps_workers_independent_and_on_governed_loopback(self):
        services = generated()
        self.assertEqual(len(services), 9)
        service = lambda name: services[f"fixture-multi_thought-khoral-{name}_1"]
        for name in IMAGES:
            self.assertIn(ENV[f"THOUGHT_KHORAL_MULTI_AGENT_{name}_IMAGE"], service(name.lower().replace("_", "-")))
        for name, uid in (("reference-agent", "10002"), ("brief-agent", "10026")):
            worker = service(name)
            self.assertIn("--network=container:fixture-multi-egress", worker)
            self.assertIn("container:fixture-multi-egress", worker)
            self.assertIn(f"{uid}:{uid}", worker)
            self.assertIn("--read-only", worker)
            self.assertFalse(any("THOUGHT_KHORAL_AGENT_GATEWAY_CLIENT_SECRET" in arg for arg in worker))
            self.assertFalse(any(arg == "-p" or arg.startswith("--publish") for arg in worker))
        self.assertIn("127.0.0.1:18082:8080", service("workspace-ui"))
        self.assertIn("127.0.0.1:18081:8080", service("keycloak"))
        self.assertTrue(any("fixture-multi-network" in arg for arg in service("workspace-ui")))
        self.assertTrue(any("fixture-multi-postgres" in arg for arg in service("postgres")))

    def test_fixture_uses_local_redirects_and_distinct_credentials(self):
        with tempfile.TemporaryDirectory() as folder:
            environment = os.environ | ENV | {"THOUGHT_KHORAL_MULTI_AGENT_RUN_DIR": folder}
            result = subprocess.run(
                ["node", "scripts/multi-agent-compose.mjs", "config"], cwd=ROOT,
                capture_output=True, text=True, timeout=20, env=environment,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            directory = Path(folder)
            profile = json.loads((directory / "profile.json").read_text())
            realm = json.loads((directory / "realm.json").read_text())
            workspace, workload = realm["clients"][:2]
            self.assertEqual(workspace["redirectUris"], ["http://localhost:18082/*"])
            self.assertEqual(workload["secret"], profile["gatewaySecret"])
            self.assertEqual(len({profile["gatewaySecret"], profile["briefSecret"], profile["referenceSecret"]}), 3)
            self.assertIn(profile["roomId"], result.stdout)
            for key in ("gatewaySecret", "briefSecret", "referenceSecret"):
                self.assertNotIn(profile[key], result.stdout)


if __name__ == "__main__":
    unittest.main()
