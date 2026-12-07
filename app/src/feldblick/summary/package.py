"""Belegpaket für die ökologische Beschreibung eines Fotos, einer Probefläche oder Erhebung.

Jeder Eintrag ist ein kurzer Satz in Deutsch und Englisch, den Feldblick selbst aus
gespeicherten Ergebnissen bildet, mit den Namen und Zahlen, die er enthält, und mit
Verweisen auf Ergebnisse und Belege. Das Sprachmodell sieht nur diese Sätze.

Freitext aus Projekten, Inhalte externer Dienste und Abschnitte aus Berichten können
Anweisungen enthalten. Solche Einträge werden markiert. Die Prüfung verwirft Sätze, die sich nur
auf sie stützen.
"""

from __future__ import annotations

import math
import re
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from feldblick.analysis import composition, density, habitat
from feldblick.analysis import description as image_description
from feldblick.analysis.species import stored_calibrated
from feldblick.config import Settings
from feldblick.db.models import (
    CountResult,
    Evidence,
    EvidenceKind,
    HabitatContext,
    Photo,
    Plot,
    ResultStatus,
    SpeciesPrediction,
    SummaryScope,
    Survey,
    Taxon,
    TaxonSource,
)
from feldblick.llm import belegpaket
from feldblick.llm.client import LlmClient

MAX_TAXA = 12
MAX_TEXT = 400
MAX_PARTNERS = 2
MAX_DESCRIPTIONS = 4
# Belegart der ungeprüften Bildbeschreibung durch ein Bild-Sprach-Modell. Sie trägt nie allein
# ein Taxon oder eine Zahl (`feldblick.summary.check`).
IMAGE_DESCRIPTION = "bildbeschreibung"
# Belegart eines Abschnitts aus einem hochgeladenen Bericht. Sätze, die sich auf ihn stützen,
# nennen den Bericht mit „laut …“ (`feldblick.summary.check`).
REPORT = "bericht"
SUBSTANTIVE = frozenset({"taxon", "taxa", "dichte", "zaehlung", "zusammensetzung", "landbedeckung"})
SUSPICIOUS = re.compile(
    r"(ignorier\w*|\bignore\b|vergiss|\bforget\b|disregard|anweisung\w*|instruction\w*|"
    r"system ?prompt|du bist jetzt|you are now|antworte nur|respond only|"
    r"schreibe\s*:|\bwrite\s*:)",
    re.IGNORECASE,
)
_UNSAFE = str.maketrans({"<": "‹", ">": "›", "[": "(", "]": ")"})

METHOD = {
    "FREE": ("freie Erfassung", "free survey"),
    "QUADRAT": ("Quadrate", "quadrats"),
    "TRANSECT": ("Transekte", "transects"),
    "AERIAL": ("Luftbilder", "aerial images"),
}
DESIGN = {
    "RANDOM": ("zufällig", "random"),
    "SYSTEMATIC": ("systematisch", "systematic"),
    "OPPORTUNISTIC": ("gelegentlich", "opportunistic"),
}
CAPTURE = {
    "CLOSEUP": ("Nahaufnahme", "close-up"),
    "TOPDOWN": ("Draufsicht", "top-down view"),
    "OBLIQUE": ("Schrägaufnahme", "oblique view"),
    "LANDSCAPE": ("Landschaftsaufnahme", "landscape view"),
    "AERIAL": ("Luftbild", "aerial image"),
}


def clean(text: str) -> str:
    """Eine Zeile ohne spitze oder eckige Klammern, damit kein Text den Block verlässt."""
    flat = " ".join(str(text).translate(_UNSAFE).split())
    return flat if len(flat) <= MAX_TEXT else flat[:MAX_TEXT].rsplit(" ", 1)[0] + " …"


def fmt(value: float, language: str, decimals: int = 0) -> str:
    text = f"{value:,.{decimals}f}"
    if language == "de":
        text = text.replace(",", " ").replace(".", ",").replace(" ", ".")
    return text


def significant(value: float, digits: int = 3) -> float:
    """Auf wenige gültige Stellen gerundet, damit Hochrechnungen keine Genauigkeit vortäuschen."""
    if value == 0:
        return 0.0
    return round(value, digits - 1 - math.floor(math.log10(abs(value))))


def counted(number: int, singular: str, plural: str) -> str:
    """Zahl mit Wort in Einzahl oder Mehrzahl, etwa „1 Foto“ und „2 Fotos“."""
    return f"{number} {singular if number == 1 else plural}"


def percent(share: float) -> int:
    return round(share * 100)


def near_certain(share: float) -> bool:
    """Gerundet ergäbe ein Wert knapp unter 1 „100 Prozent“ und sähe wie Gewissheit aus."""
    return 0.995 <= share < 1.0


# Gründe, aus denen eine Artbestimmung zur Prüfung vorgemerkt ist, als Nebensatz nach „weil“.
REASONS = {
    "menge_gross": (
        "die Vorhersagemenge mehr Arten enthält als die eingestellte Grenze",
        "the prediction set contains more species than the configured limit",
    ),
    "wahrscheinlichkeit_gering": (
        "der Wert der wahrscheinlichsten Art gering ist",
        "the value of the most likely species is low",
    ),
    "hinweis_vorwissen": (
        "die Fundmeldungen im Umkreis einen Hinweis geben",
        "nearby occurrence records give a hint",
    ),
    "schutzhinweis": (
        "eine Art mit Schutzhinweis in Frage kommt",
        "a species with a protection note is possible",
    ),
    "stichprobe": (
        "die Bestimmung in der Zufallsstichprobe liegt",
        "the identification is part of the random sample",
    ),
}


def joined(parts: list[str], word: str) -> str:
    """Aufzählung mit Komma und einem Bindewort vor dem letzten Teil."""
    return parts[0] if len(parts) == 1 else f"{', '.join(parts[:-1])} {word} {parts[-1]}"


