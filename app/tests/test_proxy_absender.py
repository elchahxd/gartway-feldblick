"""Absender, deren X-Forwarded-For der Server übernimmt."""

from __future__ import annotations

from pathlib import Path

from feldblick.server.proxy import default_gateway, trusted_proxies

TABELLE = (
    "Iface\tDestination\tGateway \tFlags\tRefCnt\tUse\tMetric\tMask\t\tMTU\tWindow\tIRTT\n"
    "eth0\t00000000\t010012AC\t0003\t0\t0\t0\t00000000\t0\t0\t0\n"
    "eth0\t000012AC\t00000000\t0001\t0\t0\t0\t0000FFFF\t0\t0\t0\n"
)


def test_gateway_aus_der_routingtabelle(tmp_path: Path) -> None:
    routen = tmp_path / "route"
    routen.write_text(TABELLE, "utf-8")
    assert default_gateway(routen) == "172.18.0.1"
    assert default_gateway(tmp_path / "fehlt") is None


def test_nur_proxy_und_localhost_statt_aller_absender(tmp_path: Path) -> None:
    routen = tmp_path / "route"
    routen.write_text(TABELLE, "utf-8")
    gateway = {"FORWARDED_ALLOW_IPS": "gateway"}
    assert trusted_proxies(gateway, routen) == "127.0.0.1,::1,172.18.0.1"
    assert trusted_proxies(gateway, tmp_path / "fehlt") == "127.0.0.1,::1"
    assert trusted_proxies({"FORWARDED_ALLOW_IPS": "10.0.0.5"}, routen) == "10.0.0.5"
    assert trusted_proxies({}, routen) is None
