"""Richtlinie für Inhalte der ausgelieferten Oberfläche."""

from __future__ import annotations

import base64
import hashlib
import json
from pathlib import Path

import httpx
import pytest
from PIL import Image

from feldblick.server.static import (
    OPENSEADRAGON_STYLE,
    OPENSEADRAGON_STYLE_HASH,
    SecurityHeadersMiddleware,
    SpaFiles,
    content_security_policy,
)

PUBLIC = Path(__file__).resolve().parents[2] / "web" / "public"

OPENSEADRAGON = (
    Path(__file__).resolve().parents[2]
    / "web"
    / "node_modules"
    / "openseadragon"
    / "build"
    / "openseadragon"
    / "openseadragon.js"
)


def test_richtlinie_ohne_unsafe_inline() -> None:
    richtlinie = content_security_policy(None)
    assert "unsafe-inline" not in richtlinie
    assert "unsafe-eval" not in richtlinie
    assert f"style-src 'self' '{OPENSEADRAGON_STYLE_HASH}';" in richtlinie
    mit_karte = content_security_policy("https://sgx.geodatenzentrum.de")
    assert "img-src 'self' data: blob: https://sgx.geodatenzentrum.de;" in mit_karte


def test_hash_passt_zum_stylesheet_des_bildbetrachters() -> None:
    summe = base64.b64encode(hashlib.sha256(OPENSEADRAGON_STYLE.encode()).digest()).decode()
    assert f"sha256-{summe}" == OPENSEADRAGON_STYLE_HASH


@pytest.mark.skipif(not OPENSEADRAGON.exists(), reason="Abhängigkeiten der Oberfläche fehlen")
def test_stylesheet_steht_so_in_der_bibliothek() -> None:
    quelle = OPENSEADRAGON.read_text(encoding="utf-8")
    for teil in (
        "'@media (hover: none) {' +",
        "'    .openseadragon-canvas:focus {' +",
        "'        outline: none !important;' +",
        "'    }' +",
        "'}';",
    ):
        assert teil in quelle


async def test_feldmodus_manifest_und_service_worker_unter_strenger_richtlinie(
    tmp_path: Path,
) -> None:
    """Manifest und Service Worker kommen aus der eigenen Herkunft, die Richtlinie bleibt streng."""
    for name in ("feld-sw.js", "feld.webmanifest"):
        (tmp_path / name).write_bytes((PUBLIC / name).read_bytes())
    (tmp_path / "index.html").write_text("<!doctype html><title>Feldblick</title>", "utf-8")
    (tmp_path / "assets").mkdir()
    (tmp_path / "assets" / "index-abc.js").write_text("export {};", "utf-8")
    app = SecurityHeadersMiddleware(SpaFiles(directory=tmp_path, html=True))
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://feld.test"
    ) as client:
        manifest = await client.get("/feld.webmanifest")
        worker = await client.get("/feld-sw.js")
        datei = await client.get("/assets/index-abc.js")
        seite = await client.get("/feld/1234")
    assert manifest.headers["content-type"] == "application/manifest+json"
    assert worker.headers["content-type"].startswith("text/javascript")
    for antwort in (manifest, worker):
        assert antwort.status_code == 200
        assert antwort.headers["cache-control"] == "no-cache"
    assert datei.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert seite.headers["cache-control"] == "no-store"
    for antwort in (manifest, worker, datei, seite):
        richtlinie = antwort.headers["content-security-policy"]
        assert richtlinie == content_security_policy(None)
        assert "manifest-src 'self'" in richtlinie
        assert "worker-src 'self' blob:" in richtlinie
        assert "unsafe-inline" not in richtlinie
        assert "*" not in richtlinie
        assert antwort.headers["permissions-policy"] == (
            "camera=(self), microphone=(), geolocation=(self)"
        )


def test_manifest_des_feldmodus() -> None:
    """Installierbar mit Symbolen in 192 und 512 px, Geltung nur für den Feldmodus."""
    manifest = json.loads((PUBLIC / "feld.webmanifest").read_text("utf-8"))
    assert manifest["scope"] == "/feld/"
    assert manifest["start_url"].startswith(manifest["scope"])
    assert manifest["display"] == "standalone"
    groessen = set()
    for symbol in manifest["icons"]:
        with Image.open(PUBLIC / symbol["src"].lstrip("/")) as bild:
            assert symbol["sizes"] == f"{bild.width}x{bild.height}"
            groessen.add((bild.width, symbol["purpose"]))
    assert {(192, "any"), (512, "any"), (512, "maskable")} <= groessen
    worker = (PUBLIC / "feld-sw.js").read_text("utf-8")
    # Der Service Worker beantwortet nur Seiten des Feldmodus und Dateien unter /assets/.
    assert 'const START = "/feld/";' in worker
    assert "/api/" not in worker
