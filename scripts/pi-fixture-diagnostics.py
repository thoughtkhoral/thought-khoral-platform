#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Capture bounded state from a disposable Pi fixture before teardown."""
import json
import re
import subprocess


REASONS = {
    "startup_failed", "monitor_failed", "forwarding_check_failed", "forwarding_enabled",
    "policy_query_failed_ipv4", "policy_query_failed_ipv6", "policy_drift_ipv4", "policy_drift_ipv6",
    "proxy_startup_timeout", "proxy_health_bad_status", "proxy_health_timeout", "proxy_health_unreachable",
}
STATES = {"configured", "created", "running", "stopped", "paused", "exited", "removing", "unknown", "stopping"}
HEALTH = {"starting", "healthy", "unhealthy"}
MEMORY_KEYS = {"high", "max", "oom", "oom_kill", "oom_group_kill"}
TURN_STATES = {"reserved", "running", "completed", "failed", "expired"}
SERVICES = {
    "worker": "pi-agent", "proxy": "pi-provider-proxy", "mediator": "pi-mediator",
    "database": "postgres", "broker": "room-gateway", "workspace": "workspace-ui", "keycloak": "keycloak",
}
LEDGER_SQL = "SELECT state, count(*), count(reply_event_id) FROM room_text_turns GROUP BY state ORDER BY state"


def podman(*args):
    try:
        result = subprocess.run(["podman", *args], capture_output=True, text=True, errors="replace", timeout=2)
    except (OSError, subprocess.TimeoutExpired):
        return None
    if result.returncode != 0:
        return None
    return result.stdout + result.stderr if args[0] == "logs" else result.stdout


def memory_events(container):
    events = {}
    for line in (podman("exec", container, "cat", "/sys/fs/cgroup/memory.events") or "").splitlines():
        if match := re.fullmatch(r"([a-z_]+) ([0-9]{1,18})", line):
            key, count = match.groups()
            if key in MEMORY_KEYS:
                events[key] = int(count)
    return events


def service_state(container):
    try:
        state = json.loads(podman("inspect", "--format", "{{json .State}}", container) or "")
    except ValueError:
        return {}
    if not isinstance(state, dict):
        return {}
    status = state.get("Status")
    health = state.get("Health") or state.get("Healthcheck")
    health_status = health.get("Status") if isinstance(health, dict) else None
    return {
        "status": status if isinstance(status, str) and status in STATES else None,
        "health": health_status if isinstance(health_status, str) and health_status in HEALTH else None,
        "exitCode": state.get("ExitCode") if type(state.get("ExitCode")) is int else None,
        "oomKilled": state.get("OOMKilled") if type(state.get("OOMKilled")) is bool else None,
    }


def capture(project):
    if not re.fullmatch(r"tk-pi-demo-[a-z0-9-]{1,32}", project):
        raise ValueError("expected a disposable Pi fixture project")
    expected = {role: f"{project}_thought-khoral-{service}_1" for role, service in SERVICES.items()}
    expected["egress"] = f"{project}-pi-egress"
    inventory = podman("ps", "-a", "--filter", f"label=io.podman.compose.project={project}", "--format", "{{.Names}}")
    present = set((inventory or "").splitlines())
    services = {role: service_state(name) for role, name in expected.items() if name in present}
    for role in ("egress", "proxy", "worker", "mediator"):
        if services.get(role, {}).get("status") == "running":
            services[role]["memoryEvents"] = memory_events(expected[role])

    reason = None
    if "egress" in services:
        for line in (podman("logs", "--tail", "12", expected["egress"]) or "").splitlines():
            prefix, _, value = line.partition("=")
            if prefix == "pi_egress_shutdown reason" and value in REASONS:
                reason = value

    ledger = None
    if services.get("database", {}).get("status") == "running":
        rows = podman("exec", expected["database"], "psql", "-XAtq", "-U", "n2n",
                      "-d", "n2n", "-v", "ON_ERROR_STOP=1", "-c", LEDGER_SQL)
        if rows is not None:
            ledger = {}
            for line in rows.splitlines():
                match = re.fullmatch(r"([a-z]+)\|([0-9]{1,18})\|([0-9]{1,18})", line)
                if not match or match[1] not in TURN_STATES:
                    ledger = None
                    break
                state, turns, replies = match.groups()
                ledger[state] = {"turns": int(turns), "replies": int(replies)}
    return {"egressShutdownReason": reason, "services": services, "ledger": ledger}