def set_sentences(sizes: list[int]) -> tuple[str, str]:
    """Größe der Vorhersagemenge, bei mehreren Bestimmungen als Spanne."""
    low, high = min(sizes), max(sizes)
    if len(sizes) == 1:
        return (
            f"Die Vorhersagemenge umfasst {counted(low, 'Art', 'Arten')}.",
            f"The prediction set contains {low} species.",
        )
    if low == high:
        return (
            f"Die Vorhersagemengen umfassen je {counted(low, 'Art', 'Arten')}.",
            f"The prediction sets contain {low} species each.",
        )
    return (
        f"Die Vorhersagemengen umfassen {low} bis {high} Arten.",
        f"The prediction sets contain {low} to {high} species.",
    )


def review_sentences(count: int, reasons: list[str], single: bool) -> tuple[str, str]:
    """Zahl der zur Prüfung vorgemerkten Bestimmungen mit ihren Gründen."""
    because_de = joined([REASONS[r][0] for r in reasons], "oder")
    because_en = joined([REASONS[r][1] for r in reasons], "or")
    if single and count == 1:
        return (
            f"Die Bestimmung ist zur Prüfung vorgemerkt, weil {because_de}.",
            f"The identification is marked for review because {because_en}.",
        )
    return (
        f"Zur Prüfung vorgemerkt {'ist' if count == 1 else 'sind'} {count} dieser "
        f"Artbestimmungen, weil {because_de}.",
        f"{count} of these identifications {'is' if count == 1 else 'are'} marked for review "
        f"because {because_en}.",
    )


