"""Startprüfung der Konfiguration und Einstufung der Endpunkte."""

from pathlib import Path

import pytest

from feldblick.config import (
    ConfigurationError,
    EndpointClass,
    classify_endpoint,
    hash_token,
    load_or_exit,
    override_settings,
    parse_settings,
)
from feldblick.instance import InstanceSettings, load_instance_defaults

TOKEN_HASH = hash_token("worker-token-fuer-tests")

BASIS = {
    "APP_URL": "http://localhost:8000",
    "DATABASE_URL": "postgresql://feldblick:geheim@localhost:5432/feldblick",
    "SESSION_SECRET": "x" * 40,
    "DATA_DIR": "/tmp/feldblick",
    "WORKER_TOKENS": TOKEN_HASH,
    "LLM_BASE_URL": "http://llm:8080/v1",
    "LLM_MODEL": "modell",
    "LLM_CONTEXT_TOKENS": "8192",
}


def _lokal(_: str) -> list[str]:
    return ["10.0.0.5"]


def test_gueltige_konfiguration() -> None:
    settings = parse_settings(BASIS, resolver=_lokal)
    assert settings.database_url.get_secret_value().startswith("postgresql+asyncpg://")
    assert settings.gpu_provider == "none"
    assert settings.worker_token_valid("worker-token-fuer-tests")
    assert not settings.worker_token_valid("falsch")
    assert settings.service_enabled("gbif")


GEHEIMER_WERT = "KOEDER-WERT-3141"

FAELLE = [
    ("APP_URL", "ftp://" + GEHEIMER_WERT, "Die Umgebungsvariable APP_URL muss eine Adresse"),
    ("APP_URL", None, "Die Umgebungsvariable APP_URL fehlt."),
    ("DATABASE_URL", "mysql://" + GEHEIMER_WERT, "DATABASE_URL muss mit postgresql://"),
    ("DATABASE_URL", None, "Die Umgebungsvariable DATABASE_URL fehlt."),
    ("SESSION_SECRET", GEHEIMER_WERT, "SESSION_SECRET muss mindestens 32 Zeichen"),
    ("DATA_DIR", None, "Die Umgebungsvariable DATA_DIR fehlt."),
    ("WORKER_TOKENS", GEHEIMER_WERT, "WORKER_TOKENS muss eine durch Kommas getrennte Liste"),
    ("GPU_PROVIDER", GEHEIMER_WERT, "GPU_PROVIDER muss none, simulator, gce oder scaleway sein"),
    ("GPU_IDLE_MINUTES", GEHEIMER_WERT, "GPU_IDLE_MINUTES muss eine ganze Zahl sein"),
    ("GPU_IDLE_MINUTES", "0", "GPU_IDLE_MINUTES ist zu klein"),
    ("GPU_BUDGET_EUR_MONTH", GEHEIMER_WERT, "GPU_BUDGET_EUR_MONTH muss eine Zahl sein"),
    ("GPU_PRICE_EUR_HOUR", "-1", "GPU_PRICE_EUR_HOUR ist zu klein"),
    ("GPU_MAX_SESSION_MINUTES", "100000", "GPU_MAX_SESSION_MINUTES ist zu groß"),
    ("LLM_BASE_URL", GEHEIMER_WERT, "LLM_BASE_URL muss eine Adresse"),
    ("LLM_BASE_URL", "http://nutzer:" + GEHEIMER_WERT + "@llm/v1", "darf keine Zugangsdaten"),
    ("LLM_MODEL", "", "LLM_MODEL darf nicht leer sein"),
    ("LLM_CONTEXT_TOKENS", "10", "LLM_CONTEXT_TOKENS ist zu klein"),
    ("ALLOW_EXTERNAL_LLM", GEHEIMER_WERT, "ALLOW_EXTERNAL_LLM muss true oder false sein"),
    ("EXTERNAL_SERVICES", GEHEIMER_WERT, "EXTERNAL_SERVICES darf nur gbif"),
    ("OFFLINE_MODE", GEHEIMER_WERT, "OFFLINE_MODE muss true oder false sein"),
    ("WORLDCOVER_URL", GEHEIMER_WERT, "WORLDCOVER_URL muss den Platzhalter {tile}"),
    ("BFN_WFS_URL", GEHEIMER_WERT, "BFN_WFS_URL muss eine Adresse"),
    ("BASEMAP_URL", GEHEIMER_WERT, "BASEMAP_URL muss eine Adresse"),
    ("UPLOAD_MAX_BYTES", "10", "UPLOAD_MAX_BYTES ist zu klein"),
    ("LOG_LEVEL", GEHEIMER_WERT, "LOG_LEVEL muss DEBUG, INFO, WARNING oder ERROR sein"),
    ("SESSION_IDLE_MINUTES", "1", "SESSION_IDLE_MINUTES ist zu klein"),
    ("REQUEST_LIMIT_PER_MINUTE", "-5", "REQUEST_LIMIT_PER_MINUTE ist zu klein"),
]


