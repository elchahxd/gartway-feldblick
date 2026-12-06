"""Feste Texte, Lizenzadressen und Formatierung für Exporte in Deutsch und Englisch."""

from __future__ import annotations

from typing import Any

from feldblick.db.models import Survey

LICENSE_URL = {
    "CC0-1.0": "http://creativecommons.org/publicdomain/zero/1.0/legalcode",
    "CC-BY-4.0": "http://creativecommons.org/licenses/by/4.0/legalcode",
    "CC-BY-SA-4.0": "http://creativecommons.org/licenses/by-sa/4.0/legalcode",
}
LICENSE_NAME = {"CC0-1.0": "CC0 1.0", "CC-BY-4.0": "CC BY 4.0", "CC-BY-SA-4.0": "CC BY-SA 4.0"}
INTERNAL = "intern"

METHOD = {
    "FREE": {"de": "freie Suche", "en": "free search"},
    "QUADRAT": {"de": "Probequadrate", "en": "quadrats"},
    "TRANSECT": {"de": "Transekte", "en": "transects"},
    "AERIAL": {"de": "Luftbilder", "en": "aerial images"},
}
DESIGN = {
    "RANDOM": {"de": "zufällige Auswahl der Probeflächen", "en": "random selection of plots"},
    "SYSTEMATIC": {"de": "systematisches Raster", "en": "systematic grid"},
    "OPPORTUNISTIC": {"de": "Auswahl ohne Plan", "en": "opportunistic selection"},
}
CAPTURE = {
    "CLOSEUP": {"de": "Nahaufnahme", "en": "close-up"},
    "TOPDOWN": {"de": "Draufsicht", "en": "top-down view"},
    "AERIAL": {"de": "Luftbild", "en": "aerial image"},
    "OBLIQUE": {"de": "Schrägaufnahme", "en": "oblique view"},
    "LANDSCAPE": {"de": "Landschaft", "en": "landscape"},
}

TEXT = {
    "photos": {"de": "Fotos", "en": "photos"},
    "plot": {"de": "Probefläche", "en": "Plot"},
    "photo": {"de": "Foto", "en": "Photo"},
    "count": {"de": "Anzahl", "en": "Count"},
    "density": {"de": "Dichte", "en": "Density"},
    "cover": {"de": "Deckung", "en": "Cover"},
    "extrapolation": {"de": "Hochrechnung", "en": "Extrapolated total"},
    "interval": {
        "de": "95-Prozent-Intervall {low} bis {high}",
        "en": "95 percent interval {low} to {high}",
    },
    "automatic": {
        "de": "Automatisch erzeugt, nicht von Fachleuten geprüft.",
        "en": "Generated automatically, not checked by experts.",
    },
    "machine_id": {
        "de": "Automatisch bestimmt mit {model} ({revision}), Wahrscheinlichkeit {p}, "
        "Vorhersagemenge mit {n} Taxa auf dem Niveau {level}.",
        "en": "Identified automatically with {model} ({revision}), probability {p}, "
        "prediction set with {n} taxa at level {level}.",
    },
    "human_id": {
        "de": "Von Fachleuten bestätigt. Vorschlag des Modells {model} ({revision}) war {name} "
        "mit Wahrscheinlichkeit {p}.",
        "en": "Confirmed by experts. The proposal of model {model} ({revision}) was {name} "
        "with probability {p}.",
    },
    "cover_id": {
        "de": "Deckung automatisch aus der Strukturanalyse von {n} Draufsichten, Benennung der "
        "Cluster durch Fachleute.",
        "en": "Cover computed automatically from the structure analysis of {n} top-down "
        "views, clusters named by experts.",
    },
    "count_method": {
        "de": "Automatische Zählung mit {model}, Verfahren {method}, kalibriert {calibrated}.",
        "en": "Automatic counting with {model}, method {method}, calibrated {calibrated}.",
    },
    "plot_density_method": {
        "de": "Zählungen der Draufsichten der Probefläche geteilt durch die abgedeckte Fläche, "
        "Quelle der Fläche {source}.",
        "en": "Counts of the top-down views of the plot divided by the covered area, area "
        "source {source}.",
    },
    "survey_density_method": {
        "de": "Mittlere Dichte über {n} Probeflächen, Intervall {method}.",
        "en": "Mean density over {n} plots, interval {method}.",
    },
    "generalized": {
        "de": "Koordinaten auf die Mitte einer Rasterzelle von {size} Grad verallgemeinert, "
        "Umrisse entfernt.",
        "en": "Coordinates generalized to the centre of a grid cell of {size} degrees, "
        "outlines removed.",
    },
    "yes": {"de": "ja", "en": "yes"},
    "no": {"de": "nein", "en": "no"},
    "abstract": {
        "de": "Ergebnisse der Fotoauswertung mit Fundorten, Artbestimmungen, Zählungen, "
        "Dichten und Deckung. Automatische Ergebnisse sind als MachineObservation "
        "gekennzeichnet, von Fachleuten bestätigte als HumanObservation.",
        "en": "Results of the photo analysis with locations, identifications, counts, "
        "densities and cover. Automatic results are marked as MachineObservation, "
        "results confirmed by experts as HumanObservation.",
    },
    "methods": {
        "de": "Fotos werden automatisch nach Aufnahmeart eingeordnet, Arten mit kalibrierten "
        "Wahrscheinlichkeiten und Vorhersagemengen bestimmt, Blüten und Kronen gezählt und "
        "die Pflanzendecke über Bildmerkmale gegliedert. Modell, Revision, Parameter und "
        "Codeversion stehen bei jedem Ergebnis.",
        "en": "Photos are classified by capture type automatically, species are identified "
        "with calibrated probabilities and prediction sets, flowers and crowns are counted "
        "and the vegetation is partitioned using image features. Model, revision, "
        "parameters and code version are given with every result.",
    },
    "rights": {
        "de": "Dieser Datensatz steht unter der Lizenz {name}. Fotos tragen ihre eigene Lizenz.",
        "en": "This dataset is licensed under {name}. Photos carry their own licence.",
    },
    "rights_internal": {
        "de": "Dieser Datensatz ist nur zur internen Verwendung bestimmt.",
        "en": "This dataset is for internal use only.",
    },
}


def text(key: str, language: str, **values: Any) -> str:
    template = TEXT[key][language]
    return template.format(**values) if values else template


def number(value: float | None, language: str, digits: int = 2) -> str:
    if value is None:
        return ""
    formatted = f"{value:.{digits}f}"
    return formatted.replace(".", ",") if language == "de" else formatted


def protocol(survey: Survey, language: str) -> str:
    method = METHOD.get(survey.method.value, {}).get(language, survey.method.value)
    design = DESIGN.get(survey.sampling_design.value, {}).get(
        language, survey.sampling_design.value
    )
    return f"{method}, {design}, {text('photos', language)}"


def license_url(code: str | None) -> str:
    if not code:
        return ""
    return LICENSE_URL.get(code, code)


def clean(value: Any) -> str:
    """Wert für eine Datei mit Tabulatoren. Umbrüche und Tabulatoren werden Leerzeichen."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, float):
        return repr(round(value, 8))
    return " ".join(str(value).replace("\t", " ").splitlines()).strip()
