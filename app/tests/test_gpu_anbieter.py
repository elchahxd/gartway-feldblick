"""GCE und Scaleway gegen nachgebildete Antworten der Anbieter-Schnittstellen."""

from __future__ import annotations

import base64
import json
import logging
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs

import httpx
import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from feldblick.errors import GpuProviderError
from feldblick.gpu.gce import GceProvider, ServiceAccount
from feldblick.gpu.providers import InstanceState, provider_for
from feldblick.gpu.scaleway import ScalewayProvider

from .hilfen import einstellungen

DATEN = Path(__file__).parent / "daten" / "gpu"
GCE_BASIS = (
    "https://compute.googleapis.com/compute/v1/projects/beispielprojekt"
    "/zones/europe-west4-a/instances/feldblick-gpu"
)
SCW_SERVER = "0b7d1f4e-5a6c-4e1d-9c2b-3f8a7e6d5c4b"
SCW_BASIS = f"https://api.scaleway.com/instance/v1/zones/fr-par-2/servers/{SCW_SERVER}"
SCW_KOEDER = "KOEDER-SCALEWAY-SCHLUESSEL-0000-0000"
TOKEN_KOEDER = "ya29.KOEDER-ZUGANGSTOKEN-NUR-FUER-TESTS"


def antwort(name: str, status: int = 200) -> httpx.Response:
    return httpx.Response(status, json=json.loads((DATEN / name).read_text(encoding="utf-8")))


class Aufzeichnung:
    """Nimmt Anfragen auf und beantwortet sie mit den Dateien aus `daten/gpu`."""

    def __init__(self, routen: dict[tuple[str, str], Callable[[httpx.Request], httpx.Response]]):
        self.routen = routen
        self.anfragen: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.anfragen.append(request)
        schluessel = (request.method, str(request.url))
        if schluessel not in self.routen:
            return httpx.Response(404, json={"unerwartet": str(request.url)})
        return self.routen[schluessel](request)

    def client(self) -> httpx.AsyncClient:
        return httpx.AsyncClient(transport=httpx.MockTransport(self))


def _schluessel() -> tuple[rsa.RSAPrivateKey, str]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    ).decode()
    return key, pem


def _b64decode(teil: str) -> bytes:
    return base64.urlsafe_b64decode(teil + "=" * (-len(teil) % 4))


def _uhr() -> datetime:
    return datetime(2026, 12, 1, 10, 0, tzinfo=UTC)


