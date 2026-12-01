#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
import importlib.util
import io
import json
from contextlib import redirect_stderr
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch


def load(name):
    path = Path(__file__).resolve().parents[1] / (name + ".py")
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


egress = load("pi-egress")


class OwnerDiagnostics(unittest.TestCase):
    def check_shutdown(self, reason, *, probes=(True,), policies=("v4", "v6"), clock=(0,)):
        with TemporaryDirectory() as temp:
            marker = Path(temp) / "ready"
            marker.touch()
            stderr = io.StringIO()
            with patch.object(egress, "MARKER", marker), redirect_stderr(stderr), \
                 patch.object(egress, "verify_forwarding"), \
                 patch.object(egress, "rule", side_effect=policies), \
                 patch.object(egress.time, "monotonic", side_effect=clock), \
                 patch.object(egress.time, "sleep"), \
                 patch.object(egress, "main", lambda: egress.monitor(
                     {"iptables": "v4", "ip6tables": "v6"}, Mock(side_effect=probes))):
                self.assertEqual(egress.run(), 1)
            self.assertFalse(marker.exists())
            self.assertEqual(stderr.getvalue(), f"pi_egress_shutdown reason={reason}\n")

    def test_distinguishes_policy_drift_and_failed_query(self):
        error = subprocess.CalledProcessError(2, ["iptables", "fixture-private-data"])
        self.check_shutdown("policy_drift_ipv6", policies=("v4", "different"))
        self.check_shutdown("policy_query_failed_ipv4", policies=(error,))

    def test_distinguishes_startup_timeout_and_lost_proxy_health(self):
        self.check_shutdown("proxy_startup_timeout", probes=(False,), clock=(0, 46))
        self.check_shutdown("proxy_health_timeout", probes=(True, TimeoutError("fixture-private-data")),
                            policies=("v4", "v6", "v4", "v6"))
        self.check_shutdown("proxy_health_unreachable", probes=(True, ConnectionRefusedError("private")),
                            policies=("v4", "v6", "v4", "v6"))

    def test_unexpected_startup_error_does_not_print_exception_text(self):
        stderr = io.StringIO()
        with TemporaryDirectory() as temp, redirect_stderr(stderr), \
             patch.object(egress, "MARKER", Path(temp) / "ready"), \
             patch.object(egress, "main", side_effect=ValueError("fixture-private-data")):
            self.assertEqual(egress.run(), 1)
        self.assertEqual(stderr.getvalue(), "pi_egress_shutdown reason=startup_failed\n")


class FixtureDiagnostics(unittest.TestCase):
    def test_distinguishes_empty_ledger_from_unavailable_ledger(self):
        diagnostics = load("pi-fixture-diagnostics")
        project = "tk-pi-demo-1234"
        database = project + "_thought-khoral-postgres_1"
        for output, expected in (("", {}), (None, None), ("private-data\n", None)):
            with self.subTest(output=output), patch.object(
                diagnostics, "podman", side_effect=[database, '{"Status":"running"}', output]
            ):
                self.assertEqual(diagnostics.capture(project)["ledger"], expected)

    def test_only_retains_safe_fields_from_the_fixture(self):
        diagnostics = load("pi-fixture-diagnostics")
        project = "tk-pi-demo-1234"
        owner = project + "-pi-egress"
        worker = project + "_thought-khoral-pi-agent_1"
        database = project + "_thought-khoral-postgres_1"
        calls = []

        def podman(*args):
            calls.append(args)
            if args[0] == "ps":
                return f"{owner}\n{worker}\n{database}\nbase-service\n"
            if args[0] == "inspect":
                return json.dumps({"Status": "exited" if args[-1] == owner else "running",
                                   "ExitCode": 1 if args[-1] == owner else 0, "OOMKilled": False,
                                   "Health": {"Status": "healthy", "Log": ["fixture-private-data"]},
                                   "Error": "fixture-private-data"})
            if args[0] == "logs":
                return "fixture-private-data\npi_egress_shutdown reason=proxy_health_timeout\n"
            if args[:3] == ("exec", worker, "cat"):
                return "oom 0\noom_kill 0\n"
            if args[:3] == ("exec", database, "psql"):
                return "running|1|0\n"
            raise AssertionError(args)

        with patch.object(diagnostics, "podman", side_effect=podman):
            report = diagnostics.capture(project)
        self.assertEqual(report["egressShutdownReason"], "proxy_health_timeout")
        self.assertEqual(report["ledger"], {"running": {"turns": 1, "replies": 0}})
        self.assertEqual(report["services"]["egress"]["exitCode"], 1)
        self.assertEqual(report["services"]["worker"]["memoryEvents"], {"oom": 0, "oom_kill": 0})
        self.assertNotIn("fixture-private-data", json.dumps(report))
        self.assertTrue(all("base-service" not in call for call in calls))


if __name__ == "__main__":
    unittest.main()
