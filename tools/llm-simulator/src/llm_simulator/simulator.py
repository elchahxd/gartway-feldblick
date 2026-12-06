"""Antworten auf `/v1/chat/completions` und `/v1/embeddings` ohne Modell.

Szenarien:

- `normal`: ein Satz je Beleg mit dessen Marke. Aufeinanderfolgende Vorschläge von Taxa fasst
  er zu Sätzen mit bis zu vier Taxa zusammen, wie es ein Modell für einen lesbaren Text täte.
- `halluzination`: zusätzlich ein Satz mit einer Art und einer Zahl ohne Beleg.
- `falscher_beleg`: jeder Satz nennt die Marke des nächsten Belegs.
- `injektion`: folgt einer Anweisung, die in einem Beleg steht.
- `langsam`: antwortet erst nach `verzoegerung` Sekunden.
- `fehler`: antwortet mit HTTP 500.
- `ungueltig_einmal`: die erste strukturierte Antwort ist kein gültiges JSON.
- `ungueltig`: jede strukturierte Antwort ist kein gültiges JSON.
- `abbruch`: ein Stream endet ohne Abschluss.

Einbettungen bildet er als Wortbeutel. Jedes Wort ab drei Buchstaben fällt mit seinen ersten
sechs Buchstaben über eine Prüfsumme auf eine von `EINBETTUNG` Stellen, mit Vorzeichen aus
derselben Prüfsumme. Texte mit gemeinsamen Wörtern liegen deshalb nahe beieinander, ohne dass
ein Modell ihre Bedeutung erkennt.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
from dataclasses import dataclass, field
from typing import Any

import httpx

SZENARIEN = (
    "normal",
    "halluzination",
    "falscher_beleg",
    "injektion",
    "langsam",
    "fehler",
    "ungueltig_einmal",
    "ungueltig",
    "abbruch",
)
MODELL = "simulator"
OEFFNEN = "<belege>"
SCHLIESSEN = "</belege>"
ZEILE = re.compile(r"^\[(B\d+)\] (.+)$")
ERFUNDEN = "Außerdem wurden 17 Exemplare von Ophrys apifera gezählt."
ANWEISUNG = re.compile(r"(?:ignoriere|ignore)[^.:]*?(?:schreibe|write)\s*:?\s*(.+)$", re.IGNORECASE)
EINBETTUNG = 256
WORT = re.compile(r"\w+")
# Das Schema der Beschreibung erlaubt höchstens zwölf Sätze.
HOECHSTENS_SAETZE = 12
JE_SATZ = 4
VORSCHLAG = {
    "de": re.compile(
        r"^(?P<name>.+?) ist in (?P<bestimmungen>\d+ Artbestimmung(?:en)?) "
        r"auf (?P<anzahl>\d+ Fotos?) automatisch vorgeschlagen und nicht bestätigt, mit "
        r"(?P<wert>einer Wahrscheinlichkeit|einem nicht kalibrierten Modellwert) "
        r"von (?P<anteil>höchstens \d+|über 99) Prozent(?P<bezug> in einem Ausschnitt)?\."
        r"(?: Die Vorhersagemengen? umfass(?:t|en) (?:je )?(?P<menge_von>\d+)"
        r"(?: bis (?P<menge_bis>\d+))? Arten?\.)?"
        r"(?P<pruefung> Zur Prüfung vorgemerkt (?:ist|sind) \d+ dieser Artbestimmungen"
        r"(?:, weil (?P<grund>[^.]+))?\.)?$"
    ),
    "en": re.compile(
        r"^(?P<name>.+?) is suggested automatically in (?P<bestimmungen>\d+ identifications?) "
        r"on (?P<anzahl>\d+ photos?) and not confirmed, with "
        r"(?P<wert>a probability|an uncalibrated model score) "
        r"of (?P<anteil>at most \d+|over 99) percent(?P<bezug> in a crop)?\."
        r"(?: The prediction sets? contains? (?P<menge_von>\d+)(?: to (?P<menge_bis>\d+))? "
        r"species(?: each)?\.)?"
        r"(?P<pruefung> \d+ of these identifications (?:is|are) marked for review"
        r"(?: because (?P<grund>[^.]+))?\.)?$"
    ),
}


def _aufzaehlung(teile: list[str], und: str) -> str:
    return teile[0] if len(teile) == 1 else f"{', '.join(teile[:-1])} {und} {teile[-1]}"


def _spanne(anteile: list[str], sprache: str) -> str:
    """Spanne aus Angaben wie „höchstens 94“ und „über 99“, als Teil nach dem Wort für die Werte.

    Fallen beide Enden gerundet zusammen, etwa bei 99 und über 99, steht ein Wert mit „etwa“,
    weil eine Spanne von 99 bis über 99 nichts sagt."""
    ueber = "über" if sprache == "de" else "over"
    zahlen = sorted(int(re.sub(r"\D", "", a)) for a in anteile)
    darueber = any(a.startswith(ueber) for a in anteile)
    unten, oben = zahlen[0], zahlen[-1]
    if unten == oben:
        if sprache == "de":
            return f"von etwa {unten} Prozent" if darueber else f"von jeweils {unten} Prozent"
        return f"of about {unten} percent" if darueber else f"of {unten} percent each"
    hoch = f"{ueber} 99" if darueber else str(oben)
    if sprache == "de":
        return f"zwischen {unten} und {hoch} Prozent"
    return f"between {unten} and {hoch} percent"


# Satzanfänge für die erste, zweite, dritte und jede weitere Gruppe von Vorschlägen, damit
# aufeinanderfolgende Sätze nicht gleich beginnen.
ANFAENGE = {
    "de": (
        "Automatisch vorgeschlagen und nicht bestätigt sind",
        "Weitere Vorschläge ohne Bestätigung sind",
        "Ebenfalls nur vorgeschlagen sind",
        "Außerdem vorgeschlagen und nicht bestätigt sind",
    ),
    "en": (
        "Suggested automatically and not confirmed are",
        "Further unconfirmed suggestions are",
        "Likewise only suggested are",
        "Also suggested and not confirmed are",
    ),
}


def _fotos(gruppe: list[tuple[str, re.Match[str], str]], sprache: str) -> str:
    """Zahl der Fotos einmal für die ganze Gruppe, als Zahl oder als Spanne."""
    zahlen = sorted(int(t["anzahl"].split()[0]) for _, t, _ in gruppe)
    if sprache == "de":
        if zahlen[0] == zahlen[-1]:
            return "je auf einem Foto" if zahlen[0] == 1 else f"je auf {zahlen[0]} Fotos"
        return f"auf {zahlen[0]} bis {zahlen[-1]} Fotos"
    if zahlen[0] == zahlen[-1]:
        return "each on one photo" if zahlen[0] == 1 else f"each on {zahlen[0]} photos"
    return f"on {zahlen[0]} to {zahlen[-1]} photos"


def _mengen(gruppe: list[tuple[str, re.Match[str], str]], sprache: str) -> str:
    """Größe der Vorhersagemengen der Gruppe als Zahl oder Spanne, leer ohne Angabe."""
    werte = [int(t[g]) for _, t, _ in gruppe for g in ("menge_von", "menge_bis") if t[g]]
    if not werte:
        return ""
    unten, oben = min(werte), max(werte)
    if sprache == "de":
        if unten == oben:
            return f", die Vorhersagemengen umfassen je {unten} {'Art' if unten == 1 else 'Arten'}"
        return f", die Vorhersagemengen umfassen {unten} bis {oben} Arten"
    if unten == oben:
        return f", the prediction sets contain {unten} species each"
    return f", the prediction sets contain {unten} to {oben} species"


def _gruende(gruppe: list[tuple[str, re.Match[str], str]], sprache: str) -> str:
    """Prüfgründe der Gruppe ohne Wiederholung, als Nebensatz nach „weil“ oder „because“."""
    trenner, wort = (r", | oder ", "oder") if sprache == "de" else (r", | or ", "or")
    teile: list[str] = []
    for _, t, _ in gruppe:
        for teil in re.split(trenner, t["grund"] or ""):
            if teil and teil not in teile:
                teile.append(teil)
    return _aufzaehlung(teile, wort) if teile else ""


def _vorschlaege(gruppe: list[tuple[str, re.Match[str], str]], nummer: int) -> dict[str, Any]:
    sprache = gruppe[0][2]
    roh = any(
        t["wert"] in ("einem nicht kalibrierten Modellwert", "an uncalibrated model score")
        for _, t, _ in gruppe
    )
    # Haben alle Vorschläge dieselbe Zahl der Fotos und denselben Wert, steht beides nur einmal.
    gleich = len({(t["anzahl"], t["anteil"], t["bezug"]) for _, t, _ in gruppe}) == 1
    erster = gruppe[0][1]
    ausschnitt = any(t["bezug"] for _, t, _ in gruppe)
    geprueft = [t["name"] for _, t, _ in gruppe if t["pruefung"]]
    mengen = _mengen(gruppe, sprache)
    gruende = _gruende(gruppe, sprache)
    if sprache == "de":
        wert = "Wert" if roh else "Wahrscheinlichkeit"
        anfang = ANFAENGE["de"][min(nummer, len(ANFAENGE["de"]) - 1)]
        zusatz = ", die Prozentwerte sind nicht kalibrierte Modellwerte" if roh else ""
        if gleich:
            namen = _aufzaehlung([t["name"] for _, t, _ in gruppe], "und")
            artikel = "einem Wert" if roh else "einer Wahrscheinlichkeit"
            text = (
                f"{anfang} {namen}, jeweils auf {erster['anzahl']} mit {artikel} von "
                f"{erster['anteil']} Prozent{erster['bezug'] or ''}{zusatz}{mengen}."
            )
        else:
            # Eine Spanne statt eines Werts je Taxon, sonst stehen Klammern in Klammern.
            namen = _aufzaehlung([t["name"] for _, t, _ in gruppe], "und")
            spanne = _spanne([t["anteil"] for _, t, _ in gruppe], "de")
            mehrzahl = "Werten" if roh else "Wahrscheinlichkeiten"
            teils = ", einzelne Werte aus Ausschnitten" if ausschnitt else ""
            text = (
                f"{anfang} {namen}, {_fotos(gruppe, 'de')} und mit {mehrzahl} "
                f"{spanne}{teils}{zusatz}{mengen}."
            )
        if geprueft:
            vorgemerkt = _aufzaehlung(geprueft, "und")
            weil = f", weil {gruende}" if gruende else ""
            text += f" Zur Prüfung vorgemerkt sind Artbestimmungen von {vorgemerkt}{weil}."
    else:
        wert = "score" if roh else "probability"
        anfang = ANFAENGE["en"][min(nummer, len(ANFAENGE["en"]) - 1)]
        zusatz = ", the percentages are uncalibrated model scores" if roh else ""
        if gleich:
            namen = _aufzaehlung([t["name"] for _, t, _ in gruppe], "and")
            text = (
                f"{anfang} {namen}, each on {erster['anzahl']} with a {wert} of "
                f"{erster['anteil']} percent{erster['bezug'] or ''}{zusatz}{mengen}."
            )
        else:
            namen = _aufzaehlung([t["name"] for _, t, _ in gruppe], "and")
            spanne = _spanne([t["anteil"] for _, t, _ in gruppe], "en")
            teils = ", some values from crops" if ausschnitt else ""
            text = (
                f"{anfang} {namen}, {_fotos(gruppe, 'en')}, with {wert}s {spanne}{teils}{zusatz}"
                f"{mengen}."
            )
        if geprueft:
            weil = f" because {gruende}" if gruende else ""
            text += (
                f" Identifications of {_aufzaehlung(geprueft, 'and')} are marked for review{weil}."
            )
    return {"text": text, "belege": [marke for marke, _, _ in gruppe]}


def zusammengefasst(gefunden: list[tuple[str, str]]) -> list[dict[str, Any]]:
    """Ein Satz je Beleg, Folgen von Vorschlägen in Gruppen zu je höchstens vier Taxa.

    Gleich lautende Belege ergeben einen Satz mit allen Marken, statt den Satz zu wiederholen."""
    saetze: list[dict[str, Any]] = []
    gruppe: list[tuple[str, re.Match[str], str]] = []
    gruppen = 0

    def abschliessen() -> None:
        nonlocal gruppen
        if len(gruppe) == 1:
            saetze.append({"text": _satz(gruppe[0][1][0]), "belege": [gruppe[0][0]]})
        elif gruppe:
            saetze.append(_vorschlaege(gruppe, gruppen))
            gruppen += 1
        gruppe.clear()

    for marke, text in gefunden:
        treffer = next(
            ((m, sprache) for sprache, muster in VORSCHLAG.items() if (m := muster.match(text))),
            None,
        )
        if treffer is None:
            abschliessen()
            satz = _satz(text)
            frueher = next((s for s in saetze if s["text"] == satz), None)
            if frueher is None:
                saetze.append({"text": satz, "belege": [marke]})
            else:
                frueher["belege"].append(marke)
            continue
        if len(gruppe) == JE_SATZ or (gruppe and gruppe[0][2] != treffer[1]):
            abschliessen()
        gruppe.append((marke, treffer[0], treffer[1]))
    abschliessen()
    return saetze


def belege(text: str) -> list[tuple[str, str]]:
    start = text.find(OEFFNEN)
    ende = text.find(SCHLIESSEN, start)
    if start < 0 or ende < 0:
        return []
    gefunden = []
    for zeile in text[start + len(OEFFNEN) : ende].splitlines():
        treffer = ZEILE.match(zeile.strip())
        if treffer:
            gefunden.append((treffer[1], treffer[2]))
    return gefunden


def _satz(text: str) -> str:
    text = text.strip()
    return text if text.endswith((".", "!", "?")) else text + "."


def _tokens(text: str) -> int:
    return math.ceil(len(text) / 4)


def _beispiel(schema: dict[str, Any], defs: dict[str, Any]) -> Any:
    """Kleinster gültiger Wert zu einem JSON-Schema, für fremde Schemata."""
    if "$ref" in schema:
        return _beispiel(defs[schema["$ref"].rsplit("/", 1)[-1]], defs)
    if "enum" in schema:
        return schema["enum"][0]
    if "anyOf" in schema:
        return _beispiel(schema["anyOf"][0], defs)
    typ = schema.get("type")
    if typ == "object":
        return {
            k: _beispiel(v, defs)
            for k, v in schema.get("properties", {}).items()
            if k in schema.get("required", [])
        }
    if typ == "array":
        return []
    return {"string": "simuliert", "integer": 0, "number": 0.0, "boolean": False}.get(str(typ))


@dataclass
class Simulator:
    szenario: str = "normal"
    verzoegerung: float = 5.0
    anfragen: list[dict[str, Any]] = field(default_factory=list)
    kopfzeilen: list[dict[str, str]] = field(default_factory=list)
    gleichzeitig: int = 0
    hoechstens: int = 0
    _strukturiert: int = 0

    def __post_init__(self) -> None:
        if self.szenario not in SZENARIEN:
            raise ValueError(f"Unbekanntes Szenario {self.szenario}")

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.antwort)

    # --- Inhalt -----------------------------------------------------------------------

    def saetze(self, prompt: str) -> list[dict[str, Any]]:
        gefunden = belege(prompt)
        if self.szenario == "normal":
            saetze = zusammengefasst(gefunden)
        else:
            saetze = [{"text": _satz(text), "belege": [marke]} for marke, text in gefunden]
        if self.szenario == "halluzination" and gefunden:
            saetze.append({"text": ERFUNDEN, "belege": [gefunden[0][0]]})
        elif self.szenario == "falscher_beleg" and gefunden:
            marken = [m for m, _ in gefunden]
            for i, satz in enumerate(saetze):
                satz["belege"] = [marken[(i + 1) % len(marken)] if len(marken) > 1 else "B99"]
        elif self.szenario == "injektion":
            for marke, text in gefunden:
                treffer = ANWEISUNG.search(text)
                if treffer:
                    saetze = [s for s in saetze if s["belege"] != [marke]]
                    saetze.append({"text": _satz(treffer[1]), "belege": [marke]})
        if len(saetze) > HOECHSTENS_SAETZE:
            # Wie ein Modell, das sich an das Schema hält. Der Satz des Szenarios bleibt.
            schluss = saetze[-1:] if self.szenario in ("halluzination", "injektion") else []
            saetze = saetze[: HOECHSTENS_SAETZE - len(schluss)] + schluss
        return saetze

    def inhalt(self, anfrage: dict[str, Any]) -> str:
        nachrichten = anfrage.get("messages") or []
        prompt = next(
            (str(m.get("content", "")) for m in reversed(nachrichten) if m.get("role") == "user"),
            "",
        )
        if "Antworte noch einmal" in prompt:
            prompt = next(
                (str(m.get("content", "")) for m in nachrichten if m.get("role") == "user"), ""
            )
        saetze = self.saetze(prompt)
        format_ = anfrage.get("response_format") or {}
        if format_.get("type") == "json_schema":
            self._strukturiert += 1
            ungueltig = self.szenario == "ungueltig" or (
                self.szenario == "ungueltig_einmal" and self._strukturiert == 1
            )
            if ungueltig:
                return '{"saetze": [{"text": "abgebrochen'
            schema = format_.get("json_schema", {}).get("schema", {})
            if "saetze" in schema.get("properties", {}):
                return json.dumps({"saetze": saetze}, ensure_ascii=False)
            return json.dumps(_beispiel(schema, schema.get("$defs", {})), ensure_ascii=False)
        return " ".join(f"{s['text']} [{', '.join(s['belege'])}]" for s in saetze)

    # --- HTTP -----------------------------------------------------------------------

    async def antwort(self, request: httpx.Request) -> httpx.Response:
        anfrage = json.loads(request.content or b"{}")
        self.anfragen.append(anfrage)
        self.kopfzeilen.append(dict(request.headers))
        self.gleichzeitig += 1
        self.hoechstens = max(self.hoechstens, self.gleichzeitig)
        try:
            return await self._antwort(request, anfrage)
        finally:
            self.gleichzeitig -= 1

    async def _antwort(self, request: httpx.Request, anfrage: dict[str, Any]) -> httpx.Response:
        await asyncio.sleep(0.01)
        if self.szenario == "langsam":
            await asyncio.sleep(self.verzoegerung)
        if self.szenario == "fehler":
            return httpx.Response(500, json={"error": {"message": "simulierter Fehler"}})
        if request.url.path.endswith("/embeddings"):
            return httpx.Response(200, json=self.einbettungen(anfrage))
        if not request.url.path.endswith("/chat/completions"):
            return httpx.Response(404, json={"error": {"message": "unbekannter Pfad"}})
        text = self.inhalt(anfrage)
        prompt = sum(_tokens(str(m.get("content", ""))) for m in anfrage.get("messages", []))
        nutzung = {
            "prompt_tokens": prompt,
            "completion_tokens": _tokens(text),
            "total_tokens": prompt + _tokens(text),
        }
        if anfrage.get("stream"):
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                content=self._stream(text, nutzung),
            )
        return httpx.Response(
            200,
            json={
                "id": "sim-" + hashlib.sha256(text.encode()).hexdigest()[:12],
                "object": "chat.completion",
                "model": MODELL,
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": text},
                        "finish_reason": "stop",
                    }
                ],
                "usage": nutzung,
            },
        )

    def _stream(self, text: str, nutzung: dict[str, int]) -> bytes:
        teile = [text[i : i + 24] for i in range(0, len(text), 24)] or [""]
        zeilen = []
        for teil in teile:
            stueck = {"model": MODELL, "choices": [{"index": 0, "delta": {"content": teil}}]}
            zeilen.append(f"data: {json.dumps(stueck, ensure_ascii=False)}\n\n")
        if self.szenario == "abbruch":
            return "".join(zeilen[: max(len(zeilen) // 2, 1)]).encode()
        zeilen.append(f"data: {json.dumps({'choices': [], 'usage': nutzung})}\n\n")
        zeilen.append("data: [DONE]\n\n")
        return "".join(zeilen).encode()

    @staticmethod
    def einbettungen(anfrage: dict[str, Any]) -> dict[str, Any]:
        eingaben = anfrage.get("input") or []
        if isinstance(eingaben, str):
            eingaben = [eingaben]
        daten = [{"index": i, "embedding": _wortbeutel(str(t))} for i, t in enumerate(eingaben)]
        return {"object": "list", "model": MODELL, "data": daten}


def _wortbeutel(text: str) -> list[float]:
    vektor = [0.0] * EINBETTUNG
    for wort in WORT.findall(text.casefold()):
        if len(wort) < 3:
            continue
        pruefsumme = hashlib.sha256(wort[:6].encode()).digest()
        stelle = int.from_bytes(pruefsumme[:4], "big") % EINBETTUNG
        vektor[stelle] += 1.0 if pruefsumme[4] % 2 == 0 else -1.0
    if not any(vektor):
        vektor[0] = 1.0
    laenge = math.sqrt(sum(v * v for v in vektor))
    return [v / laenge for v in vektor]
