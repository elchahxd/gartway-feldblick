"""Scaleway Instances: Server ein- und ausschalten über die REST-Schnittstelle.

Schnittstelle: `GET /instance/v1/zones/{zone}/servers/{id}` und
`POST /instance/v1/zones/{zone}/servers/{id}/action` mit `poweron` oder `poweroff`.
Der geheime Schlüssel geht nur in der Kopfzeile `X-Auth-Token` an api.scaleway.com.
"""

from __future__ import annotations

from typing import Any

import httpx

from feldblick.config import Settings
from feldblick.errors import GpuProviderError
from feldblick.gpu.providers import InstanceState

API = "https://api.scaleway.com/instance/v1"
STATES = {
    "running": InstanceState.RUNNING,
    "starting": InstanceState.STARTING,
    "stopping": InstanceState.STOPPING,
    "stopped": InstanceState.STOPPED,
    "stopped in place": InstanceState.STOPPED,
}


class ScalewayProvider:
    name = "scaleway"

    def __init__(self, zone: str, server_id: str, secret_key: str, http: httpx.AsyncClient) -> None:
        self.instance = server_id
        self._url = f"{API}/zones/{zone}/servers/{server_id}"
        self._headers = {"X-Auth-Token": secret_key}
        self._http = http

    @classmethod
    def from_settings(
        cls, settings: Settings, *, http: httpx.AsyncClient | None = None
    ) -> ScalewayProvider:
        zone, server = settings.scaleway_zone, settings.scaleway_server_id
        if not (zone and server and settings.scaleway_secret_key):
            raise GpuProviderError("scaleway_konfiguration")
        return cls(
            zone,
            server,
            settings.scaleway_secret_key.get_secret_value(),
            http or httpx.AsyncClient(timeout=30),
        )

    async def _request(self, method: str, url: str, body: dict[str, Any] | None = None) -> Any:
        try:
            response = await self._http.request(method, url, json=body, headers=self._headers)
        except httpx.HTTPError:
            raise GpuProviderError("scaleway_verbindung") from None
        if response.status_code >= 400:
            raise GpuProviderError(f"scaleway_{response.status_code}")
        return response.json()

    async def start(self) -> None:
        await self._request("POST", f"{self._url}/action", {"action": "poweron"})

    async def stop(self) -> None:
        await self._request("POST", f"{self._url}/action", {"action": "poweroff"})

    async def state(self) -> InstanceState:
        body = await self._request("GET", self._url)
        return STATES.get(str(body.get("server", {}).get("state", "")), InstanceState.UNKNOWN)