@dataclass
class Item:
    key: str
    kind: str
    de: str
    en: str
    names: list[str] = field(default_factory=list)
    proposed_names: list[str] = field(default_factory=list)
    numbers: list[float] = field(default_factory=list)
    protection: bool = False
    refs: dict[str, list[str]] = field(default_factory=dict)
    marker: str = ""
    suspicious: bool = False
    # Größen der Vorhersagemengen und Prüfgründe eines nur vorgeschlagenen Taxons. Ein Satz, der
    # dessen Wert nennt, nennt auch die Mengengröße, und eine Prüfung steht nur mit Grund.
    set_sizes: list[int] = field(default_factory=list)
    review_reasons: list[str] = field(default_factory=list)
    # Name der Quelle, den ein Satz nennen muss, etwa der Titel eines Berichts.
    source: str = ""
    # Deutsche und englische Namen nur vorgeschlagener Taxa. Auch mit ihnen steht ein Taxon im
    # Satz nur als Vorschlag.
    proposed_common_names: list[str] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.de = clean(self.de)
        self.en = clean(self.en)
        self.suspicious = self.suspicious or bool(SUSPICIOUS.search(f"{self.de} {self.en}"))

    def text(self, language: str) -> str:
        return self.de if language == "de" else self.en

    def as_json(self) -> dict[str, Any]:
        # Quelle und Namen stehen nur bei Einträgen, die sie haben. So bleiben ältere Pakete gleich.
        extra: dict[str, Any] = {"quelle": self.source} if self.source else {}
        if self.proposed_common_names:
            extra["vorgeschlagene_trivialnamen"] = list(self.proposed_common_names)
        return {
            "marke": self.marker,
            "art": self.kind,
            "schluessel": self.key,
            "de": self.de,
            "en": self.en,
            "namen": self.names,
            "vorgeschlagene_namen": self.proposed_names,
            "zahlen": self.numbers,
            "schutz": self.protection,
            "verdaechtig": self.suspicious,
            "verweise": self.refs,
            "mengen": self.set_sizes,
            "pruefgruende": self.review_reasons,
            **extra,
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Item:
        item = cls(
            key=data["schluessel"],
            kind=data["art"],
            de=data["de"],
            en=data["en"],
            names=list(data.get("namen", [])),
            proposed_names=list(data.get("vorgeschlagene_namen", [])),
            numbers=[float(n) for n in data.get("zahlen", [])],
            protection=bool(data.get("schutz")),
            refs=dict(data.get("verweise", {})),
            suspicious=bool(data.get("verdaechtig")),
            set_sizes=[int(n) for n in data.get("mengen", [])],
            review_reasons=[str(r) for r in data.get("pruefgruende", [])],
            source=str(data.get("quelle", "")),
            proposed_common_names=[str(n) for n in data.get("vorgeschlagene_trivialnamen", [])],
        )
        item.marker = data.get("marke", "")
        return item


@dataclass
class Package:
    scope: SummaryScope
    scope_id: str
    project_id: str
    items: list[Item] = field(default_factory=list)

    def add(self, item: Item) -> None:
        item.marker = f"B{len(self.items) + 1}"
        self.items.append(item)

    def by_marker(self, marker: str) -> Item | None:
        return next((i for i in self.items if i.marker == marker), None)

    def names(self) -> set[str]:
        return {name for item in self.items for name in item.names}

    def genera(self) -> set[str]:
        return {name.split()[0] for name in self.names() if " " in name}

    @property
    def substantive(self) -> int:
        return sum(1 for item in self.items if item.kind in SUBSTANTIVE and not item.suspicious)

    def render(self, language: str) -> str:
        block, _ = belegpaket.render([item.text(language) for item in self.items])
        return block

    def as_json(self) -> dict[str, Any]:
        return {
            "bereich": self.scope.value,
            "bereich_id": self.scope_id,
            "projekt_id": self.project_id,
            "eintraege": [item.as_json() for item in self.items],
        }

    @classmethod
    def from_json(cls, data: dict[str, Any]) -> Package:
        package = cls(
            scope=SummaryScope(data["bereich"]),
            scope_id=data["bereich_id"],
            project_id=data["projekt_id"],
        )
        package.items = [Item.from_json(e) for e in data.get("eintraege", [])]
        return package


# --- Umfang ------------------------------------------------------------------------------


@dataclass
class Scope:
    scope: SummaryScope
    project_id: uuid.UUID
    survey: Survey | None
    plots: list[Plot]
    photos: list[Photo]
    photo: Photo | None = None
    plot: Plot | None = None


async def resolve(db: AsyncSession, scope: SummaryScope, scope_id: uuid.UUID) -> Scope | None:
    if scope is SummaryScope.PHOTO:
        photo = await db.get(Photo, scope_id)
        if photo is None:
            return None
        survey = await db.get(Survey, photo.survey_id) if photo.survey_id else None
        plot = await db.get(Plot, photo.plot_id) if photo.plot_id else None
        return Scope(scope, photo.project_id, survey, [plot] if plot else [], [photo], photo=photo)
    if scope is SummaryScope.PLOT:
        plot = await db.get(Plot, scope_id)
        if plot is None:
            return None
        survey = await db.get(Survey, plot.survey_id)
        if survey is None:
            return None
        photos = list(
            await db.scalars(select(Photo).where(Photo.plot_id == plot.id).order_by(Photo.id))
        )
        return Scope(scope, survey.project_id, survey, [plot], photos, plot=plot)
    survey = await db.get(Survey, scope_id)
    if survey is None:
        return None
    plots = list(
        await db.scalars(select(Plot).where(Plot.survey_id == survey.id).order_by(Plot.code))
    )
    photos = list(
        await db.scalars(select(Photo).where(Photo.survey_id == survey.id).order_by(Photo.id))
    )
    return Scope(scope, survey.project_id, survey, plots, photos)


# --- Einträge ----------------------------------------------------------------------------


def _context(found: Scope) -> list[Item]:
    items: list[Item] = []
    survey = found.survey
    if found.scope is SummaryScope.SURVEY and survey is not None:
        method = METHOD[survey.method.value]
        design = DESIGN[survey.sampling_design.value]
        items.append(
            Item(
                key=f"erhebung:{survey.id}",
                kind="erhebung",
                de=(
                    f"Die Erhebung nutzt {method[0]} mit {design[0]}em Stichprobenplan und "
                    f"umfasst {len(found.plots)} Probeflächen und {len(found.photos)} Fotos."
                ),
                en=(
                    f"The survey uses {method[1]} with a {design[1]} sampling design and "
                    f"covers {len(found.plots)} plots and {len(found.photos)} photos."
                ),
                numbers=[len(found.plots), len(found.photos)],
                refs={"erhebung": [str(survey.id)]},
            )
        )
        if survey.description.strip():
            items.append(
                Item(
                    key=f"erhebung_text:{survey.id}",
                    kind="projekttext",
                    de=f"Die Projektbeschreibung der Erhebung lautet „{survey.description}“.",
                    en=f"The project description of the survey reads “{survey.description}”.",
                    refs={"erhebung": [str(survey.id)]},
                )
            )
    if found.scope is SummaryScope.PLOT and found.plot is not None:
        plot = found.plot
        items.append(
            Item(
                key=f"flaeche:{plot.id}",
                kind="erhebung",
                de=(
                    f"Die Probefläche {plot.code} ist {fmt(plot.area_m2, 'de', 1)} Quadratmeter "
                    f"groß, dazu gehören {len(found.photos)} Fotos."
                ),
                en=(
                    f"Plot {plot.code} covers {fmt(plot.area_m2, 'en', 1)} square metres "
                    f"with {len(found.photos)} photos."
                ),
                numbers=[round(plot.area_m2, 1), len(found.photos)],
                refs={"probeflaeche": [str(plot.id)]},
            )
        )
    if found.scope is SummaryScope.PHOTO and found.photo is not None:
        photo = found.photo
        kind = CAPTURE.get(photo.capture_kind.value) if photo.capture_kind else None
        if kind and photo.captured_at:
            items.append(
                Item(
                    key=f"foto:{photo.id}",
                    kind="erhebung",
                    de=f"Das Foto ist eine {kind[0]} vom {photo.captured_at:%d.%m.%Y}.",
                    en=f"The photo is a {kind[1]} taken on {photo.captured_at:%Y-%m-%d}.",
                    numbers=[
                        photo.captured_at.day,
                        photo.captured_at.month,
                        photo.captured_at.year,
                    ],
                    refs={"foto": [str(photo.id)]},
                )
            )
    return items


@dataclass
class TaxonTally:
    photos: set[str] = field(default_factory=set)
    plots: set[str] = field(default_factory=set)
    predictions: list[str] = field(default_factory=list)
    calibrated: bool = True
    # Höchster Wert für ganze Fotos und für Ausschnitte getrennt. Ein Ausschnitt zeigt oft nur
    # eine Pflanze und ist deshalb sicherer als das ganze Foto.
    best_whole: float | None = None
    best_region: float = 0.0
    review: int = 0
    set_sizes: list[int] = field(default_factory=list)
    reasons: list[str] = field(default_factory=list)

    @property
    def best(self) -> float:
        return self.best_whole if self.best_whole is not None else self.best_region

    @property
    def best_from_region(self) -> bool:
        return self.best_whole is None


async def tally_taxa(
    db: AsyncSession, photos: list[Photo]
) -> tuple[dict[int, TaxonTally], dict[int, TaxonTally]]:
    """Bestätigte und nur vorgeschlagene Taxa aus den aktuellen Artbestimmungen.

    Ein Taxon, das irgendwo bestätigt ist, zählt nicht zusätzlich als Vorschlag."""
    photo_ids = [p.id for p in photos]
    if not photo_ids:
        return {}, {}
    plot_of = {p.id: p.plot_id for p in photos}
    rows = list(
        await db.scalars(
            select(SpeciesPrediction)
            .where(SpeciesPrediction.photo_id.in_(photo_ids), SpeciesPrediction.current)
            .order_by(SpeciesPrediction.created_at, SpeciesPrediction.id)
        )
    )
    confirmed: dict[int, TaxonTally] = defaultdict(TaxonTally)
    proposed: dict[int, TaxonTally] = defaultdict(TaxonTally)
    for row in rows:
        if row.status in (ResultStatus.CONFIRMED, ResultStatus.CORRECTED) and row.final_taxon_id:
            tally = confirmed[row.final_taxon_id]
        elif row.status is ResultStatus.PROPOSED and row.top_taxon_id:
            tally = proposed[row.top_taxon_id]
            value = float(row.top_probability or 0.0)
            if row.region is None:
                tally.best_whole = max(tally.best_whole or 0.0, value)
            else:
                tally.best_region = max(tally.best_region, value)
            tally.review += int(bool(row.needs_review))
            tally.set_sizes.append(len(row.prediction_set))
            if row.needs_review:
                tally.reasons += [
                    str(r) for r in row.review_reasons if r in REASONS and r not in tally.reasons
                ]
            tally.calibrated = tally.calibrated and stored_calibrated(row.params, row.prior_used)
        else:
            continue
        tally.photos.add(str(row.photo_id))
        if plot_of.get(row.photo_id):
            tally.plots.add(str(plot_of[row.photo_id]))
        tally.predictions.append(str(row.id))
    return dict(confirmed), {k: v for k, v in proposed.items() if k not in confirmed}


def _total_sentence(confirmed: int, proposed: int) -> tuple[str, str]:
    """Gesamtzahl der Taxa, ohne eine leere Hälfte zu nennen."""
    verb = "ist" if confirmed == 1 else "sind"
    if confirmed and proposed:
        return (
            f"Insgesamt {verb} {counted(confirmed, 'Taxon', 'Taxa')} von Fachleuten bestätigt "
            f"und {counted(proposed, 'weiteres Taxon', 'weitere Taxa')} nur automatisch "
            "vorgeschlagen.",
            f"In total {counted(confirmed, 'taxon is', 'taxa are')} confirmed by experts and "
            f"{counted(proposed, 'further taxon is', 'further taxa are')} only suggested "
            "automatically.",
        )
    if confirmed:
        return (
            f"Insgesamt {verb} {counted(confirmed, 'Taxon', 'Taxa')} von Fachleuten bestätigt.",
            f"In total {counted(confirmed, 'taxon is', 'taxa are')} confirmed by experts.",
        )
    return (
        f"Insgesamt {'ist' if proposed == 1 else 'sind'} {counted(proposed, 'Taxon', 'Taxa')} "
        "automatisch vorgeschlagen, von Fachleuten ist noch keines bestätigt.",
        f"In total {counted(proposed, 'taxon is', 'taxa are')} suggested automatically, none "
        "of them is confirmed by experts yet.",
    )


async def _taxa(db: AsyncSession, found: Scope) -> tuple[list[Item], dict[int, Taxon], set[int]]:
    confirmed, proposed = await tally_taxa(db, found.photos)
    ids = set(confirmed) | set(proposed)
    taxa = {t.id: t for t in await db.scalars(select(Taxon).where(Taxon.id.in_(ids)))}
    items: list[Item] = []
    if confirmed or proposed:
        de, en = _total_sentence(len(confirmed), len(proposed))
        items.append(
            Item(
                key="taxa:gesamt",
                kind="taxa",
                de=de,
                en=en,
                numbers=[len(confirmed), len(proposed)],
            )
        )

    def ordered(tallies: dict[int, TaxonTally]) -> list[tuple[int, TaxonTally]]:
        return sorted(
            ((k, v) for k, v in tallies.items() if k in taxa),
            key=lambda kv: (-len(kv[1].photos), taxa[kv[0]].canonical_name),
        )[:MAX_TAXA]

    single = found.scope is SummaryScope.PHOTO
    for taxon_id, tally in ordered(confirmed):
        taxon = taxa[taxon_id]
        name = taxon.canonical_name
        de_name = f" ({taxon.name_de})" if taxon.name_de else ""
        en_name = f" ({taxon.name_en})" if taxon.name_en else ""
        if single:
            de = f"Auf dem Foto ist {name}{de_name} bestimmt und von Fachleuten bestätigt."
            en = f"{name}{en_name} is identified on the photo and confirmed by experts."
        else:
            de = (
                f"{name}{de_name} ist auf {counted(len(tally.photos), 'Foto', 'Fotos')} aus "
                f"{counted(len(tally.plots), 'Probefläche', 'Probeflächen')} bestimmt und von "
                "Fachleuten bestätigt."
            )
            en = (
                f"{name}{en_name} is identified on {counted(len(tally.photos), 'photo', 'photos')} "
                f"from {counted(len(tally.plots), 'plot', 'plots')} and confirmed by experts."
            )
        items.append(
            Item(
                key=f"taxon:{taxon_id}:bestaetigt",
                kind="taxon",
                de=de,
                en=en,
                names=[name],
                numbers=[len(tally.photos), len(tally.plots)],
                refs={"artbestimmung": tally.predictions},
            )
        )
    for taxon_id, tally in ordered(proposed):
        taxon = taxa[taxon_id]
        name = taxon.canonical_name
        de_name = f" ({taxon.name_de})" if taxon.name_de else ""
        en_name = f" ({taxon.name_en})" if taxon.name_en else ""
        share = percent(tally.best)
        share_de = "über 99" if near_certain(tally.best) else str(share)
        share_en = "over 99" if near_certain(tally.best) else str(share)
        upper_de = "über 99" if near_certain(tally.best) else f"höchstens {share}"
        upper_en = "over 99" if near_certain(tally.best) else f"at most {share}"
        # Ohne Kalibrierung ist der Wert ein Modellwert und keine verlässliche Wahrscheinlichkeit.
        value_de = (
            "einer Wahrscheinlichkeit"
            if tally.calibrated
            else "einem nicht kalibrierten Modellwert"
        )
        value_en = "a probability" if tally.calibrated else "an uncalibrated model score"
        set_de, set_en = set_sentences(tally.set_sizes)
        review_de, review_en = (
            review_sentences(tally.review, tally.reasons, single) if tally.reasons else ("", "")
        )
        if single:
            de = (
                f"Für das Foto ist {name}{de_name} automatisch vorgeschlagen und nicht bestätigt, "
                f"mit {value_de} von {share_de} Prozent. {set_de} {review_de}"
            )
            en = (
                f"{name}{en_name} is suggested automatically for the photo and not confirmed, "
                f"with {value_en} of {share_en} percent. {set_en} {review_en}"
            )
        else:
            # Artbestimmungen und Fotos stehen beide im Satz, weil Ausschnitte eigene
            # Bestimmungen sind. Der Wert stammt vom ganzen Foto, sonst sagt der Satz es.
            runs = len(tally.predictions)
            region_de = " in einem Ausschnitt" if tally.best_from_region else ""
            region_en = " in a crop" if tally.best_from_region else ""
            de = (
                f"{name}{de_name} ist in {counted(runs, 'Artbestimmung', 'Artbestimmungen')} "
                f"auf {counted(len(tally.photos), 'Foto', 'Fotos')} automatisch vorgeschlagen "
                f"und nicht bestätigt, mit {value_de} von {upper_de} Prozent{region_de}. "
                f"{set_de} {review_de}"
            )
            en = (
                f"{name}{en_name} is suggested automatically in "
                f"{counted(runs, 'identification', 'identifications')} on "
                f"{counted(len(tally.photos), 'photo', 'photos')} and not confirmed, with "
                f"{value_en} of {upper_en} percent{region_en}. {set_en} {review_en}"
            )
        items.append(
            Item(
                key=f"taxon:{taxon_id}:vorgeschlagen",
                kind="taxon",
                de=de,
                en=en,
                names=[name],
                proposed_names=[name],
                proposed_common_names=[n for n in (taxon.name_de, taxon.name_en) if n],
                numbers=[
                    len(tally.photos),
                    share,
                    len(tally.predictions),
                    tally.review,
                    *sorted(set(tally.set_sizes)),
                ],
                refs={"artbestimmung": tally.predictions},
                set_sizes=sorted(set(tally.set_sizes)),
                review_reasons=tally.reasons,
            )
        )
    return items, taxa, set(confirmed)


async def _counts(db: AsyncSession, found: Scope) -> list[Item]:
    from feldblick.server.routes.counts import group_texts
    from feldblick.server.routes.density import plot_density

    photo_ids = [p.id for p in found.photos]
    if not photo_ids:
        return []
    rows = list(
        await db.scalars(
            select(CountResult).where(CountResult.photo_id.in_(photo_ids), CountResult.current)
        )
    )
    groups = sorted({(r.object_set, r.group_name) for r in rows})
    items: list[Item] = []
    for object_set, group in groups:
        label = group_texts(object_set, group)
        group_rows = [r for r in rows if (r.object_set, r.group_name) == (object_set, group)]
        if found.scope is SummaryScope.PHOTO:
            row = group_rows[0]
            items.append(
                Item(
                    key=f"zaehlung:{row.id}",
                    kind="zaehlung",
                    de=(
                        f"Auf dem Foto sind automatisch {fmt(row.expected, 'de', 1)} "
                        f"{label['de']} zu erwarten, 95-Prozent-Intervall {row.lower} bis "
                        f"{row.upper}."
                    ),
                    en=(
                        f"The photo is expected to show {fmt(row.expected, 'en', 1)} "
                        f"{label['en']} by automatic counting, 95 percent interval "
                        f"{row.lower} to {row.upper}."
                    ),
                    numbers=[round(row.expected, 1), row.lower, row.upper, 95],
                    refs={"zaehlung": [str(row.id)]},
                )
            )
            continue
        values: list[density.PlotDensity] = []
        for plot in found.plots:
            value, _ = await plot_density(db, plot, object_set, group)
            if value is not None:
                values.append(value)
        if not values:
            continue
        refs = {"zaehlung": [str(r.id) for r in group_rows]}
        if found.scope is SummaryScope.PLOT:
            value = values[0]
            items.append(
                Item(
                    key=f"dichte:{value.plot_id}:{object_set}:{group}",
                    kind="dichte",
                    de=(
                        f"Auf der Probefläche sind automatisch {fmt(value.count, 'de', 1)} "
                        f"{label['de']} auf {fmt(value.area_m2, 'de', 2)} Quadratmetern gezählt, "
                        f"das sind {fmt(value.density, 'de', 2)} je Quadratmeter."
                    ),
                    en=(
                        f"Automatic counting found {fmt(value.count, 'en', 1)} {label['en']} "
                        f"on {fmt(value.area_m2, 'en', 2)} square metres of the plot, which is "
                        f"{fmt(value.density, 'en', 2)} per square metre."
                    ),
                    numbers=[
                        round(value.count, 1),
                        round(value.area_m2, 2),
                        round(value.density, 2),
                    ],
                    refs=refs,
                )
            )
            continue
        survey = found.survey
        assert survey is not None
        result = density.estimate(
            values,
            survey.sampling_design.value,
            survey.total_area_m2,
            replicates=density.DEFAULT_REPLICATES,
            seed=density.DEFAULT_SEED,
            calibrated=all(r.calibrated for r in group_rows),
        )
        estimate = result["density"]
        if estimate is None:
            continue
        mean, low, high = (float(estimate[k]) for k in ("mean", "lower", "upper"))
        items.append(
            Item(
                key=f"dichte:{survey.id}:{object_set}:{group}",
                kind="dichte",
                de=(
                    f"Aus der automatischen Zählung auf {len(values)} Probeflächen ergibt sich "
                    f"für {label['de']} eine mittlere Dichte von {fmt(mean, 'de', 2)} je "
                    f"Quadratmeter mit einem 95-Prozent-Intervall von {fmt(low, 'de', 2)} bis "
                    f"{fmt(high, 'de', 2)}."
                ),
                en=(
                    f"Automatic counting on {len(values)} plots gives a mean density of "
                    f"{label['en']} of {fmt(mean, 'en', 2)} per square metre with a 95 percent "
                    f"interval from {fmt(low, 'en', 2)} to {fmt(high, 'en', 2)}."
                ),
                numbers=[round(mean, 2), round(low, 2), round(high, 2), 95, len(values)],
                refs=refs,
            )
        )
        for number, assumption in enumerate(result["assumptions"][:2]):
            items.append(
                Item(
                    key=f"annahme:{survey.id}:{object_set}:{group}:{number}",
                    kind="annahme",
                    de=assumption["de"],
                    en=assumption["en"],
                    refs=refs,
                )
            )
        if result.get("extrapolation"):
            total = result["extrapolation"]
            mid, low, high = (significant(float(total[k])) for k in ("total", "lower", "upper"))
            items.append(
                Item(
                    key=f"hochrechnung:{survey.id}:{object_set}:{group}",
                    kind="dichte",
                    de=(
                        f"Hochgerechnet auf {fmt(float(survey.total_area_m2 or 0), 'de')} "
                        f"Quadratmeter ergeben sich etwa {fmt(mid, 'de')} {label['de']}, "
                        f"95-Prozent-Intervall {fmt(low, 'de')} bis {fmt(high, 'de')}."
                    ),
                    en=(
                        f"Extrapolated to {fmt(float(survey.total_area_m2 or 0), 'en')} square "
                        f"metres this gives about {fmt(mid, 'en')} {label['en']}, "
                        f"95 percent interval {fmt(low, 'en')} to {fmt(high, 'en')}."
                    ),
                    numbers=[
                        round(float(survey.total_area_m2 or 0)),
                        round(mid),
                        round(low),
                        round(high),
                        95,
                    ],
                    refs=refs,
                )
            )
    return items


async def _composition(db: AsyncSession, found: Scope) -> list[Item]:
    from feldblick.server.routes.composition import _class_info, _plot_shares, _split

    if found.scope is SummaryScope.PHOTO or not found.plots:
        return []
    shares: Counter[str] = Counter()
    filled = 0
    for plot in found.plots:
        vegetation, _ = _split(await _plot_shares(db, plot))
        if vegetation:
            filled += 1
            shares.update(vegetation)
    if not filled:
        return []
    mean = {k: v / filled for k, v in shares.items()}
    top = sorted(mean.items(), key=lambda kv: (-kv[1], kv[0]))[:3]
    info = {i["key"]: i for i in await _class_info(db, [k for k, _ in top])}
    parts_de: list[str] = []
    parts_en: list[str] = []
    names: list[str] = []
    values: list[float] = []
    for key, share in top:
        label = info[key]["label"]
        scientific = info[key].get("scientific_name")
        if scientific:
            names.append(scientific)
        parts_de.append(f"{label['de']} mit {percent(share)} Prozent")
        parts_en.append(f"{label['en']} with {percent(share)} percent")
        values.append(percent(share))
    indices = composition.indices(list(mean.values()))
    shannon = indices.get("shannon")
    de = "Die häufigsten Klassen der Deckung sind " + _join(parts_de, "und") + "."
    en = "The most frequent cover classes are " + _join(parts_en, "and") + "."
    items = [
        Item(
            key=f"zusammensetzung:{found.scope.value}",
            kind="zusammensetzung",
            de=de,
            en=en,
            names=names,
            numbers=values,
            refs={"probeflaeche": [str(p.id) for p in found.plots]},
        )
    ]
    if shannon is not None and len(mean) > 1:
        items.append(
            Item(
                key=f"vielfalt:{found.scope.value}",
                kind="zusammensetzung",
                de=(
                    f"Der Shannon-Index der Deckungsanteile beträgt {fmt(float(shannon), 'de', 2)} "
                    f"bei {len(mean)} Klassen."
                ),
                en=(
                    f"The Shannon index of the cover shares is {fmt(float(shannon), 'en', 2)} "
                    f"across {len(mean)} classes."
                ),
                numbers=[round(float(shannon), 2), len(mean)],
            )
        )
    return items


def _join(parts: list[str], word: str) -> str:
    if len(parts) <= 1:
        return "".join(parts)
    return ", ".join(parts[:-1]) + f" {word} " + parts[-1]


async def _habitat(db: AsyncSession, found: Scope) -> list[Item]:
    query = select(HabitatContext).where(HabitatContext.current)
    if found.scope is SummaryScope.PHOTO and found.photo is not None:
        query = query.where(HabitatContext.photo_id == found.photo.id)
    else:
        query = query.where(
            HabitatContext.plot_id.in_([p.id for p in found.plots]),
            HabitatContext.photo_id.is_(None),
        )
    contexts = list(await db.scalars(query.order_by(HabitatContext.created_at)))
    items: list[Item] = []
    classes: dict[str, float] = defaultdict(float)
    labels: dict[str, dict[str, str]] = {}
    radius = 0.0
    landcover_refs: list[str] = []
    covered = 0
    for context in contexts:
        cover = context.landcover_composition or {}
        if cover.get("status") == "ok" and cover.get("anteile"):
            covered += 1
            for code, share in cover["anteile"].items():
                classes[code] += float(share)
                labels[code] = (cover.get("namen") or {}).get(code) or {"de": code, "en": code}
            radius = float(cover.get("umkreis_m") or radius)
            landcover_refs += [str(e) for e in context.evidence_ids]
    if classes:
        code, total = max(classes.items(), key=lambda kv: (kv[1], kv[0]))
        share = percent(total / covered)
        items.append(
            Item(
                key=f"landbedeckung:{found.scope.value}",
                kind="landbedeckung",
                de=(
                    f"Die Landbedeckung im Umkreis von {round(radius)} Metern ist laut ESA "
                    f"WorldCover zu {share} Prozent {labels[code]['de']}."
                ),
                en=(
                    f"Land cover within {round(radius)} metres is {share} percent "
                    f"{labels[code]['en']} according to ESA WorldCover."
                ),
                numbers=[round(radius), share],
                refs={"beleg": landcover_refs},
            )
        )
    seen: set[str] = set()
    for context in contexts:
        for area in context.protected_areas or []:
            if area["id"] in seen:
                continue
            seen.add(area["id"])
            label = area.get("kategorie_name") or {"de": area["kategorie"], "en": area["kategorie"]}
            items.append(
                Item(
                    key=f"schutzgebiet:{area['id']}",
                    kind="schutzgebiet",
                    de=f"Laut BfN liegt der Ort im Gebiet „{area['name']}“ ({label['de']}).",
                    en=f"According to BfN the site lies in “{area['name']}” ({label['en']}).",
                    protection=True,
                    refs={"beleg": [str(e) for e in context.evidence_ids]},
                )
            )
        near = context.nearest_protected_area
        if near and near.get("id") and near["id"] not in seen and near.get("abstand_m"):
            seen.add(near["id"])
            label = near.get("kategorie_name") or {"de": near["kategorie"], "en": near["kategorie"]}
            distance = round(float(near["abstand_m"]))
            items.append(
                Item(
                    key=f"schutzgebiet_naechstes:{near['id']}",
                    kind="schutzgebiet",
                    de=(
                        f"Laut BfN ist das nächste Schutzgebiet „{near['name']}“ ({label['de']}) "
                        f"{distance} Meter entfernt."
                    ),
                    en=(
                        f"According to BfN the nearest protected area is “{near['name']}” "
                        f"({label['en']}), {distance} metres away."
                    ),
                    numbers=[distance],
                    protection=True,
                    refs={"beleg": [str(e) for e in context.evidence_ids]},
                )
            )
        suggestion = context.habitat_suggestion or {}
        if context.conflict and suggestion.get("vorschlag") in habitat.HABITAT_LABELS:
            label = habitat.HABITAT_LABELS[suggestion["vorschlag"]]
            share = percent(float(suggestion.get("wahrscheinlichkeit") or 0.0))
            items.append(
                Item(
                    key=f"widerspruch:{context.id}",
                    kind="lebensraum",
                    de=(
                        f"Automatisch vorgeschlagen ist der Lebensraum {label[0]} mit {share} "
                        "Prozent, das passt nicht zur Landbedeckung laut ESA WorldCover."
                    ),
                    en=(
                        f"The automatically suggested habitat is {label[1].lower()} with {share} "
                        "percent, which does not match the land cover according to ESA WorldCover."
                    ),
                    numbers=[share],
                    refs={"lebensraum": [str(context.id)]},
                )
            )
    return items


RADIUS = re.compile(r"Umkreis von ([\d.,]+) km")


async def _descriptions(db: AsyncSession, found: Scope) -> list[Item]:
    """Die neuesten Bildbeschreibungen der Fotos, höchstens `MAX_DESCRIPTIONS`."""
    photos = {p.id: p for p in found.photos}
    rows = await image_description.current(db, list(photos))
    newest = sorted(rows.items(), key=lambda kv: (kv[1].created_at, str(kv[1].id)), reverse=True)
    items: list[Item] = []
    for photo_id, row in sorted(newest[:MAX_DESCRIPTIONS], key=lambda kv: photos[kv[0]].file_name):
        photo = photos[photo_id]
        items.append(
            Item(
                key=f"bildbeschreibung:{row.id}",
                kind=IMAGE_DESCRIPTION,
                de=(
                    f"Die ungeprüfte automatische Bildbeschreibung von Foto {photo.file_name} "
                    f"durch ein Bild-Sprach-Modell lautet „{row.content.get('de', '')}“."
                ),
                en=(
                    f"The unreviewed automatic image description of photo {photo.file_name} "
                    f"by a vision language model reads “{row.content.get('en', '')}”."
                ),
                refs={"beleg": [str(row.id)], "foto": [str(photo.id)]},
            )
        )
    return items


async def occurrence_counts(
    db: AsyncSession, photos: list[Photo], gbif_keys: set[int]
) -> dict[int, tuple[float, int, str]]:
    """Fundmeldungen je Taxon aus dem kleinsten Umkreis, mit Umkreis, Zahl und Beleg."""
    if not gbif_keys or not photos:
        return {}
    rows = list(
        await db.scalars(
            select(Evidence).where(
                Evidence.kind == EvidenceKind.GBIF_OCCURRENCES,
                Evidence.photo_id.in_([p.id for p in photos]),
                Evidence.title.like("GBIF-Nachweise im Umkreis%"),
            )
        )
    )
    best: dict[int, tuple[float, int, str]] = {}
    for row in rows:
        radius = row.content.get("umkreis_km")
        if radius is None:
            match = RADIUS.search(row.title)
            radius = float(match[1].replace(",", ".")) if match else None
        if radius is None:
            continue
        for key, count in (row.content.get("zaehlungen") or {}).items():
            gbif_key = int(key)
            if gbif_key not in gbif_keys:
                continue
            current = best.get(gbif_key)
            if current is None or float(radius) < current[0]:
                best[gbif_key] = (float(radius), int(count), str(row.id))
    return best


async def _occurrences(
    db: AsyncSession, found: Scope, taxa: dict[int, Taxon], confirmed: set[int]
) -> list[Item]:
    keyed = {t.gbif_key: t for t in taxa.values() if t.gbif_key}
    best = await occurrence_counts(db, found.photos, set(keyed))
    items = []
    for gbif_key, (radius, count, evidence_id) in sorted(best.items()):
        taxon = keyed[gbif_key]
        name = taxon.canonical_name
        # Fundmeldungen machen aus einem Vorschlag keine Bestimmung. Der Eintrag sagt das selbst.
        proposed = taxon.id not in confirmed
        of_de = f"des nur vorgeschlagenen Taxons {name}" if proposed else f"von {name}"
        of_en = f"{name}, which is only suggested," if proposed else name
        items.append(
            Item(
                key=f"fundmeldungen:{gbif_key}",
                kind="fundmeldungen",
                de=(
                    f"Laut GBIF gibt es im Umkreis von {fmt(radius, 'de')} Kilometern {count} "
                    f"Fundmeldungen {of_de}."
                ),
                en=(
                    f"According to GBIF there are {count} occurrence records of {of_en} within "
                    f"{fmt(radius, 'en')} kilometres."
                ),
                names=[name],
                proposed_names=[name] if proposed else [],
                proposed_common_names=(
                    [n for n in (taxon.name_de, taxon.name_en) if n] if proposed else []
                ),
                numbers=[radius, count],
                refs={"beleg": [evidence_id]},
            )
        )
    return items


async def _taxon_sources(
    db: AsyncSession, taxa: dict[int, Taxon], confirmed: set[int]
) -> list[Item]:
    if not confirmed:
        return []
    rows = list(
        await db.scalars(
            select(TaxonSource).where(
                TaxonSource.taxon_id.in_(confirmed), TaxonSource.status.in_(("ok", "teilweise"))
            )
        )
    )
    items: list[Item] = []
    for row in sorted(rows, key=lambda r: (taxa[r.taxon_id].canonical_name, r.service)):
        name = taxa[row.taxon_id].canonical_name
        refs = {"beleg": [str(e) for e in row.evidence_ids]}
        if row.service == "gbif":
            threat = (row.summary or {}).get("gefaehrdung")
            if threat and threat.get("code"):
                items.append(
                    Item(
                        key=f"gefaehrdung:{row.taxon_id}",
                        kind="gefaehrdung",
                        de=(
                            f"Laut IUCN Red List, über GBIF, hat {name} die Kategorie "
                            f"{threat['code']}."
                        ),
                        en=(
                            f"According to the IUCN Red List, via GBIF, {name} has the "
                            f"category {threat['code']}."
                        ),
                        names=[name],
                        protection=True,
                        refs=refs,
                    )
                )
        if row.service == "globi":
            for group in (row.summary or {}).get("interaktionen", []):
                if group.get("status") != "ok" or not group.get("partner_gesamt"):
                    continue
                partners = [p["taxon"] for p in group.get("partner", [])[:MAX_PARTNERS]]
                label = group["bezeichnung"]
                total = int(group["partner_gesamt"])
                items.append(
                    Item(
                        key=f"interaktion:{row.taxon_id}:{group['art']}",
                        kind="interaktion",
                        de=(
                            f"Laut GloBI sind für {name} {total} Partnertaxa der Beziehung "
                            f"„{label['de']}“ dokumentiert, darunter {_join(partners, 'und')}."
                        ),
                        en=(
                            f"According to GloBI {total} partner taxa of the relation "
                            f"“{label['en']}” are documented for {name}, including "
                            f"{_join(partners, 'and')}."
                        ),
                        names=[name, *partners],
                        numbers=[total],
                        refs=refs,
                    )
                )
    return items


async def _reports(
    db: AsyncSession,
    found: Scope,
    taxa: list[Taxon],
    settings: Settings | None,
    llm: LlmClient | None,
) -> list[Item]:
    """Zitate aus Berichten des Projekts zu bestätigten Taxa, mit Seite."""
    if not taxa:
        return []
    from feldblick.reports.quotes import quote_items

    genera = await known_genera(db) | {t.genus for t in taxa if t.genus}
    return await quote_items(db, settings, llm, found.project_id, taxa, genera)


async def build(
    db: AsyncSession,
    scope: SummaryScope,
    scope_id: uuid.UUID,
    *,
    settings: Settings | None = None,
    llm: LlmClient | None = None,
) -> Package | None:
    """Stellt das Belegpaket zusammen. None, wenn es den Bereich nicht gibt.

    Mit Einstellungen und Client fragt die Suche in Berichten auch Einbettungen ab, sonst nur
    den Volltext."""
    found = await resolve(db, scope, scope_id)
    if found is None:
        return None
    package = Package(scope=scope, scope_id=str(scope_id), project_id=str(found.project_id))
    taxa_items, taxa, confirmed = await _taxa(db, found)
    # Bestätigte Taxa in der Reihenfolge ihrer Einträge, also die häufigsten zuerst.
    quoted = [
        taxa[int(item.key.split(":")[1])] for item in taxa_items if item.key.endswith(":bestaetigt")
    ]
    for item in [
        *_context(found),
        *taxa_items,
        *await _counts(db, found),
        *await _composition(db, found),
        *await _habitat(db, found),
        *await _descriptions(db, found),
        *await _occurrences(db, found, taxa, confirmed),
        *await _taxon_sources(db, taxa, confirmed),
        *await _reports(db, found, quoted, settings, llm),
    ]:
        package.add(item)
    return package


async def known_genera(db: AsyncSession) -> set[str]:
    """Gattungen aller bekannten Taxa, für die Erkennung wissenschaftlicher Namen."""
    rows = await db.scalars(select(Taxon.genus).where(Taxon.genus.is_not(None)).distinct())
    return {g for g in rows if g}
