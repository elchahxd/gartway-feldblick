"""Absender, deren X-Forwarded-For der Server übernimmt.

Im Container kommt der Proxy des Rechners über die Portfreigabe von Docker, aus Sicht des
Containers also vom Gateway der Brücke. Mit dem Wert `gateway` vertraut der Server genau dieser
Adresse und localhost, nicht aber anderen Containern im selben Netz."""

from __future__ import annotations

import socket
import struct
from collections.abc import Mapping
from pathlib import Path

ROUTES = Path("/proc/net/route")


def default_gateway(routes: Path = ROUTES) -> str | None:
    """Gateway der Standardroute aus der Routingtabelle des Kernels."""
    try:
        lines = routes.read_text("utf-8").splitlines()[1:]
    except OSError:
        return None
    for line in lines:
        fields = line.split()
        if len(fields) < 3 or fields[1] != "00000000":
            continue
        try:
            raw = int(fields[2], 16)
        except ValueError:
            continue
        if raw:
            return socket.inet_ntoa(struct.pack("<L", raw))
    return None


def trusted_proxies(env: Mapping[str, str], routes: Path = ROUTES) -> str | None:
    """Wert für uvicorn. Ohne Angabe gilt dessen Voreinstellung, nur localhost."""
    value = env.get("FORWARDED_ALLOW_IPS", "").strip()
    if value != "gateway":
        return value or None
    gateway = default_gateway(routes)
    return ",".join(["127.0.0.1", "::1", *([gateway] if gateway else [])])