@pytest.mark.parametrize(("variable", "wert", "erwartet"), FAELLE)
def test_ungueltige_variable_nennt_namen_ohne_wert(
    variable: str, wert: str | None, erwartet: str
) -> None:
    umgebung = dict(BASIS)
    if wert is None:
        umgebung.pop(variable)
    else:
        umgebung[variable] = wert
    with pytest.raises(ConfigurationError) as info:
        parse_settings(umgebung, resolver=_lokal)
    text = str(info.value)
    assert erwartet in text
    assert GEHEIMER_WERT not in text
    assert "geheim" not in text


@pytest.mark.parametrize(
    ("anbieter", "fehlend"),
    [
        ("gce", ["GCE_PROJECT", "GCE_ZONE", "GCE_INSTANCE"]),
        ("scaleway", ["SCALEWAY_ZONE", "SCALEWAY_SERVER_ID", "SCALEWAY_SECRET_KEY"]),
    ],
)
def test_anbieter_verlangt_zugangsangaben(anbieter: str, fehlend: list[str]) -> None:
    with pytest.raises(ConfigurationError) as info:
        parse_settings({**BASIS, "GPU_PROVIDER": anbieter}, resolver=_lokal)
    for name in fehlend:
        assert f"Die Umgebungsvariable {name} fehlt" in str(info.value)


def test_externer_sprachmodell_endpunkt_verhindert_start() -> None:
    umgebung = {**BASIS, "LLM_BASE_URL": "https://modelle.example.com/v1"}
    with pytest.raises(ConfigurationError) as info:
        parse_settings(umgebung, resolver=lambda _: ["93.184.216.34"])
    assert "ALLOW_EXTERNAL_LLM=true" in str(info.value)
    erlaubt = parse_settings(
        {**umgebung, "ALLOW_EXTERNAL_LLM": "true"}, resolver=lambda _: ["93.184.216.34"]
    )
    assert erlaubt.allow_external_llm


def test_offline_betrieb_sperrt_dienste() -> None:
    settings = parse_settings({**BASIS, "OFFLINE_MODE": "true"}, resolver=_lokal)
    assert not settings.service_enabled("gbif")
    keine = parse_settings({**BASIS, "EXTERNAL_SERVICES": "keine"}, resolver=_lokal)
    assert keine.external_services == []


def test_startpruefung_endet_mit_meldung(capsys: pytest.CaptureFixture[str]) -> None:
    override_settings(None)
    import os

    alt = dict(os.environ)
    try:
        os.environ.pop("APP_URL", None)
        os.environ["SESSION_SECRET"] = GEHEIMER_WERT
        with pytest.raises(SystemExit) as info:
            load_or_exit()
        assert info.value.code == 2
        err = capsys.readouterr().err
        assert "Die Konfiguration ist ungültig." in err
        assert GEHEIMER_WERT not in err
    finally:
        os.environ.clear()
        os.environ.update(alt)
        override_settings(None)


def _aufloesung(tabelle: dict[str, list[str]]):  # type: ignore[no-untyped-def]
    return lambda host: tabelle.get(host, [])


