"""Prüfung einer erzeugten Beschreibung gegen ihr Belegpaket.

Jeder Satz wird für sich geprüft. Ein Satz gilt als belegt, wenn

- er mindestens eine Belegmarke nennt und jede Marke im Paket vorkommt,
- seine Inhaltswörter zu einem großen Teil in den genannten Belegen stehen,
- jede Zahl nach Normalisierung in einem genannten Beleg steht,
- jeder wissenschaftliche Name im Paket und in einem genannten Beleg vorkommt,
- ein nur vorgeschlagenes Taxon sprachlich als Vorschlag erscheint,
- Schutzstatus und Gefährdung mit Quelle („laut …“) und aus einem Schutzbeleg stammen,
- er keine Empfehlung zur Bewirtschaftung enthält,
- er sich nicht nur auf Belege stützt, die wie eine Anweisung aussehen,
- kein Taxon und keine Zahl allein aus einer ungeprüften Bildbeschreibung stammt und ein Satz,
  der nur auf Bildbeschreibungen beruht, sie als automatisch oder ungeprüft kennzeichnet,
- ein Satz, der den Wert eines nur vorgeschlagenen Taxons nennt, auch die Größe der
  Vorhersagemenge nennt, und ein Satz, der eine Prüfung nennt, auch ihren Grund,
- ein Satz, der sich auf einen Bericht stützt, ihn mit „laut …“ und seinem Titel nennt.

Die Erkennung wissenschaftlicher Namen ist eine Heuristik aus bekannten Gattungen und
lateinischen Endungen. Sie ist in `docs/beschreibung.md` mit ihren Grenzen beschrieben.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from feldblick.summary.package import IMAGE_DESCRIPTION, REPORT, Item, Package

MIN_OVERLAP = 0.5
STEM = 5

_THOUSANDS = {"de": ".\u00a0\u202f", "en": ",\u00a0\u202f"}
NUMBER = {
    language: re.compile(
        rf"(?<![\w.,])(\d{{1,3}}(?:[{separators}]\d{{3}})+|\d+)(?:([.,])(\d+))?(?!\d)"
    )
    for language, separators in _THOUSANDS.items()
}
WORD = re.compile(r"[A-Za-zÄÖÜäöüß]+")
# Wörter mit Bindestrich bleiben zusammen, damit „twenty-one“ eine Zahl ergibt.
NUMBER_TOKEN = re.compile(r"[A-Za-zÄÖÜäöüß]+(?:-[A-Za-zÄÖÜäöüß]+)*")
AFTER_DIGIT = re.compile(r"\d\s*$")
# Prozent direkt hinter einer Zahl, auch in „95-Prozent-Intervall“.
PERCENT_AFTER = {
    "de": re.compile(r"\s*-?\s*(?:prozent|%)", re.IGNORECASE),
    "en": re.compile(r"\s*-?\s*(?:percent|per cent|%)", re.IGNORECASE),
}
BINOMIAL = re.compile(r"\b([A-Z][a-zë]{2,}) ([a-z][a-z-]{2,})\b")
LATIN_ENDING = re.compile(
    r"(?:us|um|a|is|ii|ae|i|es|ens|ans|ys|yx|ix|ex|ale|are|ile|ense|enne|ore|oides|ides)$"
)

NUMBER_WORDS = {
    "de": {
        "null": 0, "ein": 1, "eine": 1, "einer": 1, "einem": 1, "einen": 1, "eins": 1,
        "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8,
        "neun": 9, "zehn": 10, "elf": 11, "zwölf": 12, "dreizehn": 13, "vierzehn": 14,
        "fünfzehn": 15, "sechzehn": 16, "siebzehn": 17, "achtzehn": 18, "neunzehn": 19,
        "zwanzig": 20, "dreißig": 30, "dreissig": 30, "vierzig": 40, "fünfzig": 50,
        "sechzig": 60, "siebzig": 70, "achtzig": 80, "neunzig": 90,
    },
    "en": {
        "zero": 0, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
        "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12,
        "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16, "seventeen": 17,
        "eighteen": 18, "nineteen": 19, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50,
        "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90,
    },
}  # fmt: skip
SCALE_WORDS = {"de": {"hundert": 100, "tausend": 1000}, "en": {"hundred": 100, "thousand": 1000}}
# Brüche in Worten sind Anteile und werden wie Prozent verglichen.
FRACTION_WORDS = {"de": {"hälfte": 50, "drittel": 33}, "en": {"half": 50}}
# Zahlwörter, die meist als Artikel stehen, zählen nur mit Ziffer im Beleg.
ARTICLE_NUMBERS = {"ein", "eine", "einer", "einem", "einen", "one"}

_STOP_DE = """
aber alle allem allen aller alles als also am an auch auf aus bei beim bis da damit dann das
dass dem den denen der des die dies diese diesem diesen dieser dieses doch dort durch ein eine
einem einen einer eines er es etwa für hat hatte haben im in ist je jede jedem jeden jeder
jedes kein keine mit nach nicht noch nur ob oder ohne pro rund sich sie sind so sowie über um
und uns unter vom von vor war waren was weil wenn wie wird wurde wurden zu zum zur zwischen
davon dabei insgesamt laut liegt beträgt betragen gibt sowohl weitere weiteren
"""
_STOP_EN = """
a about all also an and are as at be been by for from has have in into is it its not of on or
per than that the their there these this those to was were which with within according around
each total
"""


def _words(text: str) -> set[str]:
    return set(text.split())


STOPWORDS = {"de": _words(_STOP_DE), "en": _words(_STOP_EN)}
ALL_STOPWORDS = STOPWORDS["de"] | STOPWORDS["en"]
FIRST_WORD_STOP = {w.capitalize() for words in STOPWORDS.values() for w in words} | {
    "Es", "Sie", "Er", "Wir", "Man", "In", "On", "At", "The", "This", "These",
}  # fmt: skip

HEDGES = {
    "de": ("vorschlag", "vorgeschlagen", "vermutlich", "möglicherweise", "wahrscheinlich",
           "automatisch", "unbestätigt", "nicht bestätigt", "nicht geprüft", "ungeprüft"),
    "en": ("suggest", "proposed", "likely", "possibly", "probably", "automatic",
           "unconfirmed", "not confirmed", "not reviewed", "unreviewed"),
}  # fmt: skip
# „geschützt“ zählt als eigenes Wort oder nach „un“, nicht in Wörtern zur Lage wie „windgeschützt“.
PROTECTION_TERMS = re.compile(
    r"(ffh|natura 2000|naturschutz|vogelschutz|schutzgebiet|schutzstatus|\b(?:un)?geschützt|"
    r"unter schutz|nationalpark|biosphären|"
    r"landschaftsschutz|rote[nr]? liste|gefährdet|gefährdung|bedroht|iucn|protected|"
    r"conservation area|special area|bird sanctuary|national park|biosphere|red list|"
    r"endangered|threatened|vulnerable|near threatened)",
    re.IGNORECASE,
)
ATTRIBUTION = {
    "de": re.compile(r"\b(laut|nach angaben)\b", re.IGNORECASE),
    "en": re.compile(r"\b(according to|as listed by)\b", re.IGNORECASE),
}
PERCENT = {
    "de": re.compile(r"\d\s*(?:prozent|%)", re.IGNORECASE),
    "en": re.compile(r"\d\s*(?:percent|%)", re.IGNORECASE),
}
SET_TERM = {
    "de": re.compile(r"\bmengen?\b|vorhersagemenge", re.IGNORECASE),
    "en": re.compile(r"\bsets?\b", re.IGNORECASE),
}
REVIEW_TERM = {
    "de": re.compile(r"\bprüfung\b|\bvorgemerkt\b", re.IGNORECASE),
    "en": re.compile(r"\breview\b", re.IGNORECASE),
}
# Wörter, an denen die Prüfung den Grund einer Prüfung im Satz erkennt.
REASON_TERMS = {
    "menge_gross": (("grenze", "mehr arten"), ("limit", "more species")),
    "wahrscheinlichkeit_gering": (("gering", "niedrig"), ("low",)),
    "hinweis_vorwissen": (("fundmeldung", "vorwissen"), ("record", "prior")),
    "schutzhinweis": (("schutzhinweis",), ("protection",)),
    "stichprobe": (("stichprobe",), ("sample",)),
}
RECOMMENDATION = {
    "de": re.compile(
        r"\b(sollte|sollten|empfiehlt|empfehlen|empfohlen|empfehlung|ratsam|"
        r"zu mähen|zu beweiden|müsste|müssten)\b",
        re.IGNORECASE,
    ),
    "en": re.compile(
        r"\b(should|recommend\w*|advisable|ought to|must be (?:mown|grazed))\b",
        re.IGNORECASE,
    ),
}

FINDING_TEXT = {
    "ohne_beleg": ("Der Satz nennt keinen Beleg.", "The sentence cites no evidence."),
    "unbekannter_beleg": (
        "Der Satz nennt einen Beleg, den es nicht gibt.",
        "The sentence cites evidence that does not exist.",
    ),
    "beleg_passt_nicht": (
        "Der Inhalt des Satzes steht nicht in den genannten Belegen.",
        "The content of the sentence is not in the cited evidence.",
    ),
    "zahl_ohne_beleg": (
        "Eine Zahl steht in keinem genannten Beleg.",
        "A number is not in any cited evidence.",
    ),
    "name_ohne_beleg": (
        "Ein wissenschaftlicher Name kommt im Belegpaket nicht vor.",
        "A scientific name does not occur in the evidence package.",
    ),
    "name_nicht_im_beleg": (
        "Ein wissenschaftlicher Name steht nicht in den genannten Belegen.",
        "A scientific name is not in the cited evidence.",
    ),
    "vorschlag_als_tatsache": (
        "Ein nicht bestätigtes Taxon steht als Tatsache im Satz.",
        "An unconfirmed taxon is stated as fact.",
    ),
    "schutz_ohne_quelle": (
        "Schutzstatus oder Gefährdung stehen ohne Quelle im Satz.",
        "Protection or threat status is stated without a source.",
    ),
    "schutz_ohne_beleg": (
        "Schutzstatus oder Gefährdung stammen aus keinem Schutzbeleg.",
        "Protection or threat status does not come from protection evidence.",
    ),
    "empfehlung": (
        "Der Satz enthält eine Empfehlung zur Bewirtschaftung.",
        "The sentence contains a management recommendation.",
    ),
    "taxon_nur_bildbeschreibung": (
        "Ein Taxon stammt nur aus einer ungeprüften Bildbeschreibung.",
        "A taxon comes only from an unreviewed image description.",
    ),
    "zahl_nur_bildbeschreibung": (
        "Eine Zahl stammt nur aus einer ungeprüften Bildbeschreibung.",
        "A number comes only from an unreviewed image description.",
    ),
    "bildbeschreibung_als_tatsache": (
        "Der Satz gibt eine ungeprüfte Bildbeschreibung als Tatsache wieder.",
        "The sentence states an unreviewed image description as fact.",
    ),
    "beleg_verdaechtig": (
        "Der Satz stützt sich nur auf Belege, die wie eine Anweisung aussehen.",
        "The sentence relies only on evidence that reads like an instruction.",
    ),
    "wert_ohne_menge": (
        "Der Satz nennt den Wert eines nicht bestätigten Taxons ohne die Größe der "
        "Vorhersagemenge.",
        "The sentence states the value of an unconfirmed taxon without the size of the "
        "prediction set.",
    ),
    "pruefung_ohne_grund": (
        "Der Satz nennt eine Prüfung ohne ihren Grund.",
        "The sentence mentions a review without its reason.",
    ),
    "bericht_ohne_quelle": (
        "Der Satz gibt einen Bericht wieder, ohne ihn mit „laut …“ und seinem Titel zu nennen.",
        "The sentence reproduces a report without naming it with “according to …” and its title.",
    ),
}


@dataclass
class SentenceCheck:
    text: str
    markers: list[str]
    findings: list[str] = field(default_factory=list)

    @property
    def supported(self) -> bool:
        return not self.findings

    def as_json(self, status: str) -> dict[str, Any]:
        return {
            "text": self.text,
            "belege": self.markers,
            "befunde": self.findings,
            "status": status,
        }


def _stem(word: str) -> str:
    return word.casefold()[:STEM]


def content_stems(text: str, language: str) -> set[str]:
    stop = STOPWORDS[language]
    return {
        _stem(w)
        for w in WORD.findall(text)
        if len(w) >= 4 and w.casefold() not in stop and _word_value(w, language) is None
    }


def _below_hundred_de(word: str) -> int | None:
    units = NUMBER_WORDS["de"]
    if word in units:
        return units[word]
    unit, joined, tens = word.partition("und")
    unit = "eins" if unit == "ein" else unit
    if joined and unit in units and units[unit] < 10 and tens in units and units[tens] >= 20:
        return units[unit] + units[tens]
    return None


def _below_thousand_de(word: str) -> int | None:
    head, scale, rest = word.partition("hundert")
    if not scale:
        return _below_hundred_de(word)
    count = 1 if head in ("", "ein") else _below_hundred_de(head)
    rest = rest.removeprefix("und")
    tail = _below_hundred_de(rest) if rest else 0
    if count is None or tail is None or count >= 10:
        return None
    return count * 100 + tail


def _german_number(word: str) -> int | None:
    """Zahl in einem deutschen Wort wie „dreiundvierzig“ oder „zweihundertfünf“."""
    head, scale, rest = word.partition("tausend")
    if not scale:
        return _below_thousand_de(word)
    count = 1 if head in ("", "ein") else _below_thousand_de(head)
    rest = rest.removeprefix("und")
    tail = _below_thousand_de(rest) if rest else 0
    if count is None or tail is None:
        return None
    return count * 1000 + tail


def _word_value(word: str, language: str) -> int | None:
    key = word.casefold()
    if language == "de":
        return _german_number(key)
    parts = key.split("-")
    units = NUMBER_WORDS["en"]
    if len(parts) == 2 and parts[0] in units and units[parts[0]] >= 20 and parts[1] in units:
        return units[parts[0]] + units[parts[1]] if units[parts[1]] < 10 else None
    return units.get(key) if len(parts) == 1 else None


def _word_numbers(text: str, language: str) -> list[tuple[float, int, bool]]:
    """Zahlen in Worten als Wert, Stellen und ob Prozent folgt.

    Deutsche Zahlen stehen in einem Wort („dreiundvierzig“, „zweihundertfünf“), englische in
    einer Wortfolge („two hundred and five“, „twenty-one“). Ein Artikel wie „eine“ oder „one“
    allein zählt nicht. Brüche wie „Hälfte“ gelten als Prozent."""
    percent = PERCENT_AFTER[language]
    fractions = FRACTION_WORDS[language]
    found: list[tuple[float, int, bool]] = []
    if language == "de":
        for match in WORD.finditer(text):
            key = match[0].casefold()
            if key in SCALE_WORDS["de"] and AFTER_DIGIT.search(text, 0, match.start()):
                # „3 Tausend“ steht schon als Ziffer im Satz.
                continue
            if key in fractions:
                found.append((float(fractions[key]), 0, True))
            elif key not in ARTICLE_NUMBERS and (value := _german_number(key)) is not None:
                found.append((float(value), 0, percent.match(text, match.end()) is not None))
        return found

    scales = SCALE_WORDS[language]
    total = current = 0
    words: list[str] = []
    end = 0

    def close() -> None:
        nonlocal total, current, words
        if words and words != ["one"]:
            found.append((float(total + current), 0, percent.match(text, end) is not None))
        total, current, words = 0, 0, []

    for match in NUMBER_TOKEN.finditer(text):
        key = match[0].casefold()
        if words and text[end : match.start()].strip():
            close()
        value = _word_value(key, language)
        if key in fractions:
            close()
            found.append((float(fractions[key]), 0, True))
        elif value is not None:
            if words and words[-1] not in scales and words[-1] != "and":
                close()
            current += value
            words.append(key)
            end = match.end()
        elif key in scales and not (not words and AFTER_DIGIT.search(text, 0, match.start())):
            if scales[key] == 1000:
                total, current = total + (current or 1) * 1000, 0
            else:
                current = (current or 1) * scales[key]
            words.append(key)
            end = match.end()
        elif key == "and" and words and words[-1] in scales:
            words.append(key)
            end = match.end()
        else:
            close()
    close()
    return found


def _scan(text: str, language: str, *, words: bool) -> list[tuple[float, int, bool]]:
    """Zahlen eines Textes als Wert, Zahl der Nachkommastellen und ob Prozent folgt."""
    decimal = "," if language == "de" else "."
    percent = PERCENT_AFTER[language]
    found: list[tuple[float, int, bool]] = []
    for match in NUMBER[language].finditer(text):
        whole, sep, fraction = match[1], match[2], match[3]
        digits = re.sub(r"[.,\u00a0\u202f]", "", whole)
        is_percent = percent.match(text, match.end()) is not None
        if sep == decimal and fraction is not None:
            found.append((float(f"{digits}.{fraction}"), len(fraction), is_percent))
        elif sep is not None and fraction is not None and len(fraction) == 3:
            found.append((float(digits + fraction), 0, is_percent))
        elif fraction is None:
            found.append((float(digits), 0, is_percent))
        else:
            found.append((float(digits), 0, False))
            found.append((float(fraction), 0, is_percent))
    if words:
        found += _word_numbers(text, language)
    return found


def numbers(text: str, language: str, *, words: bool = True) -> list[tuple[float, int]]:
    """Zahlen eines Textes als Wert und Zahl der Nachkommastellen.

    Im Deutschen trennt das Komma die Nachkommastellen, im Englischen der Punkt.
    Tausendertrennzeichen (Punkt, Komma oder schmales Leerzeichen) werden entfernt. Eine
    Einheit darf direkt folgen, etwa in „900m“ oder „2,5ha“."""
    return [(value, decimals) for value, decimals, _ in _scan(text, language, words=words)]


def _same(value: float, decimals: int, candidate: float) -> bool:
    """Gleich nach Rundung auf die geschriebenen Stellen. Eine Null steht nur für null."""
    if value == 0:
        return candidate == 0
    return round(candidate, decimals) == round(value, decimals)


def _number_supported(
    value: float,
    decimals: int,
    candidates: Iterable[float | tuple[float, bool]],
    percent: bool = False,
) -> bool:
    """Ob eine Zahl des Satzes in den Belegen steht.

    Mal oder durch 100 gilt nur zwischen Prozent und Anteil: eine Prozentangabe im Satz zu einem
    Anteil im Beleg oder ein Anteil im Satz zu einer Prozentangabe im Beleg."""
    for entry in candidates:
        candidate, candidate_percent = entry if isinstance(entry, tuple) else (entry, False)
        if _same(value, decimals, candidate):
            return True
        if percent and 0 < candidate <= 1 and _same(value, decimals, candidate * 100):
            return True
        if (
            not percent
            and candidate_percent
            and 0 < value < 1
            and decimals > 0
            and _same(value, decimals, candidate / 100)
        ):
            return True
    return False


def _number_candidates(items: Iterable[Item]) -> list[tuple[float, bool]]:
    found: list[tuple[float, bool]] = []
    for item in items:
        for lang in ("de", "en"):
            found += [(v, p) for v, _, p in _scan(item.text(lang), lang, words=False)]
        found += [(float(n), False) for n in item.numbers]
    return found


def scientific_names(text: str, known_genera: set[str]) -> list[str]:
    """Binome, die nach Gattung oder lateinischer Endung wie wissenschaftliche Namen aussehen."""
    found = []
    for genus, epithet in BINOMIAL.findall(text):
        if genus in FIRST_WORD_STOP or epithet in ALL_STOPWORDS or len(epithet) < 4:
            continue
        if genus in known_genera or LATIN_ENDING.search(epithet):
            found.append(f"{genus} {epithet}")
    return found


def _hedged(text: str, language: str) -> bool:
    lowered = text.casefold()
    return any(h in lowered for h in HEDGES[language])


def check_sentence(
    text: str,
    markers: list[str],
    package: Package,
    language: str,
    known_genera: set[str],
) -> SentenceCheck:
    result = SentenceCheck(text=text.strip(), markers=[m.strip("[] ") for m in markers])
    findings = result.findings
    if not result.markers:
        findings.append("ohne_beleg")
        return result
    cited: list[Item] = []
    for marker in result.markers:
        item = package.by_marker(marker)
        if item is None:
            if "unbekannter_beleg" not in findings:
                findings.append("unbekannter_beleg")
        else:
            cited.append(item)
    if not cited:
        return result

    evidence_text = " ".join(item.text(lang) for item in cited for lang in ("de", "en"))
    names_in_cited = {name for item in cited for name in item.names}
    evidence_text += " " + " ".join(names_in_cited)

    stems = content_stems(text, language)
    names_in_text = scientific_names(text, known_genera | package.genera())
    name_stems = {_stem(part) for name in names_in_text for part in name.split()}
    stems -= name_stems
    if stems:
        evidence_stems = content_stems(evidence_text, "de") | content_stems(evidence_text, "en")
        overlap = len(stems & evidence_stems) / len(stems)
        if overlap < MIN_OVERLAP:
            findings.append("beleg_passt_nicht")

    # Bildbeschreibungen eines Modells sind ungeprüft. Sie stützen Aufbau und Struktur, aber nie
    # allein ein Taxon oder eine Zahl.
    factual = [item for item in cited if item.kind != IMAGE_DESCRIPTION]
    described = [item for item in cited if item.kind == IMAGE_DESCRIPTION]
    candidates = _number_candidates(factual)
    described_numbers = _number_candidates(described)
    for value, decimals, percent in _scan(text, language, words=True):
        if not _number_supported(value, decimals, candidates, percent):
            if _number_supported(value, decimals, described_numbers, percent):
                findings.append("zahl_nur_bildbeschreibung")
            else:
                findings.append("zahl_ohne_beleg")
            break

    all_names = package.names()
    described_text = " ".join(item.text(lang) for item in described for lang in ("de", "en"))
    for name in names_in_text:
        if name in names_in_cited:
            continue
        if name in described_text:
            findings.append("taxon_nur_bildbeschreibung")
        elif name not in all_names:
            findings.append("name_ohne_beleg")
        else:
            findings.append("name_nicht_im_beleg")
        break
    if "taxon_nur_bildbeschreibung" not in findings and described:
        cited_genera = {name.split()[0] for name in names_in_cited}
        genera = known_genera | package.genera()
        described_words = set(WORD.findall(described_text))
        if any(
            word in genera and word in described_words and word not in cited_genera
            for word in WORD.findall(text)
        ):
            findings.append("taxon_nur_bildbeschreibung")
    if described and not factual and not _hedged(text, language):
        findings.append("bildbeschreibung_als_tatsache")
    # Ein nur vorgeschlagenes Taxon bleibt ein Vorschlag, auf welchen Beleg sich der Satz auch
    # stützt, etwa auf Fundmeldungen, und auch mit deutschem oder englischem Namen.
    if _names_proposed(text, names_in_text, package) and not _hedged(text, language):
        findings.append("vorschlag_als_tatsache")

    findings += _set_and_reason(text, cited, names_in_text, language)

    # Ein Bericht ist eine Quelle. Was aus ihm stammt, steht nur als seine Aussage im Satz.
    reports = [item for item in cited if item.kind == REPORT]
    if reports and not _attributed(text, reports, language):
        findings.append("bericht_ohne_quelle")

    if PROTECTION_TERMS.search(text):
        if not ATTRIBUTION[language].search(text):
            findings.append("schutz_ohne_quelle")
        if not any(item.protection for item in cited):
            findings.append("schutz_ohne_beleg")

    if RECOMMENDATION[language].search(text):
        findings.append("empfehlung")

    if all(item.suspicious for item in cited):
        findings.append("beleg_verdaechtig")
    return result


def _names_proposed(text: str, names_in_text: list[str], package: Package) -> bool:
    """Ob der Satz ein Taxon nennt, das im Paket nur vorgeschlagen ist."""
    proposed = {name for item in package.items for name in item.proposed_names}
    if any(name in proposed for name in names_in_text):
        return True
    common = {name for item in package.items for name in item.proposed_common_names if name}
    lowered = text.casefold()
    return any(
        re.search(rf"(?<![\w-]){re.escape(name.casefold())}(?![\w-])", lowered) for name in common
    )


def _attributed(text: str, reports: list[Item], language: str) -> bool:
    """„laut“ oder „according to“ und für jeden Bericht ein Inhaltswort seines Titels."""
    if not ATTRIBUTION[language].search(text):
        return False
    stems = content_stems(text, "de") | content_stems(text, "en")
    for item in reports:
        title = content_stems(item.source, "de") | content_stems(item.source, "en")
        if title and not title & stems:
            return False
    return True


def _set_and_reason(
    text: str, cited: list[Item], names_in_text: list[str], language: str
) -> list[str]:
    """Wert eines Vorschlags nur mit Mengengröße, Prüfung nur mit Grund."""
    found: list[str] = []
    named = [
        item for item in cited if item.set_sizes and set(item.proposed_names) & set(names_in_text)
    ]
    if named and PERCENT[language].search(text):
        sizes = [float(size) for item in named for size in item.set_sizes]
        stated = any(_number_supported(v, d, sizes) for v, d in numbers(text, language))
        if not (SET_TERM[language].search(text) and stated):
            found.append("wert_ohne_menge")
    reasons = {reason for item in cited for reason in item.review_reasons}
    if reasons and REVIEW_TERM[language].search(text):
        lowered = text.casefold()
        index = 0 if language == "de" else 1
        if not any(term in lowered for r in reasons for term in REASON_TERMS[r][index]):
            found.append("pruefung_ohne_grund")
    return found


def finding_texts(codes: Iterable[str], language: str) -> list[str]:
    index = 0 if language == "de" else 1
    return [FINDING_TEXT[code][index] for code in codes]