async def test_gce_dienstkonto_start_stop_und_zustand(tmp_path: Path) -> None:
    key, pem = _schluessel()
    konto_datei = tmp_path / "dienstkonto.json"
    konto_datei.write_text(
        json.dumps(
            {
                "type": "service_account",
                "client_email": "gpu-steuerung@beispielprojekt.iam.gserviceaccount.com",
                "private_key": pem,
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        ),
        encoding="utf-8",
    )
    zustaende = iter(["terminated", "staging", "running", "stopping", "terminated"])
    aufzeichnung = Aufzeichnung(
        {
            ("POST", "https://oauth2.googleapis.com/token"): lambda _r: antwort("gce-token.json"),
            ("POST", f"{GCE_BASIS}/start"): lambda _r: antwort("gce-vorgang-start.json"),
            ("POST", f"{GCE_BASIS}/stop"): lambda _r: antwort("gce-vorgang-stop.json"),
            ("GET", GCE_BASIS): lambda _r: antwort(f"gce-instanz-{next(zustaende)}.json"),
        }
    )
    settings = einstellungen(
        GPU_PROVIDER="gce",
        GCE_PROJECT="beispielprojekt",
        GCE_ZONE="europe-west4-a",
        GCE_INSTANCE="feldblick-gpu",
        GCE_CREDENTIALS_FILE=str(konto_datei),
    )
    anbieter = provider_for(settings, http=aufzeichnung.client(), clock=_uhr)
    assert isinstance(anbieter, GceProvider)

    assert await anbieter.state() is InstanceState.STOPPED
    await anbieter.start()
    assert await anbieter.state() is InstanceState.STARTING
    assert await anbieter.state() is InstanceState.RUNNING
    await anbieter.stop()
    assert await anbieter.state() is InstanceState.STOPPING
    assert await anbieter.state() is InstanceState.STOPPED

    token_anfragen = [a for a in aufzeichnung.anfragen if a.url.host == "oauth2.googleapis.com"]
    assert len(token_anfragen) == 1, "Das Zugangstoken wird bis kurz vor Ablauf wiederverwendet"
    formular = parse_qs(token_anfragen[0].content.decode())
    assert formular["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
    kopf, inhalt, signatur = formular["assertion"][0].split(".")
    assert json.loads(_b64decode(kopf)) == {"alg": "RS256", "typ": "JWT"}
    angaben = json.loads(_b64decode(inhalt))
    assert angaben["iss"] == "gpu-steuerung@beispielprojekt.iam.gserviceaccount.com"
    assert angaben["aud"] == "https://oauth2.googleapis.com/token"
    assert angaben["scope"] == "https://www.googleapis.com/auth/compute"
    assert angaben["exp"] - angaben["iat"] == 3600
    key.public_key().verify(
        _b64decode(signatur), f"{kopf}.{inhalt}".encode(), padding.PKCS1v15(), hashes.SHA256()
    )
    for anfrage in aufzeichnung.anfragen:
        if anfrage.url.host == "compute.googleapis.com":
            assert anfrage.headers["authorization"] == f"Bearer {TOKEN_KOEDER}"
    pfade = [(a.method, a.url.path.rsplit("/", 1)[-1]) for a in aufzeichnung.anfragen]
    assert ("POST", "start") in pfade
    assert ("POST", "stop") in pfade


async def test_gce_metadatendienst_und_fehler(caplog: pytest.LogCaptureFixture) -> None:
    aufzeichnung = Aufzeichnung(
        {
            (
                "GET",
                "http://metadata.google.internal/computeMetadata/v1/instance/"
                "service-accounts/default/token",
            ): lambda r: (
                antwort("gce-token.json")
                if r.headers.get("metadata-flavor") == "Google"
                else httpx.Response(403)
            ),
            ("POST", f"{GCE_BASIS}/start"): lambda _r: antwort("gce-fehler-403.json", 403),
        }
    )
    anbieter = GceProvider(
        "beispielprojekt", "europe-west4-a", "feldblick-gpu", None, aufzeichnung.client(), _uhr
    )
    caplog.set_level(logging.DEBUG)
    with pytest.raises(GpuProviderError) as fehler:
        await anbieter.start()
    assert fehler.value.detail == "gce_403"
    assert fehler.value.status == 502
    assert TOKEN_KOEDER not in str(fehler.value)
    assert TOKEN_KOEDER not in json.dumps(fehler.value.payload("anfrage"))
    assert TOKEN_KOEDER not in caplog.text


async def test_gce_nur_rsa_schluessel() -> None:
    from cryptography.hazmat.primitives.asymmetric import ec

    fremd = ec.generate_private_key(ec.SECP256R1()).private_bytes(
        serialization.Encoding.PEM,
        serialization.PrivateFormat.PKCS8,
        serialization.NoEncryption(),
    )
    konto = ServiceAccount("a@b.example", fremd.decode(), "https://oauth2.googleapis.com/token")
    with pytest.raises(GpuProviderError):
        konto.assertion(0)


async def test_scaleway_ein_aus_und_zustand(caplog: pytest.LogCaptureFixture) -> None:
    zustaende = iter(["stopped", "starting", "running", "stopping", "stopped"])
    aktionen: list[dict[str, Any]] = []

    def aktion(request: httpx.Request) -> httpx.Response:
        aktionen.append(json.loads(request.content))
        return antwort("scaleway-aktion.json", 202)

    aufzeichnung = Aufzeichnung(
        {
            ("GET", SCW_BASIS): lambda _r: antwort(f"scaleway-server-{next(zustaende)}.json"),
            ("POST", f"{SCW_BASIS}/action"): aktion,
        }
    )
    settings = einstellungen(
        GPU_PROVIDER="scaleway",
        SCALEWAY_ZONE="fr-par-2",
        SCALEWAY_SERVER_ID=SCW_SERVER,
        SCALEWAY_SECRET_KEY=SCW_KOEDER,
    )
    anbieter = provider_for(settings, http=aufzeichnung.client())
    assert isinstance(anbieter, ScalewayProvider)
    caplog.set_level(logging.DEBUG)
    assert await anbieter.state() is InstanceState.STOPPED
    await anbieter.start()
    assert await anbieter.state() is InstanceState.STARTING
    assert await anbieter.state() is InstanceState.RUNNING
    await anbieter.stop()
    assert await anbieter.state() is InstanceState.STOPPING
    assert await anbieter.state() is InstanceState.STOPPED
    assert aktionen == [{"action": "poweron"}, {"action": "poweroff"}]
    for anfrage in aufzeichnung.anfragen:
        assert anfrage.headers["x-auth-token"] == SCW_KOEDER
        assert anfrage.url.host == "api.scaleway.com"
    assert SCW_KOEDER not in caplog.text


async def test_scaleway_unbekannter_server() -> None:
    aufzeichnung = Aufzeichnung(
        {("GET", SCW_BASIS): lambda _r: antwort("scaleway-fehler-404.json", 404)}
    )
    anbieter = ScalewayProvider("fr-par-2", SCW_SERVER, SCW_KOEDER, aufzeichnung.client())
    with pytest.raises(GpuProviderError) as fehler:
        await anbieter.state()
    assert fehler.value.detail == "scaleway_404"
    assert SCW_KOEDER not in str(fehler.value)
    assert SCW_KOEDER not in json.dumps(fehler.value.payload("anfrage"))


async def test_unbekannter_zustand_und_verbindungsfehler() -> None:
    def kaputt(_request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("keine Verbindung")

    anbieter = ScalewayProvider(
        "fr-par-2", SCW_SERVER, SCW_KOEDER, httpx.AsyncClient(transport=httpx.MockTransport(kaputt))
    )
    with pytest.raises(GpuProviderError) as fehler:
        await anbieter.start()
    assert fehler.value.detail == "scaleway_verbindung"

    seltsam = Aufzeichnung(
        {("GET", SCW_BASIS): lambda _r: httpx.Response(200, json={"server": {"state": "locked"}})}
    )
    anbieter = ScalewayProvider("fr-par-2", SCW_SERVER, SCW_KOEDER, seltsam.client())
    assert await anbieter.state() is InstanceState.UNKNOWN
