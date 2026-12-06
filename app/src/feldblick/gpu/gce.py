"""Google Compute Engine: Instanz starten und stoppen über die REST-Schnittstelle.

Anmeldung mit einem Dienstkonto (JSON-Datei in `GCE_CREDENTIALS_FILE`) über eine
signierte Anfrage an den Token-Endpunkt (RS256). Ohne Datei fragt der Anbieter den
Metadatendienst der eigenen Instanz. Das Dienstkonto braucht nur die Rechte zum
Starten, Stoppen und Lesen dieser einen Instanz.
"""

from __future__ import annotations

import base64
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from feldblick.config import Settings, utcnow
from feldblick.errors import GpuProviderError
from feldblick.gpu.providers import Clock, InstanceState

API = "https://compute.googleapis.com/compute/v1"
SCOPE = "https://www.googleapis.com/auth/compute"
METADATA_ENDPOINT = (
    "http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token"
)
STATES = {
    "PROVISIONING": InstanceState.STARTING,
    "STAGING": InstanceState.STARTING,
    "RUNNING": InstanceState.RUNNING,
    "STOPPING": InstanceState.STOPPING,
    "SUSPENDING": InstanceState.STOPPING,
    "TERMINATED": InstanceState.STOPPED,
    "STOPPED": InstanceState.STOPPED,
    "SUSPENDED": InstanceState.STOPPED,
}


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


@dataclass(frozen=True)
class ServiceAccount:
    client_email: str
    private_key: str
    token_uri: str

    @classmethod
    def from_file(cls, path: Path) -> ServiceAccount:
        data = json.loads(path.read_text(encoding="utf-8"))
        return cls(data["client_email"], data["private_key"], data["token_uri"])

    def assertion(self, now: float) -> str:
        """Signierte Anfrage nach RFC 7523 für den Token-Endpunkt."""
        header = {"alg": "RS256", "typ": "JWT"}
        claims = {
            "iss": self.client_email,
            "scope": SCOPE,
            "aud": self.token_uri,
            "iat": int(now),
            "exp": int(now) + 3600,
        }
        signing_input = (
            _b64(json.dumps(header, separators=(",", ":")).encode())
            + "."
            + _b64(json.dumps(claims, separators=(",", ":")).encode())
        )
        key = serialization.load_pem_private_key(self.private_key.encode(), password=None)
        if not isinstance(key, rsa.RSAPrivateKey):
            raise GpuProviderError("gce_schluesselart")
        signature = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
        return signing_input + "." + _b64(signature)


class GceProvider:
    name = "gce"

    def __init__(
        self,
        project: str,
        zone: str,
        instance: str,
        account: ServiceAccount | None,
        http: httpx.AsyncClient,
        clock: Clock = utcnow,
    ) -> None:
        self.instance = instance
        self._url = f"{API}/projects/{project}/zones/{zone}/instances/{instance}"
        self._account = account
        self._http = http
        self._clock = clock
        self._token: str | None = None
        self._token_until = 0.0

    @classmethod
    def from_settings(
        cls, settings: Settings, *, http: httpx.AsyncClient | None = None, clock: Clock = utcnow
    ) -> GceProvider:
        if not (settings.gce_project and settings.gce_zone and settings.gce_instance):
            raise GpuProviderError("gce_konfiguration")
        account = (
            ServiceAccount.from_file(settings.gce_credentials_file)
            if settings.gce_credentials_file
            else None
        )
        return cls(
            settings.gce_project,
            settings.gce_zone,
            settings.gce_instance,
            account,
            http or httpx.AsyncClient(timeout=30),
            clock,
        )

    async def _access_token(self) -> str:
        now = self._clock().timestamp()
        if self._token and now < self._token_until - 60:
            return self._token
        try:
            if self._account is None:
                response = await self._http.get(
                    METADATA_ENDPOINT, headers={"Metadata-Flavor": "Google"}
                )
            else:
                response = await self._http.post(
                    self._account.token_uri,
                    data={
                        "grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                        "assertion": self._account.assertion(now),
                    },
                )
        except httpx.HTTPError:
            raise GpuProviderError("gce_anmeldung") from None
        if response.status_code >= 400:
            raise GpuProviderError(f"gce_anmeldung_{response.status_code}")
        body = response.json()
        self._token = str(body["access_token"])
        self._token_until = now + float(body.get("expires_in", 3600))
        return self._token

    async def _request(self, method: str, url: str) -> Any:
        token = await self._access_token()
        try:
            response = await self._http.request(
                method, url, headers={"Authorization": f"Bearer {token}"}
            )
        except httpx.HTTPError:
            raise GpuProviderError("gce_verbindung") from None
        if response.status_code >= 400:
            raise GpuProviderError(f"gce_{response.status_code}")
        return response.json()

    async def start(self) -> None:
        await self._request("POST", f"{self._url}/start")

    async def stop(self) -> None:
        await self._request("POST", f"{self._url}/stop")

    async def state(self) -> InstanceState:
        body = await self._request("GET", self._url)
        return STATES.get(str(body.get("status", "")), InstanceState.UNKNOWN)
