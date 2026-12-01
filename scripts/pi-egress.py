#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
"""Own the Pi worker PID and network namespaces and enforce both IP families."""
import fcntl
import importlib.util
import ipaddress
import os
from pathlib import Path
import socket
import struct
import subprocess
import time

WORKER_UID = "10001"
PROXY_UID = "10004"
CHAIN = "THOUGHT_PI"
MARKER = Path("/run/pi-policy-ready")


def rule(binary, *args):
    return subprocess.check_output([binary, "-w", *args], text=True)


def local_interface(address):
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as query:
        for _, interface in socket.if_nameindex():
            try:
                data = fcntl.ioctl(query, 0x8915, struct.pack("256s", interface.encode()))
            except OSError:
                continue
            if socket.inet_ntoa(data[20:24]) == str(address):
                return interface
    raise ValueError("Pi internal interface is missing")


def install(binary, dns, internal=None):
    # Install chain contents before making them active.
    for chain in ["INPUT", "OUTPUT", "FORWARD"]:
        rule(binary, "-N", f"{CHAIN}_{chain}")
    inbound = f"{CHAIN}_INPUT"
    outbound = f"{CHAIN}_OUTPUT"
    install_inbound = lambda *args: rule(binary, "-A", inbound, *args)
    install_outbound = lambda *args: rule(binary, "-A", outbound, *args)
    for add in (install_inbound, install_outbound):
        add("-m", "conntrack", "--ctstate", "ESTABLISHED", "--ctdir", "REPLY", "-j", "ACCEPT")
    install_inbound("-i", "lo", "-m", "conntrack", "--ctstate", "ESTABLISHED", "-j", "ACCEPT")
    if internal:
        interface, network, address = internal
        install_inbound("-i", interface, "-s", str(network), "-d", str(address),
                        "-p", "tcp", "--dport", "9093", "-j", "ACCEPT")
        install_inbound("-i", "lo", "-d", "127.0.0.1", "-p", "tcp", "--dport", "3128", "-j", "ACCEPT")
        for uid in (WORKER_UID, PROXY_UID, "0"):
            install_outbound("-o", "lo", "-d", "127.0.0.1", "-m", "owner", "--uid-owner", uid,
                             "-p", "tcp", "--dport", "3128", "-j", "ACCEPT")
    for address in dns:
        for protocol in ("tcp", "udp"):
            install_outbound("-m", "owner", "--uid-owner", PROXY_UID, "-d", str(address),
                             "-p", protocol, "--dport", "53", "-j", "ACCEPT")
    # IPv6 neighbor discovery is kernel control traffic. Only the proxy can
    # originate an application socket across the provider interface.
    if binary == "ip6tables":
        for add in (install_inbound, install_outbound):
            for icmp_type in ("135", "136"):
                add("-p", "ipv6-icmp", "--icmpv6-type", icmp_type, "-j", "ACCEPT")
    install_outbound("!", "-o", "lo", "-m", "owner", "--uid-owner", PROXY_UID,
                     "-p", "tcp", "--dport", "443", "-j", "ACCEPT")
    for direction in ("INPUT", "OUTPUT", "FORWARD"):
        name = f"{CHAIN}_{direction}"
        rule(binary, "-A", name, "-j", "DROP")
        rule(binary, "-I", direction, "1", "-j", name)
    return rule(binary, "-S")


def verify_forwarding():
    for name in ("ipv4/ip_forward", "ipv6/conf/all/forwarding"):
        if Path("/proc/sys/net", name).read_text().strip() != "0":
            raise RuntimeError("unexpected Pi namespace forwarding")


def main():
    network = ipaddress.IPv4Network(os.environ["THOUGHT_KHORAL_PI_INTERNAL_CIDR"])
    address = ipaddress.IPv4Address(os.environ["THOUGHT_KHORAL_PI_WORKER_ADDRESS"])
    if address not in network or not network.is_private or address in (network.network_address, network.broadcast_address):
        raise ValueError("invalid Pi internal address")
    interface = local_interface(address)
    dns = [ipaddress.ip_address(parts[1]) for line in Path("/etc/resolv.conf").read_text().splitlines()
           if len(parts := line.split()) >= 2 and parts[0] == "nameserver"]
    verify_forwarding()
    policies = {
        "iptables": install("iptables", [value for value in dns if value.version == 4], (interface, network, address)),
        "ip6tables": install("ip6tables", [value for value in dns if value.version == 6]),
    }
    spec = importlib.util.spec_from_file_location("pi_provider", "/opt/pi/pi-provider.py")
    health = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(health)
    MARKER.touch()
    deadline = time.monotonic() + 45
    observed = False
    while True:
        verify_forwarding()
        if any(rule(binary, "-S") != policy for binary, policy in policies.items()):
            raise RuntimeError("Pi namespace policy drift")
        try:
            ready = health.proxy_health()
        except OSError:
            ready = False
        if ready:
            observed = True
        elif observed or time.monotonic() > deadline:
            raise RuntimeError("Pi provider proxy unavailable")
        time.sleep(0.5)


if __name__ == "__main__":
    try:
        main()
    except Exception:
        MARKER.unlink(missing_ok=True)
        raise SystemExit("Pi isolation unavailable; namespace stopping")
