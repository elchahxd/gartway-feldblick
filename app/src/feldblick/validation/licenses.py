"""Lizenzangaben vereinheitlichen und offene Lizenzen erkennen.

Angaben kommen als Adresse (`http://creativecommons.org/licenses/by-nc/4.0/`), als
GBIF-Kennung (`CC_BY_4_0`) oder als Kurzname von Wikimedia Commons (`CC BY-SA 3.0`). Daraus
wird eine Kennung wie `CC-BY-SA-3.0`. Lizenzen mit NC oder ND werden immer abgewiesen,
weil sie Weitergabe oder Bearbeitung der Prüfsätze einschränken.
"""

from __future__ import annotations

import re

CC0 = "CC0-1.0"
PUBLIC_DOMAIN = "PD"
OPEN_SET_1 = frozenset({CC0, "CC-BY-4.0"})
OPEN = frozenset(
    {
        CC0,
        PUBLIC_DOMAIN,
        "CC-BY-2.0",
        "CC-BY-2.5",
        "CC-BY-3.0",
        "CC-BY-4.0",
        "CC-BY-SA-2.0",
        "CC-BY-SA-2.5",
        "CC-BY-SA-3.0",
        "CC-BY-SA-4.0",
    }
)
RESTRICTED = ("NC", "ND")

_URL = re.compile(
    r"creativecommons\.org/(?:licenses/(?P<kind>[a-z-]+)/(?P<version>[0-9.]+)"
    r"|publicdomain/(?P<pd>zero|mark)/(?P<pdversion>[0-9.]+))",
    re.IGNORECASE,
)
_SHORT = re.compile(
    r"^cc[\s_-]*(?P<kind>by(?:[\s_-]*(?:sa|nc|nd))*)[\s_-]*(?P<version>[0-9](?:[._][0-9])?)",
    re.IGNORECASE,
)
_ZERO = re.compile(r"^cc[\s_-]*0(?:[\s_-]*1[._]0)?$", re.IGNORECASE)
_PD = re.compile(r"^(public[\s_-]*domain|pd|pdm(?:[\s_-]*1\.0)?)$", re.IGNORECASE)


def normalize(raw: str | None) -> str | None:
    """Einheitliche Kennung oder None, wenn die Angabe nicht erkannt wird."""
    if not raw:
        return None
    value = raw.strip()
    match = _URL.search(value)
    if match:
        if match.group("pd"):
            return CC0 if match.group("pd").lower() == "zero" else PUBLIC_DOMAIN
        kind = match.group("kind").upper()
        return f"CC-{kind}-{match.group('version')}"
    if _ZERO.match(value):
        return CC0
    if _PD.match(value):
        return PUBLIC_DOMAIN
    match = _SHORT.match(value)
    if match:
        kind = re.sub(r"[\s_-]+", "-", match.group("kind").upper())
        version = match.group("version").replace("_", ".")
        if "." not in version:
            version += ".0"
        return f"CC-{kind}-{version}"
    return None


def restricted(code: str) -> bool:
    parts = code.split("-")
    return any(part in RESTRICTED for part in parts)


def acceptable(raw: str | None, allowed: frozenset[str] = OPEN) -> str | None:
    """Kennung, wenn die Lizenz erlaubt ist. NC und ND sind nie erlaubt."""
    code = normalize(raw)
    if code is None or restricted(code) or code not in allowed:
        return None
    return code