EINSTUFUNG = [
    ("http://localhost:8080/v1", [], EndpointClass.LOCAL),
    ("http://127.0.0.1:8080/v1", [], EndpointClass.LOCAL),
    ("http://[::1]:8080/v1", [], EndpointClass.LOCAL),
    ("http://10.1.2.3/v1", [], EndpointClass.LOCAL),
    ("http://172.20.0.4/v1", [], EndpointClass.LOCAL),
    ("http://192.168.178.20/v1", [], EndpointClass.LOCAL),
    ("http://100.64.1.1/v1", [], EndpointClass.LOCAL),
    ("http://169.254.10.1/v1", [], EndpointClass.LOCAL),
    ("http://llm:8080/v1", [], EndpointClass.LOCAL),
    ("http://modell.intern.example/v1", ["10.0.0.9"], EndpointClass.LOCAL),
    ("http://gpu.local/v1", [], EndpointClass.LOCAL),
    ("http://api.lan/v1", [], EndpointClass.LOCAL),
    ("https://api.example.com/v1", ["93.184.216.34"], EndpointClass.EXTERNAL),
    ("https://gemischt.example.com/v1", ["10.0.0.1", "93.184.216.34"], EndpointClass.EXTERNAL),
    ("https://unbekannt.example.org/v1", [], EndpointClass.EXTERNAL),
    ("http://8.8.8.8/v1", [], EndpointClass.EXTERNAL),
    ("http://0.0.0.0:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://[2a00:1450:4001:80b::200e]/v1", [], EndpointClass.EXTERNAL),
    ("http://[::ffff:10.0.0.1]/v1", [], EndpointClass.LOCAL),
    ("pmtiles:///daten/karte.pmtiles", [], EndpointClass.LOCAL),
    # Adressen ohne Punkte und in verkürzter Schreibweise zählen wie ihre Adresse.
    ("http://134744072:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://0x8080808:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://0X08080808:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://01002004010:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://8.526344:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://8.8.2056:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://0x8.0x8.0x8.0x8:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://010.010.010.010:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://8.8.8.8.:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://[::ffff:8.8.8.8]:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://[::ffff:808:808]:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://\uff18\uff0e\uff18\uff0e\uff18\uff0e\uff18:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://2130706433:8080/v1", [], EndpointClass.LOCAL),
    ("http://0x7f000001:8080/v1", [], EndpointClass.LOCAL),
    ("http://127.1:8080/v1", [], EndpointClass.LOCAL),
    ("http://0xa000001:8080/v1", [], EndpointClass.LOCAL),
    ("http://012.1:8080/v1", [], EndpointClass.LOCAL),
    # Zahlen, die keine gültige Adresse sind, gelten nicht als Dienstname.
    ("http://4294967296:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://08:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://0x1g:8080/v1", [], EndpointClass.EXTERNAL),
    ("http://1.2.3.999:8080/v1", [], EndpointClass.EXTERNAL),
    # Dienstnamen ohne Punkt sind lokal, solange sie nicht öffentlich auflösen.
    ("http://sprachmodell_1:8080/v1", [], EndpointClass.LOCAL),
    ("http://sprachmodell:8080/v1", ["172.18.0.7"], EndpointClass.LOCAL),
    ("http://sprachmodell:8080/v1", ["93.184.216.34"], EndpointClass.EXTERNAL),
    ("http://sprach%6dodell:8080/v1", [], EndpointClass.EXTERNAL),
]


@pytest.mark.parametrize(("url", "adressen", "erwartet"), EINSTUFUNG)
def test_einstufung_der_endpunkte(url: str, adressen: list[str], erwartet: EndpointClass) -> None:
    from urllib.parse import urlsplit

    host = urlsplit(url).hostname or ""
    ergebnis = classify_endpoint(url, _aufloesung({host: adressen}))
    assert ergebnis.classification is erwartet


@pytest.mark.parametrize(
    "url",
    [
        "http://134744072:8080/v1",
        "http://0x8080808:8080/v1",
        "http://01002004010:8080/v1",
        "http://[::ffff:8.8.8.8]:8080/v1",
    ],
)
def test_adresse_in_anderer_schreibweise_verhindert_start(url: str) -> None:
    umgebung = {**BASIS, "LLM_BASE_URL": url}
    with pytest.raises(ConfigurationError) as info:
        parse_settings(umgebung, resolver=lambda _: [])
    assert "ALLOW_EXTERNAL_LLM=true" in str(info.value)


def test_startwerte_der_instanz(tmp_path: Path) -> None:
    beispiel = Path(__file__).resolve().parents[2] / "config" / "instanz.example.yaml"
    werte = load_instance_defaults(beispiel)
    assert werte == InstanceSettings()
    assert load_instance_defaults(tmp_path / "fehlt.yaml") == InstanceSettings()
    with pytest.raises(ValueError, match="Akzentfarbe"):
        InstanceSettings(accent_color="gruen")


def test_geheimnisse_aus_dateien(tmp_path: Path) -> None:
    (tmp_path / "sitzung").write_text("s" * 40 + "\n")
    (tmp_path / "datenbank").write_text(BASIS["DATABASE_URL"])
    umgebung = {k: v for k, v in BASIS.items() if k not in ("SESSION_SECRET", "DATABASE_URL")}
    umgebung["SESSION_SECRET_FILE"] = str(tmp_path / "sitzung")
    umgebung["DATABASE_URL_FILE"] = str(tmp_path / "datenbank")
    settings = parse_settings(umgebung, resolver=_lokal)
    assert settings.session_secret.get_secret_value() == "s" * 40
    assert settings.database_url.get_secret_value().startswith("postgresql+asyncpg://")
    # Die Umgebung geht der Datei vor.
    settings = parse_settings({**umgebung, "SESSION_SECRET": "u" * 40}, resolver=_lokal)
    assert settings.session_secret.get_secret_value() == "u" * 40
    umgebung["SESSION_SECRET_FILE"] = str(tmp_path / GEHEIMER_WERT)
    with pytest.raises(ConfigurationError) as fehler:
        parse_settings(umgebung, resolver=_lokal)
    assert fehler.value.messages == ["Die Datei aus SESSION_SECRET_FILE ist nicht lesbar."]
    assert GEHEIMER_WERT not in str(fehler.value)
