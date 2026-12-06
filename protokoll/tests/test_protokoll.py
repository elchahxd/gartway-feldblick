"""Schemata des Worker-Protokolls."""

from __future__ import annotations

import hashlib
from pathlib import Path

import httpx
import pytest
from pydantic import TypeAdapter, ValidationError

from feldblick_protokoll import (
    PROTOKOLL_VERSION,
    AnalysisPayload,
    Capabilities,
    CaptureKindPayload,
    ClaimRequest,
    InputFile,
    ModelRef,
    ResultEnvelope,
    StructurePayload,
)
from feldblick_protokoll import client as client_modul
from feldblick_protokoll.payloads import Box

GLEICH = {k: 0.2 for k in ("CLOSEUP", "TOPDOWN", "OBLIQUE", "LANDSCAPE", "AERIAL")}


def test_protokollversion() -> None:
    assert PROTOKOLL_VERSION == "1"


def test_faehigkeiten_pruefen_kennung_und_warteschlange() -> None:
    gueltig = Capabilities(
        worker_id="gpu-1", queues=["GPU"], kinds=["species"], device="cuda", code_version="1"
    )
    assert ClaimRequest(capabilities=gueltig).protocol == "1"
    with pytest.raises(ValidationError):
        Capabilities(
            worker_id="../böse", queues=["GPU"], kinds=["x"], device="cpu", code_version="1"
        )
    with pytest.raises(ValidationError):
        Capabilities(worker_id="w", queues=["APP"], kinds=["x"], device="cpu", code_version="1")  # type: ignore[list-item]


def test_bildzuordnung_braucht_eine_verteilung() -> None:
    assert CaptureKindPayload(scores=GLEICH, prompt_set="v1").scores["AERIAL"] == 0.2  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        CaptureKindPayload(scores=GLEICH | {"AERIAL": 0.9}, prompt_set="v1")  # type: ignore[arg-type]
    with pytest.raises(ValidationError):
        CaptureKindPayload(scores={"CLOSEUP": 1.0}, prompt_set="v1")  # type: ignore[dict-item]


def test_rahmen_ohne_flaeche_ist_ungueltig() -> None:
    assert Box(x0=0, y0=0, x1=1, y1=1).x1 == 1
    with pytest.raises(ValidationError):
        Box(x0=5, y0=0, x1=5, y1=1)


def test_strukturanalyse_mit_anteilen_und_dateien() -> None:
    cluster = [
        {"index": 0, "color": "#0072b2", "area_fraction": 0.25},
        {"index": 1, "color": "#e69f00", "area_fraction": 0.75},
    ]
    ergebnis = StructurePayload.model_validate(
        {
            "quality": "vorschau",
            "method": "kmeans",
            "patch_fraction": 0.1,
            "flips": False,
            "clusters": cluster,
            "files": {"pca": "pca.png", "clusters": "cluster.png"},
        }
    )
    assert len(ergebnis.clusters) == 2
    with pytest.raises(ValidationError):
        StructurePayload.model_validate(
            {
                "quality": "voll",
                "method": "kmeans",
                "patch_fraction": 0.1,
                "flips": True,
                "clusters": [cluster[0]],
                "files": {"pca": "pca.png", "clusters": "cluster.png"},
            }
        )


def test_ergebnis_unterscheidet_analysearten() -> None:
    adapter: TypeAdapter[object] = TypeAdapter(AnalysisPayload)
    art = adapter.validate_python(
        {"kind": "species", "candidate_list": "test", "scores": [{"taxon_key": 3, "score": 1.5}]}
    )
    assert type(art).__name__ == "SpeciesPayload"
    with pytest.raises(ValidationError):
        adapter.validate_python({"kind": "unbekannt"})
    umschlag = ResultEnvelope(
        worker_id="w1",
        model=ModelRef(name="m", revision="r"),
        seed=1,
        code_version="1",
        device="cpu",
        runtime_seconds=0.1,
        payload=art,  # type: ignore[arg-type]
    )
    wieder = ResultEnvelope.model_validate_json(umschlag.model_dump_json())
    assert wieder == umschlag


async def test_worker_wartet_bei_drosselung_und_laedt_dann(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ein 429 beim Laden verwirft den Auftrag nicht. Der Worker wartet und fragt erneut."""
    gewartet: list[float] = []

    async def warten(sekunden: float) -> None:
        gewartet.append(sekunden)

    monkeypatch.setattr("feldblick_protokoll.client.asyncio.sleep", warten)
    inhalt = b"bild"
    anfragen: list[str] = []

    def antwort(request: httpx.Request) -> httpx.Response:
        anfragen.append(request.url.path)
        if request.url.path.endswith("/immer") or len(anfragen) == 1:
            return httpx.Response(
                429, headers={"retry-after": "3"}, json={"error": {"code": "zu_viele"}}
            )
        return httpx.Response(200, content=inhalt)

    faehig = Capabilities(
        worker_id="w-1", queues=["GPU"], kinds=["species"], device="cpu", code_version="1"
    )

    def eingabe(pfad: str) -> InputFile:
        return InputFile(
            name="bild",
            url=pfad,
            sha256=hashlib.sha256(inhalt).hexdigest(),
            media_type="image/jpeg",
            size_bytes=len(inhalt),
        )

    async with client_modul.WorkerClient(
        "http://anwendung", "t", faehig, transport=httpx.MockTransport(antwort)
    ) as client:
        geladen = await client.download(eingabe("/api/intern/v1/worker/input/a/bild"), tmp_path)
        assert geladen.read_bytes() == inhalt
        assert gewartet == [3.0]
        # Bleibt die Drosselung, endet der Versuch nach `ATTEMPTS` Anfragen mit dem Fehler.
        anfragen.clear()
        with pytest.raises(client_modul.ProtocolError) as fehler:
            await client.download(eingabe("/api/intern/v1/worker/input/a/immer"), tmp_path)
    assert fehler.value.status == 429
    assert len(anfragen) == client_modul.ATTEMPTS
    assert client_modul.retry_wait(httpx.Response(503), 2) == 4.0
    assert client_modul.retry_wait(httpx.Response(429, headers={"retry-after": "900"}), 0) == 60.0
