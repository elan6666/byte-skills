#!/usr/bin/env python3
"""Read-only dual-route network doctor (intranet/VPN vs public cloud proxy).

Detects route hijacking where a VPN/proxy TUN interface captures a campus/intranet
host or where a public cloud CLI/API endpoint fails while the intranet works.
Never mutates system routes, VPN sessions, or proxy configs.
"""
from __future__ import annotations

import argparse
import json
import platform
import re
import socket
import subprocess
import sys
from typing import Any


def parse_macos_route_get(stdout: str) -> dict[str, str | None]:
    gateway = None
    interface = None
    destination = None
    for line in stdout.splitlines():
        m_gw = re.match(r"^\s*gateway:\s*(\S+)", line)
        if m_gw:
            gateway = m_gw.group(1)
        m_if = re.match(r"^\s*interface:\s*(\S+)", line)
        if m_if:
            interface = m_if.group(1)
        m_dst = re.match(r"^\s*destination:\s*(\S+)", line)
        if m_dst:
            destination = m_dst.group(1)
    return {"destination": destination, "gateway": gateway, "interface": interface}


def inspect_route(host: str) -> dict[str, Any]:
    system = platform.system()
    if system == "Darwin":
        cmd = ["route", "-n", "get", host]
    else:
        cmd = ["ip", "route", "get", host]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=6)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "error": str(exc), "interface": None, "gateway": None}
    if proc.returncode != 0:
        return {
            "ok": False,
            "error": (proc.stderr or proc.stdout).strip()[:300],
            "interface": None,
            "gateway": None,
        }
    if system == "Darwin":
        parsed = parse_macos_route_get(proc.stdout)
        return {"ok": True, **parsed, "raw": proc.stdout.strip()}
    m_dev = re.search(r"\bdev\s+(\S+)", proc.stdout)
    m_via = re.search(r"\bvia\s+(\S+)", proc.stdout)
    return {
        "ok": True,
        "destination": host,
        "gateway": m_via.group(1) if m_via else None,
        "interface": m_dev.group(1) if m_dev else None,
        "raw": proc.stdout.strip(),
    }


def probe_tcp(host: str, port: int, timeout_sec: float = 4.0) -> dict[str, Any]:
    try:
        with socket.create_connection((host, port), timeout=timeout_sec):
            return {"reachable": True, "host": host, "port": port, "error": None}
    except OSError as exc:
        return {"reachable": False, "host": host, "port": port, "error": str(exc)}


def run_public_check(cmd: list[str], timeout_sec: float = 15.0) -> dict[str, Any]:
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_sec)
        text = ((proc.stdout or "") + "\n" + (proc.stderr or "")).strip()
        ssl_error = ("SSLError" in text) or ("SSLEOFError" in text) or ("ConnectionError" in text)
        ok = (proc.returncode == 0) and (not ssl_error)
        return {"ok": ok, "returncode": proc.returncode, "ssl_or_net_error": ssl_error, "snippet": text[-400:]}
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {"ok": False, "returncode": -1, "ssl_or_net_error": True, "snippet": str(exc)}


def classify_dual_route(
    intranet_tcp_ok: bool,
    intranet_route: dict[str, Any],
    public_ok: bool,
    *,
    cidr: str,
    portal_host: str | None = None,
) -> dict[str, Any]:
    iface = str(intranet_route.get("interface") or "")
    gw = str(intranet_route.get("gateway") or "")
    likely_proxy_tun = iface.startswith("utun") and gw.startswith(("2.", "198.18.", "198.19."))

    if intranet_tcp_ok and public_ok:
        state = "BOTH_OK"
        summary = "Intranet/VPN host and public cloud endpoint are both reachable concurrently."
    elif (not intranet_tcp_ok) and public_ok:
        state = "INTRANET_HIJACKED_BY_PROXY_TUN" if likely_proxy_tun else "INTRANET_UNREACHABLE"
        summary = (
            f"Public cloud works, but intranet target failed via interface={iface or 'unknown'} "
            f"gateway={gw or 'unknown'}."
        )
    elif intranet_tcp_ok and (not public_ok):
        state = "PUBLIC_ENDPOINT_FAILED"
        summary = "Intranet host is reachable, but the public cloud endpoint failed (check proxy TLS/node)."
    else:
        state = "BOTH_UNREACHABLE"
        summary = "Both intranet host and public cloud endpoint failed."

    rules = [f"IP-CIDR,{cidr},DIRECT,no-resolve"]
    if portal_host:
        rules.append(f"DOMAIN,{portal_host},DIRECT")
        parts = portal_host.split(".")
        if len(parts) >= 3:
            rules.append(f"DOMAIN-SUFFIX,{'.'.join(parts[-3:])},DIRECT")

    return {
        "state": state,
        "summary": summary,
        "likely_proxy_tun_hijack": likely_proxy_tun,
        "suggested_proxy_bypass_only_read_only": {
            "tun_route_exclude_address": [cidr],
            "clash_mihomo_rules": rules,
            "note": "Read-only suggestion. Apply manually in your proxy profile or authorize an explicit change; this doctor never edits system routes or proxy configs.",
        },
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--intranet-host", required=True, help="Campus/intranet server IP or hostname")
    ap.add_argument("--intranet-port", type=int, default=22)
    ap.add_argument("--intranet-cidr", default="10.24.0.0/16")
    ap.add_argument("--portal-host", default=None, help="Optional VPN portal hostname")
    ap.add_argument("--public-host", default="colab.research.google.com")
    ap.add_argument("--public-port", type=int, default=443)
    ap.add_argument("--public-cmd", nargs="*", default=None, help="Optional CLI health check command")
    args = ap.parse_args(argv)

    intra_route = inspect_route(args.intranet_host)
    intra_tcp = probe_tcp(args.intranet_host, args.intranet_port)
    portal_route = inspect_route(args.portal_host) if args.portal_host else None

    if args.public_cmd:
        pub = run_public_check(args.public_cmd)
        pub_ok = bool(pub["ok"])
    else:
        pub = probe_tcp(args.public_host, args.public_port)
        pub_ok = bool(pub["reachable"])

    diagnosis = classify_dual_route(
        intra_tcp["reachable"],
        intra_route,
        pub_ok,
        cidr=args.intranet_cidr,
        portal_host=args.portal_host,
    )
    report = {
        "intranet": {"route": intra_route, "tcp": intra_tcp},
        "portal_route": portal_route,
        "public": pub,
        "diagnosis": diagnosis,
    }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if diagnosis["state"] == "BOTH_OK" else 1


if __name__ == "__main__":
    raise SystemExit(main())
